"""A snapshot subdirectory that cannot be listed must be reported (#353).

`iter_snapshot_paths` walked with `root.rglob("*")`, and `pathlib`'s recursive
glob drops the `PermissionError` from scanning a directory. A subdirectory at
mode 000 was left out with no diagnostic: `validate` printed
`ok: snaps files=1 valid=1 findings=0` and exited 0 over a tree holding two
snapshots, and `stats` and `run` reported the same smaller population.

Two groups of tests:

- the unlistable directory is reported by the walk and by each of the three
  commands that share it;
- a tree in which every directory can be listed walks exactly as it did, checked
  against the old `rglob` implementation kept here as a reference. Those tests
  pass against the unfixed walk too. They are controls for the rewrite, not
  tests of the defect.

A test that needs an unlistable directory makes one with `chmod`, restores the
mode afterwards so pytest can remove `tmp_path`, and skips when the process can
still list the directory (root, or a filesystem without POSIX modes).
"""

from __future__ import annotations

import copy
import fnmatch
import json
import os
from collections.abc import Iterator
from pathlib import Path

import pytest
import yaml

from prompt_regression import io as snapshot_io
from prompt_regression.cli import main
from prompt_regression.io import SNAPSHOT_GLOBS, iter_snapshot_paths
from prompt_regression.stats import StatsError, collect_stats
from prompt_regression.validate import validate_snapshots

BASE = {
    "id": "s0",
    "schema_version": "1",
    "created_at": "2026-01-01T00:00:00Z",
    "prompt": {
        "model": "m",
        "user": "hi",
        "system": None,
        "temperature": None,
        "max_tokens": None,
        "extra": {},
    },
    "response_shape": {"semantic_categories": ["greeting"], "structured_slots": {}},
    "canonical": {"text": "hello", "embedding": [0.1, 0.2], "embedding_model": "hash-64"},
    "notes": None,
    "tolerance": None,
}


def _write(path: Path, snapshot_id: str) -> Path:
    body = copy.deepcopy(BASE)
    body["id"] = snapshot_id
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(body, allow_unicode=True), encoding="utf-8")
    return path


def _lock(directory: Path) -> None:
    """Make *directory* unlistable, or skip if this process can list it anyway."""
    directory.chmod(0o000)
    try:
        os.listdir(directory)
    except OSError:
        return
    directory.chmod(0o755)
    pytest.skip("this process can list a mode-000 directory (root, or no POSIX modes)")


@pytest.fixture
def locked_tree(tmp_path: Path) -> Iterator[tuple[Path, Path]]:
    """`snaps/a.yml` and `snaps/team_b/b.yml`, with `team_b` at mode 000.

    Yields `(snaps, team_b)`. The mode is restored on teardown whatever the
    test did, so `tmp_path` can be removed.
    """
    snaps = tmp_path / "snaps"
    _write(snaps / "a.yml", "a")
    _write(snaps / "team_b" / "b.yml", "b")
    team_b = snaps / "team_b"
    try:
        _lock(team_b)
        yield snaps, team_b
    finally:
        team_b.chmod(0o755)


# --------------------------------------------------------------------------
# The unlistable directory is reported
# --------------------------------------------------------------------------


def test_control_the_tree_holds_two_snapshots_when_listable(tmp_path: Path) -> None:
    """The population the locked tests are measured against. Green before the fix."""
    snaps = tmp_path / "snaps"
    _write(snaps / "a.yml", "a")
    _write(snaps / "team_b" / "b.yml", "b")

    assert [p.relative_to(snaps).as_posix() for p in iter_snapshot_paths(snaps)] == [
        "a.yml",
        "team_b/b.yml",
    ]
    report = validate_snapshots(snaps)
    assert (report.ok, report.n_files, report.n_valid) == (True, 2, 2)


def test_walk_returns_the_directory_it_could_not_list(locked_tree: tuple[Path, Path]) -> None:
    snaps, team_b = locked_tree

    paths, unlistable = snapshot_io.walk_snapshot_paths(snaps)

    assert paths == [snaps / "a.yml"]
    assert [directory for directory, _ in unlistable] == [team_b]
    assert isinstance(unlistable[0][1], PermissionError)


def test_iter_snapshot_paths_raises_naming_the_directory(locked_tree: tuple[Path, Path]) -> None:
    snaps, team_b = locked_tree

    with pytest.raises(PermissionError) as excinfo:
        iter_snapshot_paths(snaps)

    assert excinfo.value.filename == str(team_b)


def test_validate_reports_the_directory_and_still_validates_the_rest(
    locked_tree: tuple[Path, Path],
) -> None:
    snaps, _ = locked_tree

    report = validate_snapshots(snaps)

    assert not report.ok
    assert (report.n_files, report.n_valid) == (1, 1)
    assert [(f.path, f.code) for f in report.findings] == [("team_b", "unreadable")]
    assert "could not be listed" in report.findings[0].reason


def test_validate_cli_exits_1_and_names_the_directory(
    locked_tree: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    snaps, _ = locked_tree

    rc = main(["validate", str(snaps)])

    captured = capsys.readouterr()
    assert rc == 1
    assert "team_b [unreadable]:" in captured.err
    assert captured.out.startswith("fail:")
    assert "files=1 valid=1 findings=1" in captured.out


def test_validate_json_carries_the_finding(
    locked_tree: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    snaps, _ = locked_tree

    rc = main(["validate", str(snaps), "--json"])

    payload = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert payload["ok"] is False
    assert [(f["path"], f["code"]) for f in payload["findings"]] == [("team_b", "unreadable")]


def test_collect_stats_refuses_instead_of_counting_the_readable_part(
    locked_tree: tuple[Path, Path],
) -> None:
    snaps, team_b = locked_tree

    with pytest.raises(StatsError) as excinfo:
        collect_stats(snaps)

    assert str(team_b) in str(excinfo.value)
    assert "validate" in str(excinfo.value)


def test_stats_cli_exits_2_and_prints_no_report(
    locked_tree: tuple[Path, Path], capsys: pytest.CaptureFixture[str]
) -> None:
    snaps, team_b = locked_tree

    rc = main(["stats", str(snaps)])

    captured = capsys.readouterr()
    assert rc == 2
    assert captured.out == ""
    assert captured.err.startswith("error: could not list a directory under")
    assert str(team_b) in captured.err


def test_run_cli_exits_2_and_prints_no_summary(
    locked_tree: tuple[Path, Path], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A candidates file that covers only the readable snapshot is the case in
    which the old walk printed `total=1 failed=0` and exited 0."""
    snaps, _ = locked_tree
    candidates = tmp_path / "candidates.jsonl"
    candidates.write_text(
        json.dumps({"snapshot": "a.yml", "candidate": "hello"}) + "\n", encoding="utf-8"
    )

    rc = main(["run", "--snapshots", str(snaps), "--candidates", str(candidates)])

    captured = capsys.readouterr()
    assert rc == 2
    assert captured.out == ""
    assert captured.err.startswith("error: could not list a directory under")
    assert "team_b" in captured.err


def test_every_unlistable_directory_is_reported_in_path_order(tmp_path: Path) -> None:
    snaps = tmp_path / "snaps"
    _write(snaps / "a.yml", "a")
    _write(snaps / "zeta" / "z.yml", "z")
    _write(snaps / "deep" / "er" / "locked" / "d.yml", "d")
    _write(snaps / "deep" / "er" / "open.yml", "o")
    locked = [snaps / "zeta", snaps / "deep" / "er" / "locked"]
    try:
        for directory in locked:
            _lock(directory)

        paths, unlistable = snapshot_io.walk_snapshot_paths(snaps)
        report = validate_snapshots(snaps)
    finally:
        for directory in locked:
            directory.chmod(0o755)

    assert [p.relative_to(snaps).as_posix() for p in paths] == ["a.yml", "deep/er/open.yml"]
    assert [d.relative_to(snaps).as_posix() for d, _ in unlistable] == ["deep/er/locked", "zeta"]
    assert [(f.path, f.code) for f in report.findings] == [
        ("deep/er/locked", "unreadable"),
        ("zeta", "unreadable"),
    ]
    assert (report.n_files, report.n_valid) == (2, 2)


def test_an_unlistable_root_is_reported_too(tmp_path: Path) -> None:
    snaps = tmp_path / "snaps"
    _write(snaps / "a.yml", "a")
    try:
        _lock(snaps)
        report = validate_snapshots(snaps)
    finally:
        snaps.chmod(0o755)

    assert not report.ok
    assert (".", "unreadable") in [(f.path, f.code) for f in report.findings]


def test_control_an_unreadable_file_is_still_a_finding(tmp_path: Path) -> None:
    """The neighbouring case the issue cites, which already worked (#133).
    Green before the fix."""
    snaps = tmp_path / "snaps"
    _write(snaps / "a.yml", "a")
    locked_file = _write(snaps / "team_b" / "b.yml", "b")
    locked_file.chmod(0o000)
    try:
        try:
            locked_file.read_bytes()
        except OSError:
            pass
        else:
            pytest.skip("this process can read a mode-000 file (root, or no POSIX modes)")
        report = validate_snapshots(snaps)
    finally:
        locked_file.chmod(0o644)

    assert (report.n_files, report.n_valid) == (2, 1)
    assert [(f.path, f.code) for f in report.findings] == [("team_b/b.yml", "unreadable")]


def test_a_directory_that_vanished_before_it_was_listed_is_not_reported(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Removed between being seen in its parent and being listed. It has no
    snapshots to leave out, so there is nothing to report."""
    snaps = tmp_path / "snaps"
    _write(snaps / "a.yml", "a")
    _write(snaps / "gone" / "g.yml", "g")
    real_scandir = os.scandir

    def scandir(path):  # type: ignore[no-untyped-def]
        if Path(path).name == "gone":
            raise FileNotFoundError(2, "No such file or directory", str(path))
        return real_scandir(path)

    monkeypatch.setattr(os, "scandir", scandir)

    paths, unlistable = snapshot_io.walk_snapshot_paths(snaps)

    assert paths == [snaps / "a.yml"]
    assert unlistable == []


# --------------------------------------------------------------------------
# A fully listable tree walks exactly as before
# --------------------------------------------------------------------------


def _rglob_reference(snapshots_dir: Path) -> list[Path]:
    """The walk as it was before #353, kept verbatim as the reference."""
    root = Path(snapshots_dir)
    seen: set[Path] = set()
    out: list[Path] = []
    for p in root.rglob("*"):
        name = p.name.lower()
        if any(fnmatch.fnmatchcase(name, pattern) for pattern in SNAPSHOT_GLOBS) and p not in seen:
            seen.add(p)
            out.append(p)
    out.sort()
    return out


def _build_varied_tree(root: Path) -> None:
    """Nested directories, uppercase extensions, hidden names, a directory named
    like a snapshot, and symbolic links to a file, to a directory, to an
    ancestor (a loop), to each other (a ring) and to nothing."""
    _write(root / "top.yml", "top")
    _write(root / "UPPER.YAML", "upper")
    _write(root / "mixed.Snapshot.Yml", "mixed")
    _write(root / ".hidden.yml", "hidden")
    _write(root / ".dotdir" / "inside.yaml", "dot")
    _write(root / "nested" / "one" / "two" / "deep.snapshot.yaml", "deep")
    _write(root / "nested" / "one" / "sibling.YML", "sib")
    _write(root / "z-last" / "z.yaml", "z")
    (root / "notes.txt").write_text("not a snapshot", encoding="utf-8")
    (root / "nested" / "README.md").write_text("not a snapshot", encoding="utf-8")
    (root / "empty").mkdir()
    # A directory whose name matches a snapshot glob (#133), with a file in it.
    _write(root / "x.yml" / "inner.yml", "inner")
    (root / "nested" / "dir.YAML").mkdir()
    # Outside the tree, reachable only through links.
    outside = root.parent / "outside"
    _write(outside / "linked.yml", "linked")
    _write(outside / "sub" / "below.yaml", "below")
    try:
        (root / "file-link.yml").symlink_to(outside / "linked.yml")
        (root / "dir-link").symlink_to(outside, target_is_directory=True)
        (root / "dir-link.yaml").symlink_to(outside, target_is_directory=True)
        (root / "nested" / "loop").symlink_to(root, target_is_directory=True)
        (root / "nested" / "loop.yml").symlink_to(root / "nested", target_is_directory=True)
        (root / "ring-a.yml").symlink_to(root / "ring-b.yml")
        (root / "ring-b.yml").symlink_to(root / "ring-a.yml")
        (root / "dangling.yaml").symlink_to(root / "no-such-target")
    except (OSError, NotImplementedError):
        pytest.skip("this platform or account cannot create symbolic links")


def test_control_listable_tree_matches_the_old_rglob_walk(tmp_path: Path) -> None:
    """Old against new over the varied tree: the same list, in the same order.

    This is a comparison with the standard library's own walk on whichever
    interpreter runs it, so it holds the symlink behaviour #312 describes
    without restating it. Green before the fix, where it compares the old walk
    with itself."""
    root = tmp_path / "snaps"
    _build_varied_tree(root)

    new = iter_snapshot_paths(root)

    assert new == _rglob_reference(root)
    assert [str(p) for p in new] == [str(p) for p in _rglob_reference(root)]
    assert len(new) == len(set(new))


def test_control_listable_tree_matches_for_a_relative_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The returned paths keep the form of the root they were given. Green
    before the fix."""
    _build_varied_tree(tmp_path / "snaps")
    monkeypatch.chdir(tmp_path)

    for given in ("snaps", "./snaps", "snaps/nested", "snaps/../snaps"):
        new = iter_snapshot_paths(given)
        old = _rglob_reference(Path(given))
        assert [str(p) for p in new] == [str(p) for p in old], given

    monkeypatch.chdir(tmp_path / "snaps")
    assert [str(p) for p in iter_snapshot_paths(".")] == [
        str(p) for p in _rglob_reference(Path("."))
    ]


def test_control_what_the_varied_tree_walk_contains(tmp_path: Path) -> None:
    """The list itself, so the comparison above cannot pass on two empty lists.

    A link to a directory is listed when its name matches and is not descended
    into: nothing under `outside/` appears through `dir-link`, and the loops do
    not repeat anything. That is the behaviour #312 asks about; this pins that
    #353 did not change it. Green before the fix."""
    root = tmp_path / "snaps"
    _build_varied_tree(root)

    assert [p.relative_to(root).as_posix() for p in iter_snapshot_paths(root)] == sorted(
        [
            ".dotdir/inside.yaml",
            ".hidden.yml",
            "UPPER.YAML",
            "dangling.yaml",
            "dir-link.yaml",
            "file-link.yml",
            "mixed.Snapshot.Yml",
            "nested/dir.YAML",
            "nested/loop.yml",
            "nested/one/sibling.YML",
            "nested/one/two/deep.snapshot.yaml",
            "ring-a.yml",
            "ring-b.yml",
            "top.yml",
            "x.yml",
            "x.yml/inner.yml",
            "z-last/z.yaml",
        ],
        key=lambda rel: Path(rel),
    )


def test_control_a_missing_or_non_directory_root_yields_nothing(tmp_path: Path) -> None:
    """What `rglob` gave for these, and what the callers' own checks rely on.
    Green before the fix."""
    a_file = _write(tmp_path / "plain.yml", "plain")

    assert iter_snapshot_paths(tmp_path / "missing") == []
    assert iter_snapshot_paths(a_file) == []
