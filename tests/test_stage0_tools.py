"""Testy checker.py, projcopy.py i verify_stage0.py - bez Mendixa (udawany mx)."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

import verify_stage0
from mxgen import projcopy
from mxgen.checker import CheckResult, MxChecker, RecordedChecker, find_mx_exe, scrub_paths
from tests import synthetic

FAKE_MX = [sys.executable, str(Path(__file__).with_name("fake_mx.py"))]


@pytest.fixture
def project(tmp_path):
    return synthetic.build_project(tmp_path / "proj", name="MxGenTest.mpr",
                                   microflows=verify_stage0.REFERENCE_MICROFLOWS)


# ----------------------------------------------------------------------------- checker

def test_mx_checker_captures_output_and_scrubs_local_paths(project):
    result = MxChecker(command=FAKE_MX).check(project["mpr"])
    assert result.launched and result.returncode == 1
    assert result.codes("CE") == ["CE0117"]
    assert result.codes("CW") == ["CW0001"]
    assert result.error_count() == 1
    assert len(result.lines_with_codes()) == 2
    everything = result.stdout + result.stderr + " ".join(result.args)
    assert str(project["mpr"].parent) not in everything
    assert str(Path.home()) not in everything
    assert "<PROJECT>" in result.stdout
    assert result.args[-3:-1] == ["fake_mx.py", "check"] or "check" in result.args


def test_mx_checker_reports_launch_failure_instead_of_raising(project, tmp_path):
    result = MxChecker(command=[str(tmp_path / "no-such-mx.exe")]).check(project["mpr"])
    assert not result.launched and result.returncode is None
    assert result.launch_error
    assert result.error_count() is None


def test_mx_checker_without_exe_raises_clear_error(monkeypatch, tmp_path):
    monkeypatch.delenv("MX_EXE", raising=False)
    monkeypatch.setenv("ProgramFiles", str(tmp_path))
    monkeypatch.delenv("ProgramW6432", raising=False)
    monkeypatch.delenv("ProgramFiles(x86)", raising=False)
    with pytest.raises(FileNotFoundError):
        MxChecker()


def test_find_mx_exe_prefers_requested_version(tmp_path, monkeypatch):
    monkeypatch.delenv("MX_EXE", raising=False)
    for version in ("10.18.1.100", "10.24.3.200", "11.2.0.300"):
        d = tmp_path / "Mendix" / version / "modeler"
        d.mkdir(parents=True)
        (d / "mx.exe").write_bytes(b"")
    found = find_mx_exe("10.24", roots=[tmp_path / "Mendix"])
    assert found.parent.parent.name == "10.24.3.200"
    assert find_mx_exe("9.", roots=[tmp_path / "Mendix"]).parent.parent.name == "11.2.0.300"
    assert find_mx_exe(roots=[tmp_path / "missing"]) is None
    monkeypatch.setenv("MX_EXE", str(d / "mx.exe"))
    assert find_mx_exe("10.24", roots=[]) == d / "mx.exe"


def test_recorded_checker_replays_saved_result(tmp_path):
    original = CheckResult(1, stdout="[error] [CE0001] x\nThe app contains: 1 errors.\n",
                           args=["mx.exe", "check", "<PROJECT>/A.mpr"], duration_s=1.5)
    path = tmp_path / "out" / "rec.json"
    original.save(path)
    checker = RecordedChecker(path)
    assert checker.check(tmp_path / "any.mpr") == original
    assert checker.calls == [tmp_path / "any.mpr"]
    assert RecordedChecker(original).check(tmp_path / "x.mpr").error_count() == 1


def test_scrub_paths_ignores_case_and_slash_direction():
    text = r"at C:\Users\Someone\proj\A.mpr and c:/users/someone/proj/b"
    out = scrub_paths(text, [(Path(r"C:\Users\Someone\proj"), "<PROJECT>")])
    assert out == r"at <PROJECT>\A.mpr and <PROJECT>/b"


# ----------------------------------------------------------------------------- projcopy

def test_copy_model_is_byte_identical_and_leaves_source_alone(project, tmp_path):
    mpr = project["mpr"]
    (mpr.parent / "javasource").mkdir()
    (mpr.parent / "javasource" / "A.java").write_text("class A {}")
    before = synthetic.tree_digest(mpr.parent)
    copy = projcopy.copy_model(mpr, tmp_path / "copy")
    assert projcopy.digest(copy) == projcopy.digest(mpr)
    assert not (copy.parent / "javasource").exists()
    assert synthetic.tree_digest(mpr.parent) == before


def test_copy_project_skips_heavy_dirs(project, tmp_path):
    root = project["mpr"].parent
    for d in ("deployment", ".git", "javasource"):
        (root / d).mkdir()
        (root / d / "f.txt").write_text(d)
    copy = projcopy.copy_project(project["mpr"], tmp_path / "copy")
    assert sorted(p.name for p in copy.parent.iterdir()) == ["MxGenTest.mpr", "javasource", "mprcontents"]


def test_copy_refuses_non_empty_destination(project, tmp_path):
    dest = tmp_path / "copy"
    dest.mkdir()
    (dest / "keep.txt").write_text("important")
    with pytest.raises(FileExistsError):
        projcopy.copy_model(project["mpr"], dest)
    assert (dest / "keep.txt").read_text() == "important"


@pytest.mark.parametrize("marker", ["MxGenTest.mpr.lock", "mxgentest.MPR.LOCK", "MxGenTest.mpr-journal"])
def test_copy_model_refuses_project_in_use(project, tmp_path, marker):
    (project["mpr"].parent / marker).write_text("")
    with pytest.raises(projcopy.ProjectBusyError):
        projcopy.copy_model(project["mpr"], tmp_path / "copy")
    assert not (tmp_path / "copy").exists()


def test_sync_fixture_replaces_old_copy(project, tmp_path):
    dest = tmp_path / "fixtures" / "project"
    dest.mkdir(parents=True)
    (dest / "stale.mxunit").write_text("old")
    new = projcopy.sync_fixture(project["mpr"], dest)
    assert projcopy.digest(new) == projcopy.digest(project["mpr"])
    assert not (dest / "stale.mxunit").exists()
    assert not dest.with_name("project.new").exists()


def test_sync_fixture_refuses_to_overwrite_the_source_project(project, tmp_path):
    root = project["mpr"].parent
    before = synthetic.tree_digest(root)
    for dest in (root, root.parent, root / "sub"):
        with pytest.raises(ValueError):
            projcopy.sync_fixture(project["mpr"], dest)
    assert synthetic.tree_digest(root) == before


# ----------------------------------------------------------------------------- verify_stage0

def run_verify(project, tmp_path, *extra, checker=True):
    fixtures = tmp_path / "fixtures"
    code = verify_stage0.main([str(project["mpr"]), *extra], fixtures=fixtures,
                              checker=MxChecker(command=FAKE_MX) if checker else None)
    return code, fixtures


def test_verify_stage0_happy_path_collects_everything(project, tmp_path, capsys):
    root = project["mpr"].parent
    before = synthetic.tree_digest(root)
    code, fixtures = run_verify(project, tmp_path)
    out = capsys.readouterr().out
    assert code == 0, out
    assert "BLAD " not in out
    assert "[OK   ] WYNIK H1" in out and "[OK   ] WYNIK H2 (ContentsHash)" in out
    assert "[OK   ] wzorcowe microflowy (21/21)" in out
    assert "[OK   ] oryginal bajt w bajt bez zmian" in out
    # oryginal nietkniety, mimo ze udawany mx check smieci w katalogu projektu
    assert synthetic.tree_digest(root) == before
    assert not (root / "theme-cache").exists()

    assert "WYNIK H1: POTWIERDZONA" in (fixtures / "explore_output.txt").read_text(encoding="utf-8")
    baseline = CheckResult.load(fixtures / "mx_outputs" / "stage0_baseline.json")
    assert baseline.returncode == 1 and baseline.error_count() == 1
    assert str(Path.home()) not in baseline.stdout
    assert "Usage: mx check" in (fixtures / "mx_outputs" / "mx_help.txt").read_text(encoding="utf-8")
    assert (fixtures / "mx_outputs" / "dump_mpr_MxGenTest.json").exists()
    assert projcopy.digest(fixtures / "project" / "MxGenTest.mpr") == projcopy.digest(project["mpr"])


def test_verify_stage0_fails_when_reference_microflows_missing(tmp_path, capsys):
    project = synthetic.build_project(tmp_path / "proj", name="MxGenTest.mpr",
                                      microflows=("REF_Empty",))
    code, _ = run_verify(project, tmp_path)
    out = capsys.readouterr().out
    assert code == 1
    assert "wzorcowe microflowy (1/21)" in out and "REF_Loop" in out
    assert "ETAP 0: NIEZALICZONY" in out


def test_verify_stage0_fails_for_mpr_v1_layout(tmp_path, capsys):
    project = synthetic.build_project(tmp_path / "proj", name="MxGenTest.mpr")
    import shutil
    shutil.rmtree(project["mpr"].parent / "mprcontents")
    code, _ = run_verify(project, tmp_path, "--skip-mx", "--no-sync")
    out = capsys.readouterr().out
    assert code == 1
    assert "[BLAD ] format MPR v2" in out


def test_verify_stage0_refuses_sync_while_project_locked(project, tmp_path, capsys):
    (project["mpr"].parent / "MxGenTest.mpr.lock").write_text("")
    code, fixtures = run_verify(project, tmp_path, "--skip-mx")
    out = capsys.readouterr().out
    assert code == 1
    assert "[UWAGA] Studio Pro zamkniete" in out
    assert "[BLAD ] kopia do fixtures/project/" in out
    assert not (fixtures / "project").exists()


def test_verify_stage0_reports_blocked_mx(project, tmp_path, capsys):
    fixtures = tmp_path / "fixtures"
    code = verify_stage0.main([str(project["mpr"])], fixtures=fixtures,
                              checker=MxChecker(command=[str(tmp_path / "blocked-mx.exe")]))
    out = capsys.readouterr().out
    # Zablokowany mx.exe (AppLocker) to stan oczekiwany, nie blad: etap 0 przechodzi bez niego.
    assert code == 0, out
    assert "[INFO ] mx.exe zablokowany" in out
    assert "BLAD " not in out
    assert not (fixtures / "mx_outputs" / "stage0_baseline.json").exists()
    assert "[OK   ] kontrola spojnosci (Python)" in out
    assert CheckResult.load(fixtures / "integrity_baseline.json").returncode == 0
    assert (fixtures / "project" / "MxGenTest.mpr").exists()


def test_verify_stage0_passes_without_any_mx(project, tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("MX_EXE", raising=False)
    monkeypatch.setattr(verify_stage0, "find_mx_exe", lambda: None)
    code, _ = run_verify(project, tmp_path, checker=False)
    out = capsys.readouterr().out
    assert code == 0, out
    assert "[INFO ] mx.exe - nie znaleziono" in out


def test_verify_stage0_skip_mx_is_only_information(project, tmp_path, capsys):
    code, fixtures = run_verify(project, tmp_path, "--skip-mx")
    out = capsys.readouterr().out
    assert code == 0
    assert "[INFO ] mx check - pominiety" in out
    assert "UWAGA" not in out
    assert (fixtures / "project" / "MxGenTest.mpr").exists()


def test_verify_stage0_reports_integrity_problems_as_warning(project, tmp_path, capsys):
    (project["mpr"].parent / "mprcontents" / "mprname").write_bytes(b"Other.mpr")
    code, fixtures = run_verify(project, tmp_path, "--skip-mx")
    out = capsys.readouterr().out
    assert code == 0
    assert "[UWAGA] kontrola spojnosci (Python) - 1 problemow" in out and "MXG010" in out
    assert CheckResult.load(fixtures / "integrity_baseline.json").codes("MXG") == ["MXG010"]
