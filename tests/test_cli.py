import json
from pathlib import Path

from agent_output_contract.cli import main


def test_json_contract_passes(tmp_path, capsys):
    (tmp_path / "README.md").write_text("# Demo\n\n## Install\n\n## Usage\n", encoding="utf-8")
    (tmp_path / "package.json").write_text('{"ok": true}', encoding="utf-8")
    contract = tmp_path / "contract.json"
    contract.write_text(json.dumps({
        "required_files": ["README.md"],
        "forbidden_paths": [".env"],
        "json_files": ["package.json"],
        "files": {
            "README.md": {
                "contains": ["## Usage"],
                "regex_contains": [r"^## Usage$"],
                "not_regex_contains": [r"TODO: ship without tests"],
                "markdown_headings": ["Install", "Usage"],
            }
        },
    }), encoding="utf-8")
    assert main(["check", "--contract", str(contract), "--root", str(tmp_path)]) == 0
    assert "all checks passed" in capsys.readouterr().out


def test_missing_file_fails(tmp_path, capsys):
    contract = tmp_path / "contract.json"
    contract.write_text(json.dumps({"required_files": ["README.md"]}), encoding="utf-8")
    assert main(["check", "--contract", str(contract), "--root", str(tmp_path)]) == 1
    assert "no files matched" in capsys.readouterr().err


def test_json_output(tmp_path, capsys):
    contract = tmp_path / "contract.json"
    contract.write_text(json.dumps({"required_files": ["README.md"]}), encoding="utf-8")
    assert main(["check", "--contract", str(contract), "--root", str(tmp_path), "--json"]) == 1
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is False
    assert payload["failures"]


def test_regex_checks_fail_on_missing_required_and_present_forbidden(tmp_path, capsys):
    (tmp_path / "handoff.md").write_text("# Handoff\n\nTODO: ship without tests\n", encoding="utf-8")
    contract = tmp_path / "contract.json"
    contract.write_text(json.dumps({
        "files": {
            "handoff.md": {
                "regex_contains": [r"^## Verification$"],
                "not_regex_contains": [r"TODO: ship without tests"],
            }
        }
    }), encoding="utf-8")
    assert main(["check", "--contract", str(contract), "--root", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "does not match regex" in err
    assert "matches forbidden regex" in err


def test_invalid_regex_reports_contract_failure(tmp_path, capsys):
    (tmp_path / "README.md").write_text("# Demo\n", encoding="utf-8")
    contract = tmp_path / "contract.json"
    contract.write_text(json.dumps({"files": {"README.md": {"regex_contains": ["["]}}}), encoding="utf-8")
    assert main(["check", "--contract", str(contract), "--root", str(tmp_path)]) == 1
    assert "invalid required regex" in capsys.readouterr().err
