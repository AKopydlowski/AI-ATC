# Brief projektowy — HOLD SHORT (pomysł i wymagania)

> Wersja publiczna. **Nie zawiera** autorskiego transkryptu ani nagrań —
> prawdziwy materiał referencyjny (rozmowa pilota z ATC na EPPO) jest własnością
> autora i pozostaje poza repozytorium. Poniżej opisano wyłącznie **ideę,
> strukturę i wymagania** aplikacji, z ogólnymi (placeholder) przykładami.

Ten dokument można wkleić do agenta kodującego (Claude Code, Cursor itp.) jako
brief do zbudowania aplikacji od zera.

---

## KONTEKST I CEL

Zbuduj samodzielną aplikację, która symuluje rozmowę pilota z kontrolą ruchu
lotniczego (ATC), żeby użytkownik mógł ćwiczyć głosem prawdziwą frazeologię
radiową — jak w locie VFR. Użytkownik mówi do mikrofonu, aplikacja rozpoznaje
mowę, ocenia czy transmisja zawiera właściwe elementy, i odpowiada głosem
kontrolera zgodnie z fazą lotu.

**Twardy wymóg: aplikacja musi być całkowicie darmowa.** Zero płatnych API.
Rozpoznawanie i synteza mowy działają **lokalnie** (w wersji desktopowej:
faster-whisper + Windows SAPI; w prototypie webowym: Web Speech API). Brak
wymaganego backendu i bazy danych.

---

## STRUKTURA WYWOŁAŃ (wzorzec do odwzorowania)

Aplikacja opiera się na typowej sekwencji lotu VFR w strefie kontrolowanej.
Zamiast konkretnego transkryptu, odwzoruj **abstrakcyjny przepływ** (wartości
liczbowe są parametrami generowanymi/losowanymi przez silnik):

```
[DELIVERY]   pilot podaje pozycję + ATIS + QNH, prosi o zgodę VFR i uruchomienie
             → ATC wydaje zgodę: kierunek po starcie, limit wysokości, squawk
             → pilot robi readback wszystkich elementów
             → ATC: "zapisano poprawnie", przekazuje na częstotliwość wieży

[WIEŻA — kołowanie]  pilot gotowy do kołowania
             → ATC: droga kołowania + punkt oczekiwania przed pasem
             → readback pilota

[WIEŻA — start]  pilot w punkcie oczekiwania, gotowy do odlotu
             → ATC: wiatr, pas, zezwolenie na start
             → readback pilota

[RADAR]      ATC prosi o wysokość → pilot podaje → ATC "zidentyfikowany"

[OPUSZCZENIE STREFY]  ATC kończy służbę radarową, przekazuje na FIS/Informację

[FIS — Informacja]  pilot wywołuje i czeka na odzew, potem raport pozycji
             (punkt VFR, wysokość, QNH, zamiar); ATC potwierdza kontakt,
             prosi o zgłoszenie kolejnego punktu meldunkowego
```

Wzorce, które trzeba odwzorować w silniku:
- Pilot zaczyna od nazwy stacji, potem swój znak wywoławczy, potem treść, na końcu
  znowu znak wywoławczy przy dłuższych transmisjach.
- Readback pilota musi zawierać **te same liczby/elementy**, które podał kontroler
  (squawk, QNH, kurs/kierunek, pas, wysokość, drogi kołowania) — kolejność może się
  różnić, ale elementy muszą się zgadzać.
- Zmiana częstotliwości/stanowiska (Delivery → Wieża → Informacja) jest wyraźnie
  ogłaszana przez ATC z podaniem nowej częstotliwości.
- Do służby ATC (Delivery, Wieża, Zbliżanie) nadajemy od razu pełną wiadomość;
  do służby informacyjnej (FIS / Informacja) najpierw wywołujemy i czekamy na odzew.

---

## NIE OGRANICZAJ SIĘ DO JEDNEGO SCENARIUSZA

Powyższy przepływ to **wzorzec stylu i struktury**, a nie cały zakres aplikacji.
Docelowo użytkownik ma móc ćwiczyć **pełną frazeologię**, w tym dłuższą, swobodną
rozmowę z Informacją (FIS). Zbuduj aplikację w dwóch trybach:

### Tryb A — „Lekcja" (guided, liniowy)
Scenariusz krok-po-kroku: Delivery → Wieża → start → radar → Informacja, ze sztywną
kolejnością i sprawdzaniem readbacku. Dobre dla początkujących.

### Tryb B — „Swobodna rozmowa" (free practice, intent-based)
Zamiast jednej ścieżki — **bank intencji rozpięty na kategoriach**, żeby użytkownik
mógł prowadzić dłuższą, mniej przewidywalną rozmowę (zwłaszcza z Informacją). Silnik
rozpoznaje *intencję* wypowiedzi i odpowiada kontekstowo, korzystając z aktualnego
stanu lotu (pozycja, wysokość, QNH, plan lotu, ostatnia stacja).

Kategorie frazeologii (PL i EN, gdzie EN = standard ICAO):

- **Nawiązanie łączności / radio check**
- **Delivery / zgoda na lot VFR** (ATIS, QNH, squawk, ograniczenia po starcie)
- **Ground / kołowanie** (drogi kołowania, punkt oczekiwania, zmiana stanowiska)
- **Tower / start i lądowanie** (gotowość, wiatr, zezwolenie, krąg: po starcie /
  w wietrze bocznym / na wleczeniu / na prostej, lądowanie, opuszczenie pasa)
- **Radar / identyfikacja** (zgłoszenie wysokości, wektorowanie, zmiana kursu)
- **FIS / Informacja — kluczowy obszar do rozbudowania**: raport pozycji, prośba
  o pogodę, informacja o ruchu, zmiana poziomu/trasy, zamknięcie planu, zgłoszenie
  kolejnego punktu meldunkowego, pytanie o lotnisko docelowe/zapasowe, pożegnanie
- **Frazy proceduralne**: „powtórz", „czekaj", „nie mogę wykonać", „potwierdź",
  zmiana częstotliwości, korekta błędnego readbacku
- **Frazeologia awaryjna — wyłącznie edukacyjnie**: PAN PAN / MAYDAY jako osobny,
  wyraźnie oznaczony moduł „wiedza", bez symulowania pełnej sytuacji awaryjnej jako
  grywalnego scenariusza

Zaprojektuj to jako rozszerzalną strukturę danych
(`{kategoria, stacja, przykładowe_frazy_PL, przykładowe_frazy_EN, generator_odpowiedzi}`),
żeby dopisywać kolejne intencje bez przepisywania silnika.

---

## WYMAGANIA FUNKCJONALNE

1. **Konfiguracja lotu**: znak wywoławczy (np. `SP-XYZ`), język (PL / EN ICAO / oba),
   scenariusz („Krąg VFR" / „Pełny lot"), lotnisko (domyślne + możliwość dodania
   kolejnych zestawów danych: częstotliwości, punkty VFR, pas).
2. **Silnik scenariusza (state machine)**: kroki ze stanowiskiem ATC, oczekiwaną
   intencją, wzorcem poprawnej transmisji i generatorem odpowiedzi z losowymi/
   kontekstowymi parametrami. Po każdej instrukcji wymagany **readback** —
   sprawdzana zgodność cyfr (squawk, QNH, pas, wysokość), nie tylko słów kluczowych.
   Rozróżnienie ATC (nadajemy od razu) vs FIS (wywołanie → odzew → treść).
3. **Rozpoznawanie mowy (STT)**: PTT, transkrypcja, normalizacja tekstu (diakrytyki,
   wielkość liter, interpunkcja), żeby drobne błędy nie blokowały postępu.
4. **Synteza mowy (TTS)**: odpowiedzi ATC czytane głosem dopasowanym do języka.
5. **Ocena i feedback**: poprawny readback → kolejny krok; brak elementu → ATC prosi
   konkretnie o brakującą wartość (np. „potwierdź kod squawk"). Panel postępu lotu
   (flight strips), panel przyrządów (częstotliwość, squawk, QNH, wiatr, pas),
   rozwijana podpowiedź frazeologii.
6. **Tryb bez mikrofonu**: pole tekstowe jako pełny fallback — aplikacja działa
   dla każdego.
7. **Podsumowanie lotu**: ile transmisji za pierwszym razem / ile z powtórką,
   restart z nowymi parametrami.

## WYMAGANIA NIEFUNKCJONALNE

- Zero kosztów: brak płatnych API, kluczy i wymaganego backendu.
- Pełny fallback tekstowy.
- Brak zapisywania danych osobowych.
- Kod czytelny, bez zależności wymagających płatnych bibliotek.

---

## INTEGRACJA Z OLLAMA (lokalny LLM — ocena i swobodna rozmowa)

Opcjonalna warstwa z lokalnym modelem przez [Ollama](https://ollama.com)
(`http://localhost:11434/api/chat`), żeby ocena nie była binarna — model poprawia
użytkownika **jak instruktor**, zauważa drobne błędy, tłumaczy i podpowiada poprawną
wersję. Nadal w 100% darmowe (lokalnie, bez kluczy), z automatycznym fallbackiem do
silnika regułowego, gdy Ollama nie działa.

**Dobór modelu** (pole edytowalne w ustawieniach — dostępność w bibliotece Ollama
się zmienia):
- PL, najwyższa jakość: `SpeakLeash/bielik-11b-v2.3-instruct`
- PL, lżejszy: `SpeakLeash/bielik-7b-instruct`
- PL + EN, mocny format JSON: `qwen2.5:7b-instruct`

**Zasada: rozróżniaj błędy krytyczne od stylistycznych.** Dwuwarstwowa ocena:
1. **Deterministyczna (bez LLM)** — zawsze sprawdza, czy krytyczne liczby
   (squawk/QNH/pas/wysokość/częstotliwość) padły i się zgadzają. Twardy warunek.
2. **LLM (Ollama)** — ocenia styl, kompletność i kolejność, generuje ludzki,
   korygujący feedback; nie blokuje postępu za drobne niedociągnięcia stylistyczne.

### Przykładowy system prompt (do dostosowania)

```
Jesteś kontrolerem ruchu lotniczego na stanowisku {stacja} lotniska {lotnisko}
oraz cierpliwym instruktorem szkolącym pilota-ucznia w łączności radiowej.
Użytkownik nada transmisję rozpoznaną przez STT (może zawierać drobne błędy).

Stan lotu: {json — pozycja, wysokość, QNH, squawk, pas, ostatnia stacja}
Oczekiwana treść transmisji na tym etapie: {opis intencji}

Zwróć WYŁĄCZNIE JSON:
{
  "ocena": "poprawna" | "drobny_blad" | "brak_kluczowego_elementu" | "niezrozumiala",
  "brakujace_elementy": ["..."],
  "informacja_zwrotna_dla_pilota": "krótkie, konkretne wskazanie co poprawić, tonem życzliwego instruktora",
  "odpowiedz_kontrolera": "naturalna odpowiedź stacji, zgodna z frazeologią i stanem lotu"
}

Zasady:
- Brak liczby bezpieczeństwa (squawk/QNH/pas/wysokość) → "brak_kluczowego_elementu",
  kontroler prosi konkretnie o tę wartość.
- Drobne niedociągnięcia stylistyczne → "drobny_blad", rozmowa toczy się dalej.
- Nigdy nie wymyślaj wartości liczbowych spoza podanego stanu lotu.
```

Zaimplementuj wywołanie do `http://localhost:11434/api/chat` z system promptem i
transkrypcją pilota jako `user`, sparsuj JSON (z fallbackiem do silnika regułowego
przy błędzie parsowania) i zaktualizuj UI oraz głos kontrolera.

---

## UWAGA DO UMIESZCZENIA W APLIKACJI

Czytelny disclaimer: to narzędzie treningowe, uproszczona frazeologia poglądowa —
nie zastępuje oficjalnego szkolenia, AIP Polska ani prawdziwych procedur.
