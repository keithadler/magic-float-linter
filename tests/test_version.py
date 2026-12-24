from importlib.metadata import version

import exact_linter


def test_version_matches_the_installed_package():
    # both come from _version.py; a stale install shows up here
    assert exact_linter.__version__ == version("exact-linter")
