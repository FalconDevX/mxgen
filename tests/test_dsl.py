"""Parser skryptu: poprawne skrypty daja drzewo, bledne - liste problemow z numerem linii."""
from __future__ import annotations

from pathlib import Path

import pytest

from mxgen import dsl

EXAMPLE = Path(__file__).parent.parent / "examples" / "przelicz_zamowienie.mxs"


def problems(text: str) -> list[str]:
    with pytest.raises(dsl.ScriptError) as e:
        dsl.parse(text)
    return [str(p) for p in e.value.problems]


def test_example_from_plan_parses_into_tree():
    mf = dsl.parse(EXAMPLE.read_text(encoding="utf-8"))
    assert mf.qname == "Sales.ACT_PrzeliczZamowienie"
    assert [(p.name, str(p.type)) for p in mf.params] == [("Zamowienie", "Sales.Order")]
    assert str(mf.returns) == "Decimal"
    kinds = [type(s).__name__ for s in mf.body]
    assert kinds == ["RetrieveAssoc", "If", "VarCreate", "Loop", "Change", "Commit", "Return"]
    retrieve, cond, var, loop, change, _, ret = mf.body
    assert (retrieve.var, str(retrieve.type), retrieve.start, retrieve.association) == \
        ("Linie", "list of Sales.OrderLine", "Zamowienie", "Sales.OrderLine_Order")
    assert cond.cond == "$Linie = empty" and not cond.orelse
    assert isinstance(cond.then[0], dsl.Log) and cond.then[0].text == "Brak linii dla zamówienia"
    assert cond.then[0].level == "Warning" and cond.then[0].node == "Sales"
    assert cond.then[1].expr == "0"
    assert (var.name, str(var.type), var.expr) == ("Suma", "Decimal", "0")
    assert (loop.var, loop.list_var) == ("Linia", "Linie")
    assert loop.body[0].expr == "$Suma + $Linia/Kwota"
    assert [(a.name, a.expr) for a in change.items] == [("Suma", "$Suma")]
    assert ret.expr == "$Suma" and ret.line == 15


def test_empty_microflow_and_comments():
    mf = dsl.parse("# komentarz\n\nmicroflow A.B\n  // nic\n")
    assert mf.qname == "A.B" and mf.body == [] and mf.returns == dsl.VOID


def test_every_command_form():
    mf = dsl.parse("""
microflow M.X
  folder A / B
  param T: String
  param L: list of M.E
  retrieve R1: M.E from database
  retrieve R2: list of M.E from database where '[Name = 'x' and Total > 1]'
  retrieve R3: M.E by association $R1/Assoc
  create N: M.E
  create N2: M.E
    Name = 'a = b'
    M.Assoc = $R1
  delete $N
  call M.F() -> W
  call M.G(A = if $T = 'x, y' then f(1, 2) else 3, B = $W)
  log error 'Wezel ze spacja' 'tekst z 'apostrofem''
  if $W > 1
    return
  else
    set $T = 'z'
  loop E in $L
    continue
""")
    assert mf.folder == "A/B"
    r1, r2, r3, n, n2, _delete, c1, c2, lg, cond, loop = mf.body
    assert r1.xpath == "" and r1.type.kind == "Object"
    assert r2.xpath == "[Name = 'x' and Total > 1]" and r2.type.kind == "List"
    assert r3.association == "Assoc"
    assert n.items == [] and [(a.name, a.expr) for a in n2.items] == [("Name", "'a = b'"), ("M.Assoc", "$R1")]
    assert (c1.microflow, c1.args, c1.result) == ("M.F", [], "W")
    assert [(a.name, a.expr) for a in c2.args] == [("A", "if $T = 'x, y' then f(1, 2) else 3"), ("B", "$W")]
    assert c2.result == ""
    assert (lg.level, lg.node, lg.text) == ("Error", "Wezel ze spacja", "tekst z 'apostrofem'")
    assert isinstance(cond.then[0], dsl.Return) and cond.then[0].expr == ""
    assert isinstance(cond.orelse[0], dsl.VarSet) and cond.orelse[0].name == "T"
    assert isinstance(loop.body[0], dsl.Continue)


@pytest.mark.parametrize("text, expected", [
    ("", "skrypt jest pusty"),
    ("flow A.B\n", "linia 1: pierwsza linia musi miec postac: microflow Modul.Nazwa"),
    ("microflow A.B\nlog info X 'y'\n", "linia 2: tresc microflowa musi byc wcieta"),
    ("microflow A.B\n  retrive X: A.E from database\n", "linia 2: nieznane polecenie 'retrive' (czy chodzilo o 'retrieve'?)"),
    ("microflow A.B\n  param X: Strng\n", "linia 2: nieznany typ 'Strng' (czy chodzilo o String?)"),
    ("microflow A.B\n  log info X 'y'\n  param P: String\n", "linia 3: 'param' musi stac przed pierwszym poleceniem"),
    ("microflow A.B\n  returns String\n  returns Integer\n", "linia 3: 'returns' moze wystapic tylko raz"),
    ("microflow A.B\n  else\n    return\n", "linia 2: 'else' bez pasujacego 'if'"),
    ("microflow A.B\n  if $x\n", "linia 2: pusty blok 'if'"),
    ("microflow A.B\n  if $x\n    return\n  else if $y\n    return\n", "linia 4: 'else' stoi samo w linii"),
    ("microflow A.B\n  change $X\n", "linia 2: brakuje wcietych przypisan"),
    ("microflow A.B\n  change $X\n    Total\n", "linia 3: oczekiwano przypisania: Atrybut = wyrazenie"),
    ("microflow A.B\n  commit X\n", "linia 2: oczekiwano: commit $Zmienna"),
    ("microflow A.B\n  commit $X\n      delete $X\n", "linia 3: nieoczekiwane wciecie"),
    ("microflow A.B\n    commit $X\n  delete $X\n", "linia 3: wciecie nie pasuje"),
    ("microflow A.B\n\tcommit $X\n", "linia 2: wciecie tabulatorem"),
    ("microflow A.B\n  retrieve X: A.E from database where [a]\n", "linia 2: oczekiwano: where '[warunek xpath]'"),
    ("microflow A.B\n  retrieve X: A.E from database where 'a = 1'\n", "linia 2: warunek xpath musi byc w nawiasach kwadratowych"),
    ("microflow A.B\n  retrieve X: String from database\n", "linia 2: retrieve: typ musi byc Modul.Encja"),
    ("microflow A.B\n  call A.F(x) -> R\n", "linia 2: call: argument 'x' nie ma postaci Parametr = wyrazenie"),
    ("microflow A.B\n  call A.F(X = (1) -> R\n", "linia 2: call: niedomkniety nawias albo cudzyslow"),
    ("microflow A.B\n  log loud X 'y'\n", "linia 2: nieznany poziom logu 'loud'"),
    ("microflow A.B\n  loop X in Lista\n    return\n", "linia 2: oczekiwano: loop Element in $Lista"),
    ("microflow A.B\n  var X = 1\n", "linia 2: oczekiwano: var Nazwa: Typ = wyrazenie"),
])
def test_bad_scripts_report_line_and_reason(text, expected):
    assert any(expected in p for p in problems(text)), problems(text)


def test_all_problems_are_reported_at_once():
    found = problems("microflow A.B\n  comit $X\n  log loud X 'y'\n  var Y: Strng = 1\n")
    assert [p.split(":")[0] for p in found] == ["linia 2", "linia 3", "linia 4"]
