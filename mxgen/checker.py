"""Kontrola projektu: wynik w jednym ksztalcie i regula "liczy sie tylko to, co nowe".

W srodowisku docelowym AppLocker blokuje `mx.exe`, wiec jedynym checkerem jest PyChecker
(kontrola spojnosci plikow, mxgen/integrity.py). Nie zna on regul modelu Mendixa: bledy
CE pokazuje dopiero Studio Pro po otwarciu projektu.
"""
from __future__ import annotations

import collections
import re
import time
from dataclasses import dataclass
from pathlib import Path

CODE_RE = re.compile(r"\b(MXG\d{3})\b")


@dataclass
class CheckResult:
    lines: list[str]            # po jednej linii na problem
    duration_s: float = 0.0

    @property
    def ok(self) -> bool:
        return not self.lines

    def codes(self) -> list[str]:
        return sorted({m.group(1) for line in self.lines for m in CODE_RE.finditer(line)})


class PyChecker:
    """Kontrola spojnosci plikow projektu w Pythonie. Tylko czyta, wiec moze dzialac na oryginale."""

    def check(self, mpr: Path) -> CheckResult:
        from mxgen.integrity import check_project
        started = time.monotonic()
        issues = check_project(Path(mpr))
        return CheckResult([i.line() for i in issues], round(time.monotonic() - started, 2))


def new_issue_lines(before: CheckResult, after: CheckResult) -> list[str]:
    """Problemy obecne w `after`, a nieobecne w `before` (z uwzglednieniem krotnosci).

    Problemy, ktore projekt mial juz przed nasza zmiana, nie sa nasza porazka.
    """
    remaining = collections.Counter(before.lines)
    new = []
    for line in after.lines:
        if remaining[line] > 0:
            remaining[line] -= 1
        else:
            new.append(line)
    return new
