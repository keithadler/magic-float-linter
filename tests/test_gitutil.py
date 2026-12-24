import subprocess
import sys

import pytest

from exact_linter.gitutil import ALL_LINES, GitError, changed_lines, line_is_changed


def _git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True)


@pytest.fixture
def repo(tmp_path):
    _git("init", "-q", cwd=tmp_path)
    _git("config", "user.email", "t@example.com", cwd=tmp_path)
    _git("config", "user.name", "T", cwd=tmp_path)
    (tmp_path / "a.py").write_text("x = 1\ny = 2\nz = 3\n")
    _git("add", "a.py", cwd=tmp_path)
    _git("commit", "-q", "-m", "initial", cwd=tmp_path)
    return tmp_path


def test_no_changes_yields_no_entries(repo):
    changed = changed_lines(None, repo)
    assert changed is not None
    assert not line_is_changed(changed, repo / "a.py", 1)


def test_uncommitted_edit_is_changed(repo):
    (repo / "a.py").write_text("x = 1\ny = 200\nz = 3\n")
    changed = changed_lines(None, repo)
    assert line_is_changed(changed, repo / "a.py", 2)
    assert not line_is_changed(changed, repo / "a.py", 1)
    assert not line_is_changed(changed, repo / "a.py", 3)


def test_staged_edit_is_changed(repo):
    (repo / "a.py").write_text("x = 1\ny = 200\nz = 3\n")
    _git("add", "a.py", cwd=repo)
    changed = changed_lines(None, repo)
    assert line_is_changed(changed, repo / "a.py", 2)


def test_untracked_new_file_is_all_changed(repo):
    (repo / "b.py").write_text("q = 1\n")
    changed = changed_lines(None, repo)
    assert changed[(repo / "b.py").resolve()] is ALL_LINES
    assert line_is_changed(changed, repo / "b.py", 1)
    assert line_is_changed(changed, repo / "b.py", 999)  # ALL_LINES: any line counts


def test_since_ref_diffs_against_older_commit(repo):
    _git("branch", "-q", "base", cwd=repo)
    (repo / "a.py").write_text("x = 1\ny = 200\nz = 3\n")
    _git("add", "a.py", cwd=repo)
    _git("commit", "-q", "-m", "second", cwd=repo)
    changed = changed_lines("base", repo)
    assert line_is_changed(changed, repo / "a.py", 2)


def test_unrelated_file_not_in_map(repo):
    (repo / "a.py").write_text("x = 1\ny = 200\nz = 3\n")
    changed = changed_lines(None, repo)
    assert not line_is_changed(changed, repo / "does_not_exist.py", 1)


def test_not_a_git_repo_returns_none(tmp_path):
    assert changed_lines(None, tmp_path) is None


ODD_NAMES = ["my file.py", "café.py"]
if sys.platform != "win32":  # which does not allow these
    ODD_NAMES += ['quo"te.py', "tab\there.py", "back\\slash.py"]


@pytest.mark.parametrize("name", ODD_NAMES)
@pytest.mark.parametrize("tracked", [True, False])
def test_unusual_file_names(repo, name, tracked):
    (repo / name).write_text("x = 1\n")
    if tracked:
        _git("add", "-A", cwd=repo)
        _git("commit", "-q", "-m", "odd name", cwd=repo)
        (repo / name).write_text("x = 1\ny = 2\n")
    changed = changed_lines(None, repo)
    assert line_is_changed(changed, repo / name, 2)
    assert line_is_changed(changed, repo / name, 1) is not tracked


@pytest.mark.parametrize(
    "setting",
    [
        ("diff.noprefix", "true"),
        ("diff.mnemonicPrefix", "true"),
        ("color.ui", "always"),
        ("diff.external", "true"),
        ("diff.srcPrefix", "before/"),
        ("diff.dstPrefix", "after/"),
    ],
)
def test_user_diff_settings_do_not_matter(repo, setting):
    _git("config", *setting, cwd=repo)
    (repo / "a.py").write_text("x = 1\ny = 200\nz = 3\n")
    assert line_is_changed(changed_lines(None, repo), repo / "a.py", 2)


def test_content_that_looks_like_a_diff_header(repo):
    (repo / "a.py").write_text("x = 1\n++ b/other.py\n@@ -1 +1 @@\nw = 4\nz = 3\n")
    changed = changed_lines(None, repo)
    assert [n for n in range(1, 6) if line_is_changed(changed, repo / "a.py", n)] == [2, 3, 4]


def test_since_means_since_the_branch_point(repo):
    _git("branch", "-q", "-M", "main", cwd=repo)
    _git("checkout", "-q", "-b", "feature", cwd=repo)
    (repo / "mine.py").write_text("q = 1\n")
    _git("add", "-A", cwd=repo)
    _git("commit", "-q", "-m", "mine", cwd=repo)
    _git("checkout", "-q", "main", cwd=repo)
    (repo / "a.py").write_text("x = 1\nz = 3\n")  # main moves on without us
    _git("commit", "-q", "-am", "theirs", cwd=repo)
    _git("checkout", "-q", "feature", cwd=repo)
    changed = changed_lines("main", repo)
    assert set(changed) == {(repo / "mine.py").resolve()}


def test_unknown_revision_is_named(repo):
    with pytest.raises(GitError, match="unknown git revision 'nope'"):
        changed_lines("nope", repo)
    with pytest.raises(GitError, match="unknown git revision"):
        changed_lines("--output=x", repo)
    assert not (repo / "x").exists()


def test_repository_without_commits(tmp_path):
    _git("init", "-q", cwd=tmp_path)
    (tmp_path / "staged.py").write_text("x = 1\n")
    (tmp_path / "new.py").write_text("x = 1\n")
    _git("add", "staged.py", cwd=tmp_path)
    changed = changed_lines(None, tmp_path)
    assert line_is_changed(changed, tmp_path / "staged.py", 1)
    assert line_is_changed(changed, tmp_path / "new.py", 1)
