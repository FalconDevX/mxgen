# mxgen: wskazówki dla Claude Code

Generator microflowów Mendix w czystym Pythonie. Plan i stan etapów: `docs/PLAN.md`.
Wszystkie etapy są zaimplementowane; dalsza praca to poprawki po uruchomieniu na Studio Pro 10.24
i rozszerzenia z końca planu.

## Środowisko

- Docelowo Windows + Python z Miniforge. AppLocker blokuje obce `.exe`: żadnego mxcli ani innych
  binarek. **`mx.exe` też jest zablokowany**, więc nic nie może od niego zależeć. Działa tylko
  Python i samo Studio Pro (obsługiwane ręcznie przez użytkownika).
- Mendix Studio Pro **10.24**, projekt w formacie **MPR v2** (`.mpr` = SQLite z rejestrem jednostek,
  `mprcontents/` = pliki `.mxunit` w BSON).
- Zależności wyłącznie z conda-forge: `pymongo` (moduł `bson`) i `pytest` do testów. Nie dodawaj innych
  bez pytania.
- **Z komputera z Mendixem nie wolno niczego wysyłać, także na prywatny GitHub.** Repo jest tam tylko
  pobierane. Nie projektuj niczego, co wymaga, żeby dane użytkownika (projekt, zrzuty, szablony, logi
  jako pliki) wróciły do repo. Użytkownik może najwyżej przepisać komunikat narzędzia do rozmowy.
- Claude Code **nie ma** Studio Pro i nie widzi projektu użytkownika.

## Polecenia

```
python -m pytest                      # całość działa bez Mendixa, na syntetycznym projekcie
python -m mxgen doctor|learn|status|check|build|apply|undo|clone|dump|gui
python explore.py PROJEKT.mpr -o raport.txt
```

## Zasady

1. **Nie zgaduj struktury BSON.** Każdy generowany obiekt jest kopią szablonu nauczonego z wzorca
   `REF_...` w projekcie użytkownika (`mxgen/templates.py`). Zmieniamy tylko pola, których położenie
   `learn` sprawdził po znanej wartości z wzorca; wartość zawsze tego samego typu; nigdy nie dopisujemy
   pola, którego wzorzec nie miał. Nazwy pól w kodzie to podpowiedzi zmierzone na Mendix 11.x.
2. **Nowe polecenie skryptu = nowy wzorzec.** Dopisz go w `templates.REFERENCES`, jego skrypt
   w `reference.SCRIPTS`, opis klikania w `docs/wzorce.md` i odpowiednik w `tests/synthetic.py`.
   Samokontrola (`selfcheck`) musi odtwarzać go 1:1.
3. **Oryginał jest nietykalny.** Każda zmiana najpierw na kopii, kontrola spójności przed i po, kopia
   zapasowa, dopiero potem zapis. Każdy test zapisu kończy się porównaniem oryginału bajt w bajt.
4. Kontrola projektu: `PyChecker` (`mxgen/integrity.py`). Liczą się tylko **nowe** problemy względem
   stanu bazowego (`new_issue_lines`). Kontrola nie zna reguł modelu Mendixa: każdą nową klasę błędu,
   którą pokaże Studio Pro, a którą da się wykryć z plików, dopisujemy jako regułę `MXG…` z testem.
5. Tylko dodajemy nowe jednostki; istniejących nie modyfikujemy.
6. `tests/synthetic.py` buduje projekt o kształcie zmierzonym na prawdziwych projektach 11.x
   (`tests/data/real_shapes.json`). Służy do testów, nie jako źródło szablonów.
7. Repo jest publiczne. Nie trafia do niego nic z projektu użytkownika ani ścieżki lokalne; dane
   robocze leżą w `local/` (w `.gitignore`).
8. Kod mxcli (Go, open source) wolno czytać jako źródło wiedzy do sprawdzania ustaleń. Nie kopiujemy go.
9. Nie twierdź, że coś działa na Studio Pro 10.24, dopóki użytkownik tego nie potwierdził.

## Konwencje

- Dokumentacja po polsku; komunikaty narzędzia po polsku bez znaków diakrytycznych (konsola Windows);
  identyfikatory w kodzie po angielsku.
- Pliki `.mpr` i `.mxunit` są binarne; nigdy nie otwieraj ich w trybie tekstowym.
- Liczby w BSON: właściwości całkowite to int64 (`bson.int64.Int64`), znaczniki tablic to int32 (`int`).

## Stan

- Etapy 0–8: kod i testy gotowe; pełny cykl sprawdzony na kopii prawdziwego projektu Mendix 11.13.
- **Niesprawdzone:** cokolwiek na Studio Pro 10.24. Pierwszy test u użytkownika to `doctor`, `learn`
  i `clone` otwarty w Studio Pro (kolejność w `README.md`).
