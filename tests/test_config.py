from pathlib import Path

import pytest

from exact_linter.cli import main
from exact_linter.config import ConfigError, load_config

PLANTED = "RAD_PER_DEG = 0.017453292519943295\n"


def test_load_config_walks_up(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[tool.exact]\nmin_surplus = 5.5\n")
    nested = tmp_path / "src" / "pkg"
    nested.mkdir(parents=True)
    config = load_config(nested)
    assert config.min_surplus == 5.5
    assert config.source == tmp_path / "pyproject.toml"


def test_load_config_kebab_case_keys(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[tool.exact]\nmin-surplus = 3.0\n")
    assert load_config(tmp_path).min_surplus == 3.0


def test_load_config_missing_section_keeps_walking(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[tool.exact]\nmin_surplus = 4.0\n")
    nested = tmp_path / "sub"
    nested.mkdir()
    (nested / "pyproject.toml").write_text("[tool.other]\nx = 1\n")
    assert load_config(nested).min_surplus == 4.0


def test_load_config_defaults_without_pyproject(tmp_path):
    config = load_config(tmp_path)
    assert config.min_surplus is None
    assert config.exclude == ()
    assert config.source is None


def test_config_min_surplus_suppresses_finding(tmp_path, capsys):
    (tmp_path / "p.py").write_text(PLANTED)
    assert main([str(tmp_path)]) == 1  # found with defaults
    capsys.readouterr()
    (tmp_path / "pyproject.toml").write_text("[tool.exact]\nmin_surplus = 99.0\n")
    assert main([str(tmp_path)]) == 0  # config gate suppresses it


def test_cli_flag_beats_config(tmp_path, capsys):
    (tmp_path / "p.py").write_text(PLANTED)
    (tmp_path / "pyproject.toml").write_text("[tool.exact]\nmin_surplus = 99.0\n")
    assert main([str(tmp_path), "--min-surplus", "2.0"]) == 1


def test_config_exclude_patterns(tmp_path, capsys):
    generated = tmp_path / "generated"
    generated.mkdir()
    (generated / "g.py").write_text(PLANTED)
    (tmp_path / "p.py").write_text(PLANTED)
    (tmp_path / "pyproject.toml").write_text('[tool.exact]\nexclude = ["generated/*"]\n')
    main([str(tmp_path), "--exit-zero"])
    out = capsys.readouterr().out
    assert "p.py" in out
    assert "g.py" not in out


def test_config_min_digits(tmp_path, capsys):
    (tmp_path / "p.py").write_text("SHORT_PI = 3.1415927\n")  # 8 digits
    assert main([str(tmp_path)]) == 1
    capsys.readouterr()
    (tmp_path / "pyproject.toml").write_text("[tool.exact]\nmin_digits = 10\n")
    assert main([str(tmp_path)]) == 0


def test_config_truncation_only(tmp_path, capsys):
    (tmp_path / "p.py").write_text("FULL = 3.141592653589793\n")
    (tmp_path / "pyproject.toml").write_text("[tool.exact]\ntruncation_only = true\n")
    assert main([str(tmp_path)]) == 0  # recognized but not truncated -> filtered


def test_config_exclude_tests(tmp_path, capsys):
    (tmp_path / "test_p.py").write_text(PLANTED)
    (tmp_path / "pyproject.toml").write_text("[tool.exact]\nexclude_tests = true\n")
    assert main([str(tmp_path)]) == 0


def test_config_select(tmp_path, capsys):
    (tmp_path / "p.py").write_text("FULL = 3.141592653589793\n")
    (tmp_path / "pyproject.toml").write_text('[tool.exact]\nselect = ["truncated"]\n')
    assert main([str(tmp_path)]) == 0  # recognized (not truncated) -> filtered by select


def test_config_ignore(tmp_path, capsys):
    (tmp_path / "p.py").write_text("SHORT = 3.14159\n")
    (tmp_path / "pyproject.toml").write_text('[tool.exact]\nignore = ["truncated"]\n')
    assert main([str(tmp_path)]) == 0


def test_cli_select_beats_config(tmp_path, capsys):
    (tmp_path / "p.py").write_text("FULL = 3.141592653589793\n")
    (tmp_path / "pyproject.toml").write_text('[tool.exact]\nselect = ["truncated"]\n')
    assert main([str(tmp_path), "--select", "recognized"]) == 1


def test_config_bad_toml_is_an_error(tmp_path, capsys):
    # it may hold settings that would have failed the check, so carrying on
    # with the defaults would be reporting success on something never tried
    (tmp_path / "pyproject.toml").write_text("this is [not toml")
    with pytest.raises(ConfigError, match="invalid TOML"):
        load_config(tmp_path)
    assert main([str(tmp_path)]) == 2
    assert "invalid TOML" in capsys.readouterr().err


def test_load_config_from_file_path(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[tool.exact]\nmin_surplus = 7.0\n")
    target = tmp_path / "mod.py"
    target.write_text("x = 1\n")
    assert load_config(target).min_surplus == 7.0


def test_config_path_object_source(tmp_path):
    (tmp_path / "pyproject.toml").write_text("[tool.exact]\nmin_surplus = 1.0\n")
    assert isinstance(load_config(tmp_path).source, Path)


CUSTOM_CONSTANT = """\
[tool.exact.constants]
plastic = { value = "1.32471795724474602596", suggestion = "PLASTIC_NUMBER", note = "plastic ratio" }
"""


def test_config_parses_custom_constants(tmp_path):
    (tmp_path / "pyproject.toml").write_text(CUSTOM_CONSTANT)
    config = load_config(tmp_path)
    assert len(config.constants) == 1
    entry = config.constants[0]
    assert entry.form == "plastic"
    assert entry.suggestion == "PLASTIC_NUMBER"
    assert entry.decimal == "1.32471795724474602596"


def test_custom_constant_is_recognized(tmp_path, capsys):
    (tmp_path / "pyproject.toml").write_text(CUSTOM_CONSTANT)
    (tmp_path / "p.py").write_text("RHO = 1.3247179572447460\n")
    code = main([str(tmp_path)])
    out = capsys.readouterr().out
    assert code == 1
    assert "PLASTIC_NUMBER" in out
    assert "plastic ratio" in out


def test_custom_constant_not_recognized_without_config(tmp_path, capsys):
    (tmp_path / "p.py").write_text("RHO = 1.3247179572447460\n")
    assert main([str(tmp_path)]) == 0


def test_custom_constant_truncation_detected(tmp_path, capsys):
    (tmp_path / "pyproject.toml").write_text(CUSTOM_CONSTANT)
    (tmp_path / "p.py").write_text("RHO = 1.3247180\n")  # 8 digits of the plastic number
    main([str(tmp_path), "--exit-zero"])
    out = capsys.readouterr().out
    assert "PLASTIC_NUMBER" in out
    assert "TRUNCATED" in out


@pytest.mark.parametrize(
    ("setting", "message"),
    [
        ('exclude = "vendored/*"', "exclude must be a list of strings"),
        ('min_surplus = "2"', "min_surplus must be a number"),
        ("min_surplus = true", "min_surplus must be a number"),
        ("min_digits = 0", "min_digits must be a whole number"),
        ("min_digits = 6.5", "min_digits must be a whole number"),
        ('exclude_tests = "no"', "exclude_tests must be true or false"),
        ('select = ["truncation"]', "unknown finding code 'truncation'"),
        ('exlude = ["vendored/*"]', "did you mean 'exclude'"),
        ("constants = 5", "constants must be a table"),
        ("constants = { K = 1.5 }", "constants.K must look like"),
        ('constants = { K = { value = "x" } }', "constants.K.value must be a nonzero number"),
        ('constants = { K = { value = "nan" } }', "constants.K.value must be a nonzero number"),
        ('constants = { K = { value = "1.5", notes = "" } }', "constants.K has no setting"),
        ('constants = { K = { value = "1.5", note = 1 } }', "constants.K.note must be a string"),
    ],
)
def test_unusable_setting_is_an_error(tmp_path, capsys, setting, message):
    (tmp_path / "pyproject.toml").write_text(f"[tool.exact]\n{setting}\n")
    (tmp_path / "p.py").write_text(PLANTED)
    assert main([str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert message in err
    assert "pyproject.toml" in err


def test_exclude_is_relative_to_the_project(tmp_path, monkeypatch, capsys):
    vendored = tmp_path / "src" / "vendored" / "deep"
    vendored.mkdir(parents=True)
    (vendored / "v.py").write_text(PLANTED)
    for pattern in ("src/vendored", "src/vendored/", "src/vendored/*", "vendored", "v.py"):
        (tmp_path / "pyproject.toml").write_text(f'[tool.exact]\nexclude = ["{pattern}"]\n')
        for start in (tmp_path, tmp_path / "src", vendored):
            monkeypatch.chdir(start)
            assert main(["."]) == 0, (pattern, start)


def test_exclude_ignores_directories_above_the_project(tmp_path, capsys):
    project = tmp_path / "vendored" / "project"
    project.mkdir(parents=True)
    (project / "pyproject.toml").write_text('[tool.exact]\nexclude = ["vendored/*"]\n')
    (project / "p.py").write_text(PLANTED)
    assert main([str(project)]) == 1


def test_project_constant_in_a_sequence(tmp_path, capsys):
    (tmp_path / "pyproject.toml").write_text(CUSTOM_CONSTANT)
    (tmp_path / "p.py").write_text("W = [1.0, 1.3247179572447460, 0.3333333333333333, 0.5]\n")
    main([str(tmp_path)])
    assert "[1.0, PLASTIC_NUMBER, 1 / 3, 0.5]" in capsys.readouterr().out
