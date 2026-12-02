"""Budowanie dokumentu microflowa z drzewa skryptu i nauczonych szablonow.

Kazdy obiekt jest kopia szablonu (mxgen/templates.py) z nowymi $ID; zmieniamy wylacznie
sloty sprawdzone na wzorcu i zawsze na wartosc tego samego typu. Uklad na diagramie:
kolejne kroki w poziomie, galaz decyzji rzad nizej, petla jako kontener z wnetrzem
rozlozonym tak samo.
"""
from __future__ import annotations

import copy
import math
from dataclasses import dataclass

from bson.int64 import Int64

from mxgen import dsl
from mxgen.mprio import get_path, is_guid, new_guid, path_text, set_path, walk
from mxgen.templates import Templates, fresh

DX, DY = 190, 130            # odstep miedzy srodkami sasiednich elementow
X0, Y0 = 200, 200            # srodek zdarzenia startowego
PARAM_DY = 120               # parametry leza nad startem
LOOP_PAD_X, LOOP_PAD_Y = 70, 50
ACT_W, ACT_H = 120, 60       # typowy rozmiar aktywnosci; sluzy tylko do liczenia rozmiaru petli
RIGHT, BOTTOM, LEFT, TOP = 1, 2, 3, 0


class BuildError(Exception):
    """Blad wewnetrzny buildera (np. slot o innym typie niz we wzorcu). Niczego wtedy nie zapisujemy."""


@dataclass
class _Canvas:
    objects: list            # tablica Mendixa, do ktorej dopisujemy obiekty
    x0: int
    y0: int

    def xy(self, col: int, row: int) -> tuple[int, int]:
        return self.x0 + col * DX, self.y0 + row * DY


@dataclass
class _Pending:
    """Wyjscie z elementu, ktore czeka na polaczenie z nastepnym elementem."""
    obj: dict
    case: str | None         # 'true' / 'false' dla galezi decyzji
    col: int
    row: int


class _Builder:
    def __init__(self, mf: dsl.Microflow, t: Templates) -> None:
        self.mf, self.t = mf, t
        self.flows: list = []

    # --- szablony i sloty

    def make(self, name: str) -> dict:
        obj = fresh(self.t.items[name].obj)
        slots = self.t.items[name].slots
        if "auto_caption" in slots:
            set_path(obj, slots["auto_caption"], True)
        return obj

    def set(self, obj: dict, name: str, slot: str, value) -> None:
        path = self.t.items[name].slots[slot]
        old = get_path(obj, path)
        if isinstance(old, Int64) and isinstance(value, int):
            value = Int64(value)
        if type(old) is not type(value) and not (is_guid(old) and is_guid(value)):
            raise BuildError(f"szablon {name}: pole {path_text(path)} ma typ {type(old).__name__}, "
                             f"a probuje wpisac {type(value).__name__}")
        set_path(obj, path, value)

    def set_optional(self, obj: dict, name: str, slot: str, value) -> None:
        if slot in self.t.items[name].slots:
            self.set(obj, name, slot, value)

    def type_doc(self, type_: dsl.Type) -> dict:
        name = "type_" + type_.kind
        doc = self.make(name)
        if type_.entity:
            self.set(doc, name, "entity", type_.entity)
        return doc

    def place(self, canvas: _Canvas, obj: dict, name: str, col: int, row: int) -> _Pending:
        x, y = canvas.xy(col, row)
        self.set(obj, name, "pos", f"{x};{y}")
        canvas.objects.append(obj)
        return _Pending(obj, None, col, row)

    def connect(self, pending: list[_Pending], node: _Pending) -> None:
        for p in pending:
            name = "flow_" + p.case if p.case else "flow"
            flow = self.make(name)
            self.set(flow, name, "origin", p.obj["$ID"])
            self.set(flow, name, "dest", node.obj["$ID"])
            if p.case:
                self.set(flow, name, "case", p.case)
            if p.row == node.row:
                sides = (RIGHT, LEFT)
            elif p.row < node.row:
                sides = (BOTTOM, TOP) if p.col == node.col else (BOTTOM, LEFT)
            else:
                sides = (TOP, BOTTOM) if p.col == node.col else (RIGHT, BOTTOM)
            self.set_optional(flow, name, "origin_index", sides[0])
            self.set_optional(flow, name, "dest_index", sides[1])
            self.set_optional(flow, name, "origin_vector", "0;0")
            self.set_optional(flow, name, "dest_vector", "0;0")
            self.flows.append(flow)

    # --- pojedyncze polecenia

    def items(self, obj: dict, name: str, item_name: str, assigns: list[dsl.Assign]) -> None:
        array = get_path(obj, self.t.items[name].slots["items"])
        for a in assigns:
            if a.kind == "association":
                item = self.make("assoc_item")
                self.set(item, "assoc_item", "association", a.target)
                self.set(item, "assoc_item", "value", a.expr)
            else:
                item = self.make(item_name)
                self.set(item, item_name, "attribute", a.target)
                self.set(item, item_name, "value", a.expr)
            array.append(item)

    def activity(self, s) -> tuple[dict, str]:
        if isinstance(s, dsl.RetrieveDb):
            name = "retrieve_db_list" if s.type.kind == "List" else "retrieve_db_first"
            o = self.make(name)
            self.set(o, name, "var", s.var)
            self.set(o, name, "entity", s.type.entity)
            if s.xpath:
                self.set(o, name, "xpath", s.xpath)
        elif isinstance(s, dsl.RetrieveAssoc):
            name = "retrieve_assoc"
            o = self.make(name)
            self.set(o, name, "var", s.var)
            self.set(o, name, "association", s.association)
            self.set(o, name, "start", s.start)
        elif isinstance(s, dsl.Create):
            name = "create"
            o = self.make(name)
            self.set(o, name, "var", s.var)
            self.set(o, name, "entity", s.entity)
            self.items(o, name, "create_item", s.items)
        elif isinstance(s, dsl.Change):
            name = "change"
            o = self.make(name)
            self.set(o, name, "var", s.var)
            self.items(o, name, "change_item", s.items)
        elif isinstance(s, (dsl.Commit, dsl.Delete)):
            name = "commit" if isinstance(s, dsl.Commit) else "delete"
            o = self.make(name)
            self.set(o, name, "var", s.var)
        elif isinstance(s, dsl.VarCreate):
            name = "var_create"
            o = self.make(name)
            self.set(o, name, "name", s.name)
            self.set(o, name, "value", s.expr)
            self.set(o, name, "type", self.type_doc(s.type))
        elif isinstance(s, dsl.VarSet):
            name = "var_set"
            o = self.make(name)
            self.set(o, name, "name", s.name)
            self.set(o, name, "value", s.expr)
        elif isinstance(s, dsl.Call):
            name = "call"
            o = self.make(name)
            self.set(o, name, "microflow", s.microflow)
            self.set(o, name, "result", s.result)
            if not s.result:
                self.set(o, name, "use_result", False)
            array = get_path(o, self.t.items[name].slots["args"])
            for a in s.args:
                arg = self.make("call_arg")
                self.set(arg, "call_arg", "parameter", f"{s.microflow}.{a.name}")
                self.set(arg, "call_arg", "argument", a.expr)
                array.append(arg)
        elif isinstance(s, dsl.Log):
            name = "log"
            o = self.make(name)
            self.set(o, name, "level", s.level)
            self.set(o, name, "node", f"'{s.node}'")
            self.set(o, name, "text", s.text)
        else:
            raise BuildError(f"nieobslugiwane polecenie {type(s).__name__}")
        return o, name

    # --- bloki

    def block(self, stmts: list, canvas: _Canvas, col: int, row: int,
              pending: list[_Pending]) -> tuple[list[_Pending], int, int]:
        """Rozklada blok od komorki (col, row). Zwraca (otwarte wyjscia, szerokosc, wysokosc) w komorkach."""
        width, height = 0, 1
        for s in stmts:
            if len(pending) > 1:                     # element ma tylko jedno wejscie: najpierw merge
                merge = self.place(canvas, self.make("merge"), "merge", col + width, row)
                self.connect(pending, merge)
                pending, width = [merge], width + 1
            c = col + width
            if isinstance(s, dsl.If):
                pending, w, h = self.decision(s, canvas, c, row, pending)
            elif isinstance(s, dsl.Loop):
                pending, w, h = self.loop(s, canvas, c, row, pending)
            elif isinstance(s, dsl.Return):
                name = "end_value" if s.expr else "end"
                end = self.make(name)
                if s.expr:
                    self.set(end, name, "value", s.expr)
                self.connect(pending, self.place(canvas, end, name, c, row))
                pending, w, h = [], 1, 1
            elif isinstance(s, dsl.Continue):
                self.connect(pending, self.place(canvas, self.make("continue"), "continue", c, row))
                pending, w, h = [], 1, 1
            else:
                obj, name = self.activity(s)
                node = self.place(canvas, obj, name, c, row)
                self.connect(pending, node)
                pending, w, h = [node], 1, 1
            width, height = width + w, max(height, h)
        return pending, width, height

    def decision(self, s: dsl.If, canvas: _Canvas, col: int, row: int, pending: list[_Pending]):
        split = self.make("split")
        self.set(split, "split", "condition", s.cond)
        self.set_optional(split, "split", "caption", " ".join(s.cond.split())[:80])
        node = self.place(canvas, split, "split", col, row)
        self.connect(pending, node)
        if s.orelse:                                 # true w prawo, false rzad nizej
            out_t, wt, ht = self.block(s.then, canvas, col + 1, row, [_Pending(split, "true", col, row)])
            out_f, wf, hf = self.block(s.orelse, canvas, col, row + ht, [_Pending(split, "false", col, row)])
            return out_t + out_f, max(1 + wt, wf), ht + hf
        out_t, wt, ht = self.block(s.then, canvas, col, row + 1, [_Pending(split, "true", col, row)])
        return [_Pending(split, "false", col, row)] + out_t, max(1, wt), 1 + ht

    def loop(self, s: dsl.Loop, canvas: _Canvas, col: int, row: int, pending: list[_Pending]):
        loop = self.make("loop")
        self.set(loop, "loop", "iterator", s.var)
        self.set(loop, "loop", "list", s.list_var)
        inner = _Canvas(get_path(loop, self.t.items["loop"].slots["objects"]),
                        LOOP_PAD_X + ACT_W // 2, LOOP_PAD_Y + ACT_H // 2)
        out, wi, hi = self.block(s.body, inner, 0, 0, [])
        open_cases = [p for p in out if p.case]
        for p in open_cases:                         # galaz decyzji bez dalszego kroku -> Continue
            self.connect([p], self.place(inner, self.make("continue"), "continue", wi, p.row))
        wi += 1 if open_cases else 0
        w_px = 2 * LOOP_PAD_X + ACT_W + (max(wi, 1) - 1) * DX
        h_px = 2 * LOOP_PAD_Y + ACT_H + (hi - 1) * DY
        self.set(loop, "loop", "size", f"{w_px};{h_px}")
        x, y = canvas.xy(col, row)
        self.set(loop, "loop", "pos", f"{x - ACT_W // 2 + w_px // 2};{y - LOOP_PAD_Y - ACT_H // 2 + h_px // 2}")
        canvas.objects.append(loop)
        cols = max(1, math.ceil((w_px + 40) / DX))
        rows = max(1, math.ceil((h_px - ACT_H // 2) / DY))
        node = _Pending(loop, None, col, row)
        self.connect(pending, node)
        return [_Pending(loop, None, col + cols - 1, row)], cols, rows

    # --- caly dokument

    def document(self) -> dict:
        mf, t = self.mf, self.t
        slots = t.items["microflow"].slots
        doc = fresh(t.items["microflow"].obj)
        for key, value in doc.items():               # np. StableId: kazdy microflow ma wlasny
            if key != "$ID" and is_guid(value):
                doc[key] = new_guid()
        self.set(doc, "microflow", "name", mf.name)
        self.set(doc, "microflow", "return_type", self.type_doc(mf.returns))
        if "roles" in slots:
            del get_path(doc, slots["roles"])[1:]
        canvas = _Canvas(get_path(doc, slots["objects"]), X0, Y0)
        self.flows = get_path(doc, slots["flows"])
        for i, prm in enumerate(mf.params):
            p = self.make("param")
            self.set(p, "param", "name", prm.name)
            self.set(p, "param", "type", self.type_doc(prm.type))
            self.set(p, "param", "pos", f"{X0 + i * DX};{Y0 - PARAM_DY}")
            canvas.objects.append(p)
        start = self.place(canvas, self.make("start"), "start", 0, 0)
        pending, width, _ = self.block(mf.body, canvas, 1, 0, [start])
        if pending:                                  # niejawny koniec microflowa bez wartosci
            if len(pending) > 1:
                merge = self.place(canvas, self.make("merge"), "merge", 1 + width, 0)
                self.connect(pending, merge)
                pending, width = [merge], width + 1
            self.connect(pending, self.place(canvas, self.make("end"), "end", 1 + width, 0))
        return doc


def build_document(mf: dsl.Microflow, templates: Templates) -> dict:
    """Zwraca gotowy dokument `Microflows$Microflow`. Skrypt musi byc wczesniej zwalidowany."""
    doc = _Builder(mf, templates).document()
    problems = shape_problems(doc, templates)
    if problems:
        raise BuildError("wygenerowany dokument odbiega ksztaltem od wzorcow: " + "; ".join(problems[:5]))
    return doc


# ----------------------------------------------------------------------------- kontrola ksztaltu

def _kind(value) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "bool"
    if isinstance(value, Int64):
        return "int64"
    if isinstance(value, int):
        return "int32"
    if is_guid(value):
        return "guid"
    return {dict: "doc", list: "array", str: "str", float: "float"}.get(type(value), type(value).__name__)


def _shape(node: dict) -> tuple:
    return tuple((k, _kind(v)) for k, v in node.items())


def shape_problems(doc: dict, templates: Templates) -> list[str]:
    """Kazdy obiekt z $Type musi miec dokladnie te klucze i typy wartosci co ktorys obiekt wzorcowy tego typu."""
    known: dict[str, set] = {}
    for tpl in templates.items.values():
        for _, node in walk(tpl.obj):
            if isinstance(node, dict) and "$Type" in node:
                known.setdefault(node["$Type"], set()).add(_shape(node))
    problems, ids = [], set()
    for path, node in walk(doc):
        if isinstance(node, dict) and "$Type" in node:
            if node["$Type"] not in known:
                problems.append(f"{path_text(path)}: typ {node['$Type']} nie wystepuje we wzorcach")
            elif _shape(node) not in known[node["$Type"]]:
                problems.append(f"{path_text(path)}: {node['$Type']} ma inne pola niz wzorzec")
            if is_guid(node.get("$ID")):
                if bytes(node["$ID"]) in ids:
                    problems.append(f"{path_text(path)}: powtorzony $ID")
                ids.add(bytes(node["$ID"]))
    return problems


def clone_document(doc: dict, new_name: str, name_path: tuple = ("Name",)) -> dict:
    """Kopia dokumentu z nowymi $ID i nowa nazwa (etap 3 planu: klonowanie istniejacego microflowa)."""
    out = fresh(doc)
    for key, value in out.items():
        if key != "$ID" and is_guid(value):
            out[key] = new_guid()
    if not isinstance(get_path(out, name_path), str):
        raise BuildError("dokument nie ma tekstowego pola Name")
    set_path(out, name_path, new_name)
    return copy.deepcopy(out)
