# mxgen

Generator microflowów Mendix w czystym Pythonie. Piszesz tekstowy opis jednego microflowa,
a narzędzie dodaje go do projektu Mendix 10.24 (format MPR v2). Jeśli cokolwiek pójdzie źle,
oryginalny projekt zostaje nietknięty.

```
microflow Sales.ACT_PrzeliczZamowienie
  param Zamowienie: Sales.Order
  returns Decimal

  retrieve Linie: list of Sales.OrderLine by association $Zamowienie/Sales.OrderLine_Order
  if $Linie = empty
    log warning Sales 'Brak linii dla zamówienia'
    return 0
  var Suma: Decimal = 0
  loop Linia in $Linie
    set Suma = $Suma + $Linia/Kwota
  change $Zamowienie
    Suma = $Suma
  commit $Zamowienie
  return $Suma
```

**Wszystko działa lokalnie.** Repo tylko pobierasz. Niczego nie trzeba wysyłać z komputera
z Mendixem: szablony, kopie robocze i kopie zapasowe leżą w katalogu `local/`, którego Git nie widzi.

> **Stan:** kod jest kompletny (etapy 0–8 planu) i przetestowany bez Mendixa, także na kopii
> prawdziwego projektu Mendix 11.13. **Nie był jeszcze uruchomiony na Studio Pro 10.24** – pierwsze
> uruchomienie u Ciebie jest właściwym testem. Dlatego zacznij od projektu testowego i trybu
> „najpierw kopia”. Projekt nieoficjalny, niezwiązany z Mendix Technology B.V.

## Jak to działa

- AppLocker blokuje obce `.exe` (także `mx.exe`), więc narzędzie to sam Python: `pymongo` i biblioteka standardowa.
- **Struktury plików Mendixa nie zgadujemy.** W projekcie testowym klikasz raz 19 małych wzorcowych
  microflowów `REF_...`. Polecenie `learn` wycina z nich szablony i sprawdza, w którym polu Studio Pro
  zapisało to, co wpisałeś. Każdy generowany element jest kopią takiego szablonu z podmienionymi polami.
- `learn` od razu odtwarza każdy wzorzec ze skryptu i porównuje z oryginałem. Wynik „odtworzony 1:1”
  oznacza, że dane polecenie tworzy dokładnie to, co Studio Pro.
- Zapis jest dwuetapowy: `build` robi kopię projektu z nowym microflowem, którą oglądasz w Studio Pro;
  `apply` przenosi zmianę do oryginału z kopią zapasową; `undo` cofa ją bajt w bajt.

## Pierwsze uruchomienie

W „Miniforge Prompt”, w katalogu repo:

```
conda env create -f environment.yml
conda activate mxgen
python -m pytest
```

Testy mają przejść w całości. Potem:

1. Zbuduj projekt testowy z wzorcami według [`docs/wzorce.md`](docs/wzorce.md) i zamknij Studio Pro.
2. Sprawdź, czy narzędzie rozumie format projektu, i naucz szablony:

   ```
   set P=C:\sciezka\do\MxGenTest\MxGenTest.mpr
   python -m mxgen doctor %P%
   python -m mxgen learn %P%
   ```

   `doctor` ma nie pokazać żadnego `[BLAD ]`. `learn` wypisze dla każdego wzorca `[OK   ]`, `[UWAGA]`
   albo `[BRAK ]` z powodem oraz listę dostępnych poleceń.
3. Pierwsza próba zapisu, najprostsza z możliwych: kopia istniejącego microflowa.

   ```
   python -m mxgen clone %P% MxGenTest.REF_Decision REF_Kopia
   ```

   Otwórz w Studio Pro **kopię** projektu ze ścieżki, którą wypisze polecenie. `REF_Kopia` ma się
   otwierać i wyglądać jak `REF_Decision`, a panel Errors nie może mieć nowych błędów.
4. Pierwszy wygenerowany microflow: zapisz skrypt w pliku `.mxs` (składnia: [`docs/skrypt.md`](docs/skrypt.md)) i:

   ```
   python -m mxgen check %P% moj.mxs
   python -m mxgen build %P% moj.mxs
   ```

   Obejrzyj kopię w Studio Pro, zamknij Studio Pro, a gdy wszystko jest dobrze:

   ```
   python -m mxgen apply %P%
   ```

   Otwórz oryginał i sprawdź panel Errors. Coś nie tak: `python -m mxgen undo %P%`.

W PowerShellu zamiast `set P=...` i `%P%` użyj `$P = "..."` i `$P`. Jest też okienko: `python -m mxgen gui`.

## Polecenia

| Polecenie | Co robi |
|---|---|
| `python -m mxgen doctor PROJEKT.mpr` | sprawdza format projektu; niczego nie zapisuje |
| `python -m mxgen learn PROJEKT.mpr [--module M]` | uczy szablony z wzorców `REF_...` i zapisuje je w `local/templates.bson` |
| `python -m mxgen status` | pokazuje nauczone wzorce i dostępne polecenia skryptu |
| `python -m mxgen check PROJEKT.mpr SKRYPT.mxs` | sprawdza skrypt względem projektu; niczego nie zapisuje |
| `python -m mxgen build PROJEKT.mpr SKRYPT.mxs` | przygotowuje microflow na kopii projektu (`--apply`: od razu zapis) |
| `python -m mxgen apply PROJEKT.mpr` | przenosi przygotowaną zmianę do projektu |
| `python -m mxgen undo PROJEKT.mpr` | cofa ostatni zapis |
| `python -m mxgen clone PROJEKT.mpr Modul.Zrodlo NowaNazwa` | kopiuje istniejący microflow pod nową nazwą |
| `python -m mxgen dump PROJEKT.mpr Modul.Nazwa` | wypisuje dokument jako JSON |
| `python -m mxgen gui` | okienko z tymi samymi operacjami |
| `python explore.py PROJEKT.mpr -o raport.txt` | szczegółowy raport o formacie projektu, do diagnozy |

## Czego to narzędzie nie gwarantuje

Python sprawdza spójność plików (rejestr jednostek, hashe, identyfikatory, wskaźniki, kształt BSON)
i poprawność skryptu względem modelu (nazwy encji, atrybutów, zmiennych, parametrów). **Nie zna reguł
modelu Mendixa**: błędy typu „zły typ w wyrażeniu” pokaże dopiero Studio Pro. Stąd kolejność:
kopia → Studio Pro → zapis → Studio Pro → ewentualnie `undo`.

## Zasady bezpieczeństwa

- Najpierw prywatny projekt testowy. Na projekt firmowy dopiero po akceptacji lidera i IT.
- Zapis do oryginału zawsze z kopią zapasową i po czystej kontroli spójności na kopii.
- Studio Pro musi być zamknięte podczas `apply` i `undo`; narzędzie odmawia, gdy widzi plik blokady albo proces Studio Pro.
- Tylko dodajemy nowe jednostki. Istniejących microflowów narzędzie nie zmienia.
- Szablony naucz na projekcie w **tej samej wersji** Studio Pro co projekt docelowy; inna wersja = odmowa.

## Co jest w repo

| Ścieżka | Zawartość |
|---|---|
| [`docs/wzorce.md`](docs/wzorce.md) | projekt testowy i wzorcowe microflowy do wyklikania |
| [`docs/skrypt.md`](docs/skrypt.md) | składnia skryptu `.mxs` |
| [`docs/PLAN.md`](docs/PLAN.md) | plan projektu i stan etapów |
| [`docs/format.md`](docs/format.md) | co wiemy o formacie MPR v2 i skąd |
| `mxgen/` | pakiet: odczyt projektu, parser, walidacja, szablony, builder, zapis, CLI, okienko |
| `examples/` | przykładowy skrypt |
| `tests/` | testy pytest; działają bez Mendixa na syntetycznym projekcie |
| `local/` | powstaje u Ciebie: szablony, kopie robocze, kopie zapasowe (poza Gitem) |
