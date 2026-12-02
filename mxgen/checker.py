"""Kontrola projektu schowana za interfejsem Checker.

- PyChecker       kontrola spojnosci w czystym Pythonie (mxgen/integrity.py). Dziala
                  wszedzie i jest PODSTAWOWYM checkerem: w srodowisku docelowym
                  AppLocker blokuje mx.exe.
- MxChecker       prawdziwy `mx.exe check` z instalacji Studio Pro. Opcjonalny dodatek
                  tam, gdzie mx.exe da sie uruchomic.
- RecordedChecker odtwarza zapisany wynik (testy).

Wszystkie zwracaja CheckResult z liniami w tym samym ksztalcie, wiec regula
"porazka = tylko NOWE problemy" (new_issue_lines) dziala dla kazdego z nich.

Zapisywany wynik jest oczyszczany ze sciezek lokalnych, bo trafia do publicznego repo.

Format wyjscia mx.exe NIE jest jeszcze potwierdzony na prawdziwym uruchomieniu
(etap 0). Dlatego wynik przechowujemy w calosci (stdout, stderr, kod wyjscia),
a `codes()` i `error_count()` sa ostroznym odczytem opartym na dokumentacji Mendixa
i kodzie mxcli (docs/format.md, sekcja o mx check):

    [error] [CE0117] "Error(s) in expression." at Microflow 'ACT_X'
    The app contains: 1 errors.

Kod wyjscia wg dokumentacji to maska bitowa: 1 bledy, 2 ostrzezenia, 4 deprecations,
8 wydajnosc. Uwaga: `mx check` dopisuje pliki do katalogu projektu (theme-cache/,
deployment/), wiec zawsze uruchamiamy go na kopii. Czysty `mx check` nie dowodzi,
ze Studio Pro otworzy projekt - jest lagodniejszy niz Studio Pro.
"""
from __future__ import annotations

import collections
import json
import os
import re
import subprocess
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Protocol, Sequence

#: Kody komunikatow Studio Pro: CE = blad, CW = ostrzezenie, CD = deprecation.
CODE_RE = re.compile(r"\b(C[EWD]\d{4}|MXG\d{3})\b")
SUMMARY_RE = re.compile(r"The app contains:\s*(\d+)\s+errors?\b", re.IGNORECASE)
MX_GLOB = "*/modeler/mx.exe"
#: Bity kodu wyjscia `mx check` wg dokumentacji (do potwierdzenia w etapie 0).
EXIT_ERRORS, EXIT_WARNINGS, EXIT_DEPRECATIONS, EXIT_PERFORMANCE = 1, 2, 4, 8


@dataclass
class CheckResult:
    returncode: int | None          # None = mx.exe w ogole nie wystartowal
    stdout: str = ""
    stderr: str = ""
    args: list[str] = field(default_factory=list)
    duration_s: float = 0.0
    launch_error: str = ""          # np. blokada AppLockera

    @property
    def launched(self) -> bool:
        return self.returncode is not None

    def lines_with_codes(self) -> list[str]:
        return [ln.strip() for ln in (self.stdout + "\n" + self.stderr).splitlines()
                if CODE_RE.search(ln)]

    def codes(self, prefix: str = "CE") -> list[str]:
        """Kody z wyjscia w kolejnosci wystapien (z powtorzeniami)."""
        found = CODE_RE.findall(self.stdout + "\n" + self.stderr)
        return [c for c in found if c.startswith(prefix)]

    def error_count(self) -> int | None:
        """Liczba bledow z linii podsumowania; None, gdy jej nie ma (np. projekt sie nie wczytal)."""
        m = SUMMARY_RE.search(self.stdout + "\n" + self.stderr)
        return int(m.group(1)) if m else None

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2, ensure_ascii=False) + "\n",
                        encoding="utf-8")

    @classmethod
    def load(cls, path: Path) -> "CheckResult":
        return cls(**json.loads(Path(path).read_text(encoding="utf-8")))


class Checker(Protocol):
    def check(self, mpr: Path) -> CheckResult: ...


def find_mx_exe(version_prefix: str = "10.24", roots: Sequence[Path] | None = None) -> Path | None:
    """Szuka mx.exe: zmienna MX_EXE, potem instalacje Studio Pro w Program Files."""
    env = os.environ.get("MX_EXE")
    if env and Path(env).is_file():
        return Path(env)
    if roots is None:
        roots = [Path(os.environ.get(v, "")) / "Mendix"
                 for v in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)") if os.environ.get(v)]
    candidates = sorted({p for root in roots if root.is_dir() for p in root.glob(MX_GLOB)})
    preferred = [p for p in candidates if p.parent.parent.name.startswith(version_prefix)]
    pool = preferred or candidates
    return pool[-1] if pool else None


def _decode(raw: bytes) -> str:
    for enc in ("utf-8", "oem", "mbcs"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def scrub_paths(text: str, replacements: Sequence[tuple[Path, str]]) -> str:
    """Zamienia sciezki lokalne na znaczniki, niezaleznie od wielkosci liter i ukosnikow."""
    for path, token in replacements:
        s = str(path)
        if len(s) < 4:  # nie zamieniaj np. samego 'C:\\'
            continue
        for variant in {s, s.replace("\\", "/"), s.replace("/", "\\")}:
            text = re.sub(re.escape(variant), lambda _m: token, text, flags=re.IGNORECASE)
    return text


class MxChecker:
    """Uruchamia `mx.exe check <mpr>`. Niczego nie zaklada o formacie wyniku."""

    def __init__(self, mx_exe: Path | None = None, *, command: Sequence[str] | None = None,
                 extra_args: Sequence[str] = (), timeout_s: float = 900) -> None:
        if command is None:
            mx_exe = mx_exe or find_mx_exe()
            if mx_exe is None:
                raise FileNotFoundError(
                    "nie znaleziono mx.exe - podaj sciezke albo ustaw zmienna MX_EXE")
            command = [str(mx_exe)]
        self.command = list(command)      # zwykle ['...\\mx.exe']; w testach podstawiany
        self.extra_args = list(extra_args)
        self.timeout_s = timeout_s

    def run(self, args: Sequence[str], *, cwd: Path | None = None,
            scrub: Sequence[tuple[Path, str]] = ()) -> CheckResult:
        scrub = [*scrub, (Path.home(), "<HOME>")]
        shown = [Path(self.command[0]).name, *self.command[1:], *args]
        shown = [scrub_paths(a, scrub) for a in shown]
        started = time.monotonic()
        try:
            proc = subprocess.run([*self.command, *args], capture_output=True, cwd=cwd,
                                  timeout=self.timeout_s, check=False)
        except (OSError, subprocess.SubprocessError) as e:
            return CheckResult(None, args=shown, duration_s=round(time.monotonic() - started, 2),
                               launch_error=scrub_paths(f"{type(e).__name__}: {e}", scrub))
        return CheckResult(proc.returncode,
                           stdout=scrub_paths(_decode(proc.stdout), scrub),
                           stderr=scrub_paths(_decode(proc.stderr), scrub),
                           args=shown, duration_s=round(time.monotonic() - started, 2))

    def check(self, mpr: Path) -> CheckResult:
        mpr = Path(mpr).resolve()
        return self.run(["check", *self.extra_args, str(mpr)],
                        scrub=[(mpr.parent, "<PROJECT>")])


class PyChecker:
    """Kontrola spojnosci plikow projektu w Pythonie. Tylko czyta, wiec moze dzialac na oryginale."""

    def check(self, mpr: Path) -> CheckResult:
        from mxgen.integrity import check_project  # import tutaj: bson potrzebny tylko temu checkerowi
        started = time.monotonic()
        issues = check_project(Path(mpr))
        lines = [i.line() for i in issues] + [f"The app contains: {len(issues)} errors."]
        return CheckResult(1 if issues else 0, stdout="\n".join(lines) + "\n",
                           args=["mxgen-integrity", f"<PROJECT>/{Path(mpr).name}"],
                           duration_s=round(time.monotonic() - started, 2))


def new_issue_lines(before: CheckResult, after: CheckResult) -> list[str]:
    """Linie z problemami obecne w `after`, a nieobecne w `before` (z uwzglednieniem krotnosci).

    Problemy, ktore projekt mial juz przed nasza zmiana, nie sa nasza porazka.
    """
    remaining = collections.Counter(before.lines_with_codes())
    new = []
    for line in after.lines_with_codes():
        if remaining[line] > 0:
            remaining[line] -= 1
        else:
            new.append(line)
    return new


class RecordedChecker:
    """Zwraca zapisany wczesniej wynik, niezaleznie od podanego projektu."""

    def __init__(self, recording: Path | CheckResult) -> None:
        self.result = recording if isinstance(recording, CheckResult) else CheckResult.load(recording)
        self.calls: list[Path] = []

    def check(self, mpr: Path) -> CheckResult:
        self.calls.append(Path(mpr))
        return self.result
