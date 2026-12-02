# mxgen: wskazówki dla Claude Code

Generator microflowów Mendix w czystym Pythonie. Pracujemy **etapami z `docs/PLAN.md`**:
sesja zaczyna się od „Zrób etap N z docs/PLAN.md, kończąc na kryterium akceptacji”.
Nie zaczynaj kolejnego etapu, dopóki poprzedni nie spełnia kryterium.

## Środowisko

- Docelowo Windows + Python z Miniforge. AppLocker blokuje obce `.exe`: żadnego mxcli ani innych
  binarek. **`mx.exe` też jest zablokowany**, więc nic nie może od niego zależeć. Działa tylko
  Python i samo Studio Pro (obsługiwane ręcznie przez użytkownika).
- Mendix Studio Pro **10.24**, projekt w formacie **MPR v2** (`.mpr` = SQLite z rejestrem jednostek,
  `mprcontents/` = pliki `.mxunit` w BSON).
- Zależności wyłącznie z conda-forge: `pymongo` (moduł `bson`), `lark`, `pytest`. Nie dodawaj innych
  bez pytania.
- Claude Code **nie ma** Studio Pro. Użytkownik uruchamia `verify_stageN.py` u siebie, otwiera wynik
  w Studio Pro i przynosi wyniki (logi, zrzuty panelu Errors) do `fixtures/`.

## Polecenia

```
python -m pytest -m "not mendix"     # wszystko, co da się sprawdzić bez Mendixa
python explore.py fixtures/project/<Nazwa>.mpr
python verify_stage0.py <projekt.mpr> --skip-mx
```

## Zasady

1. **Źródłem prawdy o formacie jest `fixtures/project/`** (kopia projektu zapisanego przez Studio Pro 10.24)
   oraz wyniki w `fixtures/`. `docs/format.md` rozróżnia ustalenia potwierdzone (✅) od hipotez (⏳);
   kod zapisujący wolno opierać tylko na potwierdzonych.
2. **Nie zgaduj struktury BSON.** Każde pole bierz z prawdziwego microflowa z fixtures (szablony, etap 4).
   `tests/synthetic.py` służy wyłącznie do testowania mechaniki skryptów, nie jako wiedza o formacie.
3. **Oryginał jest nietykalny.** Każda zmiana najpierw na kopii, kontrola spójności przed i po, kopia
   zapasowa, dopiero potem zapis. Każdy test zapisu kończy się porównaniem oryginału bajt w bajt
   (`mxgen.projcopy.digest`).
4. Kontrola projektu zawsze przez interfejs `Checker` (`mxgen/checker.py`). Podstawowy jest `PyChecker`
   (`mxgen/integrity.py`, czysty Python). Liczą się tylko **nowe** problemy względem stanu bazowego
   (`new_issue_lines`). `MxChecker` jest opcjonalny i nie wolno na nim polegać.
   `PyChecker` nie zna reguł modelu Mendixa: każdą nową klasę błędu, którą pokaże Studio Pro,
   a którą da się wykryć z plików, dopisujemy jako regułę `MXG…` z testem.
5. Testy wymagające Mendixa oznaczaj `@pytest.mark.mendix`. Testy piszemy razem z kodem.
6. W pierwszej wersji tylko dodajemy nowe jednostki; istniejących nie modyfikujemy.
7. Repo jest publiczne. Do repo nie trafia nic z projektu firmowego ani ścieżki lokalne użytkownika
   (`MxChecker` zamienia je na `<PROJECT>` / `<HOME>`). Claude Code nie ogląda plików projektu firmowego.
8. Kod mxcli (Go, open source) wolno czytać jako źródło wiedzy do sprawdzania ustaleń. Nie kopiujemy go.

## Konwencje

- Dokumentacja i komunikaty po polsku, identyfikatory w kodzie po angielsku.
- Pliki `.mpr` i `.mxunit` są binarne (`.gitattributes`); nigdy nie otwieraj ich w trybie tekstowym.
- Liczby w BSON: właściwości całkowite to int64 (`bson.int64.Int64`), znaczniki tablic to int32 (`int`).
  Pomyłka psuje round-trip (hipoteza z `format.md`, do potwierdzenia w etapie 2).

## Stan

- Etap 0: narzędzia i dokumentacja gotowe; **czeka na dane od użytkownika** (`docs/etap0.md`).
  Po ich dostarczeniu: przejść `docs/format.md` i zamienić każde ⏳ na ✅ albo ❌ na podstawie
  `fixtures/explore_output.txt`, `fixtures/experiments/` i `fixtures/integrity_baseline.json`.
- Etapy 1–8: nierozpoczęte.
