"""Builder: wygenerowany dokument ma poprawna strukture grafu, uklad bez nakladania i ksztalt wzorcow."""
from __future__ import annotations

import collections
from pathlib import Path

import bson
import pytest

from mxgen import dsl, reference
from mxgen.build import BuildError, build_document, clone_document, shape_problems
from mxgen.mprio import Project, get_path, is_guid, items, walk
from mxgen.selfcheck import compare
from mxgen.templates import REFERENCES
from mxgen.validate import validate
from tests import synthetic

EXAMPLE = (Path(__file__).parent.parent / "examples" / "przelicz_zamowienie.mxs").read_text(encoding="utf-8")
COMPLEX = """
microflow Sales.ACT_Zlozony
  param Zamowienie: Sales.Order
  folder Procesy
  retrieve Wszystkie: list of Sales.Order from database where '[IsPaid = false()]'
  loop Z in $Wszystkie
    if $Z/IsPaid
      log info Sales 'ok'
    create L: Sales.OrderLine
      Opis = 'x'
      OrderLine_Order = $Z
    retrieve Linie: list of Sales.OrderLine by association $Z/OrderLine_Order
    loop Linia in $Linie
      delete $Linia
    if $Z/Suma > 10
      change $Z
        IsPaid = true
  if $Zamowienie/IsPaid
    call Sales.SUB_Policz(Zamowienie = $Zamowienie, Mnoznik = 2) -> Wynik
    if $Wynik > 5
      log info Sales 'duzo'
    else
      log info Sales 'malo'
  else
    call Sales.SUB_Nic()
  delete $Zamowienie
"""


def make(project, learned, text, allow_existing=False):
    mf = dsl.parse(text)
    result = validate(mf, Project(project["mpr"]), learned, allow_existing)
    assert result.problems == [], [str(p) for p in result.problems]
    return build_document(mf, learned)


def graph(doc):
    """(obiekty najwyzszego poziomu, wszystkie obiekty po $ID, przeplywy)."""
    top = items(doc["ObjectCollection"]["Objects"])
    every = {}

    def collect(objs):
        for o in objs:
            every[bytes(o["$ID"])] = o
            if "ObjectCollection" in o:
                collect(items(o["ObjectCollection"]["Objects"]))

    collect(top)
    return top, every, items(doc["Flows"])


def kind(o) -> str:
    return o["$Type"].split("$")[1]


def assert_well_formed(doc):
    top, every, flows = graph(doc)
    inc, out = collections.Counter(), collections.Counter()
    for f in flows:
        assert bytes(f["OriginPointer"]) in every and bytes(f["DestinationPointer"]) in every
        out[bytes(f["OriginPointer"])] += 1
        inc[bytes(f["DestinationPointer"])] += 1
    assert [kind(o) for o in top].count("StartEvent") == 1
    for i, o in every.items():
        k = kind(o)
        if k == "StartEvent":
            assert (inc[i], out[i]) == (0, 1)
        elif k in ("EndEvent", "ContinueEvent"):
            assert (inc[i], out[i]) == (1, 0)
        elif k == "MicroflowParameter":
            assert (inc[i], out[i]) == (0, 0)
        elif k == "ExclusiveSplit":
            assert inc[i] <= 1 and out[i] == 2          # pierwszy element w petli nie ma wejscia
            cases = sorted(f["CaseValues"][1]["Value"] for f in flows if bytes(f["OriginPointer"]) == i)
            assert cases == ["false", "true"]
        elif k == "ExclusiveMerge":
            assert inc[i] >= 2 and out[i] == 1
        else:
            assert inc[i] <= 1 and out[i] <= 1, k
    # przeplyw nie przekracza granicy petli
    owner = {}

    def owners(objs, parent):
        for o in objs:
            owner[bytes(o["$ID"])] = parent
            if "ObjectCollection" in o:
                owners(items(o["ObjectCollection"]["Objects"]), bytes(o["$ID"]))

    owners(top, None)
    for f in flows:
        assert owner[bytes(f["OriginPointer"])] == owner[bytes(f["DestinationPointer"])]
    # nic sie nie naklada w obrebie jednego diagramu
    def boxes(objs):
        seen = []
        for o in objs:
            x, y = map(int, o["RelativeMiddlePoint"].split(";"))
            w, h = map(int, o["Size"].split(";"))
            box = (x - w // 2, y - h // 2, x + w // 2, y + h // 2)
            for other in seen:
                assert box[2] <= other[0] or other[2] <= box[0] or box[3] <= other[1] or other[3] <= box[1], \
                    (kind(o), o["RelativeMiddlePoint"])
            seen.append(box)
            if "ObjectCollection" in o:
                inner = items(o["ObjectCollection"]["Objects"])
                boxes(inner)
                for i in inner:                      # wnetrze miesci sie w petli
                    ix, iy = map(int, i["RelativeMiddlePoint"].split(";"))
                    iw, ih = map(int, i["Size"].split(";"))
                    assert 0 <= ix - iw // 2 and ix + iw // 2 <= w and 0 <= iy - ih // 2 and iy + ih // 2 <= h

    boxes(top)
    ids = [bytes(n["$ID"]) for _, n in walk(doc) if isinstance(n, dict) and is_guid(n.get("$ID"))]
    assert len(ids) == len(set(ids))
    assert bson.decode(bson.encode(doc)) == doc


def test_example_from_plan(project, learned):
    doc = make(project, learned, EXAMPLE)
    assert_well_formed(doc)
    top, every, flows = graph(doc)
    assert doc["Name"] == "ACT_PrzeliczZamowienie"
    assert doc["MicroflowReturnType"]["$Type"] == "DataTypes$DecimalType"
    assert [kind(o) for o in top] == ["MicroflowParameter", "StartEvent", "ActionActivity", "ExclusiveSplit",
                                      "ActionActivity", "EndEvent", "ActionActivity", "LoopedActivity",
                                      "ActionActivity", "ActionActivity", "EndEvent"]
    prm = top[0]
    assert prm["Name"] == "Zamowienie" and prm["VariableType"]["Entity"] == "Sales.Order"
    retrieve = top[2]["Action"]
    assert retrieve["ResultVariableName"] == "Linie"
    assert retrieve["RetrieveSource"]["AssociationId"] == "Sales.OrderLine_Order"
    assert retrieve["RetrieveSource"]["StartVariableName"] == "Zamowienie"
    assert top[3]["SplitCondition"]["Expression"] == "$Linie = empty"
    log = top[4]["Action"]
    assert (log["Level"], log["Node"], log["MessageTemplate"]["Text"]) == \
        ("Warning", "'Sales'", "Brak linii dla zamówienia")
    assert [o["ReturnValue"] for o in top if kind(o) == "EndEvent"] == ["0", "$Suma"]
    var = top[6]["Action"]
    assert (var["VariableName"], var["InitialValue"], var["VariableType"]["$Type"]) == \
        ("Suma", "0", "DataTypes$DecimalType")
    loop = top[7]
    assert (loop["LoopSource"]["VariableName"], loop["LoopSource"]["ListVariableName"]) == ("Linia", "Linie")
    inner = items(loop["ObjectCollection"]["Objects"])
    assert [i["Action"]["Value"] for i in inner] == ["$Suma + $Linia/Kwota"]
    change = top[8]["Action"]
    assert change["ChangeVariableName"] == "Zamowienie"
    assert [(i["Attribute"], i["Value"]) for i in items(change["Items"])] == [("Sales.Order.Suma", "$Suma")]
    assert top[9]["Action"]["CommitVariableName"] == "Zamowienie"
    assert len(flows) == 9 and shape_problems(doc, learned) == []


def test_complex_script_with_nested_loops_branches_and_calls(project, learned):
    doc = make(project, learned, COMPLEX)
    assert_well_formed(doc)
    top, every, flows = graph(doc)
    kinds = collections.Counter(kind(o) for o in every.values())
    assert kinds["LoopedActivity"] == 2 and kinds["ContinueEvent"] == 1 and kinds["ExclusiveSplit"] == 4
    calls = [o["Action"] for o in every.values() if kind(o) == "ActionActivity"
             and o["Action"]["$Type"] == "Microflows$MicroflowCallAction"]
    with_result = next(c for c in calls if c["ResultVariableName"])
    assert with_result["UseReturnVariable"] is True and with_result["ResultVariableName"] == "Wynik"
    assert [(m["Parameter"], m["Argument"]) for m in items(with_result["MicroflowCall"]["ParameterMappings"])] == \
        [("Sales.SUB_Policz.Zamowienie", "$Zamowienie"), ("Sales.SUB_Policz.Mnoznik", "2")]
    without = next(c for c in calls if not c["ResultVariableName"])
    assert without["UseReturnVariable"] is False and items(without["MicroflowCall"]["ParameterMappings"]) == []
    create = next(o["Action"] for o in every.values() if kind(o) == "ActionActivity"
                  and o["Action"]["$Type"] == "Microflows$CreateChangeAction")
    assert [(i["Attribute"], i["Association"], i["Value"]) for i in items(create["Items"])] == \
        [("Sales.OrderLine.Opis", "", "'x'"), ("", "Sales.OrderLine_Order", "$Z")]
    xpath = next(o["Action"]["RetrieveSource"] for o in top if kind(o) == "ActionActivity")
    assert xpath["XpathConstraint"] == "[IsPaid = false()]" and xpath["Range"]["SingleObject"] is False


def test_two_builds_share_no_ids_and_do_not_change_templates(project, learned):
    snapshot = bson.encode({k: v.obj for k, v in learned.items.items()})
    a, b = make(project, learned, EXAMPLE), make(project, learned, EXAMPLE)
    ids = lambda d: {bytes(n["$ID"]) for _, n in walk(d) if isinstance(n, dict) and is_guid(n.get("$ID"))}  # noqa: E731
    template_ids = set()
    for tpl in learned.items.values():
        template_ids |= ids(tpl.obj)
    assert not (ids(a) & ids(b)) and not (ids(a) & template_ids)
    assert a["StableId"] != b["StableId"] != learned.items["microflow"].obj["StableId"]
    assert bson.encode({k: v.obj for k, v in learned.items.items()}) == snapshot


@pytest.mark.parametrize("name", REFERENCES)
def test_each_reference_rebuilt_from_its_script_equals_the_original(project, learned, name):
    doc = make(project, learned, reference.script(name, synthetic.M), allow_existing=True)
    assert_well_formed(doc)
    assert compare(Project(project["mpr"]).find_document(f"{synthetic.M}.{name}"), doc) == ""


def test_void_microflow_ending_in_branches_gets_merge_and_single_end(project, learned):
    doc = make(project, learned, "microflow Sales.X\n  param Z: Sales.Order\n  if $Z/IsPaid\n    commit $Z\n")
    assert_well_formed(doc)
    top, _, _ = graph(doc)
    assert [kind(o) for o in top].count("EndEvent") == 1 and [kind(o) for o in top].count("ExclusiveMerge") == 1


def test_slot_of_wrong_type_is_refused_instead_of_written(project, learned):
    learned.items["log"].obj["Action"]["Level"] = 3      # wzorzec trzyma liczbe, builder chce wpisac tekst
    with pytest.raises(BuildError, match="pole Action.Level ma typ int"):
        make(project, learned, "microflow Sales.X\n  log info A 'b'\n")


def test_shape_check_catches_added_field(project, learned):
    doc = make(project, learned, EXAMPLE)
    get_path(doc, ("ObjectCollection", "Objects", 2))["Wymyslone"] = "x"
    assert any("ma inne pola niz wzorzec" in p for p in shape_problems(doc, learned))


def test_clone_has_new_ids_and_same_content(project):
    proj = Project(project["mpr"])
    original = proj.find_document(f"{synthetic.M}.REF_Decision")
    copy = clone_document(original, "REF_Kopia")
    assert copy["Name"] == "REF_Kopia" and copy["$ID"] != original["$ID"] and copy["StableId"] != original["StableId"]
    assert_well_formed(copy)
    copy["Name"] = "REF_Decision"
    assert compare(original, copy) == ""
