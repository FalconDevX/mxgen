"""Parser skryptu `.mxs`: jeden plik = jeden microflow. Wynik to drzewo dataclass.

Bloki wyznacza wciecie (spacje), jak w Pythonie. Wyrazenia przechodza do Mendixa bez zmian,
wiec ich skladnia jest dokladnie ta ze Studio Pro. Parser sprawdza tylko ksztalt skryptu;
to, czy encje, atrybuty i zmienne istnieja, sprawdza mxgen/validate.py.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

IDENT = r"[A-Za-z_][A-Za-z0-9_]*"
QNAME = rf"{IDENT}\.{IDENT}"
PRIMITIVES = {"string": "String", "integer": "Integer", "boolean": "Boolean",
              "decimal": "Decimal", "datetime": "DateTime"}
COMMANDS = ("param", "returns", "folder", "retrieve", "create", "change", "commit", "delete",
            "var", "set", "call", "log", "if", "else", "loop", "return", "continue")
#: Tylko poziomy widziane w plikach zapisanych przez Studio Pro (wzorce REF_Log i REF_Decision, projekty 11.x).
LOG_LEVELS = {"info": "Info", "warning": "Warning", "error": "Error"}


@dataclass(frozen=True, order=True)
class Problem:
    line: int
    message: str

    def __str__(self) -> str:
        return f"linia {self.line}: {self.message}" if self.line else self.message


class ScriptError(Exception):
    def __init__(self, problems: list[Problem]) -> None:
        self.problems = sorted(problems)
        super().__init__("\n".join(str(p) for p in self.problems))


@dataclass(frozen=True)
class Type:
    kind: str                # String, Integer, Boolean, Decimal, DateTime, Object, List, Void
    entity: str = ""

    def __str__(self) -> str:
        if self.kind == "Object":
            return self.entity
        if self.kind == "List":
            return f"list of {self.entity}"
        return self.kind

    @property
    def primitive(self) -> bool:
        return self.kind in PRIMITIVES.values()


VOID = Type("Void")


@dataclass
class Assign:
    name: str
    expr: str
    line: int
    kind: str = ""       # 'attribute' albo 'association'; uzupelnia walidacja
    target: str = ""     # pelna nazwa: Modul.Encja.Atrybut albo Modul.Asocjacja


@dataclass
class Param:
    name: str
    type: Type
    line: int


@dataclass
class RetrieveDb:
    var: str
    type: Type
    xpath: str
    line: int


@dataclass
class RetrieveAssoc:
    var: str
    type: Type
    start: str
    association: str
    line: int


@dataclass
class Create:
    var: str
    entity: str
    items: list[Assign]
    line: int


@dataclass
class Change:
    var: str
    items: list[Assign]
    line: int


@dataclass
class Commit:
    var: str
    line: int


@dataclass
class Delete:
    var: str
    line: int


@dataclass
class VarCreate:
    name: str
    type: Type
    expr: str
    line: int


@dataclass
class VarSet:
    name: str
    expr: str
    line: int


@dataclass
class Call:
    microflow: str
    args: list[Assign]
    result: str
    line: int


@dataclass
class Log:
    level: str
    node: str
    text: str
    line: int


@dataclass
class If:
    cond: str
    then: list
    orelse: list
    line: int


@dataclass
class Loop:
    var: str
    list_var: str
    body: list
    line: int


@dataclass
class Return:
    expr: str
    line: int


@dataclass
class Continue:
    line: int


@dataclass
class Microflow:
    module: str
    name: str
    line: int
    folder: str = ""
    params: list[Param] = field(default_factory=list)
    returns: Type = VOID
    returns_line: int = 0
    body: list = field(default_factory=list)

    @property
    def qname(self) -> str:
        return f"{self.module}.{self.name}"


@dataclass
class _Line:
    no: int
    text: str
    children: list
    child_indent: int = -1


def parse_type(text: str) -> Type | None:
    text = " ".join(text.split())
    m = re.fullmatch(rf"list\s+of\s+({QNAME})", text, re.IGNORECASE)
    if m:
        return Type("List", m.group(1))
    if text.lower() in PRIMITIVES:
        return Type(PRIMITIVES[text.lower()])
    if re.fullmatch(QNAME, text):
        return Type("Object", text)
    return None


def _type_hint(text: str) -> str:
    close = difflib.get_close_matches(text.strip().lower(), list(PRIMITIVES), n=1)
    hint = f" (czy chodzilo o {PRIMITIVES[close[0]]}?)" if close else ""
    return (f"nieznany typ '{text.strip()}'{hint}; dozwolone: String, Integer, Boolean, Decimal, "
            "DateTime, Modul.Encja, list of Modul.Encja")


def split_args(text: str) -> list[str] | None:
    """Dzieli 'a = f(x, y), b = \\'p,q\\'' po przecinkach najwyzszego poziomu. None = zle nawiasy/cudzyslowy."""
    parts, depth, quote, current = [], 0, False, ""
    for ch in text:
        if ch == "'":
            quote = not quote
        elif not quote:
            if ch in "([":
                depth += 1
            elif ch in ")]":
                depth -= 1
                if depth < 0:
                    return None
            elif ch == "," and depth == 0:
                parts.append(current)
                current = ""
                continue
        current += ch
    if quote or depth != 0:
        return None
    if current.strip() or parts:
        parts.append(current)
    return parts


class _Parser:
    def __init__(self, text: str) -> None:
        self.problems: list[Problem] = []
        self.text = text

    def err(self, line: int, message: str) -> None:
        self.problems.append(Problem(line, message))

    # --- wciecia -> drzewo linii

    def tree(self) -> list[_Line]:
        roots: list[_Line] = []
        stack: list[tuple[int, _Line]] = []
        for no, raw in enumerate(self.text.lstrip("﻿").splitlines(), 1):
            stripped = raw.strip()
            if not stripped or stripped.startswith("#") or stripped.startswith("//"):
                continue
            lead = raw[: len(raw) - len(raw.lstrip())]
            if "\t" in lead:
                self.err(no, "wciecie tabulatorem; uzyj spacji")
                lead = lead.replace("\t", "    ")
            indent = len(lead)
            node = _Line(no, stripped, [])
            while stack and stack[-1][0] >= indent:    # zdejmij rodzenstwo i glebsze poziomy
                stack.pop()
            if stack:
                parent = stack[-1][1]
                if parent.children and parent.child_indent != indent:
                    self.err(no, "wciecie nie pasuje do zadnego wczesniejszego poziomu")
                parent.child_indent = indent
                parent.children.append(node)
            else:
                roots.append(node)
            stack.append((indent, node))
        return roots

    # --- skladnia

    def parse(self) -> Microflow:
        roots = self.tree()
        if not roots:
            raise ScriptError([Problem(0, "skrypt jest pusty; pierwsza linia to: microflow Modul.Nazwa")])
        head = roots[0]
        m = re.fullmatch(rf"microflow\s+({IDENT})\.({IDENT})", head.text)
        if not m:
            self.err(head.no, "pierwsza linia musi miec postac: microflow Modul.Nazwa")
            raise ScriptError(self.problems)
        for extra in roots[1:]:
            self.err(extra.no, "tresc microflowa musi byc wcieta pod linia 'microflow ...' "
                               "(jeden plik = jeden microflow)")
        mf = Microflow(m.group(1), m.group(2), head.no)
        seen_body = False
        body_lines: list[_Line] = []
        for ln in head.children:
            word = ln.text.split(None, 1)[0]
            if word in ("param", "returns", "folder"):
                if seen_body:
                    self.err(ln.no, f"'{word}' musi stac przed pierwszym poleceniem")
                self.header(mf, ln, word)
            else:
                seen_body = True
                body_lines.append(ln)
        mf.body = self.block(body_lines)
        if self.problems:
            raise ScriptError(self.problems)
        return mf

    def header(self, mf: Microflow, ln: _Line, word: str) -> None:
        self.no_children(ln)
        if word == "param":
            m = re.fullmatch(rf"param\s+({IDENT})\s*:\s*(.+)", ln.text)
            if not m:
                return self.err(ln.no, "oczekiwano: param Nazwa: Typ")
            t = parse_type(m.group(2))
            if t is None:
                return self.err(ln.no, _type_hint(m.group(2)))
            mf.params.append(Param(m.group(1), t, ln.no))
        elif word == "returns":
            m = re.fullmatch(r"returns\s+(.+)", ln.text)
            t = parse_type(m.group(1)) if m else None
            if t is None:
                return self.err(ln.no, _type_hint(m.group(1)) if m else "oczekiwano: returns Typ")
            if mf.returns_line:
                return self.err(ln.no, "'returns' moze wystapic tylko raz")
            mf.returns, mf.returns_line = t, ln.no
        else:
            m = re.fullmatch(r"folder\s+(.+)", ln.text)
            if not m:
                return self.err(ln.no, "oczekiwano: folder Nazwa/Podfolder")
            mf.folder = "/".join(p.strip() for p in m.group(1).replace("\\", "/").split("/") if p.strip())

    def no_children(self, ln: _Line) -> None:
        if ln.children:
            self.err(ln.children[0].no, "nieoczekiwane wciecie: to polecenie nie ma bloku")

    def assigns(self, ln: _Line, required: bool) -> list[Assign]:
        out = []
        for child in ln.children:
            m = re.fullmatch(rf"({IDENT}(?:\.{IDENT}){{0,2}})\s*=\s*(.+)", child.text)
            if not m:
                self.err(child.no, "oczekiwano przypisania: Atrybut = wyrazenie")
            else:
                out.append(Assign(m.group(1), m.group(2).strip(), child.no))
            self.no_children(child)
        if required and not ln.children:
            self.err(ln.no, "brakuje wcietych przypisan: Atrybut = wyrazenie")
        return out

    def block(self, lines: list[_Line]) -> list:
        out: list = []
        for ln in lines:
            stmt = self.statement(ln, out)
            if stmt is not None:
                out.append(stmt)
        return out

    def statement(self, ln: _Line, previous: list):
        text, no = ln.text, ln.no
        word = text.split(None, 1)[0]

        if word == "else":
            if text != "else":
                return self.err(no, "'else' stoi samo w linii ('else if' zapisz jako else i wciete if)")
            if not previous or not isinstance(previous[-1], If) or previous[-1].orelse:
                return self.err(no, "'else' bez pasujacego 'if' na tym samym poziomie")
            if not ln.children:
                return self.err(no, "pusty blok 'else'")
            previous[-1].orelse = self.block(ln.children)
            return None

        if word == "if":
            m = re.fullmatch(r"if\s+(.+)", text)
            if not m:
                return self.err(no, "oczekiwano: if wyrazenie")
            if not ln.children:
                return self.err(no, "pusty blok 'if'")
            return If(m.group(1).strip(), self.block(ln.children), [], no)

        if word == "loop":
            m = re.fullmatch(rf"loop\s+({IDENT})\s+in\s+\$({IDENT})", text)
            if not m:
                return self.err(no, "oczekiwano: loop Element in $Lista")
            if not ln.children:
                return self.err(no, "pusty blok 'loop'")
            return Loop(m.group(1), m.group(2), self.block(ln.children), no)

        if word == "create":
            m = re.fullmatch(rf"create\s+({IDENT})\s*:\s*(.+)", text)
            if not m or not re.fullmatch(QNAME, m.group(2).strip()):
                return self.err(no, "oczekiwano: create Nazwa: Modul.Encja")
            return Create(m.group(1), m.group(2).strip(), self.assigns(ln, False), no)

        if word == "change":
            m = re.fullmatch(rf"change\s+\$({IDENT})", text)
            if not m:
                return self.err(no, "oczekiwano: change $Zmienna (i wciete przypisania)")
            return Change(m.group(1), self.assigns(ln, True), no)

        self.no_children(ln)

        if word == "retrieve":
            m = re.fullmatch(rf"retrieve\s+({IDENT})\s*:\s*(.+?)\s+(from\s+database|by\s+association)\b(.*)", text)
            if not m:
                return self.err(no, "oczekiwano: retrieve X: [list of] Modul.Encja from database [where '[xpath]'] "
                                    "albo: retrieve X: [list of] Modul.Encja by association $Obiekt/Modul.Asocjacja")
            t = parse_type(m.group(2))
            if t is None or t.kind not in ("Object", "List"):
                return self.err(no, "retrieve: typ musi byc Modul.Encja albo list of Modul.Encja")
            rest = m.group(4).strip()
            if m.group(3).startswith("from"):
                xpath = ""
                if rest:
                    w = re.fullmatch(r"where\s+'(.*)'", rest)
                    if not w:
                        return self.err(no, "oczekiwano: where '[warunek xpath]' (w pojedynczych cudzyslowach)")
                    xpath = w.group(1).strip()
                    if not (xpath.startswith("[") and xpath.endswith("]")):
                        return self.err(no, "warunek xpath musi byc w nawiasach kwadratowych, np. '[IsPaid = false()]'")
                return RetrieveDb(m.group(1), t, xpath, no)
            a = re.fullmatch(rf"\$({IDENT})/({IDENT}(?:\.{IDENT})?)", rest)
            if not a:
                return self.err(no, "oczekiwano: by association $Obiekt/Modul.Asocjacja")
            return RetrieveAssoc(m.group(1), t, a.group(1), a.group(2), no)

        if word in ("commit", "delete"):
            m = re.fullmatch(rf"{word}\s+\$({IDENT})", text)
            if not m:
                return self.err(no, f"oczekiwano: {word} $Zmienna")
            return (Commit if word == "commit" else Delete)(m.group(1), no)

        if word == "var":
            m = re.fullmatch(rf"var\s+({IDENT})\s*:\s*([^=]+?)\s*=\s*(.+)", text)
            if not m:
                return self.err(no, "oczekiwano: var Nazwa: Typ = wyrazenie")
            t = parse_type(m.group(2))
            if t is None:
                return self.err(no, _type_hint(m.group(2)))
            return VarCreate(m.group(1), t, m.group(3).strip(), no)

        if word == "set":
            m = re.fullmatch(rf"set\s+\$?({IDENT})\s*=\s*(.+)", text)
            if not m:
                return self.err(no, "oczekiwano: set Nazwa = wyrazenie")
            return VarSet(m.group(1), m.group(2).strip(), no)

        if word == "call" or word.startswith("call"):
            m = re.fullmatch(rf"call\s+({QNAME})\s*\((.*)\)\s*(?:->\s*({IDENT}))?", text)
            if not m:
                return self.err(no, "oczekiwano: call Modul.Microflow(Parametr = wyrazenie, ...) [-> Wynik]")
            parts = split_args(m.group(2))
            if parts is None:
                return self.err(no, "call: niedomkniety nawias albo cudzyslow w argumentach")
            args = []
            for part in parts:
                a = re.fullmatch(rf"\s*({IDENT})\s*=\s*(.+?)\s*", part)
                if not a:
                    return self.err(no, f"call: argument '{part.strip()}' nie ma postaci Parametr = wyrazenie")
                args.append(Assign(a.group(1), a.group(2), no))
            return Call(m.group(1), args, m.group(3) or "", no)

        if word == "log":
            m = re.fullmatch(rf"log\s+({IDENT})\s+({IDENT}|'[^']*')\s+'(.*)'", text)
            if not m:
                return self.err(no, "oczekiwano: log info|warning|error Wezel 'tekst'")
            level = LOG_LEVELS.get(m.group(1).lower())
            if level is None:
                return self.err(no, f"nieznany poziom logu '{m.group(1)}'; dozwolone: " + ", ".join(LOG_LEVELS))
            return Log(level, m.group(2).strip("'"), m.group(3), no)

        if word == "return":
            m = re.fullmatch(r"return(?:\s+(.+))?", text)
            if not m:
                return self.err(no, "oczekiwano: return [wyrazenie]")
            return Return((m.group(1) or "").strip(), no)

        if text == "continue":
            return Continue(no)

        close = difflib.get_close_matches(word, COMMANDS, n=1)
        hint = f" (czy chodzilo o '{close[0]}'?)" if close else ""
        return self.err(no, f"nieznane polecenie '{word}'{hint}")


def parse(text: str) -> Microflow:
    """Zamienia tekst skryptu na drzewo. Rzuca ScriptError z lista problemow (numer linii + opis)."""
    return _Parser(text).parse()
