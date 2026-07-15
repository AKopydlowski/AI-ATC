"""
HOLD SHORT - trener lacznosci radiowej ATC (aplikacja desktopowa).

- Interfejs: CustomTkinter (nowoczesny, ciemny motyw).
- Rozpoznawanie mowy (STT): Whisper (faster-whisper), lokalnie, offline.
- Synteza mowy (TTS): Windows SAPI (win32com).
- Agent AI (opcjonalny): lokalny LLM przez Ollame (domyslnie qwen2.5:7b-instruct)
  jako kontroler-instruktor; twarde liczby zawsze sprawdza silnik regulowy.

Uruchom:  run.bat   (albo:  python atc_desktop.py)
Instalacja:  setup.bat  |  Agent AI:  setup_ai.bat
"""
import os
import sys
import json
import queue
import threading

# Uzyj systemowego magazynu certyfikatow Windows (pobieranie modelu Whisper z HF).
try:
    import truststore
    truststore.inject_into_ssl()
except Exception:
    pass

import customtkinter as ctk

import atc_engine as E

# Katalog aplikacji (obok .exe w trybie PyInstaller).
if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(sys.executable)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))
MODELS_DIR = os.path.join(APP_DIR, "models")
WHISPER_DIR = os.path.join(MODELS_DIR, "whisper")
WHISPER_SIZE = "medium"   # jakosc; mozna zmienic na "small" dla szybkosci
# Liczba watkow CPU dla Whispera. Domyslny wybor ctranslate2 bywa nieoptymalny,
# a uzycie WSZYSTKICH watkow logicznych (np. 22) powoduje thrashing (kilkanascie x
# wolniej). Testy: cap na 8 daje najlepszy czas na tej maszynie (~30% szybciej).
WHISPER_THREADS = min(8, os.cpu_count() or 4)


def resource_path(name):
    """Sciezka do zasobu: najpierw obok exe (mozna podmienic), potem w paczce."""
    p = os.path.join(APP_DIR, name)
    if os.path.isfile(p):
        return p
    return os.path.join(getattr(sys, "_MEIPASS", APP_DIR), name)


_PHRASE_CACHE = None
def load_phraseology():
    """Wczytaj frazeologia.md -> {nazwa_sekcji: tekst przykladow}."""
    global _PHRASE_CACHE
    if _PHRASE_CACHE is not None:
        return _PHRASE_CACHE
    sections, cur, buf = {}, None, []
    try:
        with open(resource_path("frazeologia.md"), encoding="utf-8") as f:
            for line in f:
                if line.startswith("## "):
                    if cur:
                        sections[cur] = "".join(buf).strip()
                    cur, buf = line[3:].strip(), []
                elif cur and (line.startswith("Pilot:") or line.startswith("Kontroler:")):
                    buf.append(line)
            if cur:
                sections[cur] = "".join(buf).strip()
    except Exception:
        pass
    _PHRASE_CACHE = sections
    return sections


def fewshot_for(station, free):
    """Wybierz przyklady frazeologii pasujace do biezacego stanowiska."""
    secs = load_phraseology()
    if not secs:
        return ""
    st = (station or "").lower()
    limit = 3
    if free or "informacj" in st or "information" in st:
        fis = [k for k in secs if k.startswith("FIS")]
        # pierwszenstwo: FIS oznaczone VFR, potem inne sekcje VFR (np. z importu
        # nagran: "## VFR - ..."), potem pozostale FIS
        vfr = [k for k in fis if "VFR" in k]
        other_vfr = [k for k in secs if "VFR" in k and k not in fis]
        keys = vfr + other_vfr + [k for k in fis if k not in vfr]
        limit = 4
    elif "delivery" in st:
        keys = [k for k in secs if k.startswith("DELIVERY")]
    elif "wiez" in st or "tower" in st:
        keys = [k for k in secs if k.split()[0] in ("KOLOWANIE", "START", "KRAG", "PO", "VFR")]
    else:
        keys = list(secs)[:2]
    if not keys:
        keys = list(secs)[:2]
    return "\n\n".join(secs[k] for k in keys[:limit])

# ---- opcjonalne zaleznosci ----
try:
    import numpy as np
    import sounddevice as sd
    from faster_whisper import WhisperModel
    HAVE_STT = True
except Exception:
    HAVE_STT = False
try:
    import pythoncom
    import win32com.client
    HAVE_TTS = True
except Exception:
    HAVE_TTS = False
import urllib.request

# ---- kolory (spojne z motywem) ----
ACCENT = "#37c6ff"; GREEN = "#3ddc84"; RED = "#ff5a5a"; AMBER = "#ffcc4d"
ATC_BUBBLE = "#12384f"; PILOT_BUBBLE = "#1d4a34"; SYS_FG = "#8aa0b4"
CARD = "#182838"; CARD2 = "#0f1e2c"

ctk.set_appearance_mode("Dark")
ctk.set_default_color_theme("dark-blue")


# ============================================================ Ollama (agent)
class OllamaClient:
    def __init__(self):
        self.enabled = False
        self.model = "qwen2.5:7b-instruct"

    def _post(self, payload, timeout=120):
        req = urllib.request.Request(
            "http://localhost:11434/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))

    def test(self):
        try:
            self._post({"model": self.model, "stream": False,
                        "messages": [{"role": "user", "content": "Odpowiedz jednym slowem: OK"}]},
                       timeout=30)
            return True
        except Exception:
            return False

    def _system_prompt(self, engine, turn):
        fs = engine.fs
        st = engine.current_station()
        state = json.dumps({
            "znak_wywolawczy": fs["call"], "lotnisko": fs["apt"]["name"],
            "stanowisko": st, "pozycja_VFR": fs["point"], "wysokosc_ft": fs["alt"],
            "QNH": fs["qnh"], "squawk": fs["squawk"], "pas": fs["rwy"],
            "wiatr": f"{fs['wind']['dir']} st / {fs['wind']['spd']} kt",
            "ATIS": fs["atis"], "plan_lotu_do": fs["dest"],
            "czest_wieza": fs["apt"]["freq_tower"], "czest_info": fs["apt"]["freq_info"],
        }, ensure_ascii=False)
        etap = ("swobodna rozmowa ze stanowiskiem Informacja (FIS) - pilot moze pytac o pogode, "
                "ruch, zglaszac pozycje/zmiane wysokosci, konczyc lacznosc") if turn is None \
            else "pilot ma powtorzyc (readback) lub zglosic wymagana informacje zgodnie z etapem"
        examples = fewshot_for(st, turn is None)
        return (
            "Jestes doswiadczonym polskim kontrolerem ruchu lotniczego oraz cierpliwym instruktorem "
            "szkolacym pilota-ucznia VFR w lacznosci radiowej. Odpowiadasz krotko, realistyczna "
            "frazeologia, po polsku.\n\n"
            "PRZYKLADY poprawnej korespondencji dla tego stanowiska (wzorzec stylu i frazeologii):\n"
            f"{examples}\n\n"
            f"STAN LOTU (uzywaj TYLKO tych liczb, nie wymyslaj): {state}\n"
            f"ETAP: {etap}\n\n"
            "Zwroc WYLACZNIE JSON:\n"
            '{"ocena":"poprawna|drobny_blad|brak_kluczowego_elementu|niezrozumiala",'
            '"informacja_zwrotna_dla_pilota":"krotka, zyczliwa uwaga instruktora po polsku (1 zdanie)",'
            '"odpowiedz_kontrolera":"naturalna odpowiedz stacji, zgodna ze stanem lotu"}\n\n'
            "ZASADY:\n"
            "- Brak liczby bezpieczenstwa (squawk/QNH/pas/wysokosc), gdy etap jej wymaga => ocena "
            '"brak_kluczowego_elementu" i popros konkretnie o te wartosc.\n'
            "- BLEDNY readback: jesli pilot POWTORZYL liczbe, ale INNA niz w STANIE LOTU "
            "(np. QNH 1005 zamiast 1015, pas 26 zamiast 28, squawk 7100 zamiast 7000) => to blad "
            'bezpieczenstwa: ocena "brak_kluczowego_elementu", wyraznie podaj poprawna wartosc i popros '
            "o ponowny, poprawny readback (\"korekta ... powtorz\"). Nigdy nie akceptuj blednej liczby.\n"
            "- Drobne bledy stylu (kolejnosc, brak grzecznosci) => ocena \"drobny_blad\", rozmowa idzie dalej, "
            "delikatnie modeluj poprawna forme w swojej odpowiedzi.\n"
            "- Jesli pilot poprawnie powtorzyl wszystkie liczby i elementy z instrukcji => ocena \"poprawna\" "
            "i krotka pochwala; NIE dorabiaj nowych zarzutow.\n"
            "- Wysokosc w lotnictwie VFR podaje sie w STOPACH (ft) i to jest POPRAWNE - nigdy nie sugeruj metrow.\n"
            "- Nie wymyslaj wymagan spoza STANU LOTU i przykladow (nie istnieje np. \"numer pasazera\"); "
            "trzymaj sie realnej frazeologii lotniczej.\n"
            "- Nigdy nie podawaj liczb spoza STANU LOTU.")

    def evaluate(self, engine, user_text, turn):
        try:
            data = self._post({
                "model": self.model, "stream": False, "format": "json",
                "options": {"temperature": 0.3},
                "messages": [{"role": "system", "content": self._system_prompt(engine, turn)},
                             {"role": "user", "content": user_text}]})
            return json.loads(data.get("message", {}).get("content", ""))
        except Exception:
            return None


# ============================================================ Aplikacja
class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("HOLD SHORT - trener lacznosci ATC")
        self.geometry("1180x760")
        self.minsize(1000, 680)

        self.engine = None
        self.cfg = {"call": "SP-SMF", "lang": "pl", "mode": "lesson", "scenario": "full", "apt": "EPPO"}
        self.ollama = OllamaClient()

        # STT
        self.recording = False
        self.rec_frames = []
        self._stream = None
        self.whisper = None
        self.whisper_state = "brak" if not HAVE_STT else "ladowanie"

        # TTS
        self.tts_on = ctk.BooleanVar(value=True)
        self.tts_q = queue.Queue()
        self.tts_ready = False
        if HAVE_TTS:
            threading.Thread(target=self._tts_worker, daemon=True).start()

        self.last_atc = ""
        self._build_setup()
        self._build_training()
        self._show("setup")

        if HAVE_STT:
            threading.Thread(target=self._load_whisper, daemon=True).start()

    # -------------------------------------------------- TTS (SAPI)
    def _tts_worker(self):
        sapi = pl_tok = en_tok = None
        try:
            pythoncom.CoInitialize()
            sapi = win32com.client.Dispatch("SAPI.SpVoice")
            vs = sapi.GetVoices()
            for i in range(vs.Count):
                tok = vs.Item(i); d = tok.GetDescription().lower()
                if pl_tok is None and any(k in d for k in ("polish", "paulina", "polski")):
                    pl_tok = tok
                if en_tok is None and "english" in d:
                    en_tok = tok
            self.tts_ready = True
        except Exception:
            sapi = None
        while True:
            item = self.tts_q.get()
            if item is None:
                break
            if sapi is None:
                continue
            text, lang = item
            try:
                tok = en_tok if lang == "en" else pl_tok
                if tok is not None:
                    sapi.Voice = tok
                sapi.Rate = 1
                sapi.Speak(text)
            except Exception:
                pass

    def speak(self, text):
        self.last_atc = text
        if not (HAVE_TTS and self.tts_on.get()):
            return
        lang = "en" if (self.engine and self.engine.is_en()) else "pl"
        self.tts_q.put((text, lang))

    # -------------------------------------------------- Whisper (STT)
    def _load_whisper(self):
        try:
            os.makedirs(WHISPER_DIR, exist_ok=True)
            self.whisper = WhisperModel(WHISPER_SIZE, device="cpu", compute_type="int8",
                                        download_root=WHISPER_DIR, cpu_threads=WHISPER_THREADS)
            # Rozgrzewka: pierwsza transkrypcja jest wolniejsza (leniwa inicjalizacja
            # jader). Robimy ja na cichym buforze przy ladowaniu, poza sciezka uzytkownika,
            # zeby PIERWSZE "kliknij i mow" nie czekalo dluzej niz kolejne.
            try:
                warm = np.zeros(16000, dtype=np.float32)
                list(self.whisper.transcribe(warm, language="pl", beam_size=1)[0])
            except Exception:
                pass
            self.whisper_state = "gotowy"
        except Exception as ex:
            self.whisper_state = "blad"
            self._whisper_err = str(ex)
        self.after(0, self._update_stt_status)

    def _update_stt_status(self):
        if not hasattr(self, "rec_btn"):
            return
        if self.whisper_state == "gotowy":
            self.rec_btn.configure(state="normal", text="  KLIKNIJ I MOW  ", fg_color=GREEN, hover_color="#34c476")
            self._set_interim("Gotowe. Kliknij, powiedz transmisje, kliknij ponownie.")
        elif self.whisper_state == "ladowanie":
            self.rec_btn.configure(state="disabled", text="  Laduje model mowy...  ")
            self._set_interim("Pierwsze uruchomienie pobiera model Whisper (jednorazowo). Chwile to potrwa...")
        else:
            self.rec_btn.configure(state="disabled", text="  Mowa niedostepna - pisz tekstem  ")
            self._set_interim("Nie udalo sie zaladowac Whispera. Uzyj pola tekstowego.")

    def toggle_record(self):
        if self.recording:
            self.stop_record()
        else:
            self.start_record()

    def start_record(self):
        if not HAVE_STT or self.whisper_state != "gotowy" or self.recording:
            return
        try:
            self.rec_sr = int(sd.query_devices(kind="input")["default_samplerate"])
        except Exception:
            self.rec_sr = 16000
        self.rec_frames = []
        try:
            self._stream = sd.InputStream(samplerate=self.rec_sr, channels=1, dtype="float32",
                                          callback=self._audio_cb)
            self._stream.start()
        except Exception as ex:
            self._set_interim("Nie mozna otworzyc mikrofonu. Ustawienia Windows -> Prywatnosc "
                              "-> Mikrofon -> zezwol aplikacjom klasycznym. (Pole tekstowe dziala.)")
            return
        self.recording = True
        self.rec_btn.configure(text="  ● NAGRYWAM - kliknij, aby ZAKONCZYC  ", fg_color=RED, hover_color="#e04a4a")
        self._set_interim("Slucham... mow teraz.")

    def _audio_cb(self, indata, frames, t, status):
        if self.recording:
            self.rec_frames.append(indata.copy())

    def stop_record(self):
        if not self.recording:
            return
        self.recording = False
        self.rec_btn.configure(state="disabled", text="  Rozpoznaje...  ")
        try:
            if self._stream:
                self._stream.stop(); self._stream.close()
        except Exception:
            pass
        self._set_interim("Rozpoznaje mowe...")
        threading.Thread(target=self._transcribe_worker, daemon=True).start()

    def _transcribe_worker(self):
        text = ""
        try:
            if self.rec_frames:
                audio = np.concatenate(self.rec_frames, axis=0).flatten().astype(np.float32)
                if self.rec_sr != 16000 and len(audio) > 1:
                    n = int(len(audio) * 16000 / self.rec_sr)
                    audio = np.interp(np.linspace(0, 1, n, endpoint=False),
                                      np.linspace(0, 1, len(audio), endpoint=False),
                                      audio).astype(np.float32)
                fs = self.engine.fs if self.engine else None
                cs = fs["call"] if fs else "SP-SMF"
                nato = ("Alfa Bravo Charlie Delta Echo Foxtrot Golf Hotel India Juliett Kilo Lima "
                        "Mike November Oscar Papa Quebec Romeo Sierra Tango Uniform Victor Whiskey Zulu")
                if fs:
                    A = fs["apt"]
                    stations = f"{A['delivery']}, {A['tower']}, {A['info']}"
                    points = ", ".join(A["vfr_points"])
                else:
                    stations = "Poznan Delivery, Poznan Wieza, Poznan Informacja"
                    points = "Delta, November, Sierra, Whiskey"
                # 'initial_prompt' nastawia model na te slowa -> lepsze znaki i nazwy
                prompt = (f"Lacznosc lotnicza ATC. Znak wywolawczy: {cs}. Stacje: {stations}. "
                          f"Alfabet ICAO: {nato}. Punkty VFR: {points}. Drogi kolowania: Golf, Alfa, Foxtrot, Bravo. "
                          "Zwroty: koluj, punkt oczekiwania przed pasem, zezwalam startowac, zezwalam ladowac, "
                          "squawk, QNH, pas, zglos wysokosc, informacja.")
                lang = "en" if (self.engine and self.engine.is_en()) else "pl"
                # beam_size=1 (greedy): dla krotkich transmisji radiowych jakosc niemal
                # identyczna jak beam=5, a szybciej. Liczby i tak weryfikuje silnik regulowy.
                segs, _ = self.whisper.transcribe(audio, language=lang, initial_prompt=prompt,
                                                  beam_size=1, vad_filter=True,
                                                  condition_on_previous_text=False)
                text = " ".join(s.text for s in segs).strip()
        except Exception:
            text = ""
        self.after(0, lambda: self._after_transcribe(text))

    def _after_transcribe(self, text):
        self.rec_btn.configure(state="normal", text="  KLIKNIJ I MOW  ", fg_color=GREEN, hover_color="#34c476")
        if text:
            self._set_interim("")
            self.handle_pilot(text)
        else:
            self._set_interim("(nie rozpoznano mowy - sprobuj ponownie lub wpisz tekst)")

    # -------------------------------------------------- SETUP screen
    def _build_setup(self):
        self.setup = ctk.CTkFrame(self, fg_color="transparent")
        card = ctk.CTkFrame(self.setup, corner_radius=16, fg_color=CARD)
        card.place(relx=0.5, rely=0.5, anchor="center")
        pad = dict(padx=30)

        ctk.CTkLabel(card, text="HOLD SHORT", font=ctk.CTkFont(size=30, weight="bold"),
                     text_color=ACCENT).grid(row=0, column=0, columnspan=2, sticky="w", padx=30, pady=(28, 0))
        ctk.CTkLabel(card, text="Trener lacznosci radiowej ATC  ·  EPPO Poznan-Lawica",
                     text_color=SYS_FG).grid(row=1, column=0, columnspan=2, sticky="w", padx=30, pady=(0, 18))

        ctk.CTkLabel(card, text="Znak wywolawczy").grid(row=2, column=0, sticky="w", **pad, pady=8)
        self.e_call = ctk.CTkEntry(card, width=260, font=ctk.CTkFont("Consolas", 14))
        self.e_call.insert(0, "SP-SMF")
        self.e_call.grid(row=2, column=1, sticky="w", padx=(0, 30), pady=8)

        self.seg_lang = self._seg(card, 3, "Jezyk", ["Polski", "Angielski", "Oba"], "Polski")
        self.seg_mode = self._seg(card, 4, "Tryb", ["A - Lekcja", "B - Swobodna"], "A - Lekcja")
        self.seg_scen = self._seg(card, 5, "Scenariusz", ["Pelny lot", "Krag VFR"], "Pelny lot")

        ctk.CTkLabel(card, text="Lotnisko").grid(row=6, column=0, sticky="w", **pad, pady=8)
        ctk.CTkLabel(card, text="EPPO - Poznan-Lawica", text_color=ACCENT).grid(row=6, column=1, sticky="w", pady=8)

        ctk.CTkButton(card, text="Rozpocznij trening", height=44, command=self.start_training,
                      font=ctk.CTkFont(size=15, weight="bold")).grid(
            row=7, column=0, columnspan=2, sticky="ew", padx=30, pady=(18, 8))
        self.setup_note = ctk.CTkLabel(card, text="", text_color=SYS_FG, wraplength=520, justify="left",
                                       font=ctk.CTkFont(size=11))
        self.setup_note.grid(row=8, column=0, columnspan=2, sticky="w", padx=30, pady=(0, 26))
        self._refresh_setup_note()

    def _seg(self, parent, row, label, values, default):
        ctk.CTkLabel(parent, text=label).grid(row=row, column=0, sticky="w", padx=30, pady=8)
        seg = ctk.CTkSegmentedButton(parent, values=values)
        seg.set(default)
        seg.grid(row=row, column=1, sticky="w", padx=(0, 30), pady=8)
        return seg

    def _refresh_setup_note(self):
        n = []
        n.append("Mowa (Whisper, offline): " + (
            "gotowa/pobiera sie przy 1. uruchomieniu." if HAVE_STT else "brak bibliotek - uruchom setup.bat."))
        n.append("Glos ATC (SAPI): " + ("dostepny." if HAVE_TTS else "brak."))
        n.append("Agent AI: opcjonalny (Ollama) - wlacz w panelu po prawej po treningu; setup_ai.bat instaluje model.")
        self.setup_note.configure(text="  ".join(n))

    # -------------------------------------------------- TRAINING screen
    def _build_training(self):
        self.train = ctk.CTkFrame(self, fg_color="transparent")
        self.train.grid_columnconfigure(0, weight=1)
        self.train.grid_rowconfigure(1, weight=1)

        top = ctk.CTkFrame(self.train, height=52, corner_radius=0, fg_color=CARD2)
        top.grid(row=0, column=0, sticky="ew")
        ctk.CTkLabel(top, text="HOLD SHORT", font=ctk.CTkFont(size=16, weight="bold"),
                     text_color=ACCENT).pack(side="left", padx=16, pady=10)
        ctk.CTkButton(top, text="Konfiguracja", width=110, fg_color=CARD, command=lambda: self._show("setup")
                      ).pack(side="right", padx=(4, 14), pady=9)
        ctk.CTkButton(top, text="Nowy lot", width=100, fg_color=CARD, command=self.start_training
                      ).pack(side="right", padx=4, pady=9)

        body = ctk.CTkFrame(self.train, fg_color="transparent")
        body.grid(row=1, column=0, sticky="nsew", padx=12, pady=12)
        body.grid_columnconfigure(1, weight=1)
        body.grid_rowconfigure(0, weight=1)

        # LEFT
        left = ctk.CTkFrame(body, width=250, fg_color="transparent")
        left.grid(row=0, column=0, sticky="ns", padx=(0, 12))
        left.grid_propagate(False)
        self.strips_frame = ctk.CTkScrollableFrame(left, label_text="PASKI POSTEPU LOTU",
                                                   fg_color=CARD, height=300)
        self.strips_frame.pack(fill="x")
        self.inst_frame = ctk.CTkFrame(left, fg_color=CARD)
        self.inst_frame.pack(fill="x", pady=(12, 0))
        ctk.CTkLabel(self.inst_frame, text="PRZYRZADY", text_color=SYS_FG,
                     font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=12, pady=(10, 2))
        self.inst_body = ctk.CTkFrame(self.inst_frame, fg_color="transparent")
        self.inst_body.pack(fill="x", padx=6, pady=(0, 10))

        # CENTER
        center = ctk.CTkFrame(body, fg_color=CARD)
        center.grid(row=0, column=1, sticky="nsew")
        center.grid_rowconfigure(2, weight=1)
        center.grid_columnconfigure(0, weight=1)

        self.seg_live = ctk.CTkSegmentedButton(center, values=["A - Lekcja", "B - Swobodna"],
                                               command=self._switch_mode)
        self.seg_live.set("A - Lekcja")
        self.seg_live.grid(row=0, column=0, sticky="w", padx=12, pady=(12, 6))

        self.status = ctk.CTkLabel(center, text="", anchor="w", fg_color=CARD2, corner_radius=8,
                                   font=ctk.CTkFont(size=13, weight="bold"), height=32)
        self.status.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 8))

        self.chat = ctk.CTkScrollableFrame(center, fg_color=CARD2)
        self.chat.grid(row=2, column=0, sticky="nsew", padx=12)
        self.chat.grid_columnconfigure(0, weight=1)

        self.interim = ctk.CTkLabel(center, text="", text_color=SYS_FG, anchor="w",
                                    font=ctk.CTkFont(size=12, slant="italic"))
        self.interim.grid(row=3, column=0, sticky="ew", padx=14, pady=(4, 0))

        ctrl = ctk.CTkFrame(center, fg_color="transparent")
        ctrl.grid(row=4, column=0, sticky="ew", padx=12, pady=12)
        ctrl.grid_columnconfigure(0, weight=1)
        self.rec_btn = ctk.CTkButton(ctrl, text="  Laduje model mowy...  ", height=46, state="disabled",
                                     font=ctk.CTkFont(size=15, weight="bold"), command=self.toggle_record)
        self.rec_btn.grid(row=0, column=0, columnspan=2, sticky="ew")
        self.e_text = ctk.CTkEntry(ctrl, placeholder_text="...albo wpisz transmisje i Enter",
                                   font=ctk.CTkFont("Consolas", 13))
        self.e_text.grid(row=1, column=0, sticky="ew", pady=(8, 0))
        self.e_text.bind("<Return>", lambda e: self.send_text())
        ctk.CTkButton(ctrl, text="Nadaj", width=90, command=self.send_text, fg_color=CARD2
                      ).grid(row=1, column=1, padx=(8, 0), pady=(8, 0))
        self.hint = ctk.CTkLabel(ctrl, text="", text_color=SYS_FG, anchor="w", justify="left",
                                 wraplength=520, font=ctk.CTkFont(size=11))
        self.hint.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        # RIGHT
        right = ctk.CTkFrame(body, width=270, fg_color="transparent")
        right.grid(row=0, column=2, sticky="ns", padx=(12, 0))
        right.grid_propagate(False)

        ai = ctk.CTkFrame(right, fg_color=CARD)
        ai.pack(fill="x")
        ctk.CTkLabel(ai, text="AGENT AI (OLLAMA)", text_color=SYS_FG,
                     font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=12, pady=(12, 4))
        self.v_ai = ctk.BooleanVar(value=False)
        ctk.CTkSwitch(ai, text="Kontroler AI zamiast regul", variable=self.v_ai,
                      command=self._toggle_ai).pack(anchor="w", padx=12, pady=4)
        self.e_model = ctk.CTkEntry(ai, font=ctk.CTkFont("Consolas", 11))
        self.e_model.insert(0, self.ollama.model)
        self.e_model.pack(fill="x", padx=12, pady=6)
        ctk.CTkButton(ai, text="Testuj polaczenie", fg_color=CARD2, command=self._test_ai
                      ).pack(fill="x", padx=12, pady=2)
        self.ai_status = ctk.CTkLabel(ai, text="Wylaczony (dziala silnik regulowy)", text_color=SYS_FG,
                                      wraplength=230, justify="left", font=ctk.CTkFont(size=11))
        self.ai_status.pack(anchor="w", padx=12, pady=(4, 6))
        ctk.CTkLabel(ai, text="setup_ai.bat  -> instaluje Ollame + model", text_color=SYS_FG,
                     font=ctk.CTkFont("Consolas", 10), wraplength=240, justify="left").pack(
            anchor="w", padx=12, pady=(0, 12))

        sc = ctk.CTkFrame(right, fg_color=CARD)
        sc.pack(fill="x", pady=(12, 0))
        ctk.CTkLabel(sc, text="STEROWANIE", text_color=SYS_FG,
                     font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=12, pady=(12, 4))
        ctk.CTkButton(sc, text="Powtorz ATC (glos)", fg_color=CARD2,
                      command=lambda: self.speak(self.last_atc)).pack(fill="x", padx=12, pady=4)
        ctk.CTkButton(sc, text="Podpowiedz i dalej", fg_color=CARD2,
                      command=self.skip_step).pack(fill="x", padx=12, pady=4)
        ctk.CTkSwitch(sc, text="Glos ATC (TTS)", variable=self.tts_on).pack(anchor="w", padx=12, pady=(6, 4))
        ctk.CTkLabel(sc, text="AWARYJNE (wiedza): PAN PAN x3 = pilne;  MAYDAY x3 = zagrozenie zycia. "
                     "Modul edukacyjny, nie scenariusz.", text_color=AMBER, wraplength=240,
                     justify="left", font=ctk.CTkFont(size=10)).pack(anchor="w", padx=12, pady=(6, 12))

        ctk.CTkLabel(self.train, text="Narzedzie treningowe - uproszczona frazeologia pogladowa. "
                     "Nie zastepuje szkolenia, AIP Polska ani rzeczywistych procedur.",
                     text_color=SYS_FG, font=ctk.CTkFont(size=10)).grid(row=2, column=0, pady=(0, 6))

    # -------------------------------------------------- screens
    def _show(self, which):
        self.setup.pack_forget()
        self.train.grid_forget() if self.train.winfo_manager() else None
        if which == "setup":
            self.setup.pack(fill="both", expand=True)
            self._refresh_setup_note()
        else:
            self.train.grid(row=0, column=0, sticky="nsew")
            self.grid_rowconfigure(0, weight=1)
            self.grid_columnconfigure(0, weight=1)

    # -------------------------------------------------- lifecycle
    def _seg_to_cfg(self):
        self.cfg["call"] = self.e_call.get().strip() or "SP-SMF"
        self.cfg["lang"] = {"Polski": "pl", "Angielski": "en", "Oba": "both"}[self.seg_lang.get()]
        self.cfg["mode"] = "lesson" if self.seg_mode.get().startswith("A") else "free"
        self.cfg["scenario"] = "full" if self.seg_scen.get() == "Pelny lot" else "circuit"

    def start_training(self):
        self._seg_to_cfg()
        self.seg_live.set("A - Lekcja" if self.cfg["mode"] == "lesson" else "B - Swobodna")
        self.engine = E.Engine(self.cfg)
        self._clear_chat()
        res = self.engine.start()
        self._show("training")
        self._update_stt_status()
        self._apply(res)

    def _switch_mode(self, _=None):
        mode = "lesson" if self.seg_live.get().startswith("A") else "free"
        if mode == self.cfg["mode"]:
            return
        self.cfg["mode"] = mode
        self.engine = E.Engine(self.cfg)
        self._clear_chat()
        self._apply(self.engine.start())

    def skip_step(self):
        if self.engine and self.cfg["mode"] == "lesson":
            self._apply(self.engine.skip())

    def send_text(self):
        t = self.e_text.get().strip()
        if not t:
            return
        self.e_text.delete(0, "end")
        self.handle_pilot(t)

    def handle_pilot(self, text):
        self._add_bubble("pilot", text)
        threading.Thread(target=self._process, args=(text,), daemon=True).start()

    def _process(self, text):
        llm = None
        if self.v_ai.get() and self.ollama.enabled:
            llm = lambda t, turn: self.ollama.evaluate(self.engine, t, turn)
        res = self.engine.handle_pilot(text, llm=llm)
        self.after(0, lambda: self._apply(res))

    def _apply(self, res):
        for who, txt, cls in res["messages"]:
            self._add_bubble(who, txt, cls)
            if who == "atc":
                self.speak(txt)
        self.status.configure(text="  " + res.get("status", ""))
        self._render_panels()
        if res.get("finished"):
            self._summary()

    # -------------------------------------------------- chat bubbles
    def _clear_chat(self):
        for w in self.chat.winfo_children():
            w.destroy()

    def _add_bubble(self, who, text, cls=""):
        row = ctk.CTkFrame(self.chat, fg_color="transparent")
        row.pack(fill="x", pady=4)
        if who == "atc":
            name = self.engine.current_station() if self.engine else "ATC"
            b = ctk.CTkFrame(row, fg_color=ATC_BUBBLE, corner_radius=12)
            b.pack(anchor="w", padx=(0, 60))
            ctk.CTkLabel(b, text=name, text_color=ACCENT, font=ctk.CTkFont(size=11, weight="bold")
                         ).pack(anchor="w", padx=12, pady=(6, 0))
            ctk.CTkLabel(b, text=text, wraplength=430, justify="left").pack(anchor="w", padx=12, pady=(0, 8))
        elif who == "pilot":
            b = ctk.CTkFrame(row, fg_color=PILOT_BUBBLE, corner_radius=12)
            b.pack(anchor="e", padx=(60, 0))
            ctk.CTkLabel(b, text="Pilot · " + (self.engine.fs["call"] if self.engine else ""),
                         text_color=GREEN, font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=12, pady=(6, 0))
            ctk.CTkLabel(b, text=text, wraplength=430, justify="left").pack(anchor="w", padx=12, pady=(0, 8))
        else:
            color = {"good": GREEN, "warn": AMBER, "bad": RED}.get(cls, SYS_FG)
            ctk.CTkLabel(row, text=text, text_color=color, wraplength=560, justify="left",
                         font=ctk.CTkFont(size=12, slant="italic")).pack(anchor="w")
        self.after(30, self._scroll_bottom)

    def _scroll_bottom(self):
        try:
            self.chat._parent_canvas.yview_moveto(1.0)
        except Exception:
            pass

    def _set_interim(self, text):
        if hasattr(self, "interim"):
            self.interim.configure(text=text)

    # -------------------------------------------------- panels
    def _render_panels(self):
        for w in self.strips_frame.winfo_children():
            w.destroy()
        for state, name in self.engine.get_strips():
            color = GREEN if state == "done" else ACCENT if state == "cur" else SYS_FG
            mark = "✓" if state == "done" else "▶" if state == "cur" else "·"
            r = ctk.CTkFrame(self.strips_frame, fg_color="transparent")
            r.pack(fill="x", pady=2)
            ctk.CTkLabel(r, text=mark, text_color=color, width=18, font=ctk.CTkFont(size=13, weight="bold")
                         ).pack(side="left")
            ctk.CTkLabel(r, text=name, anchor="w", font=ctk.CTkFont(size=12)).pack(side="left", fill="x")
        for w in self.inst_body.winfo_children():
            w.destroy()
        for k, v in self.engine.get_instruments().items():
            r = ctk.CTkFrame(self.inst_body, fg_color="transparent")
            r.pack(fill="x", padx=6, pady=1)
            ctk.CTkLabel(r, text=k, text_color=SYS_FG, width=110, anchor="w",
                         font=ctk.CTkFont(size=11)).pack(side="left")
            ctk.CTkLabel(r, text=str(v), text_color=GREEN, anchor="w",
                         font=ctk.CTkFont("Consolas", 13, "bold")).pack(side="left")
        self.hint.configure(text="PODPOWIEDZ:  " + self.engine.get_hint())

    def _summary(self):
        s = self.engine.stats
        retr = max(0, s["total"] - s["first_try"])
        win = ctk.CTkToplevel(self)
        win.title("Podsumowanie lotu")
        win.geometry("380x260")
        win.transient(self); win.grab_set()
        ctk.CTkLabel(win, text="Podsumowanie lotu", font=ctk.CTkFont(size=18, weight="bold")).pack(pady=(18, 8))
        for k, v in [("Ukonczone kroki", len(self.engine.turns)),
                     ("Poprawnie za 1. razem", s["first_try"]),
                     ("Wymagalo powtorki", retr), ("Wszystkich transmisji", s["total"])]:
            r = ctk.CTkFrame(win, fg_color="transparent"); r.pack(fill="x", padx=30, pady=3)
            ctk.CTkLabel(r, text=k, text_color=SYS_FG).pack(side="left")
            ctk.CTkLabel(r, text=str(v), text_color=GREEN, font=ctk.CTkFont(weight="bold")).pack(side="right")
        ctk.CTkButton(win, text="Nowy lot", command=lambda: (win.destroy(), self.start_training())
                      ).pack(pady=16, padx=30, fill="x")

    # -------------------------------------------------- AI (Ollama)
    def _toggle_ai(self):
        if self.v_ai.get():
            self._test_ai()
        else:
            self.ollama.enabled = False
            self.ai_status.configure(text="Wylaczony (dziala silnik regulowy)", text_color=SYS_FG)

    def _test_ai(self):
        self.ollama.model = self.e_model.get().strip()
        self.ai_status.configure(text="Testowanie polaczenia...", text_color=SYS_FG)

        def work():
            ok = self.ollama.test()
            self.ollama.enabled = ok

            def upd():
                if ok:
                    self.ai_status.configure(text="Polaczono ✓  (" + self.ollama.model + ")", text_color=GREEN)
                    self.v_ai.set(True)
                else:
                    self.ai_status.configure(text="Brak Ollamy - uruchom setup_ai.bat. Dziala silnik regulowy.",
                                             text_color=RED)
                    self.v_ai.set(False)
            self.after(0, upd)
        threading.Thread(target=work, daemon=True).start()


def main():
    app = App()
    if "--selftest" in sys.argv:
        app.after(500, lambda: app.start_training())
        app.after(1500, lambda: app.speak("Test."))

        def _quit():
            lines = [f"HAVE_STT={HAVE_STT}", f"HAVE_TTS={HAVE_TTS}",
                     f"tts_ready={app.tts_ready}", f"whisper_state={app.whisper_state}",
                     f"turns={len(app.engine.turns) if app.engine else 0}", "CONSTRUCT_OK"]
            try:
                with open(os.path.join(APP_DIR, "selftest.log"), "w", encoding="utf-8") as fh:
                    fh.write("\n".join(lines) + "\n")
            except Exception:
                pass
            app.destroy()
        app.after(4000, _quit)
    app.mainloop()


if __name__ == "__main__":
    main()
