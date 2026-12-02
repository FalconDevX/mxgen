"""Zapis: build nie dotyka oryginalu, apply dopisuje jedna jednostke, undo i kazda awaria zostawiaja oryginal bajt w bajt."""
from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from mxgen import apply as applier
from mxgen import dsl, service
from mxgen.build import build_document
from mxgen.checker import CheckResult, PyChecker
from mxgen.integrity import check_project
from mxgen.mprio import FormatError, Project, contents_hash, unit_file
from mxgen.validate import validate
from tests import synthetic

EXAMPLE = (Path(__file__).parent.parent / "examples" / "przelicz_zamowienie.mxs").read_text(encoding="utf-8")


def prepared(project, learned, text=EXAMPLE):
    mf = dsl.parse(text)
    result = validate(mf, Project(project["mpr"]), learned)
    assert result.ok
    return build_document(mf, learned), result.container_id, mf.qname


class FailingChecker:
    """Udaje kontrole, ktora od n-tego wywolania zglasza nowy problem."""

    def __init__(self, fail_from: int) -> None:
        self.calls, self.fail_from = 0, fail_from

    def check(self, mpr):
        self.calls += 1
        return CheckResult(['[error] [MXG999] "wymyslony" at Unit \'x\''] if self.calls >= self.fail_from else [])


def test_build_then_apply_then_undo(project, learned):
    mpr, root = project["mpr"], project["root"]
    before = synthetic.tree_digest(root)
    doc, container, label = prepared(project, learned)

    pending, copy = applier.build(mpr, doc, container, label)
    assert synthetic.tree_digest(root) == before                 # build tylko czyta oryginal
    assert copy != mpr and Project(copy).find_document(label)["Name"] == "ACT_PrzeliczZamowienie"
    assert check_project(copy) == []

    old_tx = Project(mpr).transaction
    applier.apply(mpr)
    after = synthetic.tree_digest(root)
    added = set(after) - set(before)
    assert added == {unit_file(mpr, pending.unit_id).relative_to(root).as_posix()}
    assert {k for k in before if before[k] != after[k]} == {"App.mpr"}     # zmienil sie tylko rejestr
    proj = Project(mpr)
    row = proj.rows[pending.unit_id]
    model = proj.rows[project["units"]["SUB_Nic"]]
    assert (row.container_id, row.containment, row.tree_conflict, row.contents_conflicts) == \
        (project["units"]["Sales"], model.containment, model.tree_conflict, model.contents_conflicts)
    assert row.contents_hash == contents_hash(proj.raw(pending.unit_id))
    assert proj.doc(pending.unit_id) == doc
    assert proj.transaction != old_tx and len(proj.rows) == len(Project(copy).rows)
    assert check_project(mpr) == []
    assert not list(root.glob("App.mpr-*")) and not list(root.glob("*.mxgen-tmp"))

    assert applier.undo(mpr) == label
    assert synthetic.tree_digest(root) == before                 # bajt w bajt, bez pustych katalogow
    assert sorted(p.name for p in root.iterdir()) == ["App.mpr", "mprcontents"]
    with pytest.raises(applier.ApplyError, match="nie ma zapisu"):
        applier.undo(mpr)


def test_new_problem_on_copy_stops_before_original_is_touched(project, learned):
    before = synthetic.tree_digest(project["root"])
    doc, container, label = prepared(project, learned)
    with pytest.raises(applier.ApplyError, match="nowe problemy"):
        applier.build(project["mpr"], doc, container, label, checker=FailingChecker(2))
    assert synthetic.tree_digest(project["root"]) == before
    with pytest.raises(applier.ApplyError, match="najpierw uruchom 'build'"):
        applier.apply(project["mpr"])


def test_problem_after_write_restores_original(project, learned):
    before = synthetic.tree_digest(project["root"])
    doc, container, label = prepared(project, learned)
    applier.build(project["mpr"], doc, container, label)
    with pytest.raises(applier.ApplyError, match="po zapisie"):
        applier.apply(project["mpr"], checker=FailingChecker(2))
    assert synthetic.tree_digest(project["root"]) == before
    with pytest.raises(applier.ApplyError, match="nie ma zapisu"):
        applier.undo(project["mpr"])


def test_crash_in_the_middle_of_database_write_restores_original(project, learned, monkeypatch):
    before = synthetic.tree_digest(project["root"])
    doc, container, label = prepared(project, learned)
    applier.build(project["mpr"], doc, container, label)

    class Boom(RuntimeError):
        pass

    def explode():
        raise Boom("przerwanie w polowie")

    with monkeypatch.context() as m:                             # wiersz Unit juz wstawiony, transakcja otwarta
        m.setattr(applier.uuid, "uuid4", explode)
        with pytest.raises(Boom):
            applier.apply(project["mpr"])
    assert synthetic.tree_digest(project["root"]) == before
    applier.apply(project["mpr"])                                # po awarii da sie sprobowac ponownie
    assert check_project(project["mpr"]) == []


def test_project_changed_between_build_and_apply_is_refused(project, learned):
    doc, container, label = prepared(project, learned)
    applier.build(project["mpr"], doc, container, label)
    con = sqlite3.connect(project["mpr"])
    con.execute("update _Transaction set LastTransactionID = 'ktos-inny'")
    con.commit()
    con.close()
    before = synthetic.tree_digest(project["root"])
    with pytest.raises(applier.ApplyError, match="zmienil sie od czasu 'build'"):
        applier.apply(project["mpr"])
    assert synthetic.tree_digest(project["root"]) == before


def test_undo_refuses_when_project_changed_after_apply(project, learned):
    doc, container, label = prepared(project, learned)
    applier.build(project["mpr"], doc, container, label)
    applier.apply(project["mpr"])
    con = sqlite3.connect(project["mpr"])
    con.execute("update _Transaction set LastTransactionID = 'zapis-w-studio-pro'")
    con.commit()
    con.close()
    before = synthetic.tree_digest(project["root"])
    with pytest.raises(applier.ApplyError, match="Usun microflow recznie"):
        applier.undo(project["mpr"])
    assert synthetic.tree_digest(project["root"]) == before


@pytest.mark.parametrize("marker", ["App.mpr.lock", "app.MPR.LOCK", "App.mpr-journal"])
def test_open_project_is_refused(project, learned, marker):
    doc, container, label = prepared(project, learned)
    (project["root"] / marker).write_text("")
    with pytest.raises(applier.ApplyError, match="Zamknij Studio Pro"):
        applier.build(project["mpr"], doc, container, label)
    (project["root"] / marker).unlink()
    applier.build(project["mpr"], doc, container, label)
    (project["root"] / marker).write_text("")
    with pytest.raises(applier.ApplyError, match="Zamknij Studio Pro"):
        applier.apply(project["mpr"])


def test_running_studio_pro_blocks_apply_but_not_build(project, learned, monkeypatch):
    monkeypatch.setattr(applier, "studio_pro_running", lambda: True)
    doc, container, label = prepared(project, learned)
    applier.build(project["mpr"], doc, container, label)
    before = synthetic.tree_digest(project["root"])
    with pytest.raises(applier.ApplyError, match="Studio Pro jest uruchomione"):
        applier.apply(project["mpr"])
    assert synthetic.tree_digest(project["root"]) == before


def test_unknown_hash_rule_means_no_write(project, learned):
    con = sqlite3.connect(project["mpr"])
    con.execute("update Unit set ContentsHash = 'inny-algorytm'")
    con.commit()
    con.close()
    before = synthetic.tree_digest(project["root"])
    doc, container, label = prepared(project, learned)
    with pytest.raises(FormatError, match="ContentsHash nie jest base64"):
        applier.build(project["mpr"], doc, container, label)
    assert synthetic.tree_digest(project["root"]) == before
    assert not service.build(project["mpr"], EXAMPLE, learned).ok


def test_existing_problems_do_not_block_only_new_ones_count(project, learned):
    (project["root"] / "mprcontents" / "mprname").write_bytes(b"Inna.mpr")       # problem bazowy MXG010
    assert PyChecker().check(project["mpr"]).codes() == ["MXG010"]
    doc, container, label = prepared(project, learned)
    applier.build(project["mpr"], doc, container, label)
    applier.apply(project["mpr"])
    assert PyChecker().check(project["mpr"]).codes() == ["MXG010"]


def test_unexpected_unit_table_is_refused(project):
    con = sqlite3.connect(project["mpr"])
    con.execute("alter table Unit add column Nowa TEXT")
    con.commit()
    con.close()
    with pytest.raises(FormatError, match="tabela Unit ma kolumny"):
        Project(project["mpr"])


def test_two_projects_with_same_file_name_get_separate_workspaces(tmp_path):
    a = synthetic.build_project(tmp_path / "a", name="App.mpr")
    b = synthetic.build_project(tmp_path / "b", name="App.mpr")
    assert applier.workspace(a["mpr"]) != applier.workspace(b["mpr"])
