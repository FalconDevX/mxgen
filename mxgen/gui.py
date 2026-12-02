"""Okienko: wklej skrypt, wskaz projekt, kliknij. Uruchamianie: python -m mxgen gui

Robi dokladnie to samo co wiersz polecen (mxgen/service.py). Ostatnio uzyty projekt jest
zapamietywany w local/gui.json.
"""
from __future__ import annotations

import json
import traceback
from pathlib import Path

from mxgen import service
from mxgen.templates import DEFAULT_MODULE, local_dir

EXAMPLE = """microflow Modul.ACT_Nazwa
  param Zamowienie: Modul.Order
  returns Decimal

  var Suma: Decimal = 0
  return $Suma
"""


def _settings_path() -> Path:
    return local_dir() / "gui.json"


def _load_settings() -> dict:
    try:
        return json.loads(_settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def run() -> int:
    import tkinter as tk
    from tkinter import filedialog, scrolledtext, ttk

    settings = _load_settings()
    root = tk.Tk()
    root.title("mxgen - generator microflowow")
    root.geometry("900x700")

    top = ttk.Frame(root, padding=6)
    top.pack(fill="x")
    ttk.Label(top, text="Projekt (.mpr):").pack(side="left")
    project = tk.StringVar(value=settings.get("project", ""))
    ttk.Entry(top, textvariable=project).pack(side="left", fill="x", expand=True, padx=4)

    def browse() -> None:
        path = filedialog.askopenfilename(filetypes=[("Projekt Mendix", "*.mpr")])
        if path:
            project.set(path)

    ttk.Button(top, text="Wybierz...", command=browse).pack(side="left")

    editor = scrolledtext.ScrolledText(root, height=20, font=("Consolas", 11), undo=True)
    editor.pack(fill="both", expand=True, padx=6)
    editor.insert("1.0", settings.get("script", EXAMPLE))

    buttons = ttk.Frame(root, padding=6)
    buttons.pack(fill="x")
    log = scrolledtext.ScrolledText(root, height=12, font=("Consolas", 10), state="disabled")
    log.pack(fill="both", expand=False, padx=6, pady=(0, 6))

    def show(lines: list[str]) -> None:
        log.configure(state="normal")
        log.delete("1.0", "end")
        log.insert("1.0", "\n".join(lines))
        log.configure(state="disabled")

    def remember() -> None:
        try:
            _settings_path().parent.mkdir(parents=True, exist_ok=True)
            _settings_path().write_text(json.dumps(
                {"project": project.get(), "script": editor.get("1.0", "end-1c")}), encoding="utf-8")
        except OSError:
            pass

    def action(fn):
        def wrapped() -> None:
            remember()
            path = project.get().strip().strip('"')
            if not path:
                return show(["[BLAD ] wskaz plik projektu .mpr"])
            show(["pracuje..."])
            root.update_idletasks()
            try:
                show(fn(Path(path)).lines)
            except Exception as e:  # noqa: BLE001 - okienko nie moze zniknac przez wyjatek
                show([f"[BLAD ] {e}", "", traceback.format_exc()])
        return wrapped

    def script() -> str:
        return editor.get("1.0", "end-1c")

    def learn(path: Path) -> service.Outcome:
        t, where = service.learn(path, DEFAULT_MODULE)
        return service.Outcome(True, service.learn_report(t) + ["", f"Zapisano: {where}"])

    for label, fn in (
        ("Sprawdz skrypt", lambda p: service.check(p, script(), service.load_templates())),
        ("Buduj na kopii", lambda p: service.build(p, script(), service.load_templates())),
        ("Zapisz w projekcie", lambda p: service.apply(p)),
        ("Cofnij zapis", lambda p: service.undo(p)),
        ("Diagnoza projektu", lambda p: service.doctor(p)),
        ("Naucz wzorce", learn),
    ):
        ttk.Button(buttons, text=label, command=action(fn)).pack(side="left", padx=3)

    root.protocol("WM_DELETE_WINDOW", lambda: (remember(), root.destroy()))
    root.mainloop()
    return 0
