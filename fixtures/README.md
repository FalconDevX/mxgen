# fixtures/

Jedyne źródło prawdy o formacie. Wszystko tutaj pochodzi z **prywatnego projektu testowego**
(nigdy z projektu firmowego) i jest tworzone przez `verify_stage0.py` oraz kroki z `docs/etap0.md`.

| Ścieżka | Co to jest | Kto tworzy |
|---|---|---|
| `project/` | kopia modelu: `<Nazwa>.mpr` + `mprcontents/` | `verify_stage0.py`, potem `tools/sync_fixture.py` |
| `explore_output.txt` | raport `explore.py` z prawdziwego projektu | `verify_stage0.py` |
| `mx_outputs/stage0_baseline.json` | zapisany wynik `mx check` (dla `RecordedChecker`) | `verify_stage0.py` |
| `mx_outputs/mx_help.txt` | `mx --help` i `mx check --help` | `verify_stage0.py` |
| `mx_outputs/dump_mpr_MxGenTest.json` | oficjalny zrzut modułu testowego (`mx dump-mpr`) | `verify_stage0.py` |
| `experiments/*.txt` | wyniki `explore.py diff` z eksperymentów A, B, C | ręcznie, wg `docs/etap0.md` |

Po każdej zmianie projektu testowego w Studio Pro: `python tools/sync_fixture.py <projekt.mpr>`,
a potem commit całego `fixtures/`.

Pliki `.mpr` i `.mxunit` są oznaczone w `.gitattributes` jako binarne: testy porównują je bajt w bajt.
