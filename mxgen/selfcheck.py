"""Samokontrola szablonow: odtworz kazdy wzorzec ze skryptu i porownaj z oryginalem ze Studio Pro.

Porownanie pomija to, co musi sie roznic ($ID, polozenie na diagramie, podpisy) i nie zalezy
od kolejnosci obiektow i przeplywow. Wynik "" oznacza zgodnosc 1:1; inaczej dostajemy
krotki opis roznic. Roznice nie blokuja pracy, ale mowia, ktore polecenie generuje cos
innego niz Studio Pro (albo ze wzorzec wyklikano inaczej niz w docs/wzorce.md).
"""
from __future__ import annotations

from mxgen import dsl, reference
from mxgen.build import BuildError, build_document
from mxgen.mprio import Project, is_guid, path_text, walk
from mxgen.templates import Templates
from mxgen.validate import validate

COSMETIC = {"RelativeMiddlePoint", "Size", "OriginConnectionIndex", "DestinationConnectionIndex",
            "Line", "Caption", "AutoGenerateCaption"}
UNORDERED = {"Objects", "Flows"}


def canonical(doc: dict):
    """Dokument bez $ID i kosmetyki; wskazniki zastapione trescia wskazywanego obiektu."""
    by_id = {bytes(n["$ID"]): n for _, n in walk(doc) if isinstance(n, dict) and is_guid(n.get("$ID"))}

    def strip(node, follow: bool):
        if isinstance(node, dict):
            out = {}
            for k, v in node.items():
                if k == "$ID" or k in COSMETIC:
                    continue
                if is_guid(v):
                    target = by_id.get(bytes(v))
                    out[k] = ("->", strip(target, False)) if follow and target is not None else "<guid>"
                elif isinstance(v, list) and k in UNORDERED:
                    out[k] = sorted((strip(x, follow) for x in v), key=repr)
                else:
                    out[k] = strip(v, follow)
            return out
        if isinstance(node, list):
            return [strip(x, follow) for x in node]
        return node

    return strip(doc, True)


def _diff(a, b, path: tuple, out: list[str]) -> None:
    if len(out) >= 6:
        return
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(a.keys() | b.keys()):
            if k not in a:
                out.append(f"{path_text(path + (k,))}: pole jest tylko w wygenerowanym")
            elif k not in b:
                out.append(f"{path_text(path + (k,))}: pola brakuje w wygenerowanym")
            else:
                _diff(a[k], b[k], path + (k,), out)
    elif isinstance(a, list) and isinstance(b, list):
        if path and path[-1] in UNORDERED:
            only_a = [x for x in a if x not in b]
            only_b = [x for x in b if x not in a]
            if len(a) != len(b):
                out.append(f"{path_text(path)}: wzorzec ma {len(a) - 1} elementow, wygenerowany {len(b) - 1}")
            for x, y in zip(only_a, only_b):
                tx = x.get("$Type") if isinstance(x, dict) else None
                ty = y.get("$Type") if isinstance(y, dict) else None
                if tx == ty:
                    _diff(x, y, path + (str(tx),), out)
                else:
                    out.append(f"{path_text(path)}: we wzorcu {tx}, w wygenerowanym {ty}")
        elif len(a) != len(b):
            out.append(f"{path_text(path)}: wzorzec ma {len(a)} pozycji, wygenerowany {len(b)}")
        else:
            for i, (x, y) in enumerate(zip(a, b)):
                _diff(x, y, path + (i,), out)
    elif a != b or type(a) is not type(b):
        out.append(f"{path_text(path)}: wzorzec {a!r}, wygenerowany {b!r}")


def compare(expected: dict, built: dict) -> str:
    a, b = canonical(expected), canonical(built)
    if a == b:
        return ""
    out: list[str] = []
    _diff(a, b, (), out)
    return "; ".join(out) or "roznica w strukturze"


def check_reference(project: Project, t: Templates, name: str) -> str:
    original = project.find_document(f"{t.module}.{name}")
    if original is None:
        return "brak wzorca w projekcie"
    try:
        mf = dsl.parse(reference.script(name, t.module))
        result = validate(mf, project, t, allow_existing=True)
        if not result.ok:
            return "nie da sie odtworzyc: " + "; ".join(str(p) for p in result.problems[:3])
        return compare(original, build_document(mf, t))
    except (dsl.ScriptError, BuildError) as e:
        return f"nie da sie odtworzyc: {e}"


def run(project: Project, t: Templates) -> dict[str, str]:
    """Sprawdza wszystkie nauczone wzorce; wynik zapisuje tez w `t.checks`."""
    t.checks = {name: check_reference(project, t, name)
                for name in reference.SCRIPTS if t.notes.get(name) == ""}
    return t.checks
