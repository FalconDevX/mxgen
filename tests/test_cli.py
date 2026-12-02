"""Wiersz polecen od poczatku do konca: learn -> check -> build -> apply -> undo, oraz clone, dump, doctor."""
from __future__ import annotations

import json
from pathlib import Path

from mxgen import cli, service
from mxgen.mprio import Project
from tests import synthetic

EXAMPLE = Path(__file__).parent.parent / "examples" / "przelicz_zamowienie.mxs"


def run(capsys, *args) -> tuple[int, str]:
    code = cli.main([str(a) for a in args])
    return code, capsys.readouterr().out


def test_commands_before_learn_explain_what_to_do(project, capsys):
    code, out = run(capsys, "check", project["mpr"], EXAMPLE)
    assert code == 1 and "Uruchom: python -m mxgen learn PROJEKT.mpr" in out
    code, out = run(capsys, "status")
    assert code == 1 and "nie ma jeszcze nauczonych szablonow" in out


def test_full_workflow(project, capsys, tmp_path):
    mpr, root = project["mpr"], project["root"]
    before = synthetic.tree_digest(root)

    code, out = run(capsys, "learn", mpr)
    assert code == 0 and out.count("nauczony i odtworzony 1:1") == 19 and "Niedostepne" not in out
    code, out = run(capsys, "status")
    assert code == 0 and "+ loop" in out

    code, out = run(capsys, "doctor", mpr)
    assert code == 0 and "BLAD" not in out and "kontrola spojnosci: 0 problemow" in out

    code, out = run(capsys, "check", mpr, EXAMPLE)
    assert code == 0 and "[OK   ] skrypt poprawny: Sales.ACT_PrzeliczZamowienie" in out

    code, out = run(capsys, "apply", mpr)
    assert code == 1 and "najpierw uruchom 'build'" in out

    code, out = run(capsys, "build", mpr, EXAMPLE)
    assert code == 0 and "przygotowano na kopii projektu" in out and "python -m mxgen apply" in out
    assert synthetic.tree_digest(root) == before
    copy = Path(next(line for line in out.splitlines() if "kopia do obejrzenia" in line).split(": ", 1)[1])
    assert Project(copy).find_document("Sales.ACT_PrzeliczZamowienie") is not None

    code, out = run(capsys, "apply", mpr)
    assert code == 0 and "zapisano w projekcie" in out
    assert Project(mpr).find_document("Sales.ACT_PrzeliczZamowienie") is not None

    code, out = run(capsys, "build", mpr, EXAMPLE)
    assert code == 1 and "jest juz dokument o nazwie ACT_PrzeliczZamowienie" in out and "Niczego nie zapisano" in out

    dump = tmp_path / "dump.json"
    code, _ = run(capsys, "dump", mpr, "Sales.ACT_PrzeliczZamowienie", "-o", dump)
    doc = json.loads(dump.read_text(encoding="utf-8"))
    assert code == 0 and doc["Name"] == "ACT_PrzeliczZamowienie" and "$guid" in doc["$ID"]
    assert doc["Flows"][1]["OriginConnectionIndex"] == {"$int64": 1}

    code, out = run(capsys, "undo", mpr)
    assert code == 0 and "bajt w bajt" in out
    assert synthetic.tree_digest(root) == before


def test_build_with_apply_and_bad_script(project, capsys, tmp_path):
    run(capsys, "learn", project["mpr"])
    bad = tmp_path / "bad.mxs"
    bad.write_text("microflow Sales.X\n  comit $Z\n", encoding="utf-8")
    before = synthetic.tree_digest(project["root"])
    code, out = run(capsys, "build", project["mpr"], bad, "--apply")
    assert code == 1 and "[BLAD ] linia 2: nieznane polecenie 'comit' (czy chodzilo o 'commit'?)" in out
    assert synthetic.tree_digest(project["root"]) == before

    good = tmp_path / "good.mxs"
    good.write_bytes("﻿microflow Sales.ACT_Żółw\n".encode("utf-8"))      # BOM z Notatnika, zla nazwa
    code, out = run(capsys, "build", project["mpr"], good, "--apply")
    assert code == 1 and "linia 1" in out
    good.write_bytes("﻿microflow Sales.ACT_Log\n  log info Sales 'Zażółć gęślą jaźń'\n".encode("utf-8"))
    code, out = run(capsys, "build", project["mpr"], good, "--apply")
    assert code == 0 and "zapisano w projekcie" in out
    doc = Project(project["mpr"]).find_document("Sales.ACT_Log")
    assert doc["ObjectCollection"]["Objects"][2]["Action"]["MessageTemplate"]["Text"] == "Zażółć gęślą jaźń"


def test_clone_existing_microflow(project, capsys):
    code, out = run(capsys, "clone", project["mpr"], "MxGenTest.REF_Decision", "REF_Kopia", "--apply")
    assert code == 0 and "MxGenTest.REF_Kopia: zapisano w projekcie" in out
    proj = Project(project["mpr"])
    assert proj.find_document("MxGenTest.REF_Kopia")["Name"] == "REF_Kopia"
    code, out = run(capsys, "clone", project["mpr"], "MxGenTest.REF_Decision", "REF_Kopia")
    assert code == 1 and "jest juz dokument REF_Kopia" in out
    code, out = run(capsys, "clone", project["mpr"], "MxGenTest.Brak", "X")
    assert code == 1 and "nie ma dokumentu MxGenTest.Brak" in out


def test_doctor_on_broken_or_missing_project(tmp_path, capsys):
    code, out = run(capsys, "doctor", tmp_path / "brak.mpr")
    assert code == 1 and "nie ma pliku" in out
    p = synthetic.build_project(tmp_path / "v1")
    import shutil
    shutil.rmtree(p["root"] / "mprcontents")
    code, out = run(capsys, "doctor", p["mpr"])
    assert code == 1 and "to nie jest format MPR v2" in out


def test_learn_report_names_missing_references(tmp_path, capsys):
    p = synthetic.build_project(tmp_path / "p", microflows=["REF_Empty"])
    code, out = run(capsys, "learn", p["mpr"])
    assert code == 0
    assert "[OK   ] REF_Empty" in out and "[BRAK ] REF_Loop: brak takiego microflowa w module MxGenTest" in out
    assert "- loop" in out
    assert service.load_templates().has("microflow")


def test_gui_window_can_be_created(monkeypatch):
    import pytest
    tk = pytest.importorskip("tkinter")
    try:
        tk.Tk().destroy()
    except tk.TclError:
        pytest.skip("brak ekranu")
    monkeypatch.setattr(tk.Tk, "mainloop", lambda self: self.destroy())
    from mxgen import gui
    assert gui.run() == 0
