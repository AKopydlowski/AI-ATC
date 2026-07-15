# Baza frazeologii — SZABLON / EXAMPLE

> To jest **przykładowy szablon formatu**, a nie prawdziwa baza.
> Skopiuj ten plik jako `frazeologia.md` i wypełnij własnymi przykładami
> (do których masz prawa), albo rozbuduj go automatycznie z nagrań przez
> `import_link.bat` / `import_audio.bat`.
>
> **Format, którego wymaga aplikacja:**
> - sekcja zaczyna się od nagłówka `## NAZWA_SEKCJI`,
> - każda linia dialogu zaczyna się od `Pilot:` albo `Kontroler:`,
> - reszta linii (komentarze, puste) jest ignorowana przez parser.
>
> Nazwy sekcji sterują doborem przykładów (few-shot) dla stanowiska:
> `DELIVERY...`, `KOLOWANIE/START/KRAG/PO/VFR...` (wieża), `FIS.../VFR...` (informacja).

## DELIVERY — ZGODA VFR (przykład ogólny)

Pilot: Ground, dzień dobry, SP-XYZ; Na płycie, informacja Alfa, QNH 1013; Gotowy do zapisania zgody.
Kontroler: SP-XYZ, dzień dobry; Informacja Alfa aktualna, QNH 1013. Zezwalam na lot VFR w strefie. Po odlocie z pasa 10 w lewo, 1500 stóp lub niżej, squawk 4321.
Pilot: Zezwalasz na lot VFR w strefie; Po odlocie z pasa 10 w lewo, 1500 stóp lub niżej, squawk 4321; SP-XYZ.
Kontroler: SP-XYZ, zapisano poprawnie. Po instrukcje kołowania zgłoś się na wieżę 118.500.

## KOLOWANIE — DO PUNKTU OCZEKIWANIA (przykład ogólny)

Pilot: Wieża, dzień dobry, SP-XYZ; Gotowy do kołowania.
Kontroler: SP-XYZ, kołuj drogą Alfa do punktu oczekiwania przed pasem 10.
Pilot: Kołuję Alfa do punktu oczekiwania przed pasem 10, SP-XYZ.

## START — ZGODA NA START (przykład ogólny)

Pilot: SP-XYZ, gotowy do odlotu, pas 10.
Kontroler: SP-XYZ, wiatr 090 stopni 5 węzłów, pas 10, zezwalam na start.
Pilot: Pas 10, zezwalasz na start, SP-XYZ.

## FIS — ZGŁOSZENIE POZYCJI (przykład ogólny)

Pilot: Informacja, SP-XYZ, dzień dobry.
Kontroler: SP-XYZ, Informacja, dzień dobry, proszę pozycję i zamiary.
Pilot: SP-XYZ, 10 km na północ od lotniska, 2000 stóp, VFR do EPXX.
Kontroler: SP-XYZ, zrozumiałem, QNH 1013, ruch nieznany.
