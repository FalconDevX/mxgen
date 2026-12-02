"""Walidacja skryptu wzgledem projektu i nauczonych szablonow, zanim cokolwiek dotkniemy.

Sprawdza: czy polecenia maja swoje szablony, czy istnieja modul, encje, atrybuty, asocjacje
i wywolywane microflowy, czy nazwa jest wolna, czy zmienne sa zadeklarowane przed uzyciem
i czy kazda sciezka konczy sie `return`, gdy microflow cos zwraca.

Przy okazji uzupelnia drzewo skryptu o ustalone nazwy kwalifikowane (pola `kind`/`target`
przypisan, pelna nazwa asocjacji), z ktorych korzysta builder.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

from mxgen import dsl
from mxgen.dsl import Problem, Type
from mxgen.mprio import Project, get_path, has_path, items
from mxgen.templates import MICROFLOW_TYPE, Templates

VAR_RE = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)")
SYSTEM_VARS = {"currentUser", "currentSession", "currentDeviceType", "currentObject",
               "latestError", "latestSoapFault", "latestHttpResponse"}
KINDS = ("String", "Integer", "Boolean", "Decimal", "DateTime", "Object", "List", "Void")


@dataclass
class Result:
    problems: list[Problem] = field(default_factory=list)
    warnings: list[Problem] = field(default_factory=list)
    container_id: bytes = b""

    @property
    def ok(self) -> bool:
        return not self.problems


def _hint(name: str, candidates) -> str:
    close = difflib.get_close_matches(name, list(candidates), n=1)
    return f" (czy chodzilo o {close[0]}?)" if close else ""


def without_strings(expr: str) -> str | None:
    """Wyrazenie bez literalow tekstowych; None, gdy cudzyslow albo nawias jest niedomkniety."""
    out, quote, depth = "", False, 0
    for ch in expr:
        if ch == "'":
            quote = not quote
            continue
        if quote:
            continue
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth -= 1
            if depth < 0:
                return None
        out += ch
    return None if quote or depth else out


def callee_signature(project: Project, t: Templates, doc: dict):
    """(nazwy parametrow, typ zwracany albo None) wywolywanego microflowa; None, gdy nie umiemy odczytac."""
    if not t.has("microflow", "param"):
        return None
    objects_path = t.items["microflow"].slots["objects"]
    name_path = t.items["param"].slots["name"]
    param_type = t.items["param"].obj.get("$Type")
    if not has_path(doc, objects_path):
        return None
    names = [get_path(o, name_path) for o in items(get_path(doc, objects_path))
             if isinstance(o, dict) and o.get("$Type") == param_type and has_path(o, name_path)]
    returns = None
    rt_path = t.items["microflow"].slots["return_type"]
    if has_path(doc, rt_path) and isinstance(get_path(doc, rt_path), dict):
        rt = get_path(doc, rt_path)
        for kind in KINDS:
            tpl = t.items.get("type_" + kind)
            if tpl and tpl.obj.get("$Type") == rt.get("$Type"):
                entity = ""
                if "entity" in tpl.slots and has_path(rt, tpl.slots["entity"]):
                    entity = get_path(rt, tpl.slots["entity"])
                returns = Type(kind, entity)
    return names, returns


class _Validator:
    def __init__(self, mf: dsl.Microflow, project: Project, t: Templates, allow_existing: bool) -> None:
        self.mf, self.p, self.t = mf, project, t
        self.allow_existing = allow_existing
        self.r = Result()
        self.scopes: list[dict[str, Type | None]] = [{}]

    def err(self, line: int, message: str) -> None:
        self.r.problems.append(Problem(line, message))

    def warn(self, line: int, message: str) -> None:
        self.r.warnings.append(Problem(line, message))

    # --- szablony

    def need(self, line: int, command: str, *names: str) -> bool:
        ok = True
        for n in names:
            if not self.t.has(n):
                self.err(line, f"polecenie '{command}' jest niedostepne - {self.t.why_missing(n)}")
                ok = False
        return ok

    def need_slot(self, line: int, command: str, name: str, slot: str, what: str) -> bool:
        if self.t.has(name) and slot not in self.t.items[name].slots:
            self.err(line, f"'{command}': {what} jest niedostepne - wzorzec {self.t.items[name].source} "
                           "nie ma potrzebnego pola")
            return False
        return True

    # --- zmienne

    def lookup(self, name: str):
        for scope in reversed(self.scopes):
            if name in scope:
                return True, scope[name]
        return False, None

    def declare(self, line: int, name: str, type_: Type | None) -> None:
        if self.lookup(name)[0]:
            self.err(line, f"zmienna ${name} juz istnieje w tym miejscu microflowa")
        self.scopes[-1][name] = type_

    def use(self, line: int, name: str) -> Type | None:
        found, type_ = self.lookup(name)
        if not found:
            visible = [n for s in self.scopes for n in s]
            self.err(line, f"zmienna ${name} nie jest zadeklarowana przed uzyciem{_hint(name, visible)}")
        return type_

    def expr(self, line: int, text: str) -> None:
        bare = without_strings(text)
        if bare is None:
            return self.err(line, f"niedomkniety cudzyslow albo nawias w wyrazeniu: {text}")
        for name in dict.fromkeys(VAR_RE.findall(bare)):
            if name not in SYSTEM_VARS:
                self.use(line, name)

    # --- model

    def entity(self, line: int, qname: str) -> None:
        module, _, name = qname.partition(".")
        if module == "System":
            return
        if module not in self.p.modules:
            return self.err(line, f"modul {module} nie istnieje{_hint(module, self.p.modules)}")
        if name in self.p.entities(module):
            return
        if not self.p.domain_understood(module):
            return self.warn(line, f"nie umiem odczytac modelu domeny modulu {module}; nie sprawdzam encji {qname}")
        candidates = [e.qname for e in self.p.entities(module).values()]
        self.err(line, f"encja {qname} nie istnieje{_hint(qname, candidates)}")

    def type(self, line: int, command: str, type_: Type) -> None:
        self.need(line, command, "type_" + type_.kind)
        if type_.entity:
            self.entity(line, type_.entity)

    def member(self, line: int, command: str, item_tpl: str, entity: str, a: dsl.Assign) -> None:
        """Ustala, czy przypisanie dotyczy atrybutu czy asocjacji, i zapisuje pelna nazwe w a.target."""
        parts = a.name.split(".")
        module = entity.partition(".")[0] if entity else ""
        if len(parts) == 3:
            a.kind, a.target = "attribute", a.name
            known = self.p.has_attribute(f"{parts[0]}.{parts[1]}", parts[2])
            if known is False:
                self.err(a.line, f"atrybut {a.name} nie istnieje")
        elif len(parts) == 2:
            a.kind, a.target = "association", a.name
            if parts[0] in self.p.modules and self.p.domain_understood(parts[0]) \
                    and self.p.association(a.name) is None:
                self.err(a.line, f"asocjacja {a.name} nie istnieje"
                                 f"{_hint(a.name, [x.qname for x in self.p.associations(parts[0]).values()])}")
        elif not entity:
            return self.err(a.line, f"nie znam encji zmiennej, wiec nie wiem, czyj jest '{a.name}'; "
                                    "zapisz pelna nazwe: Modul.Encja.Atrybut albo Modul.Asocjacja")
        else:
            known = self.p.has_attribute(entity, a.name)
            if known:
                a.kind, a.target = "attribute", f"{entity}.{a.name}"
            elif self.p.association(f"{module}.{a.name}") is not None:
                a.kind, a.target = "association", f"{module}.{a.name}"
            elif known is None:
                a.kind, a.target = "attribute", f"{entity}.{a.name}"
                self.warn(a.line, f"nie umiem sprawdzic, czy {entity} ma atrybut {a.name}")
            else:
                ent = self.p.entity(entity)
                names = sorted((ent.attributes if ent else set()) | set(self.p.associations(module)))
                return self.err(a.line, f"{entity} nie ma atrybutu ani asocjacji '{a.name}'{_hint(a.name, names)}")
        self.need(a.line, command, item_tpl if a.kind == "attribute" else "assoc_item")
        self.expr(a.line, a.expr)

    # --- struktura

    def run(self) -> Result:
        mf = self.mf
        self.need(mf.line, "microflow", "microflow", "start", "end", "flow", "type_Void")
        if self.t.version and self.p.version != self.t.version:
            self.err(0, f"szablony nauczono na Mendix {self.t.version}, a projekt jest w wersji "
                        f"{self.p.version}; uruchom 'learn' na projekcie wzorcowym w tej samej wersji")
        if mf.module not in self.p.modules:
            self.err(mf.line, f"modul {mf.module} nie istnieje{_hint(mf.module, self.p.modules)}")
        else:
            self.r.container_id = self.p.modules[mf.module]
            if mf.name in self.p.documents(mf.module) and not self.allow_existing:
                self.err(mf.line, f"w module {mf.module} jest juz dokument o nazwie {mf.name}")
            if mf.folder:
                folders = self.p.folders(mf.module)
                if mf.folder not in folders:
                    self.err(mf.line, f"folder {mf.folder} nie istnieje w module {mf.module}{_hint(mf.folder, folders)}")
                else:
                    self.r.container_id = folders[mf.folder]
        for prm in mf.params:
            self.need(prm.line, "param", "param")
            self.type(prm.line, "param", prm.type)
            self.declare(prm.line, prm.name, prm.type)
        if mf.returns.kind != "Void":
            self.need(mf.returns_line, "returns", "end_value")
            self.type(mf.returns_line, "returns", mf.returns)
        self.block(mf.body, in_loop=False)
        if mf.returns.kind != "Void" and not self.terminates(mf.body):
            self.err(mf.line, f"microflow zwraca {mf.returns}, ale nie kazda sciezka konczy sie 'return wyrazenie'")
        self.r.problems.sort()
        self.r.warnings.sort()
        return self.r

    @staticmethod
    def terminates(block: list) -> bool:
        if not block:
            return False
        last = block[-1]
        if isinstance(last, (dsl.Return, dsl.Continue)):
            return True
        return isinstance(last, dsl.If) and bool(last.orelse) and \
            _Validator.terminates(last.then) and _Validator.terminates(last.orelse)

    @staticmethod
    def open_case(block: list) -> bool:
        """Czy blok konczy sie galezia decyzji, za ktora nie ma juz zadnego elementu."""
        if not block or not isinstance(block[-1], dsl.If):
            return False
        last = block[-1]
        return not last.orelse or _Validator.open_case(last.then) or _Validator.open_case(last.orelse)

    def block(self, stmts: list, in_loop: bool) -> None:
        for i, s in enumerate(stmts):
            if i and self.terminates(stmts[:i]):
                self.err(s.line, "kod nieosiagalny: wczesniejsze polecenia zawsze koncza te sciezke")
                break
            self.statement(s, in_loop)

    def nested(self, stmts: list, in_loop: bool, extra: dict | None = None) -> None:
        self.scopes.append(dict(extra or {}))
        self.block(stmts, in_loop)
        self.scopes.pop()

    def statement(self, s, in_loop: bool) -> None:
        line = s.line
        if isinstance(s, dsl.RetrieveDb):
            name = "retrieve_db_list" if s.type.kind == "List" else "retrieve_db_first"
            self.need(line, "retrieve ... from database", name)
            if s.xpath:
                self.need_slot(line, "retrieve", name, "xpath", "'where'")
                if not self.t.has("xpath"):
                    self.err(line, f"'where' jest niedostepne - {self.t.why_missing('xpath')}")
                self.expr(line, s.xpath)
            self.entity(line, s.type.entity)
            self.declare(line, s.var, s.type)
        elif isinstance(s, dsl.RetrieveAssoc):
            self.need(line, "retrieve ... by association", "retrieve_assoc")
            self.entity(line, s.type.entity)
            start = self.use(line, s.start)
            if "." not in s.association:
                module = (start.entity if start and start.entity else s.type.entity).partition(".")[0]
                s.association = f"{module}.{s.association}"
            module = s.association.partition(".")[0]
            assoc = self.p.association(s.association)
            if module not in self.p.modules and module != "System":
                self.err(line, f"modul {module} nie istnieje{_hint(module, self.p.modules)}")
            elif assoc is None and self.p.domain_understood(module):
                self.err(line, f"asocjacja {s.association} nie istnieje"
                               f"{_hint(s.association, [a.qname for a in self.p.associations(module).values()])}")
            elif assoc is not None and assoc.parent and assoc.child \
                    and s.type.entity not in (assoc.parent, assoc.child):
                self.err(line, f"asocjacja {s.association} laczy {assoc.parent} z {assoc.child}, "
                               f"a nie z {s.type.entity}")
            self.declare(line, s.var, s.type)
        elif isinstance(s, dsl.Create):
            self.need(line, "create", "create")
            self.entity(line, s.entity)
            for a in s.items:
                self.member(line, "create", "create_item", s.entity, a)
            self.declare(line, s.var, Type("Object", s.entity))
        elif isinstance(s, dsl.Change):
            self.need(line, "change", "change")
            type_ = self.use(line, s.var)
            if type_ is not None and type_.kind != "Object":
                self.err(line, f"change: ${s.var} ma typ {type_}, a potrzebny jest pojedynczy obiekt")
            entity = type_.entity if type_ is not None and type_.kind == "Object" else ""
            for a in s.items:
                self.member(line, "change", "change_item", entity, a)
        elif isinstance(s, (dsl.Commit, dsl.Delete)):
            command = "commit" if isinstance(s, dsl.Commit) else "delete"
            self.need(line, command, command)
            type_ = self.use(line, s.var)
            if type_ is not None and type_.kind not in ("Object", "List"):
                self.err(line, f"{command}: ${s.var} ma typ {type_}, a potrzebny jest obiekt albo lista")
        elif isinstance(s, dsl.VarCreate):
            self.need(line, "var", "var_create")
            if not s.type.primitive:
                self.err(line, "var: typ zmiennej musi byc prosty (String, Integer, Boolean, Decimal, DateTime); "
                               "obiekty powstaja przez create albo retrieve")
            self.type(line, "var", s.type)
            self.expr(line, s.expr)
            self.declare(line, s.name, s.type)
        elif isinstance(s, dsl.VarSet):
            self.need(line, "set", "var_set")
            type_ = self.use(line, s.name)
            if type_ is not None and not type_.primitive:
                self.err(line, f"set: ${s.name} ma typ {type_}; 'set' zmienia tylko zmienne proste "
                               "(atrybuty obiektu zmienia 'change')")
            self.expr(line, s.expr)
        elif isinstance(s, dsl.Call):
            self.call(s)
        elif isinstance(s, dsl.Log):
            self.need(line, "log", "log")
        elif isinstance(s, dsl.If):
            self.need(line, "if", "split", "flow_true", "flow_false", "merge")
            self.expr(line, s.cond)
            self.nested(s.then, in_loop)
            self.nested(s.orelse, in_loop)
        elif isinstance(s, dsl.Loop):
            self.need(line, "loop", "loop")
            type_ = self.use(line, s.list_var)
            if type_ is not None and type_.kind != "List":
                self.err(line, f"loop: ${s.list_var} ma typ {type_}, a potrzebna jest lista")
            element = Type("Object", type_.entity) if type_ is not None and type_.kind == "List" else None
            if self.lookup(s.var)[0]:
                self.err(line, f"zmienna ${s.var} juz istnieje w tym miejscu microflowa")
            self.nested(s.body, True, {s.var: element})
            if self.open_case(s.body) and not self.t.has("continue"):
                self.err(line, "petla konczy sie galezia 'if' bez dalszego kroku; to wymaga zdarzenia Continue - "
                               + self.t.why_missing("continue"))
        elif isinstance(s, dsl.Return):
            if in_loop:
                return self.err(line, "'return' wewnatrz petli nie jest dozwolony w Mendixie")
            if self.mf.returns.kind == "Void" and s.expr:
                self.err(line, "'return' z wartoscia, a microflow nie ma linii 'returns Typ'")
            elif self.mf.returns.kind != "Void" and not s.expr:
                self.err(line, f"'return' bez wartosci, a microflow zwraca {self.mf.returns}")
            if s.expr:
                self.expr(line, s.expr)
        elif isinstance(s, dsl.Continue):
            if not in_loop:
                return self.err(line, "'continue' ma sens tylko wewnatrz petli")
            self.need(line, "continue", "continue")

    def call(self, s: dsl.Call) -> None:
        line = s.line
        if self.need(line, "call", "call"):
            if s.args:
                self.need(line, "call", "call_arg")
            if not s.result:
                self.need_slot(line, "call", "call", "use_result", "wywolanie bez '-> Wynik'")
        for a in s.args:
            self.expr(line, a.expr)
        module = s.microflow.partition(".")[0]
        result_type = None
        if module not in self.p.modules:
            self.err(line, f"modul {module} nie istnieje{_hint(module, self.p.modules)}")
        else:
            doc = self.p.find_document(s.microflow, MICROFLOW_TYPE)
            if doc is None:
                names = [f"{module}.{n}" for n in self.p.documents(module)]
                self.err(line, f"microflow {s.microflow} nie istnieje{_hint(s.microflow, names)}")
            else:
                sig = callee_signature(self.p, self.t, doc)
                if sig is None:
                    self.warn(line, f"nie umiem odczytac parametrow {s.microflow}; nie sprawdzam argumentow")
                else:
                    names, result_type = sig
                    given = [a.name for a in s.args]
                    for n in names:
                        if n not in given:
                            self.err(line, f"call: brakuje argumentu dla parametru {n}")
                    for n in given:
                        if n not in names:
                            self.err(line, f"call: {s.microflow} nie ma parametru {n}{_hint(n, names)}")
                    if len(set(given)) != len(given):
                        self.err(line, "call: ten sam parametr podany dwa razy")
                    if s.result and result_type is not None and result_type.kind == "Void":
                        self.err(line, f"call: {s.microflow} niczego nie zwraca, usun '-> {s.result}'")
        if s.result:
            self.declare(line, s.result, result_type)


def validate(mf: dsl.Microflow, project: Project, templates: Templates,
             allow_existing: bool = False) -> Result:
    return _Validator(mf, project, templates, allow_existing).run()
