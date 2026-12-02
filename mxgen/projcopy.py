"""Kopiowanie projektu Mendix i odciski plikow modelu.

Model w formacie MPR v2 to plik `.mpr` + katalog `mprcontents/` obok niego.
Funkcje tutaj nigdy nie pisza do katalogu zrodlowego.
"""
from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

#: Katalogi, ktorych nie kopiujemy razem z projektem (duze, odtwarzalne albo nie nasze).
SKIP_DIRS = frozenset({".git", ".svn", "deployment", "node_modules", ".mendix-cache"})
#: Pliki, ktore SQLite trzyma obok bazy, gdy ktos ma ja otwarta albo praca zostala przerwana.
SQLITE_SIDECARS = ("-wal", "-shm", "-journal")


class ProjectBusyError(RuntimeError):
    """Obok .mpr lezy blokada Studio Pro albo pliki robocze SQLite: projekt jest w uzyciu."""


def lock_files(mpr: Path) -> list[Path]:
    """Plik blokady Studio Pro: `<projekt>.mpr.lock` obok .mpr (wielkosc liter bywa rozna).

    Hipoteza z kodu mxcli (niepotwierdzona na 10.24). Po awarii Studio Pro plik moze zostac.
    """
    wanted = (mpr.name + ".lock").lower()
    try:
        return sorted(p for p in mpr.parent.iterdir() if p.name.lower() == wanted)
    except OSError:
        return []


def sidecars(mpr: Path) -> list[Path]:
    """Wszystko, co swiadczy o tym, ze projekt jest w uzyciu: blokada Studio Pro i pliki SQLite."""
    sqlite = [p for s in SQLITE_SIDECARS if (p := mpr.with_name(mpr.name + s)).exists()]
    return lock_files(mpr) + sqlite


def model_files(mpr: Path) -> list[Path]:
    """Plik .mpr i wszystkie pliki z mprcontents/, w stabilnej kolejnosci."""
    contents = mpr.parent / "mprcontents"
    files = [mpr]
    if contents.is_dir():
        files += sorted(p for p in contents.rglob("*") if p.is_file())
    return files


def digest(mpr: Path) -> dict[str, str]:
    """sha256 kazdego pliku modelu, kluczem jest sciezka wzgledem katalogu projektu.

    Sluzy do asercji "oryginal bajt w bajt bez zmian".
    """
    root = mpr.parent
    out = {}
    for p in model_files(mpr):
        h = hashlib.sha256()
        with open(p, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        out[p.relative_to(root).as_posix()] = h.hexdigest()
    return out


def _require_empty(dest_dir: Path) -> None:
    if dest_dir.exists() and any(dest_dir.iterdir()):
        raise FileExistsError(f"katalog docelowy nie jest pusty: {dest_dir}")
    dest_dir.mkdir(parents=True, exist_ok=True)


def copy_model(mpr: Path, dest_dir: Path) -> Path:
    """Kopiuje sam model (.mpr + mprcontents/) do pustego katalogu. Zwraca sciezke nowego .mpr."""
    busy = sidecars(mpr)
    if busy:
        raise ProjectBusyError(
            f"obok {mpr.name} leza pliki {', '.join(p.name for p in busy)} - "
            "zamknij Studio Pro i sprobuj ponownie")
    _require_empty(dest_dir)
    root = mpr.parent
    for p in model_files(mpr):
        target = dest_dir / p.relative_to(root)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(p, target)
    return dest_dir / mpr.name


def copy_project(mpr: Path, dest_dir: Path) -> Path:
    """Kopiuje caly katalog projektu poza SKIP_DIRS, zeby kopie dalo sie otworzyc w Studio Pro."""
    _require_empty(dest_dir)
    shutil.copytree(mpr.parent, dest_dir, dirs_exist_ok=True,
                    ignore=lambda _dir, names: [n for n in names if n in SKIP_DIRS])
    return dest_dir / mpr.name
