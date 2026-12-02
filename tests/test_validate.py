"""Walidacja: bledne skrypty zatrzymuja sie przed dotknieciem projektu, z numerem linii i podpowiedzia."""
from __future__ import annotations

import pytest

from mxgen import dsl, templates
from mxgen.mprio import Project
from mxgen.validate import validate
from tests import synthetic

HEAD = "microflow Sales.ACT_T\n  param Z: Sales.Order\n"


def check(project, learned, text):
    return validate(dsl.parse(text), Project(project["mpr"]), learned)


def errors(project, learned, text) -> list[str]:
    return [str(p) for p in check(project, learned, text).problems]


def test_example_from_plan_is_valid_and_resolved(project, learned):
    from pathlib import Path
    mf = dsl.parse((Path(__file__).parent.parent / "examples" / "przelicz_zamowienie.mxs").read_text(encoding="utf-8"))
    result = validate(mf, Project(project["mpr"]), learned)
    assert result.problems == [] and result.warnings == []
    assert result.container_id == project["units"]["Sales"]
    change = mf.body[4]
    assert (change.items[0].kind, change.items[0].target) == ("attribute", "Sales.Order.Suma")


def test_folder_becomes_the_container(project, learned):
    result = check(project, learned, "microflow Sales.ACT_T\n  folder Procesy\n")
    assert result.ok and result.container_id == project["units"]["Sales/Procesy"]


@pytest.mark.parametrize("body, expected", [
    ("  retrieve L: list of Sales.Oder from database\n", "linia 3: encja Sales.Oder nie istnieje (czy chodzilo o Sales.Order?)"),
    ("  retrieve L: list of Sale.Order from database\n", "linia 3: modul Sale nie istnieje (czy chodzilo o Sales?)"),
    ("  change $Z\n    Sumaa = 1\n", "linia 4: Sales.Order nie ma atrybutu ani asocjacji 'Sumaa' (czy chodzilo o Suma?)"),
    ("  change $Zz\n    Suma = 1\n", "linia 3: zmienna $Zz nie jest zadeklarowana przed uzyciem (czy chodzilo o Z?)"),
    ("  var S: Decimal = $Suma\n", "linia 3: zmienna $Suma nie jest zadeklarowana przed uzyciem"),
    ("  var S: Decimal = 0\n  var S: Decimal = 1\n", "linia 4: zmienna $S juz istnieje"),
    ("  var S: Sales.Order = empty\n", "linia 3: var: typ zmiennej musi byc prosty"),
    ("  set Z = 1\n", "linia 3: set: $Z ma typ Sales.Order"),
    ("  var S: String = 'abc\n", "linia 3: niedomkniety cudzyslow albo nawias"),
    ("  retrieve L: list of Sales.OrderLine by association $Z/Sales.Line_Order\n", "linia 3: asocjacja Sales.Line_Order nie istnieje (czy chodzilo o Sales.OrderLine_Order?)"),
    ("  loop X in $Z\n    commit $X\n", "linia 3: loop: $Z ma typ Sales.Order, a potrzebna jest lista"),
    ("  retrieve L: list of Sales.Order from database\n  loop X in $L\n    return\n", "linia 5: 'return' wewnatrz petli"),
    ("  continue\n", "linia 3: 'continue' ma sens tylko wewnatrz petli"),
    ("  return 5\n", "linia 3: 'return' z wartoscia, a microflow nie ma linii 'returns Typ'"),
    ("  return\n  commit $Z\n", "linia 4: kod nieosiagalny"),
    ("  call Sales.SUB_Policzz(Zamowienie = $Z) -> W\n", "linia 3: microflow Sales.SUB_Policzz nie istnieje (czy chodzilo o Sales.SUB_Policz?)"),
    ("  call Sales.SUB_Policz(Zamowienie = $Z) -> W\n", "linia 3: call: brakuje argumentu dla parametru Mnoznik"),
    ("  call Sales.SUB_Policz(Zamowienie = $Z, Mnoznik = 1, Rabat = 2) -> W\n", "linia 3: call: Sales.SUB_Policz nie ma parametru Rabat"),
    ("  call Sales.SUB_Nic() -> W\n", "linia 3: call: Sales.SUB_Nic niczego nie zwraca"),
    ("  commit $Z\n  if $Z/IsPaid\n    var A: Integer = 1\n  set A = 2\n", "linia 6: zmienna $A nie jest zadeklarowana"),
    ("  delete $Tekst\n", "linia 3: zmienna $Tekst nie jest zadeklarowana"),
])
def test_semantic_errors(project, learned, body, expected):
    found = errors(project, learned, HEAD + body)
    assert any(expected in e for e in found), found


def test_name_must_be_free_and_module_must_exist(project, learned):
    assert "w module Sales jest juz dokument o nazwie SUB_Nic" in errors(project, learned, "microflow Sales.SUB_Nic\n")[0]
    assert "modul Sprzedaz nie istnieje" in errors(project, learned, "microflow Sprzedaz.X\n")[0]
    assert "folder Proces nie istnieje w module Sales (czy chodzilo o Procesy?)" in \
        errors(project, learned, "microflow Sales.X\n  folder Proces\n")[0]


def test_every_path_must_return_when_microflow_returns_a_value(project, learned):
    head = HEAD + "  returns Decimal\n"
    assert "nie kazda sciezka konczy sie 'return wyrazenie'" in errors(project, learned, head + "  commit $Z\n")[0]
    assert "nie kazda sciezka" in errors(project, learned, head + "  if $Z/IsPaid\n    return 1\n")[0]
    assert "'return' bez wartosci" in errors(project, learned, head + "  return\n")[0]
    assert errors(project, learned, head + "  if $Z/IsPaid\n    return 1\n  else\n    return 2\n") == []
    assert errors(project, learned, head + "  if $Z/IsPaid\n    return 1\n  return 2\n") == []


def test_call_result_gets_the_callee_return_type(project, learned):
    text = HEAD + "  call Sales.SUB_Policz(Zamowienie = $Z, Mnoznik = 2) -> W\n  set W = $W + 1\n"
    assert errors(project, learned, text) == []


def test_system_variables_and_string_contents_are_not_variables(project, learned):
    text = HEAD + "  var S: String = 'koszt $USD' + $currentUser/Name\n"
    assert errors(project, learned, text) == []


def test_commands_without_learned_template_are_rejected(tmp_path):
    p = synthetic.build_project(tmp_path / "p", microflows=["REF_Empty", "REF_Log"])
    t = templates.learn(Project(p["mpr"]), synthetic.M)
    found = [str(x) for x in validate(dsl.parse("microflow Sales.X\n  log info A 'b'\n  commit $Z\n"),
                                      Project(p["mpr"]), t).problems]
    assert any("linia 3: polecenie 'commit' jest niedostepne - wzorzec REF_Commit: brak takiego microflowa" in e
               for e in found), found
    assert not any("linia 2" in e for e in found)


def test_loop_ending_with_open_branch_needs_continue_template(project, learned):
    text = ("microflow Sales.X\n  retrieve L: list of Sales.Order from database\n"
            "  loop O in $L\n    if $O/IsPaid\n      commit $O\n")
    assert errors(project, learned, text) == []
    del learned.items["continue"]
    assert "wymaga zdarzenia Continue" in errors(project, learned, text)[0]


def test_other_mendix_version_is_refused(project, learned):
    learned.version = "10.18.1"
    assert "szablony nauczono na Mendix 10.18.1, a projekt jest w wersji 10.24.0" in \
        errors(project, learned, "microflow Sales.X\n")[0]


def test_unreadable_domain_model_gives_warning_not_guess(tmp_path):
    def mutate(doc):
        if doc.get("$Type") == "DomainModels$DomainModel":
            doc["Encje"] = doc.pop("Entities")

    p = synthetic.build_project(tmp_path / "p", mutate=mutate)
    t = templates.learn(Project(p["mpr"]), synthetic.M)
    result = validate(dsl.parse("microflow Sales.X\n  retrieve L: list of Sales.Cokolwiek from database\n"),
                      Project(p["mpr"]), t)
    assert result.problems == []
    assert "nie umiem odczytac modelu domeny modulu Sales" in str(result.warnings[0])
