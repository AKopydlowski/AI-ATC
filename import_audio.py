"""
HOLD SHORT - importer nagran audio do bazy frazeologii.

Zamienia realne nagrania lacznosci VFR (mp3/wav/m4a/ogg) na tekst i dopisuje
je do frazeologia.md w formacie Pilot:/Kontroler:, ktory czyta agent AI.

Jak dziala (wszystko lokalnie, za darmo):
  1. Whisper (ten sam model co w aplikacji) transkrybuje nagranie.
  2. Ollama (lokalny LLM) dzieli transkrypcje na role Pilot/Kontroler
     i nadaje tytul sekcji. Gdy Ollamy brak - prosty podzial slownikowy.
  3. Wynik dopisany do frazeologia.md jako nowa sekcja "## VFR - ...".

Uzycie:
  A) Z LINKU (YouTube/LiveATC): uruchom import_link.bat i wklej link -
     program sam pobierze audio, przetranskrybuje i doda do bazy.
     Albo:  python import_audio.py https://youtu.be/XXXX
  B) Z PLIKOW: wrzuc pliki audio do folderu nagrania\ i uruchom import_audio.bat.
  Potem otworz aplikacje - agent od razu korzysta z nowych przykladow.

Opcje:
  python import_audio.py [link | plik | folder ...]  # domyslnie folder nagrania\
  python import_audio.py                             # bez argumentow: zapyta o link
  python import_audio.py --en                        # nagrania po angielsku
  python import_audio.py --model small               # szybszy/mniej dokladny Whisper

Filtr jakosci: linie-smiec i typowe halucynacje Whispera (np. "Thank you",
"Napisy...") sa automatycznie odrzucane - do bazy trafiaja tylko sensowne wymiany.
"""
import os
import re
import sys
import json
import shutil
import urllib.request

APP_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(APP_DIR, "models")
WHISPER_DIR = os.path.join(MODELS_DIR, "whisper")
AUDIO_DIR = os.path.join(APP_DIR, "nagrania")
DONE_FILE = os.path.join(AUDIO_DIR, "_zaimportowane.txt")
PHRASE_FILE = os.path.join(APP_DIR, "frazeologia.md")
# Kopia bazy obok zbudowanego .exe (jesli istnieje) - trzymamy ja zsynchronizowana,
# zeby zbudowana aplikacja tez widziala zaimportowane nagrania.
BUILT_PHRASE = os.path.join(APP_DIR, "dist", "HOLD-SHORT", "frazeologia.md")
AUDIO_EXT = (".mp3", ".wav", ".m4a", ".ogg", ".flac", ".aac", ".wma", ".mp4",
             ".webm", ".opus")   # webm/opus - typowe formaty strumienia z YouTube
OLLAMA_MODEL = "qwen2.5:7b-instruct"

# Heurystyka awaryjna (bez LLM): rozroznienie mowcy po slowach-kluczach.
# Kontroler wydaje instrukcje/zgody (tryb rozkazujacy); pilot zglasza i powtarza (readback).
CTRL_WORDS = (r"zezwalam", r"koluj\b", r"kołuj\b", r"zatwierdzam", r"zglos\b", r"zgłoś\b",
              r"zglos sie", r"utrzymuj", r"skrec\b", r"skręć\b", r"wznos\b", r"zniz\b", r"zniżaj",
              r"zatrzymaj\b", r"ustap\b", r"ustąp\b", r"wstrzymaj", r"nie wyzej", r"nie wyżej",
              r"numer \w+", r"radar kontakt", r"identyfikacja", r"squawk", r"cleared", r"taxi\b",
              r"runway", r"report\b", r"hold\b", r"line up", r"descend", r"climb", r"maintain")
PILOT_WORDS = (r"zezwalasz", r"koluj[eę]", r"kołuj[eę]", r"zglosze", r"zgłoszę", r"powtarzam",
               r"przyj[ae]?łem", r"przyjmuj[eę]", r"gotow[yi]", r"gotów", r"na wleczeniu",
               r"downwind", r"na prostej", r"final", r"prosze o", r"proszę o", r"na plycie",
               r"na płycie", r"do ladowania", r"do lądowania", r"do zapisania", r"na pokladzie")

# Deterministyczne prostowanie liczb w tekscie po transkrypcji.
# "dwa osiem" bywa rozpoznane jako "2.8" - laczymy cyfry pojedyncze (pas/squawk/wysokosc),
# ale NIE ruszamy czestotliwosci typu "119.980" (cyfra przed kropka jest w wiekszej liczbie).
_DEC = re.compile(r"(?<!\d)(\d)\.(\d)(?!\d)")
# Kandydat na polski znak wywolawczy: SP + 2-4 litery, tylko z lacznikiem/kropka
# miedzy znakami (NIE spacja - spacja moze byc granica slow): "SP-SMF", "SPS-MF",
# "SPSMF", "S.P.S.M.F". Formy ze spacjami zostawiamy Ollamie.
_CALL = re.compile(r"\bS[.\-]?P[.\-]?[A-Za-z](?:[.\-]?[A-Za-z]){1,3}\b", re.I)


def _fix_call(m):
    raw = m.group(0)
    letters = re.sub(r"[^A-Za-z]", "", raw).upper()      # np. "SPSMF"
    upper = sum(1 for c in raw if c.isupper())
    # Reformatuj tylko gdy to naprawde wyglada na znak (ma lacznik albo >=3 wielkie litery),
    # by nie psuc zwyklych slow ("spokojnie", "spis").
    if 4 <= len(letters) <= 6 and ("-" in raw or upper >= 3):
        return "SP-" + letters[2:]
    return raw


def normalize_line(s):
    """Bezpieczne, deterministyczne prostowanie liczb i formatu znaku w jednej linii."""
    s = _DEC.sub(r"\1\2", s)
    s = _CALL.sub(_fix_call, s)
    return re.sub(r"\s{2,}", " ", s).strip()


# ------------------------------------------------------------ filtr jakosci
# Whisper na ciszy/muzyce/szumie potrafi "halucynowac" typowe napisy z YouTube.
# Te linie to smiec - nie moga trafic do bazy frazeologii.
_JUNK_EXACT = {"you", "bye", "thanks", "thank you", "dziekuje", "dzieki", "napisy",
               "subtitles", "the", "yeah", "okay", "ok", "mhm", "hmm", "."}
_JUNK_SUB = ("thanks for watching", "thank you for watching", "please subscribe",
             "subscribe to", "like and subscribe", "amara.org", "www.", "http",
             "napisy stworzone", "napisy: ", "dziekuje za uwage", "zapraszam do",
             "see you next", "do zobaczenia w nast")
# Slowa-klucze lotnicze (PL + EN + alfabet ICAO) - obecnosc = linia ma sens.
AVIA_WORDS = {
    "koluj", "koluje", "koluję", "kołuj", "pas", "runway", "taxi", "taxiway",
    "zezwalam", "zezwalasz", "cleared", "clear", "squawk", "qnh", "qfe", "wiatr", "wind",
    "wysokosc", "wysokość", "altitude", "feet", "stop", "stopy", "final", "finalna",
    "downwind", "base", "krag", "krąg", "strefa", "informacja", "information", "info",
    "wieza", "wieża", "tower", "ground", "delivery", "radar", "kontakt", "contact",
    "ladowanie", "lądowania", "landing", "land", "start", "startu", "takeoff", "departure",
    "hold", "holding", "report", "zglos", "zgłoś", "traffic", "ruch", "poznan",
    " lawica", "ławica", "vfr", "ifr", "atis", "transition", "przejsciowy", "identyfikacja",
    "approach", "podejscie", "podejście", "roger", "wilco", "affirm", "negative", "standby",
    "gotowy", "gotow", "prosze", "proszę", "level", "poziom", "heading", "kurs", "climb",
    "descend", "wznos", "zniz", "zniż", "maintain", "utrzymuj", "runway", "backtrack",
    # alfabet ICAO
    "alfa", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel", "india",
    "juliett", "kilo", "lima", "mike", "november", "oscar", "papa", "quebec", "romeo",
    "sierra", "tango", "uniform", "victor", "whiskey", "zulu", "xray", "yankee",
}


def quality_ok(text):
    """Czy linia to sensowna korespondencja, a nie smiec/halucynacja Whispera?

    Przepuszcza linie z: cyfra, znak wywolawczy (SP-), slowo lotnicze, albo >=4 slowa.
    Odrzuca krotkie halucynacje ('Thank you', 'Napisy...') i puste/jednownyrazowe szumy."""
    low = text.lower().strip(" .,-!?…")
    if len(low) < 3:
        return False
    if low in _JUNK_EXACT:
        return False
    for j in _JUNK_SUB:
        if j in low:
            return False
    words = re.findall(r"\w+", low, re.UNICODE)
    if not words:
        return False
    has_digit = any(c.isdigit() for c in text)
    has_call = bool(_CALL.search(text)) or "sp-" in low
    has_avia = any(w in AVIA_WORDS for w in words) or any(k in low for k in AVIA_WORDS if " " in k)
    if has_digit or has_call or has_avia:
        return True
    # Brak jakiegokolwiek sygnalu lotniczego - przyjmij tylko dluzsze wypowiedzi.
    return len(words) >= 4


def log(msg):
    print(msg, flush=True)


# ------------------------------------------------------------ Whisper
def load_whisper(size):
    try:
        import truststore
        truststore.inject_into_ssl()
    except Exception:
        pass
    from faster_whisper import WhisperModel
    os.makedirs(WHISPER_DIR, exist_ok=True)
    # Cap watkow CPU na 8 - uzycie wszystkich watkow logicznych (np. 22) powoduje
    # thrashing i kilkukrotne spowolnienie; 8 daje najlepszy czas (patrz atc_desktop).
    threads = min(8, os.cpu_count() or 4)
    log(f"[1/3] Laduje model Whisper '{size}' (offline, pierwszy raz moze pobierac)...")
    return WhisperModel(size, device="cpu", compute_type="int8",
                        download_root=WHISPER_DIR, cpu_threads=threads)


def transcribe(model, path, lang):
    nato = ("Alfa Bravo Charlie Delta Echo Foxtrot Golf Hotel India Juliett Kilo Lima "
            "Mike November Oscar Papa Quebec Romeo Sierra Tango Uniform Victor Whiskey Zulu")
    prompt = (f"Lacznosc lotnicza ATC VFR. Alfabet ICAO: {nato}. "
              "Zwroty: koluj, punkt oczekiwania przed pasem, zezwalam startowac, "
              "zezwalam ladowac, squawk, QNH, pas, zglos wysokosc, informacja, "
              "strefa kontrolowana, wlot VFR, krag nadlotniskowy.")
    segs, _ = model.transcribe(path, language=lang, initial_prompt=prompt,
                               beam_size=5, vad_filter=True, condition_on_previous_text=False)
    lines = [s.text.strip() for s in segs if s.text and s.text.strip()]
    return lines


# ------------------------------------------------------------ pobieranie z linku (YouTube itp.)
def is_url(s):
    return s.lower().startswith(("http://", "https://", "www."))


def download_audio(url):
    """Pobiera sciezke audio z linku (YouTube, LiveATC, itp.) do folderu nagrania\\.

    Pobiera surowy strumien 'bestaudio' (webm/m4a/opus) BEZ konwersji - nie wymaga
    ffmpeg, bo Whisper (PyAV) dekoduje te formaty bezposrednio. Zwraca sciezke pliku."""
    try:
        import truststore
        truststore.inject_into_ssl()
    except Exception:
        pass
    try:
        from yt_dlp import YoutubeDL
    except ImportError:
        log("    BLAD: brak yt-dlp. Zainstaluj:  pip install yt-dlp")
        return None
    if url.lower().startswith("www."):
        url = "https://" + url
    os.makedirs(AUDIO_DIR, exist_ok=True)
    opts = {
        "format": "bestaudio/best",
        "outtmpl": os.path.join(AUDIO_DIR, "%(title).70s-%(id)s.%(ext)s"),
        "restrictfilenames": True,   # bezpieczne nazwy plikow (bez spacji/znakow spec.)
        "noplaylist": True,          # pojedyncze nagranie, nie cala playlista
        "quiet": True,
        "no_warnings": True,
        "nocheckcertificate": True,  # truststore juz zweryfikowal; unikamy podwojnych bledow SSL
        "postprocessors": [],        # bez konwersji - Whisper zdekoduje surowy strumien
    }
    try:
        log(f"    pobieram audio z linku...")
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
            path = ydl.prepare_filename(info)
        if not os.path.isfile(path):
            # yt-dlp mogl zapisac z inna koncowka - znajdz plik po ID
            vid = info.get("id", "")
            for n in os.listdir(AUDIO_DIR):
                if vid and vid in n and n.lower().endswith(AUDIO_EXT):
                    path = os.path.join(AUDIO_DIR, n)
                    break
        if os.path.isfile(path):
            log(f"    pobrano: {os.path.basename(path)}")
            return path
        log("    BLAD: pobrano, ale nie znaleziono pliku audio.")
        return None
    except Exception as ex:
        log(f"    BLAD pobierania z linku: {ex}")
        return None


# ------------------------------------------------------------ Ollama (podzial rol)
def ollama_available():
    try:
        req = urllib.request.Request("http://localhost:11434/api/tags")
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


def ollama_split(raw_lines, lang):
    """Poprosi lokalny LLM o podzial transkrypcji na Pilot:/Kontroler: + tytul."""
    text = "\n".join(raw_lines)
    sys_p = (
        "Jestes ekspertem lacznosci lotniczej. Dostajesz surowa transkrypcje realnej "
        "korespondencji radiowej VFR (moze zawierac bledy rozpoznawania mowy). "
        "Twoje zadanie:\n"
        "1. Podziel tresc na kolejne wypowiedzi i przypisz kazdej role: 'Pilot' albo 'Kontroler'.\n"
        "   KTO MOWI - rozpoznawaj po roli, nie po kolejnosci:\n"
        "   * KONTROLER wydaje instrukcje i zgody w trybie rozkazujacym: 'koluj', 'zezwalam', "
        "'zglos', 'numer 1', podaje QNH/squawk/wiatr/pas, 'wiatr 270 stopni'.\n"
        "   * PILOT wywoluje stacje i przedstawia sie znakiem, zglasza pozycje/gotowosc "
        "('gotowy do...', 'na wleczeniu', 'prosze o...') oraz POWTARZA instrukcje (readback: "
        "'koluje...', 'zezwalasz...'). Wypowiedz pilota zwykle KONCZY sie znakiem wywolawczym.\n"
        "   Zwykle pilot wywoluje jako pierwszy, potem role sie wymieniaja.\n"
        "2. Delikatnie popraw oczywiste bledy transkrypcji (znaki wywolawcze, liczby, nazwy stacji), "
        "NIE zmyslaj tresci ktorej nie ma.\n"
        "3. UJEDNOLIC znak wywolawczy: wybierz JEDNA poprawna forme (polskie znaki maja postac "
        "SP-XXX, np. SP-SMF) i uzyj jej identycznie we wszystkich liniach; popraw warianty z bledow "
        "rozpoznawania (np. 'SPS-MF', 'SP S MF', 'S P S M F' -> 'SP-SMF').\n"
        "4. LICZBY: pas, squawk i wysokosc zapisuj jako grupy cyfr BEZ kropki dziesietnej "
        "(pas 28 - nie '2.8'; squawk 7000; wysokosc 1500 stop). Czestotliwosci zostaw z kropka "
        "(np. 119.980). QNH to 4 cyfry (np. 1015).\n"
        "5. Nadaj krotki tytul sekcji opisujacy faze lotu (np. 'Wlot do strefy', 'Krag nadlotniskowy', "
        "'Informacja o ruchu', 'Kolowanie i start').\n"
        "PRZYKLAD:\n"
        "Wejscie: 'Poznan Wieza SP-SMF gotowy do kolowania / SP-SMF koluj Golf Alfa'\n"
        "Wyjscie: Pilot='Poznan Wieza, SP-SMF, gotowy do kolowania', "
        "Kontroler='SP-SMF, koluj Golf Alfa'.\n"
        "Zwroc WYLACZNIE JSON:\n"
        '{"tytul":"...", "linie":[{"kto":"Pilot|Kontroler","tekst":"..."}]}')
    if lang == "en":
        sys_p = sys_p.replace("po polsku", "in English")
    try:
        payload = {"model": OLLAMA_MODEL, "stream": False, "format": "json",
                   "options": {"temperature": 0.2},
                   "messages": [{"role": "system", "content": sys_p},
                                {"role": "user", "content": text}]}
        req = urllib.request.Request("http://localhost:11434/api/chat",
                                     data=json.dumps(payload).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=180) as r:
            data = json.loads(r.read().decode("utf-8"))
        obj = json.loads(data.get("message", {}).get("content", ""))
        linie = obj.get("linie", [])
        out = []
        for it in linie:
            kto = "Kontroler" if str(it.get("kto", "")).lower().startswith(("k", "c")) else "Pilot"
            txt = str(it.get("tekst", "")).strip()
            if txt:
                out.append((kto, txt))
        return obj.get("tytul", "").strip(), out
    except Exception as ex:
        log(f"    (Ollama niedostepna/blad: {ex} - uzywam podzialu slownikowego)")
        return "", []


def heuristic_split(raw_lines):
    """Podzial awaryjny bez LLM: rola wg wagi slow-kluczy, remis -> naprzemiennie.

    Pierwsza wypowiedz zwykle nalezy do pilota (wywoluje stacje)."""
    out = []
    last = "Pilot"  # po pilocie spodziewamy sie kontrolera itd.
    for i, ln in enumerate(raw_lines):
        low = ln.lower()
        pilot = sum(1 for w in PILOT_WORDS if re.search(w, low))
        ctrl = sum(1 for w in CTRL_WORDS if re.search(w, low))
        if pilot > ctrl:
            kto = "Pilot"
        elif ctrl > pilot:
            kto = "Kontroler"
        elif i == 0:
            kto = "Pilot"
        else:
            kto = "Kontroler" if last == "Pilot" else "Pilot"
        out.append((kto, ln))
        last = kto
    return out


# ------------------------------------------------------------ zapis
def load_done():
    if not os.path.isfile(DONE_FILE):
        return set()
    with open(DONE_FILE, encoding="utf-8") as f:
        return {ln.strip() for ln in f if ln.strip()}


def mark_done(name):
    with open(DONE_FILE, "a", encoding="utf-8") as f:
        f.write(name + "\n")


def slug_title(title, fallback):
    t = (title or "").strip().upper()
    t = re.sub(r"[^A-Z0-9ĄĆĘŁŃÓŚŹŻ \-]", "", t)
    return t or fallback


def append_section(title, pairs, source):
    if not pairs:
        return False
    head = f"\n## VFR - {title}  (import: {source})\n"
    body = "".join(f"{kto}: {txt}\n" for kto, txt in pairs)
    with open(PHRASE_FILE, "a", encoding="utf-8") as f:
        f.write(head + body)
    return True


# ------------------------------------------------------------ main
def gather_files(args):
    paths = []
    for a in args:
        if os.path.isdir(a):
            for n in sorted(os.listdir(a)):
                if n.lower().endswith(AUDIO_EXT):
                    paths.append(os.path.join(a, n))
        elif os.path.isfile(a) and a.lower().endswith(AUDIO_EXT):
            paths.append(a)
    return paths


def process_one(model, path, lang, use_llm):
    """Transkrypcja -> podzial rol -> korekta liczb -> FILTR JAKOSCI. Zwraca (title, pairs)."""
    name = os.path.basename(path)
    try:
        raw = transcribe(model, path, lang)
    except Exception as ex:
        log(f"      BLAD transkrypcji: {ex}")
        return None, []
    if not raw:
        log("      (cisza / nic nie rozpoznano - pomijam)")
        return None, []

    title, pairs = ("", [])
    if use_llm:
        title, pairs = ollama_split(raw, lang)
    if not pairs:
        pairs = heuristic_split(raw)
    # Deterministyczna korekta liczb/znaku - dziala takze bez LLM (siatka bezpieczenstwa).
    pairs = [(kto, normalize_line(txt)) for kto, txt in pairs if normalize_line(txt)]
    # Filtr jakosci - wyrzuc smiec/halucynacje, by do bazy trafily tylko sensowne linie.
    before = len(pairs)
    pairs = [(kto, txt) for kto, txt in pairs if quality_ok(txt)]
    dropped = before - len(pairs)
    if dropped:
        log(f"      (filtr jakosci odrzucil {dropped} z {before} linii)")
    title = slug_title(title, os.path.splitext(name)[0].upper())
    return title, pairs


def ask_links():
    """Interaktywnie: uzytkownik wkleja linki (YouTube itp.), pusta linia konczy."""
    if not sys.stdin or not sys.stdin.isatty():
        return []
    log("")
    log("Wklej link do nagrania (YouTube, LiveATC, itp.) i nacisnij Enter.")
    log("Mozesz wkleic kilka - kazdy w nowej linii. Pusta linia = zacznij / pomin.")
    urls = []
    while True:
        try:
            line = input("  link> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line:
            break
        if is_url(line):
            urls.append(line)
        else:
            log("    (to nie wyglada na link http/https - pomijam)")
    return urls


def main():
    argv = sys.argv[1:]
    lang = "pl"
    size = "medium"
    if "--en" in argv:
        lang = "en"; argv.remove("--en")
    if "--model" in argv:
        i = argv.index("--model"); size = argv[i + 1]; del argv[i:i + 2]

    # Rozdziel argumenty na linki (URL) i sciezki plikow/folderow.
    urls = [a for a in argv if is_url(a)]
    file_args = [a for a in argv if not is_url(a)]

    os.makedirs(AUDIO_DIR, exist_ok=True)
    files = gather_files(file_args if file_args else [AUDIO_DIR])

    # Brak jakichkolwiek zrodel podanych z linii polecen -> zapytaj o link interaktywnie.
    if not urls and not file_args and not files:
        urls = ask_links()

    if not urls and not files:
        log("Brak plikow audio i linkow.")
        log(f"Wrzuc nagrania (mp3/wav/m4a/ogg) do folderu:\n  {AUDIO_DIR}")
        log("...albo wklej link, np.:  import_audio.bat https://youtu.be/XXXX")
        log("Zrodla: LiveATC.net (archiwa), nasluchy VFR z YouTube, wlasne nagrania.")
        log("Uzywaj tylko materialow, do ktorych masz prawo.")
        return

    model = load_whisper(size)
    use_llm = ollama_available()
    log(f"[2/3] Podzial rol: {'Ollama (' + OLLAMA_MODEL + ')' if use_llm else 'slownikowy (bez LLM)'}")

    added = 0

    # 1) Najpierw pobierz i przetworz linki (pobrane pliki laduja w nagrania\).
    for u in urls:
        log(f"\n  link: {u}")
        path = download_audio(u)
        if not path:
            continue
        name = os.path.basename(path)
        if name in load_done():
            log("      (to nagranie juz zaimportowano - pomijam)")
            continue
        log(f"      {name} - transkrypcja...")
        title, pairs = process_one(model, path, lang, use_llm)
        if pairs and append_section(title, pairs, name):
            added += 1
            log(f"      + dopisano sekcje '## VFR - {title}' ({len(pairs)} linii)")
        mark_done(name)

    # 2) Potem pliki z folderu nagrania\ (pomijajac juz zaimportowane).
    done = load_done()
    todo = [p for p in files if os.path.basename(p) not in done]
    if files and not todo and not urls:
        log(f"Wszystkie {len(files)} nagran juz zaimportowano (patrz {DONE_FILE}).")
        log("Aby ponownie zaimportowac - usun wpis z tego pliku.")
    if todo:
        log(f"[3/3] Przetwarzam {len(todo)} nagran z folderu...\n")
    for i, path in enumerate(todo, 1):
        name = os.path.basename(path)
        log(f"  ({i}/{len(todo)}) {name} - transkrypcja...")
        title, pairs = process_one(model, path, lang, use_llm)
        if pairs and append_section(title, pairs, name):
            added += 1
            log(f"      + dopisano sekcje '## VFR - {title}' ({len(pairs)} linii)")
        mark_done(name)

    # Zsynchronizuj kopie obok zbudowanego .exe (jesli jest), by aplikacja tez ja widziala.
    if added and os.path.isfile(BUILT_PHRASE):
        try:
            shutil.copy(PHRASE_FILE, BUILT_PHRASE)
            log(f"Zsynchronizowano baze obok aplikacji: {BUILT_PHRASE}")
        except Exception as ex:
            log(f"(nie udalo sie zsynchronizowac kopii obok exe: {ex})")

    log(f"\nGotowe. Dopisano {added} nowych sekcji do frazeologia.md.")
    log("Uruchom aplikacje (run.bat lub HOLD-SHORT.exe) - agent AI od razu korzysta z nowej wiedzy.")
    log("Wskazowka: otworz frazeologia.md i popraw ewentualne bledy transkrypcji recznie.")


if __name__ == "__main__":
    main()
