"""Uczenie szablonow z wzorcow: pelny zestaw, braki, inny ksztalt pol, zle wyklikany wzorzec."""
from __future__ import annotations

import json
from pathlib import Path

from mxgen import selfcheck, service, templates
from mxgen.build import _shape
from mxgen.mprio import Project, is_guid, walk
from mxgen.templates import REFERENCES, Templates, fresh
from tests import synthetic


def learn(project) -> Templates:
    proj = Project(project["mpr"])
    t = templates.learn(proj, synthetic.M)
    selfcheck.run(proj, t)
    return t


def test_full_reference_set_is_learned_and_reproduced_exactly(learned):
    assert [r for r in REFERENCES if learned.notes[r]] == []
    assert set(learned.items) == set(templates.SOURCES)
    assert {r: d for r, d in learned.checks.items() if d} == {}
    assert sorted(learned.checks) == sorted(REFERENCES)
    yes, no = service.available_commands(learned)
    assert no == [] and len(yes) == len(service.COMMANDS)


def test_reference_documentation_lists_every_reference():
    text = (Path(__file__).parent.parent / "docs" / "wzorce.md").read_text(encoding="utf-8")
    assert [r for r in REFERENCES if f"`{r}`" not in text] == []


def test_learning_does_not_touch_the_project(project):
    before = synthetic.tree_digest(project["root"])
    learn(project)
    assert synthetic.tree_digest(project["root"]) == before


def test_missing_references_only_disable_their_commands(tmp_path):
    p = synthetic.build_project(tmp_path / "p", microflows=["REF_Empty", "REF_Log"])
    t = learn(p)
    assert t.notes["REF_Empty"] == "" and t.notes["REF_Log"] == ""
    assert "brak takiego microflowa" in t.notes["REF_Loop"]
    yes, no = service.available_commands(t)
    assert "log" in yes and "loop" in no and "param" in no
    assert "REF_Loop" in t.why_missing("loop")


def test_missing_module_is_a_clear_error(project):
    try:
        templates.learn(Project(project["mpr"]), "Nieistniejacy")
    except templates.LearnError as e:
        assert "nie ma modulu Nieistniejacy" in str(e) and "MxGenTest" in str(e)
    else:
        raise AssertionError("oczekiwano LearnError")


def test_renamed_field_is_found_by_its_reference_value(tmp_path):
    def mutate(doc):
        for _, node in walk(doc):
            if isinstance(node, dict) and node.get("$Type") == "Microflows$CreateVariableAction":
                node["NazwaZmiennej"] = node.pop("VariableName")

    t = learn(synthetic.build_project(tmp_path / "p", mutate=mutate))
    assert t.notes["REF_VarChange"] == ""
    assert t.items["var_create"].slots["name"] == ("Action", "NazwaZmiennej")
    assert t.checks["REF_VarChange"] == ""


def test_wrongly_built_reference_is_rejected_with_reason(tmp_path):
    def mutate(doc):
        if doc.get("Name") == "REF_VarChange":
            for _, node in walk(doc):
                if isinstance(node, dict) and node.get("VariableName") == "Suma":
                    node["VariableName"] = "Total"
        if doc.get("Name") == "REF_Create":
            for _, node in walk(doc):
                if isinstance(node, dict) and node.get("$Type") == "Microflows$CreateChangeAction":
                    del node["Items"][2:]

    t = learn(synthetic.build_project(tmp_path / "p", mutate=mutate))
    assert "oczekiwano 'Suma'" in t.notes["REF_VarChange"] and "'Total'" in t.notes["REF_VarChange"]
    assert "oczekiwano 2 pozycji" in t.notes["REF_Create"]
    assert not t.has("var_create") and not t.has("var_set") and not t.has("create")
    assert t.has("log", "change")


def test_unknown_geometry_format_disables_the_reference(tmp_path):
    def mutate(doc):
        for _, node in walk(doc):
            if isinstance(node, dict) and node.get("$Type") == "Microflows$ExclusiveMerge":
                node["RelativeMiddlePoint"] = {"x": 1}

    t = learn(synthetic.build_project(tmp_path / "p", mutate=mutate))
    assert "RelativeMiddlePoint" in t.notes["REF_Decision"] and not t.has("split")


def test_loop_flows_outside_main_list_are_not_guessed(tmp_path):
    def mutate(doc):
        if doc.get("Name") == "REF_Loop":
            del doc["Flows"][-1]                     # przeplyw miedzy aktywnosciami w petli

    t = learn(synthetic.build_project(tmp_path / "p", mutate=mutate))
    assert "nie lezy w glownej liscie Flows" in t.notes["REF_Loop"] and not t.has("loop")


def test_selfcheck_reports_difference_between_reference_and_generated(tmp_path):
    def mutate(doc):
        if doc.get("Name") == "REF_Decision":
            for _, node in walk(doc):
                if isinstance(node, dict) and node.get("$Type") == "Microflows$LogMessageAction":
                    node["IncludeLatestStackTrace"] = True

    t = learn(synthetic.build_project(tmp_path / "p", mutate=mutate))
    assert t.notes["REF_Decision"] == ""
    assert "IncludeLatestStackTrace: wzorzec True, wygenerowany False" in t.checks["REF_Decision"]
    assert any("[UWAGA] REF_Decision" in line for line in service.learn_report(t))


def test_templates_survive_save_and_load(learned, tmp_path):
    path = tmp_path / "x" / "templates.bson"
    learned.save(path)
    loaded = Templates.load(path)
    assert loaded.version == "10.24.0" and loaded.module == synthetic.M
    assert loaded.notes == learned.notes and loaded.checks == learned.checks
    for name, tpl in learned.items.items():
        assert loaded.items[name].slots == tpl.slots
        assert loaded.items[name].obj == tpl.obj
        assert [_shape(n) for _, n in walk(loaded.items[name].obj) if isinstance(n, dict)] == \
               [_shape(n) for _, n in walk(tpl.obj) if isinstance(n, dict)]    # int64 zostaje int64


def test_fresh_copy_gets_new_ids_and_keeps_internal_pointers():
    a, b = synthetic.start(), synthetic.end(400)
    doc = {"$ID": synthetic.new_id(), "objs": [3, a, b], "flow": synthetic.flow(a, b), "foreign": synthetic.new_id()}
    copy = fresh(doc)
    old = {bytes(n["$ID"]) for _, n in walk(doc) if isinstance(n, dict) and is_guid(n.get("$ID"))}
    new = {bytes(n["$ID"]) for _, n in walk(copy) if isinstance(n, dict) and is_guid(n.get("$ID"))}
    assert len(new) == len(old) and not (old & new)
    assert copy["flow"]["OriginPointer"] == copy["objs"][1]["$ID"]
    assert copy["flow"]["DestinationPointer"] == copy["objs"][2]["$ID"]
    assert copy["foreign"] == doc["foreign"]
    assert doc["flow"]["OriginPointer"] == a["$ID"]


def test_synthetic_documents_have_the_shape_of_real_studio_pro_documents(project):
    """Testy cwicza kod na realistycznych danych: ksztalt elementow microflowa jest taki jak w Mendix 11.x."""
    data = json.loads((Path(__file__).parent / "data" / "real_shapes.json").read_text(encoding="utf-8"))
    real = {t: {tuple(map(tuple, s)) for s in v} for t, v in data["shapes"].items()}
    proj = Project(project["mpr"])
    unverified, different = set(), set()
    for uid in proj.documents_of_type("Microflows$Microflow"):
        for _, node in walk(proj.doc(uid)):
            if isinstance(node, dict) and "$Type" in node:
                if node["$Type"] not in real:
                    unverified.add(node["$Type"])
                elif _shape(node) not in real[node["$Type"]]:
                    different.add(node["$Type"])
    assert different == set()
    assert unverified == {"DataTypes$DateTimeType", "DataTypes$DecimalType",
                          "Microflows$CommitAction", "Microflows$ContinueEvent"}
