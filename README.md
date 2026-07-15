<div align="center">

# 🛫 HOLD SHORT

**Darmowy, offline trener łączności radiowej pilot–ATC (PL / EN, frazeologia ICAO VFR).**

*A free, fully-offline desktop trainer for pilot–ATC radio phraseology.*

Mów głosem do mikrofonu → aplikacja rozpoznaje mowę → ocenia readback →
odpowiada głosem kontrolera zgodnie z fazą lotu.

</div>

---

## Dlaczego

Nauka frazeologii radiowej z podręcznika jest sucha, a realnego mikrofonu boimy się
najbardziej. **HOLD SHORT** pozwala ćwiczyć całą sekwencję lotu VFR — od zgody
u *Delivery*, przez kołowanie i start, po *Informację (FIS)* — mówiąc na głos,
z natychmiastową oceną i głosową odpowiedzią „kontrolera". Wszystko **lokalnie,
za darmo, bez żadnych płatnych API i bez wysyłania czegokolwiek do sieci**.

## Jak to działa

| Warstwa | Technologia |
|---|---|
| Interfejs | **CustomTkinter** (nowoczesny, ciemny) |
| Rozpoznawanie mowy | **faster-whisper** (`medium`, int8) — lokalnie, offline, dokładne dla liczb i znaków wywoławczych |
| Głos kontrolera | systemowe głosy Windows (**SAPI**: Paulina PL / Zira EN) |
| Ocena readbacku | deterministyczny **silnik regułowy** (`atc_engine.py`) — liczby bezpieczeństwa weryfikowane zawsze |
| Kontroler-instruktor (opcjonalnie) | lokalny LLM przez **Ollamę** (`qwen2.5:7b-instruct`) |

Agenta „uczymy" bez trenowania modelu: **system prompt + kontekst stanu lotu +
przykłady frazeologii (few-shot) + wymuszony JSON**. Gdy Ollamy brak — aplikacja
automatycznie działa na samym silniku regułowym.

## Szybki start (ze źródeł)

```bat
setup.bat      :: tworzy .venv, instaluje zależności, pobiera model Whisper
run.bat        :: uruchamia aplikację  (albo: python atc_desktop.py)
```

Wymaga **Pythona 3.10+** („Add Python to PATH" przy instalacji).
Aby zbudować samodzielny `.exe` (folder `dist\HOLD-SHORT\`):

```bat
build_exe.bat
```

### Baza frazeologii (wymagana do działania)

Aplikacja czyta plik **`frazeologia.md`** — bazę przykładów (few-shot dla agenta).
**Nie jest ona częścią repozytorium** (materiał autorski). Utwórz własną:

```bat
copy frazeologia.example.md frazeologia.md
```

…a potem uzupełnij ją własnymi przykładami (patrz format w `frazeologia.example.md`)
lub rozbuduj automatycznie z nagrań (niżej). Używaj tylko materiałów, do których masz prawa.

## Kontroler AI (opcjonalnie)

Włącz przełącznik **„Kontroler AI"** w panelu po prawej. Wymaga Ollamy + modelu:

```bat
setup_ai.bat      :: instaluje Ollamę i pobiera qwen2.5:7b-instruct
```

## Rozbudowa bazy z nagrań (audio → tekst)

Realne rozmowy VFR są zwykle w formie **audio** — możesz je zamienić w wiedzę agenta:

- **Z linku (najprościej):** `import_link.bat`, wklej link (YouTube / LiveATC…) i Enter —
  program sam pobierze audio (`yt-dlp`) i zrobi resztę.
- **Z plików:** wrzuć pliki (mp3 / wav / m4a / ogg) do `nagrania\` i uruchom `import_audio.bat`.

Pipeline (w 100% lokalnie): audio → **Whisper** (transkrypcja) → **Ollama**
(podział na role `Pilot:` / `Kontroler:` + tytuł) → **filtr jakości** (odrzuca
halucynacje typu „Thank you", „Napisy…") → dopisanie sekcji do `frazeologia.md`.
Agent korzysta z nowej wiedzy od razu, bez przebudowy. Wersja angielska:
`import_link.bat --en`. Szczegóły: `nagrania\CZYTAJ_MNIE.txt`.

## Tryby treningu

- **A — Lekcja** (liniowo): Delivery → Wieża → start → radar → Informacja (FIS).
  Każdy krok wymaga poprawnego **readbacku** liczb bezpieczeństwa.
  Scenariusze: *Pełny lot* / *Krąg VFR*.
- **B — Swobodna rozmowa** (FIS): pozycja, pogoda, ruch, zmiana wysokości/trasy,
  zamknięcie planu — w dowolnej kolejności (rozpoznawanie intencji lub agent AI).

## Struktura repozytorium

| Plik | Rola |
|------|------|
| `atc_desktop.py` | UI (CustomTkinter) + Whisper STT + SAPI TTS + agent |
| `atc_engine.py` | silnik: scenariusz (Tryb A), bank intencji (Tryb B), ocena readbacku |
| `import_audio.py` | import nagrań / linków → baza frazeologii (Whisper + Ollama + filtr) |
| `frazeologia.example.md` | szablon formatu bazy (skopiuj → `frazeologia.md`) |
| `DESIGN.md` | brief projektowy — pomysł, struktura i wymagania aplikacji |
| `index.html` | wczesny prototyp przeglądarkowy (Web Speech API) — poglądowy |
| `setup.bat` / `run.bat` / `build_exe.bat` | instalacja / uruchomienie / budowa `.exe` |
| `setup_ai.bat` | instalacja Ollamy + modelu AI |
| `import_link.bat` / `import_audio.bat` | import z linku / z plików |

> **Poza repozytorium** (własność autora / dane wrażliwe / duże pliki):
> `frazeologia.md` (autorska baza), nagrania, pobierane modele Whisper/Ollama,
> `.venv/`, `dist/`, instalatory.

## Licencja

Oprogramowanie **własnościowe — wszelkie prawa zastrzeżone** (patrz `LICENSE`).
Kod jest publicznie widoczny wyłącznie w celach poglądowych/portfolio; użycie,
kopiowanie czy rozpowszechnianie wymaga pisemnej zgody autora. Autorska baza
frazeologii, brief z prawdziwymi transkryptami oraz nagrania **nie są** częścią
repozytorium ani objęte żadną licencją.

## Uwaga

Narzędzie **treningowe** z uproszczoną, poglądową frazeologią. Nie zastępuje
oficjalnego szkolenia, AIP Polska ani rzeczywistych procedur.
**Nie do rzeczywistej łączności.**
