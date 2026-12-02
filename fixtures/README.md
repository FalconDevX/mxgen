# fixtures/

Jedyne źródło prawdy o formacie. Wszystko tutaj pochodzi z **prywatnego projektu testowego**
(nigdy z projektu firmowego) i jest tworzone przez `verify_stage0.py` oraz kroki z `docs/etap0.md`.

| Ścieżka | Co to jest | Kto tworzy |
|---|---|---|
| `project/` | kopia modelu: `<Nazwa>.mpr` + `mprcontents/` | `verify_stage0.py`, potem `tools/sync_fixture.py` |
| `explore_output.txt` | raport `explore.py` z prawdziwego projektu | `verify_stage0.py` |
| `integrity_baseline.json` | wynik kontroli spójności w Pythonie na nietkniętym projekcie | `verify_stage0.py` |
| `mx_outputs/` | wyniki `mx.exe`, tylko jeśli da się go uruchomić (zwykle puste: AppLocker) | `verify_stage0.py` |
| `experiments/*.txt` | wyniki `explore.py diff` z eksperymentów A, B, C | ręcznie, wg `docs/etap0.md` |

Po każdej zmianie projektu testowego w Studio Pro: `python tools/sync_fixture.py <projekt.mpr>`,
a potem commit całego `fixtures/`.

Pliki `.mpr` i `.mxunit` są oznaczone w `.gitattributes` jako binarne: testy porównują je bajt w bajt.
