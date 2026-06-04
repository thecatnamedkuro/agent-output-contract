from __future__ import annotations

import argparse
import fnmatch
import json
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


@dataclass
class Failure:
    check: str
    message: str


def load_contract(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".json"}:
        data = json.loads(text)
    else:
        try:
            import yaml  # type: ignore
        except Exception as exc:
            raise ValueError(
                "YAML contracts require PyYAML; use JSON or install agent-output-contract[yaml]"
            ) from exc
        data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ValueError("contract must be a mapping/object")
    return data


def iter_files(root: Path) -> list[Path]:
    return [p for p in root.rglob("*") if p.is_file() and ".git" not in p.parts]


def match_paths(root: Path, pattern: str) -> list[Path]:
    normalized = pattern.replace("\\", "/")
    files = iter_files(root)
    direct = root / pattern
    matches: list[Path] = []
    if direct.exists() and direct.is_file():
        matches.append(direct)
    for p in files:
        rel = p.relative_to(root).as_posix()
        if fnmatch.fnmatch(rel, normalized):
            matches.append(p)
    # stable de-dupe
    seen = set()
    result = []
    for p in matches:
        if p not in seen:
            seen.add(p)
            result.append(p)
    return sorted(result)


def markdown_heading_titles(text: str) -> set[str]:
    titles: set[str] = set()
    for line in text.splitlines():
        match = re.match(r"^#{1,6}\s+(.+?)\s*#*\s*$", line)
        if match:
            titles.add(match.group(1).strip())
    return titles


def validate(contract: dict[str, Any], root: Path) -> list[Failure]:
    failures: list[Failure] = []

    for pattern in contract.get("required_files", []) or []:
        if not match_paths(root, str(pattern)):
            failures.append(Failure("required_files", f"no files matched {pattern!r}"))

    for pattern in contract.get("forbidden_paths", []) or []:
        matches = match_paths(root, str(pattern))
        if matches:
            rels = ", ".join(p.relative_to(root).as_posix() for p in matches[:5])
            failures.append(Failure("forbidden_paths", f"{pattern!r} matched forbidden file(s): {rels}"))

    json_patterns = contract.get("json_files", []) or []
    for pattern in json_patterns:
        matches = match_paths(root, str(pattern))
        if not matches:
            failures.append(Failure("json_files", f"no JSON files matched {pattern!r}"))
            continue
        for path in matches:
            try:
                json.loads(path.read_text(encoding="utf-8"))
            except Exception as exc:
                failures.append(Failure("json_files", f"{path.relative_to(root)} is not valid JSON: {exc}"))

    file_checks = contract.get("files", {}) or {}
    if not isinstance(file_checks, dict):
        failures.append(Failure("files", "files must be a mapping of path/glob to checks"))
        return failures

    for pattern, checks in file_checks.items():
        if checks is None:
            checks = {}
        if not isinstance(checks, dict):
            failures.append(Failure("files", f"checks for {pattern!r} must be a mapping"))
            continue
        matches = match_paths(root, str(pattern))
        if not matches:
            failures.append(Failure("files", f"no files matched {pattern!r}"))
            continue
        for path in matches:
            rel = path.relative_to(root).as_posix()
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                text = path.read_text(errors="ignore")
            max_bytes = checks.get("max_bytes")
            if max_bytes is not None and path.stat().st_size > int(max_bytes):
                failures.append(Failure("max_bytes", f"{rel} exceeds {max_bytes} bytes"))
            for needle in checks.get("contains", []) or []:
                if str(needle) not in text:
                    failures.append(Failure("contains", f"{rel} does not contain {needle!r}"))
            for needle in checks.get("not_contains", []) or []:
                if str(needle) in text:
                    failures.append(Failure("not_contains", f"{rel} contains forbidden text {needle!r}"))
            for pattern_text in checks.get("regex_contains", []) or []:
                try:
                    if not re.search(str(pattern_text), text, flags=re.MULTILINE):
                        failures.append(Failure("regex_contains", f"{rel} does not match regex {pattern_text!r}"))
                except re.error as exc:
                    failures.append(Failure("regex_contains", f"{rel} has invalid required regex {pattern_text!r}: {exc}"))
            for pattern_text in checks.get("not_regex_contains", []) or []:
                try:
                    if re.search(str(pattern_text), text, flags=re.MULTILINE):
                        failures.append(Failure("not_regex_contains", f"{rel} matches forbidden regex {pattern_text!r}"))
                except re.error as exc:
                    failures.append(Failure("not_regex_contains", f"{rel} has invalid forbidden regex {pattern_text!r}: {exc}"))
            required_headings = set(str(h) for h in (checks.get("markdown_headings", []) or []))
            if required_headings:
                actual = markdown_heading_titles(text)
                for missing in sorted(required_headings - actual):
                    failures.append(Failure("markdown_headings", f"{rel} is missing Markdown heading {missing!r}"))
    return failures


def format_failures(failures: Iterable[Failure]) -> str:
    return "\n".join(f"[{f.check}] {f.message}" for f in failures)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Validate agent deliverables against a file contract.")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser("check", help="run contract checks")
    check.add_argument("--contract", default="agent-output-contract.yml", help="YAML or JSON contract path")
    check.add_argument("--root", default=".", help="repository/output root to inspect")
    check.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "check":
        root = Path(args.root).resolve()
        contract_path = Path(args.contract).resolve()
        try:
            if not root.exists() or not root.is_dir():
                raise ValueError(f"root is not a directory: {root}")
            contract = load_contract(contract_path)
            failures = validate(contract, root)
        except Exception as exc:
            if args.json:
                print(json.dumps({"ok": False, "error": str(exc), "failures": []}, indent=2))
            else:
                print(f"agent-output-contract error: {exc}", file=sys.stderr)
            return 2
        if args.json:
            print(json.dumps({"ok": not failures, "failures": [f.__dict__ for f in failures]}, indent=2))
        elif failures:
            print(format_failures(failures), file=sys.stderr)
        else:
            print("agent-output-contract: all checks passed")
        return 1 if failures else 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
