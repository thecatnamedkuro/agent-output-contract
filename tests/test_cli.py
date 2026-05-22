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
        "files": {"README.md": {"contains": ["## Usage"], "markdown_headings": ["Install", "Usage"]}},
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
