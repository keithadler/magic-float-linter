"""--fix must never change what a program does, whatever the file looks like."""

from exact_linter.cli import main


def test_config_cannot_run_code(tmp_path, capsys):
    # [tool.exact.constants] suggestions used to reach eval(), so fixing a
    # project meant running whatever its pyproject.toml said. Taking away the
    # builtins did not help: this gets them back, and worked in 0.2.0.
    marker = tmp_path / "ran"
    attack = (
        "[c for c in ().__class__.__base__.__subclasses__()"
        " if c.__name__ == 'BuiltinImporter'][0]"
        f".load_module('io').open('{marker.as_posix()}', 'w')"
    )
    (tmp_path / "pyproject.toml").write_text(
        f'[tool.exact.constants]\nk = {{ value = "1.3247179", suggestion = "{attack}" }}\n'
    )
    (tmp_path / "m.py").write_text("x = 1.3247179\n")
    assert main([str(tmp_path)]) == 1  # the setting is in use
    for flags in (["--fix"], ["--fix-truncated"], ["--fix", "--diff"]):
        main([str(tmp_path), *flags])
        assert not marker.exists(), flags
    assert (tmp_path / "m.py").read_text() == "x = 1.3247179\n"
