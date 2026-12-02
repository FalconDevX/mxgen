"""Testy kontroli spojnosci w Pythonie (zamiennik `mx check` tam, gdzie mx.exe jest zablokowany)."""
from __future__ import annotations

import sqlite3

import bson
import pytest

from mxgen import integrity
from mxgen.checker import CheckResult, PyChecker, new_issue_lines
from tests import synthetic


@pytest.fixture
def project(tmp_path):
    return synthetic.build_project(tmp_path / "proj")


def codes(mpr) -> list[str]:
    return [i.code for i in integrity.check_project(mpr)]


def rewrite_unit(project, name, mutate, fix_hash=True):
    """Zmienia dokument jednostki na dysku; domyslnie poprawia tez hash w rejestrze."""
    uid = project["units"][name]
    path = synthetic.unit_path(project["mpr"].parent, uid)
    doc = bson.decode(path.read_bytes())
    mutate(doc)
    data = bson.encode(doc)
    path.write_bytes(data)
    if fix_hash:
        con = sqlite3.connect(project["mpr"])
        con.execute("update Unit set ContentsHash = ? where UnitID = ?",
                    (synthetic.content_hash(data), uid))
        con.commit()
        con.close()


def test_clean_project_has_no_issues_and_is_not_modified(project):
    before = synthetic.tree_digest(project["mpr"].parent)
    assert integrity.check_project(project["mpr"]) == []
    result = PyChecker().check(project["mpr"])
    assert result.returncode == 0 and result.error_count() == 0
    assert synthetic.tree_digest(project["mpr"].parent) == before


def test_stale_hash_is_reported(project):
    rewrite_unit(project, "REF_Empty", lambda d: d.update(Name="Changed"), fix_hash=False)
    assert codes(project["mpr"]) == ["MXG004"]


def test_missing_unit_file_is_reported(project):
    synthetic.unit_path(project["mpr"].parent, project["units"]["REF_Empty"]).unlink()
    assert codes(project["mpr"]) == ["MXG003"]


def test_corrupt_bson_is_reported(project):
    uid = project["units"]["REF_Empty"]
    path = synthetic.unit_path(project["mpr"].parent, uid)
    data = path.read_bytes()[:-10]
    path.write_bytes(data)
    con = sqlite3.connect(project["mpr"])
    con.execute("update Unit set ContentsHash = ? where UnitID = ?",
                (synthetic.content_hash(data), uid))
    con.commit()
    con.close()
    assert codes(project["mpr"]) == ["MXG005"]


def test_top_level_id_must_equal_unit_id(project):
    rewrite_unit(project, "REF_Empty", lambda d: d.update({"$ID": synthetic.new_id()}))
    assert codes(project["mpr"]) == ["MXG006"]


def test_duplicate_id_inside_one_unit_is_reported(project):
    def mutate(doc):
        objects = doc["ObjectCollection"]["Objects"]
        objects[2]["$ID"] = objects[1]["$ID"]
        doc["Flows"][1]["DestinationPointer"] = objects[1]["$ID"]
    rewrite_unit(project, "REF_Empty", mutate)
    assert codes(project["mpr"]) == ["MXG007"]


def test_duplicate_id_across_units_is_reported(project):
    other = bson.decode(synthetic.unit_path(
        project["mpr"].parent, project["units"]["REF_Loop"]).read_bytes())
    stolen = other["ObjectCollection"]["$ID"]
    rewrite_unit(project, "REF_Empty", lambda d: d["ObjectCollection"].update({"$ID": stolen}))
    issues = integrity.check_project(project["mpr"])
    assert [i.code for i in issues] == ["MXG007"]
    assert "2x" in issues[0].detail


def test_dangling_flow_pointer_is_reported(project):
    rewrite_unit(project, "REF_Empty",
                 lambda d: d["Flows"][1].update(DestinationPointer=synthetic.new_id()))
    issues = integrity.check_project(project["mpr"])
    assert [i.code for i in issues] == ["MXG011"]
    assert issues[0].detail.startswith("DestinationPointer -> ")


def test_unknown_container_is_reported(project):
    con = sqlite3.connect(project["mpr"])
    con.execute("update Unit set ContainerID = ? where UnitID = ?",
                (synthetic.new_id(), project["units"]["REF_Empty"]))
    con.commit()
    con.close()
    assert codes(project["mpr"]) == ["MXG008"]


def test_orphan_unit_file_is_reported(project):
    orphan = synthetic.new_id()
    path = synthetic.unit_path(project["mpr"].parent, orphan)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bson.encode({"$ID": orphan, "$Type": "X$Y"}))
    assert codes(project["mpr"]) == ["MXG009"]


def test_mprname_mismatch_is_reported(project):
    (project["mpr"].parent / "mprcontents" / "mprname").write_bytes(b"Other.mpr")
    assert codes(project["mpr"]) == ["MXG010"]


@pytest.mark.parametrize("bad", [[], ["no-marker"], [bson.int64.Int64(3)], [True]])
def test_array_without_int32_marker_is_reported(project, bad):
    rewrite_unit(project, "REF_Empty", lambda d: d.update(Extra=bad))
    issues = integrity.check_project(project["mpr"])
    assert [i.code for i in issues] == ["MXG012"]
    assert "Extra" in issues[0].detail


def test_unreadable_mpr_is_one_clear_issue(tmp_path):
    bogus = tmp_path / "x.mpr"
    bogus.write_bytes(b"not a database")
    assert codes(bogus) == ["MXG001"]


def test_pychecker_output_has_same_shape_as_mx_check(project):
    synthetic.unit_path(project["mpr"].parent, project["units"]["REF_Empty"]).unlink()
    result = PyChecker().check(project["mpr"])
    assert result.returncode == 1 and result.error_count() == 1
    assert result.codes("MXG") == ["MXG003"]
    assert result.lines_with_codes()[0].startswith('[error] [MXG003] "')
    assert str(project["mpr"].parent) not in result.stdout + " ".join(result.args)


def test_new_issue_lines_ignores_problems_present_before(project):
    mpr = project["mpr"]
    rewrite_unit(project, "REF_Loop", lambda d: d.update(Name="x"), fix_hash=False)
    before = PyChecker().check(mpr)                      # projekt mial juz jeden problem
    assert new_issue_lines(before, PyChecker().check(mpr)) == []
    synthetic.unit_path(mpr.parent, project["units"]["REF_Empty"]).unlink()
    new = new_issue_lines(before, PyChecker().check(mpr))
    assert len(new) == 1 and "[MXG003]" in new[0]


def test_new_issue_lines_respects_multiplicity():
    line = '[error] [CE0001] "x" at Microflow \'A\''
    one = CheckResult(1, stdout=line + "\n")
    two = CheckResult(1, stdout=line + "\n" + line + "\n")
    assert new_issue_lines(one, two) == [line]
    assert new_issue_lines(two, one) == []
