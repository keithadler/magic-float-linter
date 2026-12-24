"""What scripts and CI jobs rely on: exit codes, stdout vs stderr, and never
reporting success for a check that did not happen."""

import json
import os
import subprocess
import sys

import pytest

import exact_linter
from exact_linter.cli import main

PLANTED = "RAD_PER_DEG = 0.017453292519943295\n"


def run(*args, cwd, text=True, **env):
    return subprocess.run(
        [sys.executable, "-m", "exact_linter", *args],
        cwd=cwd,
        capture_output=True,
        text=text,
        env={**os.environ, **env},
    )


def test_version(capsys):
    with pytest.raises(SystemExit) as exit_info:
        main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out == f"exact {exact_linter.__version__}\n"


def test_runs_as_a_module(tmp_path):
    (tmp_path / "p.py").write_text(PLANTED)
    result = run(cwd=tmp_path)
    assert result.returncode == 1
    assert "pi/180" in result.stdout


def test_missing_path_is_an_error(tmp_path, capsys):
    (tmp_path / "p.py").write_text("x = 1\n")
    assert main([str(tmp_path / "p.py"), str(tmp_path / "typo.py")]) == 2
    captured = capsys.readouterr()
    assert "no such file or directory" in captured.err and "typo.py" in captured.err
    assert captured.out == ""


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (b"def broken(:\n", "cannot parse"),
        (b"x = 1\ny = '\xff'\n", "cannot decode"),
        (b"# coding: no-such-codec\nx = 1\n", "cannot decode"),
        (b"x = 1\0\n", "cannot"),
    ],
)
def test_unreadable_file_is_reported(tmp_path, capsys, data, reason):
    (tmp_path / "bad.py").write_bytes(data)
    (tmp_path / "good.py").write_text(PLANTED)
    assert main([str(tmp_path), "--json"]) == 1  # the rest is still checked
    captured = capsys.readouterr()
    assert "bad.py" in captured.err and "not checked" in captured.err and reason in captured.err
    assert len(json.loads(captured.out)["findings"]) == 1  # and stdout stays valid


def test_no_python_files_is_reported(tmp_path, capsys):
    (tmp_path / "notes.txt").write_text("0.017453292519943295")
    assert main([str(tmp_path)]) == 0
    assert "no Python files found" in capsys.readouterr().err


def test_named_file_is_checked_whatever_it_is_called(tmp_path, capsys):
    script = tmp_path / "convert"
    script.write_text(f"#!/usr/bin/env python\n{PLANTED}")
    assert main([str(script)]) == 1


def test_file_with_byte_order_mark_is_checked(tmp_path, capsys):
    (tmp_path / "p.py").write_text(PLANTED, encoding="utf-8-sig")
    assert main([str(tmp_path)]) == 1


def test_file_named_twice_is_reported_once(tmp_path, capsys):
    (tmp_path / "p.py").write_text(PLANTED)
    main([str(tmp_path), str(tmp_path / "p.py"), "--json"])
    assert len(json.loads(capsys.readouterr().out)["findings"]) == 1


def test_columns_count_characters_not_bytes(tmp_path, capsys):
    (tmp_path / "p.py").write_text("θθθ = 0.017453292519943295\n", encoding="utf-8")
    main([str(tmp_path), "--json"])
    assert json.loads(capsys.readouterr().out)["findings"][0]["col"] == 7


@pytest.mark.parametrize(
    ("before", "after"),
    [
        (
            b"x = 1\nR = 0.017453292519943295\ny = 3.141592653589793",  # no newline at the end
            b"import math\nx = 1\nR = math.pi / 180\ny = math.pi",
        ),
        (b"x = 1\r\ny = 3.141592653589793\r\n", b"import math\r\nx = 1\r\ny = math.pi\r\n"),
        (b"\xef\xbb\xbfy = 3.141592653589793\n", b"\xef\xbb\xbfimport math\ny = math.pi\n"),
        (
            b"# coding: latin-1\ns = 'caf\xe9'; y = 3.141592653589793\n",
            b"# coding: latin-1\nimport math\ns = 'caf\xe9'; y = math.pi\n",
        ),
    ],
    ids=["no newline at the end", "crlf", "byte order mark", "latin-1"],
)
def test_diff_stdout_is_a_patch_that_applies(tmp_path, before, after):
    file = tmp_path / "p.py"
    file.write_bytes(before)
    result = run("p.py", "--diff", cwd=tmp_path, text=False)  # --diff alone means --fix --diff
    assert result.returncode == 0
    assert file.read_bytes() == before
    assert b"would be fixed" in result.stderr
    apply = ["git", "-c", "core.autocrlf=false", "apply", "-p0"]
    subprocess.run(apply, input=result.stdout, cwd=tmp_path, check=True, capture_output=True)
    assert file.read_bytes() == after


def test_name_outside_the_output_encoding_is_not_a_crash(tmp_path):
    # what Windows does with a pipe
    (tmp_path / "p.py").write_text("θ = 3.14159\n", encoding="utf-8")
    result = run("p.py", cwd=tmp_path, PYTHONIOENCODING="cp1252")
    assert result.returncode == 1
    assert result.stderr == ""
    assert "3.14159  (\\u03b8)" in result.stdout


def test_jobs_do_not_change_the_result(tmp_path, capsys):
    for index in range(6):
        (tmp_path / f"m{index}.py").write_text(f"x{index} = 1\n" * index + PLANTED)
    outputs = []
    for jobs in ("1", "3"):
        assert main([str(tmp_path), "--jobs", jobs]) == 1
        outputs.append(capsys.readouterr().out)
    assert outputs[0] == outputs[1]
    assert main([str(tmp_path), "--jobs", "-1"]) == 2


def test_closed_pipe_is_not_a_crash(tmp_path):
    (tmp_path / "p.py").write_text("x = 0.017453292519943295\n" * 5000)
    with subprocess.Popen(
        [sys.executable, "-m", "exact_linter", "p.py"],
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as process:
        process.stdout.readline()
        process.stdout.close()
        assert process.stderr.read() == b""


def test_command_line_selection_replaces_configured_selection(tmp_path, capsys):
    (tmp_path / "pyproject.toml").write_text('[tool.exact]\nselect = ["recognized"]\n')
    (tmp_path / "p.py").write_text(f"{PLANTED}SHORT = 3.14159\n")
    main([str(tmp_path), "--truncation-only", "--json"])
    findings = json.loads(capsys.readouterr().out)["findings"]
    assert [finding["literal"] for finding in findings] == ["3.14159"]


# --- identify ---


@pytest.mark.parametrize("value", ["nan", "inf", "-inf", "1e400"])
def test_identify_rejects_values_that_are_not_finite(value, capsys):
    assert main(["identify", value]) == 2
    assert "not a finite number" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("value", "form"),
    [("-3.14159", "-pi"), ("-1.602176634e-19", "-(elementary charge e)"), ("+3.14159", "pi")],
)
def test_identify_signed(value, form, capsys):
    assert main(["identify", value]) == 0
    assert f"{value} = {form}" in capsys.readouterr().out


def test_identify_describes_a_typo_as_one(capsys):
    assert main(["identify", "2.71827"]) == 0
    out = capsys.readouterr().out
    assert "2.71827 ~ e - LIKELY TYPO" in out
    assert "matches all" not in out


def test_identify_knows_the_project_constants(tmp_path, monkeypatch, capsys):
    (tmp_path / "pyproject.toml").write_text(
        '[tool.exact.constants]\nRHO = { value = "1.32471795724474602596" }\n'
    )
    monkeypatch.chdir(tmp_path)
    assert main(["identify", "1.324717957244746"]) == 0
    assert "= RHO" in capsys.readouterr().out
