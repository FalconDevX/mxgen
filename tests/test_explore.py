"""Testy mechaniki explore.py na syntetycznym projekcie (bez Mendixa)."""
from __future__ import annotations

import json
import sqlite3
import uuid

import bson
import pytest

import explore
from tests import synthetic


@pytest.fixture
def project(tmp_path):
    return synthetic.build_project(tmp_path / "proj")


def run_report(mpr, tmp_path, *extra):
    out = tmp_path / "report.txt"
    code = explore.main([str(mpr), "-o", str(out), *extra])
    return code, out.read_text(encoding="utf-8")


def test_guid_helpers_are_inverse_of_uuid_constructors():
    u = uuid.UUID("00112233-4455-6677-8899-aabbccddeeff")
    assert explore.guid_le(u.bytes_le) == str(u)
    assert explore.guid_be(u.bytes) == str(u)
    assert explore.guid_le(u.bytes) != str(u)


def test_report_confirms_hypotheses_on_synthetic_project(project, tmp_path, capsys):
    code, text = run_report(project["mpr"], tmp_path)
    capsys.readouterr()
    assert code == 0
    assert "WYNIK H1: POTWIERDZONA" in text
    assert "xx/yy = znaki 1-2 i 3-4 tekstu GUID" in text
    assert "WYNIK H2 (ContentsHash): POTWIERDZONA: sha256 / base64" in text
    assert "identyczne 28, rozne 0" in text
    assert "$ID == UnitID bajt w bajt" in text
    assert "int32 3" in text
    assert "binary subtype 0 len 16" in text
    assert "MxGenTest/REF_Empty" in text
    assert "StartEventx1" in text
    assert "korzenie (ContainerID == wlasny UnitID albo spoza tabeli): 1" in text
    assert "plik blokady Synth.mpr.lock: brak" in text
    assert "tabela _Transaction: 1 wierszy" in text
    assert "inne pliki w mprcontents/ (nie .mxunit, nie sa jednostkami): 1" in text
    assert "mprcontents/mprname" in text and "b'Synth.mpr'" in text


def test_report_never_modifies_the_project(project, tmp_path, capsys):
    root = project["mpr"].parent
    before = synthetic.tree_digest(root)
    run_report(project["mpr"], tmp_path)
    explore.main(["snapshot", str(project["mpr"]), "-o", str(tmp_path / "s.json")])
    capsys.readouterr()
    assert synthetic.tree_digest(root) == before
    assert sorted(p.name for p in root.iterdir()) == ["Synth.mpr", "mprcontents"]


def test_dump_option_prints_named_unit_as_json(project, tmp_path, capsys):
    _, text = run_report(project["mpr"], tmp_path, "--dump", "REF_Loop")
    capsys.readouterr()
    body = text.split("--- MxGenTest/REF_Loop", 1)[1].split("\n", 1)[1]
    doc = json.loads(body)
    assert doc["Name"] == "REF_Loop"
    assert doc["$ID"]["subtype"] == 0 and len(doc["$ID"]["$binary"]) == 32
    assert doc["Flows"][1]["OriginConnectionIndex"] == {"$int64": 1}
    assert doc["Flows"][0] == 3


def test_report_flags_wrong_hash_and_orphan_file(project, tmp_path, capsys):
    root = project["mpr"].parent
    con = sqlite3.connect(project["mpr"])
    con.execute("update Unit set ContentsHash = 'bogus' where UnitID = ?",
                (project["units"]["REF_Empty"],))
    con.commit()
    con.close()
    orphan = synthetic.new_id()
    path = synthetic.unit_path(root, orphan)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(bson.encode({"$ID": orphan, "$Type": "X$Y"}))
    _, text = run_report(project["mpr"], tmp_path)
    capsys.readouterr()
    assert "WYNIK H1: NIEJEDNOZNACZNA" in text
    assert "plikow .mxunit bez wiersza w Unit: 1" in text
    assert "WYNIK H2 (ContentsHash): NIEPOTWIERDZONA" in text
    assert "bez dopasowania: 1" in text


def test_report_survives_project_without_mprcontents(tmp_path, capsys):
    mpr = tmp_path / "v1.mpr"
    con = sqlite3.connect(mpr)
    con.execute("create table Unit (UnitID blob, ContainerID blob, ContainmentName text, "
                "Contents blob)")
    con.execute("insert into Unit values (?, ?, 'Documents', ?)",
                (synthetic.new_id(), bytes(16), b"x" * 100))
    con.commit()
    con.close()
    code, text = run_report(mpr, tmp_path)
    capsys.readouterr()
    assert code == 0
    assert "mprcontents/ istnieje: False" in text
    assert "kolumna Contents: niepusta w 1/1" in text


def test_report_rejects_non_mpr_sqlite(tmp_path, capsys):
    db = tmp_path / "other.mpr"
    con = sqlite3.connect(db)
    con.execute("create table Foo (x)")
    con.commit()
    con.close()
    assert explore.main([str(db)]) == 2
    assert "brak tabeli Unit" in capsys.readouterr().out


def test_missing_file_returns_error(tmp_path, capsys):
    assert explore.main([str(tmp_path / "nope.mpr")]) == 2
    capsys.readouterr()


def test_snapshot_diff_shows_changed_and_added_units(project, tmp_path, capsys):
    root, mpr = project["mpr"].parent, project["mpr"]
    a, b = tmp_path / "a.json", tmp_path / "b.json"
    assert explore.main(["snapshot", str(mpr), "-o", str(a)]) == 0

    changed = project["units"]["REF_Empty"]
    path = synthetic.unit_path(root, changed)
    data = bson.encode(synthetic.microflow_doc(changed, "REF_Empty_Renamed"))
    path.write_bytes(data)
    added = synthetic.new_id()
    added_data = bson.encode(synthetic.microflow_doc(added, "REF_New"))
    added_path = synthetic.unit_path(root, added)
    added_path.parent.mkdir(parents=True, exist_ok=True)
    added_path.write_bytes(added_data)
    con = sqlite3.connect(mpr)
    con.execute("update Unit set ContentsHash = ? where UnitID = ?",
                (synthetic.content_hash(data), changed))
    con.execute("insert into Unit values (?, ?, 'Documents', 0, ?, '')",
                (added, project["units"]["MxGenTest"], synthetic.content_hash(added_data)))
    con.commit()
    con.close()
    (root / "Synth.mpr.lock").write_text("locked")

    assert explore.main(["snapshot", str(mpr), "-o", str(b)]) == 0
    capsys.readouterr()
    assert explore.main(["diff", str(a), str(b)]) == 0
    text = capsys.readouterr().out
    assert f"* UnitID=hex:{changed.hex()}" in text
    assert "ContentsHash:" in text
    assert f"'UnitID': 'hex:{added.hex()}'" in text
    assert "+ Synth.mpr.lock" in text
    assert f"* {path.relative_to(root).as_posix()}" in text
    assert f"+ {added_path.relative_to(root).as_posix()}" in text
    assert "== tabela _MetaData ==\n  (bez zmian)" in text


def test_diff_of_identical_snapshots_reports_no_changes(project, tmp_path, capsys):
    a = tmp_path / "a.json"
    explore.main(["snapshot", str(project["mpr"]), "-o", str(a)])
    capsys.readouterr()
    explore.main(["diff", str(a), str(a)])
    text = capsys.readouterr().out
    assert text.count("(bez zmian)") == 4  # pliki, _MetaData, _Transaction, Unit


def test_diff_skips_tables_when_mpr_could_not_be_read(project, tmp_path, capsys):
    a = tmp_path / "a.json"
    explore.main(["snapshot", str(project["mpr"]), "-o", str(a)])
    snap = json.loads(a.read_text(encoding="utf-8"))
    locked = dict(snap, tables={}, mpr_read_error="PermissionError: locked")
    capsys.readouterr()
    lines = explore.diff_snapshots(snap, locked)
    assert any("BLAD ODCZYTU .mpr" in ln for ln in lines)
    assert any("tabele == pominiete" in ln for ln in lines)
    assert not any(ln.startswith("  - {") for ln in lines)
