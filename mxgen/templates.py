"""Szablony elementow microflowa, uczone z wzorcowych microflowow uzytkownika.

Zasada: struktury BSON nie zgadujemy. Kazdy generowany obiekt jest kopia obiektu, ktory
Studio Pro zapisalo we wzorcowym microflowie `REF_...`; podmieniamy w nim tylko pola
("sloty"), ktorych polozenie zostalo SPRAWDZONE na wzorcu: wiemy, co uzytkownik wpisal
we wzorcu (np. nazwe zmiennej `Suma`), wiec sprawdzamy, ze to pole naprawde trzyma te
wartosc. Nazwy pol w kodzie (np. `Action.VariableName`) sa tylko podpowiedzia z projektow
Mendix 11.x; jesli w danej wersji pole nazywa sie inaczej, szukamy go po wartosci, a gdy
sie nie da - dany wzorzec nie zostaje nauczony i polecenia, ktore go potrzebuja, sa
niedostepne. Nigdy nie dopisujemy pola, ktorego wzorzec nie mial.

Szablony leza lokalnie w pliku `local/templates.bson` (poza Gitem).
"""
from __future__ import annotations

import collections
import copy
import datetime
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import bson

from mxgen.mprio import (Project, get_path, has_path, is_guid, is_marker, items, new_guid,
                         path_text, walk)

POINT_RE = re.compile(r"-?\d+;-?\d+")
MICROFLOW_TYPE = "Microflows$Microflow"
DEFAULT_MODULE = "MxGenTest"
PRIMITIVE_PARAMS = {"Text": "String", "Count": "Integer", "Flag": "Boolean",
                    "Amount": "Decimal", "When": "DateTime"}

#: Z ktorego wzorcowego microflowa pochodzi dany szablon.
SOURCES = {
    "microflow": "REF_Empty", "start": "REF_Empty", "end": "REF_Empty", "flow": "REF_Empty",
    "type_Void": "REF_Empty",
    "param": "REF_Param", "type_Object": "REF_Param",
    "type_String": "REF_ParamTypes", "type_Integer": "REF_ParamTypes",
    "type_Boolean": "REF_ParamTypes", "type_Decimal": "REF_ParamTypes",
    "type_DateTime": "REF_ParamTypes", "type_List": "REF_ParamTypes",
    "end_value": "REF_ReturnValue",
    "retrieve_db_list": "REF_RetrieveDbList", "retrieve_db_first": "REF_RetrieveDbFirst",
    "xpath": "REF_RetrieveDbXPath", "retrieve_assoc": "REF_RetrieveAssoc",
    "create": "REF_Create", "create_item": "REF_Create", "assoc_item": "REF_SetAssoc",
    "change": "REF_Change", "change_item": "REF_Change",
    "commit": "REF_Commit", "delete": "REF_Delete",
    "var_create": "REF_VarChange", "var_set": "REF_VarChange",
    "call": "REF_Call", "call_arg": "REF_Call", "log": "REF_Log",
    "split": "REF_Decision", "merge": "REF_Decision",
    "flow_true": "REF_Decision", "flow_false": "REF_Decision",
    "loop": "REF_Loop", "continue": "REF_Continue",
}
REFERENCES = tuple(dict.fromkeys(SOURCES.values()))


class LearnError(Exception):
    """Wzorzec nie wyglada tak, jak opisano w docs/wzorce.md, albo ma nieznany ksztalt."""


@dataclass
class Template:
    obj: dict
    slots: dict[str, tuple] = field(default_factory=dict)
    source: str = ""


@dataclass
class Templates:
    version: str = ""
    module: str = DEFAULT_MODULE
    project: str = ""
    learned_at: str = ""
    items: dict[str, Template] = field(default_factory=dict)
    notes: dict[str, str] = field(default_factory=dict)     # wzorzec -> "" (OK) albo opis problemu
    checks: dict[str, str] = field(default_factory=dict)    # wzorzec -> "" (odtworzony 1:1) albo roznice

    def has(self, *names: str) -> bool:
        return all(n in self.items for n in names)

    def why_missing(self, name: str) -> str:
        ref = SOURCES.get(name, "?")
        note = self.notes.get(ref) or "nie zostal nauczony"
        return f"wzorzec {ref}: {note}"

    def save(self, path: Path) -> None:
        payload = {
            "format": 1, "version": self.version, "module": self.module, "project": self.project,
            "learned_at": self.learned_at, "notes": self.notes, "checks": self.checks,
            "items": {name: {"obj": t.obj, "source": t.source,
                             "slots": {k: list(v) for k, v in t.slots.items()}}
                      for name, t in self.items.items()},
        }
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_bytes(bson.encode(payload))
        os.replace(tmp, path)

    @classmethod
    def load(cls, path: Path) -> "Templates":
        d = bson.decode(Path(path).read_bytes())
        if d.get("format") != 1:
            raise LearnError(f"{path}: nieznany format pliku szablonow; uruchom ponownie 'learn'")
        t = cls(d["version"], d["module"], d["project"], d["learned_at"],
                notes=dict(d["notes"]), checks=dict(d["checks"]))
        for name, item in d["items"].items():
            t.items[name] = Template(item["obj"], {k: tuple(v) for k, v in item["slots"].items()},
                                     item["source"])
        return t


def local_dir() -> Path:
    """Katalog na dane lokalne (szablony, kopie robocze, kopie zapasowe). Nie trafia do Gita."""
    env = os.environ.get("MXGEN_HOME")
    return Path(env) if env else Path(__file__).resolve().parent.parent / "local"


def default_path() -> Path:
    return local_dir() / "templates.bson"


# ----------------------------------------------------------------------------- kopiowanie szablonu

def fresh(obj: dict) -> dict:
    """Gleboka kopia z nowymi $ID. Wskazniki na obiekty wewnatrz kopii sa przepinane na nowe $ID."""
    out = copy.deepcopy(obj)
    mapping: dict[bytes, bytes] = {}
    for _, node in walk(out):
        if isinstance(node, dict) and is_guid(node.get("$ID")):
            mapping[bytes(node["$ID"])] = new_guid()
    for _, node in walk(out):
        if isinstance(node, dict):
            for k, v in node.items():
                if is_guid(v) and bytes(v) in mapping:
                    node[k] = mapping[bytes(v)]
    return out


# ----------------------------------------------------------------------------- szukanie slotow

def _loose(value) -> str:
    return "".join(str(value).split())


def _same(value, expected, loose: bool) -> bool:
    if type(value) is not type(expected):
        return False
    return _loose(value) == _loose(expected) if loose and isinstance(value, str) else value == expected


def slot(obj: dict, hint: tuple, expected, what: str, loose: bool = False) -> tuple:
    """Sciezka pola, ktore we wzorcu trzyma `expected`. Najpierw podpowiedz, potem szukanie po wartosci."""
    if has_path(obj, hint) and _same(get_path(obj, hint), expected, loose):
        return hint
    found = [p for p, v in walk(obj) if p and _same(v, expected, loose)]
    if len(found) == 1:
        return found[0]
    actual = repr(get_path(obj, hint)) if has_path(obj, hint) else "brak pola"
    if not found:
        raise LearnError(f"{what}: oczekiwano {expected!r}, a w polu {path_text(hint)} jest {actual}")
    raise LearnError(f"{what}: wartosc {expected!r} wystepuje w {len(found)} polach "
                     f"({', '.join(path_text(p) for p in found[:3])}), a w {path_text(hint)} jest {actual}")


def doc_slot(obj: dict, hint: tuple, type_prefix: str, what: str) -> tuple:
    def ok(v) -> bool:
        return isinstance(v, dict) and str(v.get("$Type", "")).startswith(type_prefix)

    if has_path(obj, hint) and ok(get_path(obj, hint)):
        return hint
    found = [p for p, v in walk(obj) if p and ok(v)]
    if len(found) == 1:
        return found[0]
    raise LearnError(f"{what}: nie znalazlem jednoznacznie pola typu {type_prefix}... "
                     f"(kandydatow: {len(found)})")


def list_slot(obj: dict, hint: tuple, count: int, what: str) -> tuple:
    if not has_path(obj, hint):
        raise LearnError(f"{what}: brak pola {path_text(hint)}")
    value = get_path(obj, hint)
    if not (isinstance(value, list) and value and is_marker(value[0])):
        raise LearnError(f"{what}: pole {path_text(hint)} nie jest tablica Mendixa")
    if len(value) - 1 != count:
        raise LearnError(f"{what}: oczekiwano {count} pozycji w {path_text(hint)}, jest {len(value) - 1}")
    return hint


def point_slot(obj: dict, key: str, what: str) -> tuple:
    if not (isinstance(obj.get(key), str) and POINT_RE.fullmatch(obj[key])):
        raise LearnError(f"{what}: pole {key} nie ma postaci 'x;y' (jest {obj.get(key)!r})")
    return (key,)


def _geometry(obj: dict, what: str) -> dict:
    slots = {"pos": point_slot(obj, "RelativeMiddlePoint", what)}
    if isinstance(obj.get("Size"), str) and POINT_RE.fullmatch(obj["Size"]):
        slots["size"] = ("Size",)
    if isinstance(obj.get("AutoGenerateCaption"), bool):
        slots["auto_caption"] = ("AutoGenerateCaption",)
    return slots


def _flow_slots(flow: dict) -> dict:
    slots = {"origin": ("OriginPointer",), "dest": ("DestinationPointer",)}
    for name, key in (("origin_index", "OriginConnectionIndex"), ("dest_index", "DestinationConnectionIndex")):
        if isinstance(flow.get(key), int) and not isinstance(flow.get(key), bool):
            slots[name] = (key,)
    line = flow.get("Line")
    if isinstance(line, dict):
        for name, key in (("origin_vector", "OriginControlVector"), ("dest_vector", "DestinationControlVector")):
            if isinstance(line.get(key), str) and POINT_RE.fullmatch(line[key]):
                slots[name] = ("Line", key)
    return slots


def emptied(obj: dict, list_path: tuple) -> dict:
    """Kopia obiektu z tablica pod `list_path` skrocona do samego znacznika."""
    out = copy.deepcopy(obj)
    arr = get_path(out, list_path)
    del arr[1:]
    return out


# ----------------------------------------------------------------------------- analiza wzorca

class Ref:
    """Wzorcowy microflow: obiekty, przeplywy i kto z kim jest polaczony."""

    def __init__(self, name: str, doc: dict) -> None:
        self.name, self.doc = name, doc
        self.objects_path = ("ObjectCollection", "Objects")
        self.flows_path = ("Flows",)
        for path in (self.objects_path, self.flows_path):
            arr = get_path(doc, path) if has_path(doc, path) else None
            if not (isinstance(arr, list) and arr and is_marker(arr[0])):
                raise LearnError(f"brak tablicy {path_text(path)} w dokumencie microflowa")
        self.top = [o for o in items(get_path(doc, self.objects_path)) if isinstance(o, dict)]
        self.flows = [f for f in items(get_path(doc, self.flows_path)) if isinstance(f, dict)]
        self.by_id = {bytes(n["$ID"]): n for _, n in walk(doc)
                      if isinstance(n, dict) and is_guid(n.get("$ID"))}
        self.out: dict[bytes, list] = collections.defaultdict(list)
        self.inc: dict[bytes, list] = collections.defaultdict(list)
        for f in self.flows:
            o, d = f.get("OriginPointer"), f.get("DestinationPointer")
            if not (is_guid(o) and is_guid(d) and bytes(o) in self.by_id and bytes(d) in self.by_id):
                raise LearnError("przeplyw nie ma pol OriginPointer/DestinationPointer wskazujacych na elementy")
            self.out[bytes(o)].append(f)
            self.inc[bytes(d)].append(f)

    def degree(self, obj: dict) -> tuple[int, int]:
        i = bytes(obj["$ID"])
        return len(self.inc[i]), len(self.out[i])

    def target(self, flow: dict) -> dict:
        return self.by_id[bytes(flow["DestinationPointer"])]

    def params(self) -> list[dict]:
        return [o for o in self.top if self.degree(o) == (0, 0)]

    def chain(self) -> list[dict]:
        starts = [o for o in self.top if self.degree(o) == (0, 1)]
        if len(starts) != 1:
            raise LearnError(f"oczekiwano jednego zdarzenia startowego, znalazlem {len(starts)}")
        chain, seen = [starts[0]], {bytes(starts[0]["$ID"])}
        while self.degree(chain[-1])[1] == 1:
            nxt = self.target(self.out[bytes(chain[-1]["$ID"])][0])
            if bytes(nxt["$ID"]) in seen:
                raise LearnError("przeplywy tworza petle")
            seen.add(bytes(nxt["$ID"]))
            chain.append(nxt)
        return chain

    def linear(self, activities: int, params: int | None = None) -> list[dict]:
        """Sprawdza ksztalt 'start -> N aktywnosci -> koniec' i zwraca te aktywnosci."""
        chain = self.chain()
        if self.degree(chain[-1])[1] != 0 or len(chain) - 2 != activities:
            raise LearnError(f"oczekiwano: start, {activities} aktywnosci, koniec; "
                             f"jest {max(len(chain) - 2, 0)} aktywnosci w linii")
        if params is not None and len(self.params()) != params:
            raise LearnError(f"oczekiwano {params} parametrow, jest {len(self.params())}")
        extra = len(self.top) - len(chain) - len(self.params())
        if extra:
            raise LearnError(f"{extra} elementow poza linia start-koniec (np. adnotacja); usun je ze wzorca")
        return chain[1:-1]


# ----------------------------------------------------------------------------- uczenie

class _Learner:
    def __init__(self, project: Project, module: str) -> None:
        self.project, self.m = project, module
        self.t = Templates(project.version, module, project.mpr.name,
                           datetime.datetime.now().isoformat(timespec="seconds"))

    def put(self, name: str, obj: dict, slots: dict) -> None:
        self.t.items[name] = Template(copy.deepcopy(obj), slots, SOURCES[name])

    def activity(self, name: str, obj: dict, slots: dict) -> None:
        self.put(name, obj, {**_geometry(obj, name), **slots})

    def run(self) -> Templates:
        docs = self.project.documents(self.m)
        if self.m not in self.project.modules:
            raise LearnError(f"w projekcie nie ma modulu {self.m} (moduly: "
                             f"{', '.join(sorted(self.project.modules))})")
        for ref_name in REFERENCES:
            uid = docs.get(ref_name)
            if uid is None:
                self.t.notes[ref_name] = "brak takiego microflowa w module " + self.m
                continue
            doc = self.project.doc(uid)
            if doc.get("$Type") != MICROFLOW_TYPE:
                self.t.notes[ref_name] = f"dokument ma typ {doc.get('$Type')}, a nie {MICROFLOW_TYPE}"
                continue
            before = set(self.t.items)
            try:
                getattr(self, "learn_" + ref_name)(Ref(ref_name, doc))
                self.t.notes[ref_name] = ""
            except LearnError as e:
                for added in set(self.t.items) - before:
                    del self.t.items[added]
                self.t.notes[ref_name] = str(e)
            except (KeyError, IndexError, TypeError, AttributeError) as e:
                for added in set(self.t.items) - before:
                    del self.t.items[added]
                self.t.notes[ref_name] = f"nieoczekiwany ksztalt dokumentu ({type(e).__name__}: {e})"
        self.finish()
        return self.t

    def finish(self) -> None:
        """Slot 'xpath' wolno dodac innym retrieve tylko wtedy, gdy maja to samo pole z pustym tekstem."""
        xp = self.t.items.get("xpath")
        for name in ("retrieve_db_list", "retrieve_db_first"):
            tpl = self.t.items.get(name)
            if xp and tpl and has_path(tpl.obj, xp.slots["xpath"]) and get_path(tpl.obj, xp.slots["xpath"]) == "":
                tpl.slots["xpath"] = xp.slots["xpath"]

    # --- poszczegolne wzorce

    def learn_REF_Empty(self, r: Ref) -> None:
        r.linear(0, params=0)
        start, end = r.chain()
        doc = r.doc
        slots = {"name": slot(doc, ("Name",), "REF_Empty", "nazwa microflowa"),
                 "objects": r.objects_path, "flows": r.flows_path,
                 "return_type": doc_slot(doc, ("MicroflowReturnType",), "DataTypes$", "typ zwracany")}
        if len(slots["return_type"]) != 1 or len(slots["name"]) != 1:
            raise LearnError("nazwa albo typ zwracany nie lezy na najwyzszym poziomie dokumentu")
        if isinstance(doc.get("AllowedModuleRoles"), list) and is_marker(doc["AllowedModuleRoles"][0]):
            slots["roles"] = ("AllowedModuleRoles",)
        shell = emptied(emptied(doc, r.objects_path), r.flows_path)
        self.put("microflow", shell, slots)
        self.put("type_Void", get_path(doc, slots["return_type"]), {})
        self.put("start", start, _geometry(start, "start"))
        self.put("end", end, _geometry(end, "koniec"))
        self.put("flow", r.flows[0], _flow_slots(r.flows[0]))

    def learn_REF_Param(self, r: Ref) -> None:
        r.linear(0, params=1)
        p = r.params()[0]
        slots = {"pos": point_slot(p, "RelativeMiddlePoint", "parametr"),
                 "name": slot(p, ("Name",), "Order", "nazwa parametru"),
                 "type": doc_slot(p, ("VariableType",), "DataTypes$", "typ parametru")}
        self.put("param", p, slots)
        t = get_path(p, slots["type"])
        self.put("type_Object", t, {"entity": slot(t, ("Entity",), f"{self.m}.Order", "encja parametru")})

    def learn_REF_ParamTypes(self, r: Ref) -> None:
        by_name = {p.get("Name"): p for p in r.params()}
        wanted = [*PRIMITIVE_PARAMS, "Orders"]
        missing = [n for n in wanted if n not in by_name]
        if missing:
            raise LearnError("brak parametrow: " + ", ".join(missing))
        seen: dict[str, str] = {}
        for pname, kind in PRIMITIVE_PARAMS.items():
            t = get_path(by_name[pname], doc_slot(by_name[pname], ("VariableType",), "DataTypes$", pname))
            if t["$Type"] in seen:
                raise LearnError(f"parametry {seen[t['$Type']]} i {pname} maja ten sam typ {t['$Type']}")
            seen[t["$Type"]] = pname
            self.put("type_" + kind, t, {})
        t = get_path(by_name["Orders"], doc_slot(by_name["Orders"], ("VariableType",), "DataTypes$", "Orders"))
        self.put("type_List", t, {"entity": slot(t, ("Entity",), f"{self.m}.Order", "encja listy Orders")})

    def learn_REF_ReturnValue(self, r: Ref) -> None:
        r.linear(0, params=1)
        end = r.chain()[-1]
        self.put("end_value", end, {**_geometry(end, "koniec"),
                                    "value": slot(end, ("ReturnValue",), "$Order/Total", "wartosc zwracana", True)})

    def _retrieve_db(self, r: Ref, name: str, var: str) -> dict:
        a = r.linear(1, params=0)[0]
        self.activity(name, a, {
            "var": slot(a, ("Action", "ResultVariableName"), var, "nazwa zmiennej wyniku"),
            "entity": slot(a, ("Action", "RetrieveSource", "Entity"), f"{self.m}.Order", "encja")})
        return a

    def learn_REF_RetrieveDbList(self, r: Ref) -> None:
        self._retrieve_db(r, "retrieve_db_list", "OrderList")

    def learn_REF_RetrieveDbFirst(self, r: Ref) -> None:
        self._retrieve_db(r, "retrieve_db_first", "Order")

    def learn_REF_RetrieveDbXPath(self, r: Ref) -> None:
        a = r.linear(1, params=0)[0]
        self.put("xpath", a, {"xpath": slot(a, ("Action", "RetrieveSource", "XpathConstraint"),
                                            "[IsPaid = false()]", "warunek XPath", True)})

    def learn_REF_RetrieveAssoc(self, r: Ref) -> None:
        a = r.linear(1, params=1)[0]
        self.activity("retrieve_assoc", a, {
            "var": slot(a, ("Action", "ResultVariableName"), "OrderLineList", "nazwa zmiennej wyniku"),
            "association": slot(a, ("Action", "RetrieveSource", "AssociationId"),
                                f"{self.m}.OrderLine_Order", "asocjacja"),
            "start": slot(a, ("Action", "RetrieveSource", "StartVariableName"), "Order", "obiekt startowy")})

    def _item(self, a: dict, items_path: tuple, key: str, expected: str, what: str) -> dict:
        for item in items(get_path(a, items_path)):
            if isinstance(item, dict) and item.get(key) == expected:
                return item
        raise LearnError(f"{what}: brak pozycji z {key} = {expected!r}")

    def learn_REF_Create(self, r: Ref) -> None:
        a = r.linear(1, params=0)[0]
        items_path = list_slot(a, ("Action", "Items"), 2, "przypisania w Create")
        self.activity("create", emptied(a, items_path), {
            "var": slot(a, ("Action", "VariableName"), "NewOrder", "nazwa nowego obiektu"),
            "entity": slot(a, ("Action", "Entity"), f"{self.m}.Order", "encja"),
            "items": items_path})
        item = self._item(a, items_path, "Attribute", f"{self.m}.Order.Number", "Create")
        self.put("create_item", item, {"attribute": ("Attribute",),
                                       "value": slot(item, ("Value",), "'A-1'", "wartosc Number")})

    def learn_REF_SetAssoc(self, r: Ref) -> None:
        a = r.linear(1, params=1)[0]
        items_path = list_slot(a, ("Action", "Items"), 1, "przypisania w Create")
        item = self._item(a, items_path, "Association", f"{self.m}.OrderLine_Order", "Create OrderLine")
        self.put("assoc_item", item, {"association": ("Association",),
                                      "value": slot(item, ("Value",), "$Order", "wartosc asocjacji", True)})

    def learn_REF_Change(self, r: Ref) -> None:
        a = r.linear(1, params=1)[0]
        items_path = list_slot(a, ("Action", "Items"), 2, "przypisania w Change")
        self.activity("change", emptied(a, items_path), {
            "var": slot(a, ("Action", "ChangeVariableName"), "Order", "zmieniany obiekt"),
            "items": items_path})
        item = self._item(a, items_path, "Attribute", f"{self.m}.Order.Total", "Change")
        self.put("change_item", item, {"attribute": ("Attribute",),
                                       "value": slot(item, ("Value",), "10", "wartosc Total")})

    def learn_REF_Commit(self, r: Ref) -> None:
        a = r.linear(1, params=1)[0]
        self.activity("commit", a, {"var": slot(a, ("Action", "CommitVariableName"), "Order", "obiekt")})

    def learn_REF_Delete(self, r: Ref) -> None:
        a = r.linear(1, params=1)[0]
        self.activity("delete", a, {"var": slot(a, ("Action", "DeleteVariableName"), "Order", "obiekt")})

    def learn_REF_VarChange(self, r: Ref) -> None:
        create, change = r.linear(2, params=0)
        self.activity("var_create", create, {
            "name": slot(create, ("Action", "VariableName"), "Suma", "nazwa zmiennej"),
            "value": slot(create, ("Action", "InitialValue"), "0", "wartosc poczatkowa"),
            "type": doc_slot(create, ("Action", "VariableType"), "DataTypes$", "typ zmiennej")})
        self.activity("var_set", change, {
            "name": slot(change, ("Action", "ChangeVariableName"), "Suma", "nazwa zmiennej"),
            "value": slot(change, ("Action", "Value"), "$Suma + 1", "nowa wartosc", True)})

    def learn_REF_Call(self, r: Ref) -> None:
        a = r.linear(1, params=1)[0]
        args_path = list_slot(a, ("Action", "MicroflowCall", "ParameterMappings"), 1, "argumenty wywolania")
        slots = {"microflow": slot(a, ("Action", "MicroflowCall", "Microflow"),
                                   f"{self.m}.REF_ReturnValue", "wywolywany microflow"),
                 "result": slot(a, ("Action", "ResultVariableName"), "Wynik", "zmienna wyniku"),
                 "args": args_path}
        if get_path(a, ("Action",)).get("UseReturnVariable") is True:
            slots["use_result"] = ("Action", "UseReturnVariable")
        self.activity("call", emptied(a, args_path), slots)
        arg = items(get_path(a, args_path))[0]
        self.put("call_arg", arg, {
            "parameter": slot(arg, ("Parameter",), f"{self.m}.REF_ReturnValue.Order", "parametr"),
            "argument": slot(arg, ("Argument",), "$Order", "argument", True)})

    def learn_REF_Log(self, r: Ref) -> None:
        a = r.linear(1, params=0)[0]
        self.activity("log", a, {
            "level": slot(a, ("Action", "Level"), "Warning", "poziom logu"),
            "node": slot(a, ("Action", "Node"), "'MxGenTest'", "wezel logu", True),
            "text": slot(a, ("Action", "MessageTemplate", "Text"), "Brak linii", "tekst logu")})

    def learn_REF_Decision(self, r: Ref) -> None:
        splits = [o for o in r.top if r.degree(o)[1] == 2]
        merges = [o for o in r.top if r.degree(o)[0] == 2]
        if len(splits) != 1 or len(merges) != 1:
            raise LearnError(f"oczekiwano jednej decyzji i jednego merge, jest {len(splits)} i {len(merges)}")
        split, merge = splits[0], merges[0]
        slots = {**_geometry(split, "decyzja"),
                 "condition": slot(split, ("SplitCondition", "Expression"), "$Order/IsPaid", "warunek decyzji", True)}
        if isinstance(split.get("Caption"), str):
            slots["caption"] = ("Caption",)
        self.put("split", split, slots)
        self.put("merge", merge, _geometry(merge, "merge"))
        found = {}
        for f in r.out[bytes(split["$ID"])]:
            for value in ("true", "false"):
                try:
                    found[value] = (f, slot(f, ("CaseValues", 1, "Value"), value, "galaz decyzji"))
                except LearnError:
                    pass
        if set(found) != {"true", "false"}:
            raise LearnError("galezie decyzji nie maja wartosci true i false")
        for value, (f, path) in found.items():
            self.put("flow_" + value, f, {**_flow_slots(f), "case": path})

    def _loop(self, r: Ref) -> tuple[dict, tuple, list[dict]]:
        chain = r.chain()
        if len(chain) != 4 or r.degree(chain[-1])[1] != 0:
            raise LearnError("oczekiwano: start, Retrieve, petla, koniec")
        loop = chain[2]
        inner_path = ("ObjectCollection", "Objects")
        if not has_path(loop, inner_path) or not is_marker((get_path(loop, inner_path) or [None])[0]):
            raise LearnError("trzeci element nie jest petla (brak ObjectCollection.Objects)")
        return loop, inner_path, [o for o in items(get_path(loop, inner_path)) if isinstance(o, dict)]

    def learn_REF_Loop(self, r: Ref) -> None:
        loop, inner_path, inner = self._loop(r)
        if len(inner) != 2:
            raise LearnError(f"w petli maja byc 2 aktywnosci polaczone przeplywem, jest {len(inner)}")
        ids = {bytes(o["$ID"]) for o in inner}
        joining = [f for f in r.flows if bytes(f["OriginPointer"]) in ids and bytes(f["DestinationPointer"]) in ids]
        if len(joining) != 1:
            raise LearnError("przeplyw miedzy aktywnosciami w petli nie lezy w glownej liscie Flows microflowa")
        slots = {**_geometry(loop, "petla"),
                 "iterator": slot(loop, ("LoopSource", "VariableName"), "IteratorOrder", "zmienna petli"),
                 "list": slot(loop, ("LoopSource", "ListVariableName"), "OrderList", "lista petli"),
                 "objects": inner_path}
        if "size" not in slots:
            raise LearnError("petla nie ma pola Size w postaci 'szer;wys'")
        self.put("loop", emptied(loop, inner_path), slots)

    def learn_REF_Continue(self, r: Ref) -> None:
        _loop, _path, inner = self._loop(r)
        splits = [o for o in inner if r.degree(o)[1] == 2]
        if len(splits) != 1:
            raise LearnError("w petli ma byc jedna decyzja")
        for f in r.out[bytes(splits[0]["$ID"])]:
            try:
                slot(f, ("CaseValues", 1, "Value"), "false", "galaz false")
            except LearnError:
                continue
            target = r.target(f)
            if r.degree(target) != (1, 0) or "Action" in target:
                raise LearnError("galaz false decyzji ma prowadzic prosto do zdarzenia Continue")
            self.put("continue", target, _geometry(target, "continue"))
            return
        raise LearnError("decyzja w petli nie ma galezi false")


def learn(project: Project, module: str = DEFAULT_MODULE) -> Templates:
    """Czyta wzorcowe microflowy REF_... z modulu `module` i zwraca nauczone szablony."""
    return _Learner(project, module).run()
