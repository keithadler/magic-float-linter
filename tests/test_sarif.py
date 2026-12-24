import json
from pathlib import Path

from exact_linter.cli import main
from exact_linter.report import render_github
from exact_linter.scan import scan_source


def test_sarif_output_structure(tmp_path, capsys):
    (tmp_path / "p.py").write_text(
        "FULL = 3.141592653589793\nSHORT = 3.14159\n"
    )
    code = main([str(tmp_path), "--format", "sarif", "--exit-zero"])
    assert code == 0
    doc = json.loads(capsys.readouterr().out)

    assert doc["version"] == "2.1.0"
    run = doc["runs"][0]
    assert run["tool"]["driver"]["name"] == "exact"
    rule_ids = {rule["id"] for rule in run["tool"]["driver"]["rules"]}
    assert rule_ids == {
        "recognized-constant",
        "truncated-constant",
        "mistyped-constant",
        "recognized-sequence",
    }

    results = run["results"]
    assert len(results) == 2
    by_rule = {r["ruleId"]: r for r in results}
    assert by_rule["recognized-constant"]["level"] == "note"
    assert by_rule["truncated-constant"]["level"] == "warning"
    assert "lost digits" in by_rule["truncated-constant"]["message"]["text"]

    location = results[0]["locations"][0]["physicalLocation"]
    assert location["artifactLocation"]["uri"].endswith("p.py")
    assert location["region"]["startLine"] in (1, 2)
    assert location["region"]["startColumn"] >= 1


def test_sarif_empty_findings_is_valid(tmp_path, capsys):
    (tmp_path / "clean.py").write_text("x = 1\n")
    main([str(tmp_path), "--format", "sarif"])
    doc = json.loads(capsys.readouterr().out)
    assert doc["runs"][0]["results"] == []


def _sarif(path, capsys):
    main([str(path), "--format", "sarif", "--exit-zero"])
    return json.loads(capsys.readouterr().out)["runs"][0]


def test_sarif_typo_has_its_own_rule(tmp_path, capsys):
    (tmp_path / "p.py").write_text("E = 2.71827\n")
    run = _sarif(tmp_path, capsys)
    (result,) = run["results"]
    assert result["ruleId"] == "mistyped-constant"
    assert result["level"] == "warning"
    assert result["message"]["text"] == "2.71827 is likely a typo for e; did you mean math.e?"
    assert run["tool"]["driver"]["rules"][result["ruleIndex"]]["id"] == "mistyped-constant"


def test_sarif_columns_and_paths(tmp_path, monkeypatch, capsys):
    (tmp_path / "my file.py").write_text("π = 3.141592653589793\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    for path in (".", "my file.py", tmp_path / "my file.py"):
        run = _sarif(path, capsys)
        assert run["columnKind"] == "unicodeCodePoints"
        location = run["results"][0]["locations"][0]["physicalLocation"]
        assert location["artifactLocation"]["uri"] == "my%20file.py"
        assert location["region"] == {"startLine": 1, "startColumn": 5, "endColumn": 22}


def test_sarif_path_outside_the_working_directory(tmp_path, monkeypatch, capsys):
    (tmp_path / "p.py").write_text("x = 3.141592653589793\n")
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.chdir(tmp_path / "elsewhere")
    location = _sarif(tmp_path, capsys)["results"][0]["locations"][0]["physicalLocation"]
    assert location["artifactLocation"]["uri"] == (tmp_path / "p.py").as_uri()


def test_github_annotations_are_escaped():
    # not a real file: Windows does not allow such a name
    scan = scan_source("x = 3.14159\n", Path("a,b:c%.py"))
    assert render_github(scan.findings) == (
        "::warning file=a%2Cb%3Ac%25.py,line=1,col=5::3.14159 is pi; suggest math.pi"
    )
