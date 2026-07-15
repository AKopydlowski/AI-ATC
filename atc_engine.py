"""
HOLD SHORT - silnik treningu lacznosci ATC (bez zaleznosci zewnetrznych).
Czysta logika: normalizacja tekstu, ekstrakcja liczb, scenariusz (Tryb A),
bank intencji (Tryb B), ocena readbacku. Uzywany przez atc_desktop.py.
"""
import random
import unicodedata

# ---------------------------------------------------------------- dane lotnisk
AIRPORTS = {
    "EPPO": {
        "name": "Poznan-Lawica",
        "delivery": "Poznan Delivery",
        "tower": "Poznan Wieza", "tower_en": "Poznan Tower",
        "info": "Poznan Informacja", "info_en": "Poznan Information",
        "freq_delivery": "121.905", "freq_tower": "119.980", "freq_info": "126.300",
        "runways": ["28", "10"],
        "taxiways": [["Golf", "Alfa"], ["Foxtrot", "Bravo"]],
        "vfr_points": ["Delta", "November", "Sierra", "Whiskey"],
        "destinations": ["Pila", "Leszno", "Gniezno"],
    }
}
NATO = {"A": "Alfa", "B": "Bravo", "C": "Charlie", "D": "Delta", "E": "Echo",
        "F": "Foxtrot", "G": "Golf", "H": "Hotel", "I": "India", "J": "Juliett",
        "K": "Kilo", "L": "Lima", "M": "Mike", "N": "November", "O": "Oscar",
        "P": "Papa", "Q": "Quebec", "R": "Romeo", "S": "Sierra", "T": "Tango",
        "U": "Uniform", "V": "Victor", "W": "Whiskey", "X": "X-ray",
        "Y": "Yankee", "Z": "Zulu"}

# ---------------------------------------------------- normalizacja i liczby
def strip_diacritics(s: str) -> str:
    s = s.replace("ł", "l").replace("Ł", "L")  # l z kreska
    nfkd = unicodedata.normalize("NFD", s)
    return "".join(c for c in nfkd if unicodedata.category(c) != "Mn")

def norm(s: str) -> str:
    s = strip_diacritics((s or "").lower())
    out = []
    for ch in s:
        if ch.isalnum() or ch.isspace() or ch == ".":
            out.append(ch)
        else:
            out.append(" ")
    return " ".join("".join(out).split())

DIGIT_WORDS = {"zero": "0", "oh": "0", "jeden": "1", "one": "1", "dwa": "2",
               "two": "2", "trzy": "3", "three": "3", "cztery": "4", "four": "4",
               "piec": "5", "five": "5", "szesc": "6", "six": "6", "siedem": "7",
               "seven": "7", "osiem": "8", "eight": "8", "dziewiec": "9",
               "nine": "9", "niner": "9"}
PHRASES = [("one thousand five hundred", "1500"), ("tysiac piecset", "1500"),
           ("eight hundred", "800"), ("osiemset", "800"),
           ("seven hundred", "700"), ("siedemset", "700"),
           ("six hundred", "600"), ("szescset", "600"),
           ("five hundred", "500"), ("piecset", "500"),
           ("four hundred", "400"), ("czterysta", "400"),
           ("three hundred", "300"), ("trzysta", "300"),
           ("two hundred", "200"), ("dwiescie", "200"),
           ("one thousand", "1000"), ("tysiac", "1000"), ("sto", "100")]

def extract_nums(n: str):
    s = n
    for a, b in PHRASES:
        s = s.replace(a, b)
    runs, cur = [], ""
    for t in s.split():
        if t.isdigit():
            cur += t
        elif t in DIGIT_WORDS:
            cur += DIGIT_WORDS[t]
        elif "." in t and t.replace(".", "").isdigit():
            if cur:
                runs.append(cur); cur = ""
            runs.append(t.replace(".", ""))
        else:
            if cur:
                runs.append(cur); cur = ""
    if cur:
        runs.append(cur)
    return runs

class Ctx:
    __slots__ = ("raw", "norm", "nums")
    def __init__(self, text):
        self.raw = text
        self.norm = norm(text)
        self.nums = extract_nums(self.norm)

def has_num(ctx: Ctx, target) -> bool:
    t = str(target)
    if any(x == t or t in x for x in ctx.nums) or t in ctx.norm:
        return True
    # luzniejsze: liczba mogla zostac rozbita na kawalki przez wtracone slowa
    # (np. "jeden zero ... jeden piec" -> ["10","15"]); sklej wszystkie cyfry
    joined = "".join(ctx.nums)
    return len(t) >= 3 and t in joined

def has_word(ctx: Ctx, *words) -> bool:
    return any(strip_diacritics(w.lower()) in ctx.norm for w in words)

def word_count(ctx: Ctx) -> int:
    return len(ctx.norm.split()) if ctx.norm else 0

# ---------------------------------------------------------- stan lotu
def new_flight_state(cfg):
    A = AIRPORTS[cfg["apt"]]
    letter = random.choice(list(NATO.keys()))
    return {
        "apt": A, "call": cfg["call"].upper(), "lang": cfg["lang"],
        "qnh": str(random.randint(998, 1032)),
        "squawk": random.choice(["7000", "4271", "5301", "6203", "7010", "4502"]),
        "wind": {"dir": f"{random.randint(1,36)*10:03d}", "spd": str(random.randint(2, 14))},
        "rwy": random.choice(A["runways"]),
        "turn_dir": random.choice([{"pl": "prawo", "en": "right"},
                                   {"pl": "lewo", "en": "left"}]),
        "atis": NATO[letter], "atis_letter": letter,
        "alt": "1500", "rpt_alt": str(random.randint(6, 12) * 100),
        "point": random.choice(A["vfr_points"]),
        "taxi": random.choice(A["taxiways"]),
        "dest": random.choice(A["destinations"]),
    }

def _e(pl, en, critical, test):
    return {"pl": pl, "en": en, "critical": critical, "test": test}

def _nontrivial(ctx):
    return word_count(ctx) >= 2

# ---------------------------------------------------------- Tryb A: scenariusz
def build_scenario(s, scenario):
    A = s["apt"]; cs = s["call"]; T = []

    T.append({"station": {"pl": A["delivery"], "en": "Poznan Delivery"}, "kind": "init", "lead": None,
        "required": [_e("wywolanie stacji", "station call", False,
                        lambda c: has_word(c, "delivery") or _nontrivial(c))],
        "followup": {
            "pl": f"{cs}, {A['delivery']}, dzien dobry. Informacja {s['atis']} aktualna, QNH {s['qnh']}. Zezwalam na lot VFR w strefie kontrolowanej lotniska. Po odlocie z pasa {s['rwy']} w {s['turn_dir']['pl']} na {s['point']}, {s['alt']} stop lub nizej, squawk {s['squawk']}.",
            "en": f"{cs}, Poznan Delivery, good day. Information {s['atis']} current, QNH {s['qnh']}. Cleared VFR in the controlled zone. After departure runway {s['rwy']} turn {s['turn_dir']['en']} to {s['point']}, {s['alt']} feet or below, squawk {s['squawk']}."},
        "hint": {
            "pl": f"{A['delivery']}, dzien dobry, {cs}; Na plycie poludniowej, informacja {s['atis']}, QNH {s['qnh']}; Gotowy do zapisania zgody i uruchomienia.",
            "en": f"Poznan Delivery, good day, {cs}; South apron, information {s['atis']}, QNH {s['qnh']}; Request VFR clearance and start-up."}})

    T.append({"station": {"pl": A["delivery"], "en": "Poznan Delivery"}, "kind": "readback", "lead": None,
        "required": [
            _e(f"pas {s['rwy']}", f"runway {s['rwy']}", True, lambda c: has_num(c, s["rwy"])),
            _e(f"kierunek ({s['turn_dir']['pl']})", f"turn ({s['turn_dir']['en']})", False,
               lambda c: has_word(c, s["turn_dir"]["pl"], s["turn_dir"]["en"])),
            _e(f"wysokosc {s['alt']} ft", f"altitude {s['alt']} ft", True, lambda c: has_num(c, s["alt"])),
            _e(f"squawk {s['squawk']}", f"squawk {s['squawk']}", True, lambda c: has_num(c, s["squawk"]))],
        "followup": {
            "pl": f"{cs}, zapisano poprawnie. Mozesz uruchamiac. Po instrukcje kolowania zglos sie na wieze {A['freq_tower']}. Do uslyszenia.",
            "en": f"{cs}, readback correct. Start-up approved. For taxi contact tower {A['freq_tower']}."},
        "hint": {
            "pl": f"Zezwalasz na lot VFR w strefie kontrolowanej; Po odlocie z pasa {s['rwy']} w {s['turn_dir']['pl']} na {s['point']}, {s['alt']} stop lub nizej, squawk {s['squawk']}; {cs}.",
            "en": f"Cleared VFR in the zone; after departure runway {s['rwy']} turn {s['turn_dir']['en']} to {s['point']}, {s['alt']} feet or below, squawk {s['squawk']}; {cs}."}})

    T.append({"station": {"pl": A["delivery"], "en": "Poznan Delivery"}, "kind": "readback", "lead": None,
        "required": [_e(f"czestotliwosc wiezy {A['freq_tower']}", f"tower freq {A['freq_tower']}", True,
                        lambda c: has_num(c, A["freq_tower"][:3]) or has_word(c, "wiez", "tower"))],
        "followup": {"pl": "", "en": ""},
        "hint": {
            "pl": f"Mam zgode na uruchomienie; Po instrukcje kolowania zglosze sie na wieze {A['freq_tower']}. Do uslyszenia, {cs}.",
            "en": f"Start-up approved; for taxi will contact tower {A['freq_tower']}. {cs}."}})

    T.append({"station": {"pl": A["tower"], "en": A["tower_en"]}, "kind": "init", "lead": None,
        "required": [_e("wywolanie wiezy", "tower call", False,
                        lambda c: has_word(c, "wiez", "tower") or _nontrivial(c))],
        "followup": {
            "pl": f"{cs}, {A['tower']}, dzien dobry. Informacja {s['atis']} aktualna, QNH {s['qnh']}. Koluj {s['taxi'][0]}, {s['taxi'][1]} do punktu oczekiwania przed pasem {s['rwy']}.",
            "en": f"{cs}, Poznan Tower, good day. Information {s['atis']} current, QNH {s['qnh']}. Taxi via {s['taxi'][0]}, {s['taxi'][1]} to holding point runway {s['rwy']}."},
        "hint": {
            "pl": f"{A['tower']}, dzien dobry, {cs}; Na plycie poludniowej, informacja {s['atis']}, QNH {s['qnh']}; Gotowy do kolowania.",
            "en": f"Poznan Tower, good day, {cs}; South apron, information {s['atis']}, QNH {s['qnh']}; Ready to taxi."}})

    T.append({"station": {"pl": A["tower"], "en": A["tower_en"]}, "kind": "readback", "lead": None,
        "required": [
            _e(f"droga kolowania {s['taxi'][0]}", f"taxiway {s['taxi'][0]}", True, lambda c: has_word(c, s["taxi"][0])),
            _e(f"droga kolowania {s['taxi'][1]}", f"taxiway {s['taxi'][1]}", True, lambda c: has_word(c, s["taxi"][1])),
            _e(f"pas {s['rwy']}", f"runway {s['rwy']}", True, lambda c: has_num(c, s["rwy"]))],
        "followup": {"pl": "", "en": ""},
        "hint": {
            "pl": f"Kolowac {s['taxi'][0]}, {s['taxi'][1]} do punktu oczekiwania przed pasem {s['rwy']}, {cs}.",
            "en": f"Taxi via {s['taxi'][0]}, {s['taxi'][1]} to holding point runway {s['rwy']}, {cs}."}})

    T.append({"station": {"pl": A["tower"], "en": A["tower_en"]}, "kind": "init", "lead": None,
        "required": [_e("gotowosc do odlotu", "ready for departure", False,
                        lambda c: has_word(c, "gotowy", "ready", "departure", "odlotu") or _nontrivial(c))],
        "followup": {
            "pl": f"{cs}, {A['tower']}. Wiatr {s['wind']['dir']} stopni, {s['wind']['spd']} wezlow. Pas {s['rwy']}, zezwalam startowac.",
            "en": f"{cs}, Poznan Tower. Wind {s['wind']['dir']} degrees, {s['wind']['spd']} knots. Runway {s['rwy']}, cleared for take-off."},
        "hint": {
            "pl": f"{A['tower']}, {cs}; W punkcie oczekiwania przed pasem {s['rwy']}, gotowy do odlotu.",
            "en": f"Poznan Tower, {cs}; Holding point runway {s['rwy']}, ready for departure."}})

    T.append({"station": {"pl": A["tower"], "en": A["tower_en"]}, "kind": "readback", "lead": None,
        "required": [
            _e(f"pas {s['rwy']}", f"runway {s['rwy']}", True, lambda c: has_num(c, s["rwy"])),
            _e("zezwolenie na start", "cleared for take-off", True,
               lambda c: has_word(c, "startowac", "start", "take off", "takeoff", "departure"))],
        "followup": {"pl": "", "en": ""},
        "hint": {"pl": f"Zezwalasz startowac z pasa {s['rwy']}, {cs}.",
                 "en": f"Cleared for take-off runway {s['rwy']}, {cs}."}})

    if scenario == "circuit":
        T.append({"station": {"pl": A["tower"], "en": A["tower_en"]}, "kind": "init", "lead": None,
            "required": [_e("zgloszenie pozycji w kregu", "circuit position", False,
                            lambda c: has_word(c, "wleczeniu", "downwind", "podstawie", "base", "wietrze") or _nontrivial(c))],
            "followup": {"pl": f"{cs}, numer 1, zglos na prostej pasa {s['rwy']}.",
                         "en": f"{cs}, number 1, report final runway {s['rwy']}."},
            "hint": {"pl": f"{A['tower']}, {cs}; Na wleczeniu (downwind), pas {s['rwy']}.",
                     "en": f"Poznan Tower, {cs}; Downwind runway {s['rwy']}."}})
        T.append({"station": {"pl": A["tower"], "en": A["tower_en"]}, "kind": "init", "lead": None,
            "required": [_e("zgloszenie na prostej", "report final", False,
                            lambda c: has_word(c, "prostej", "final") or _nontrivial(c))],
            "followup": {"pl": f"{cs}, wiatr {s['wind']['dir']} stopni, {s['wind']['spd']} wezlow. Pas {s['rwy']}, zezwalam ladowac.",
                         "en": f"{cs}, wind {s['wind']['dir']} degrees, {s['wind']['spd']} knots. Runway {s['rwy']}, cleared to land."},
            "hint": {"pl": f"{A['tower']}, {cs}; Na prostej, pas {s['rwy']}, do ladowania.",
                     "en": f"Poznan Tower, {cs}; Final, runway {s['rwy']}, to land."}})
        T.append({"station": {"pl": A["tower"], "en": A["tower_en"]}, "kind": "readback", "lead": None,
            "required": [
                _e(f"pas {s['rwy']}", f"runway {s['rwy']}", True, lambda c: has_num(c, s["rwy"])),
                _e("zezwolenie na ladowanie", "cleared to land", True,
                   lambda c: has_word(c, "ladowac", "landing", "land", "ladowanie"))],
            "followup": {"pl": f"{cs}, koluj z pasa w prawo, do uslyszenia.", "en": f"{cs}, vacate to the right, good day."},
            "hint": {"pl": f"Zezwalasz ladowac pas {s['rwy']}, {cs}.", "en": f"Cleared to land runway {s['rwy']}, {cs}."}})
        return T

    # pelny lot: radar + FIS
    T.append({"station": {"pl": A["tower"], "en": A["tower_en"]}, "kind": "report",
        "lead": {"pl": f"{cs}, zglos wysokosc.", "en": f"{cs}, report altitude."},
        "required": [_e(f"wysokosc {s['rpt_alt']} ft", f"altitude {s['rpt_alt']} ft", True,
                        lambda c: has_num(c, s["rpt_alt"]))],
        "followup": {"pl": f"{cs}, zidentyfikowany.", "en": f"{cs}, identified."},
        "hint": {"pl": f"{s['rpt_alt']} stop, {cs}.", "en": f"{s['rpt_alt']} feet, {cs}."}})

    T.append({"station": {"pl": A["tower"], "en": A["tower_en"]}, "kind": "readback",
        "lead": {"pl": f"{cs}, opuszczasz przestrzen kontrolowana, sluzba radarowa zakonczona. Dalsza lacznosc {A['info']} {A['freq_info']}.",
                 "en": f"{cs}, leaving controlled airspace, radar service terminated. Further contact {A['info_en']} {A['freq_info']}."},
        "required": [_e(f"czestotliwosc Informacji {A['freq_info']}", f"info freq {A['freq_info']}", True,
                        lambda c: has_num(c, A["freq_info"][:3]) or has_word(c, "informacj", "information"))],
        "followup": {"pl": "", "en": ""},
        "hint": {"pl": f"Dalsza lacznosc {A['info']} {A['freq_info']}, dzieki i do powrotu, {cs}.",
                 "en": f"Further contact {A['info_en']} {A['freq_info']}, thanks, {cs}."}})

    T.append({"station": {"pl": A["info"], "en": A["info_en"]}, "kind": "init", "lead": None,
        "required": [_e("wywolanie Informacji", "information call", False,
                        lambda c: has_word(c, "informacj", "information") or _nontrivial(c))],
        "followup": {"pl": f"{cs}, {A['info']}, witam.", "en": f"{cs}, Poznan Information, pass your message."},
        "hint": {"pl": f"{A['info']}, dzien dobry, {cs}. (przy FIS: wywolujemy i czekamy na odzew)",
                 "en": f"Poznan Information, good day, {cs}. (FIS: call and wait for reply)"}})

    T.append({"station": {"pl": A["info"], "en": A["info_en"]}, "kind": "report", "lead": None,
        "required": [
            _e(f"punkt {s['point']}", f"point {s['point']}", True, lambda c: has_word(c, s["point"])),
            _e(f"wysokosc {s['alt']} ft", f"altitude {s['alt']} ft", True, lambda c: has_num(c, s["alt"])),
            _e(f"QNH {s['qnh']}", f"QNH {s['qnh']}", True, lambda c: has_num(c, s["qnh"]))],
        "followup": {"pl": f"{cs}, w kontakcie radarowym, QNH {s['qnh']}. Zglos {s['dest']}.",
                     "en": f"{cs}, radar contact, QNH {s['qnh']}. Report {s['dest']}."},
        "hint": {"pl": f"{A['info']}, {cs}; Po opuszczeniu Lawicy przez punkt {s['point']}, wysokosc {s['alt']} stop, QNH {s['qnh']}; Wykonuje zgodnie z planem lotu do {s['dest']}; {cs}.",
                 "en": f"Poznan Information, {cs}; Leaving Lawica via {s['point']}, altitude {s['alt']} feet, QNH {s['qnh']}; Proceeding as filed to {s['dest']}; {cs}."}})

    T.append({"station": {"pl": A["info"], "en": A["info_en"]}, "kind": "readback", "lead": None,
        "required": [
            _e(f"QNH {s['qnh']}", f"QNH {s['qnh']}", True, lambda c: has_num(c, s["qnh"])),
            _e(f"zgloszenie {s['dest']}", f"report {s['dest']}", False,
               lambda c: has_word(c, s["dest"]) or _nontrivial(c))],
        "followup": {"pl": f"{cs}, do uslyszenia.", "en": f"{cs}, good day."},
        "hint": {"pl": f"QNH {s['qnh']}, zglosze {s['dest']}; {cs}.", "en": f"QNH {s['qnh']}, will report {s['dest']}; {cs}."}})
    return T

# ---------------------------------------------------------- Tryb B: intencje
def build_intents(s):
    A = s["apt"]; cs = s["call"]
    def LL(pl, en):
        return en if s["lang"] == "en" else pl
    return [
        {"id": "radio_check", "cat": "Radio check",
         "kw": ["radio check", "jak mnie slyszysz", "how do you read", "sprawdzenie"],
         "respond": lambda: LL(f"{cs}, {A['info']}, slysze cie glosno i wyraznie.",
                               f"{cs}, Poznan Information, read you five.")},
        {"id": "position", "cat": "Zgloszenie pozycji",
         "kw": ["pozycja", "punkt", "nad", "mijam", "wysokosc", "position", "overhead", "passing", "point"],
         "respond": lambda: LL(f"{cs}, w kontakcie radarowym, QNH {s['qnh']}. Zglos {s['dest']}.",
                               f"{cs}, radar contact, QNH {s['qnh']}. Report {s['dest']}.")},
        {"id": "weather", "cat": "Pogoda / meteo",
         "kw": ["pogoda", "meteo", "warunki", "qnh", "metar", "weather", "wind", "wiatr"],
         "respond": lambda: LL(f"{cs}, QNH {s['qnh']}, wiatr {s['wind']['dir']} stopni {s['wind']['spd']} wezlow, widzialnosc ponad 10 kilometrow, bez zjawisk.",
                               f"{cs}, QNH {s['qnh']}, wind {s['wind']['dir']} degrees {s['wind']['spd']} knots, visibility more than 10 km, no significant weather.")},
        {"id": "traffic", "cat": "Informacja o ruchu",
         "kw": ["ruch", "traffic", "kolizja", "inny samolot"],
         "respond": lambda: (LL(f"{cs}, ruch nieznany, na godzinie {random.randint(9,12)}, w odleglosci 5 kilometrow, kierunek przeciwny.",
                                f"{cs}, unknown traffic, {random.randint(9,12)} o'clock, 5 km, opposite direction.")
                             if random.random() < 0.5 else
                             LL(f"{cs}, w Twojej okolicy bez znanego ruchu.",
                                f"{cs}, no reported traffic in your vicinity."))},
        {"id": "level_change", "cat": "Zmiana wysokosci",
         "kw": ["zmieniam wysokosc", "wznosze", "znizam", "poziom", "climbing", "descending", "changing level", "climb", "descend"],
         "respond": lambda: LL(f"{cs}, zrozumialem, zglos osiagniecie nowej wysokosci.",
                               f"{cs}, roger, report reaching new level.")},
        {"id": "route_change", "cat": "Zmiana trasy",
         "kw": ["zmiana trasy", "kieruje sie", "route", "direct", "zmieniam kurs", "heading"],
         "respond": lambda: LL(f"{cs}, zrozumialem zmiane trasy, kontynuuj i zglos nastepny punkt.",
                               f"{cs}, roger route change, continue and report next point.")},
        {"id": "reporting_point", "cat": "Punkt meldunkowy",
         "kw": ["zglaszam", "reporting", "abeam", "przelot"],
         "respond": lambda: LL(f"{cs}, dziekuje, zglos {s['dest']}.", f"{cs}, thank you, report {s['dest']}.")},
        {"id": "airport_avail", "cat": "Dostepnosc lotniska",
         "kw": ["dostepnosc", "lotnisko docelowe", "zapasowe", "alternate", "available", "otwarte"],
         "respond": lambda: LL(f"{cs}, lotnisko {s['dest']} czynne, pas w uzyciu {s['rwy']}, QNH {s['qnh']}.",
                               f"{cs}, {s['dest']} available, runway {s['rwy']} in use, QNH {s['qnh']}.")},
        {"id": "close_fpl", "cat": "Zamkniecie planu lotu",
         "kw": ["zamykam plan", "zamkniecie planu", "close flight plan", "wyladowalem", "landed"],
         "respond": lambda: LL(f"{cs}, plan lotu zamkniety, dziekuje. Do uslyszenia.",
                               f"{cs}, flight plan closed, thank you. Good day.")},
        {"id": "standby", "cat": "Standby",
         "kw": ["czekaj", "standby"],
         "respond": lambda: LL(f"{cs}, czekaj, wywolam.", f"{cs}, standby.")},
        {"id": "farewell", "cat": "Pozegnanie",
         "kw": ["do widzenia", "dziekuje", "koncze", "goodbye", "thanks", "good day", "zegnam"],
         "respond": lambda: LL(f"{cs}, do uslyszenia, szczesliwego lotu.", f"{cs}, good day, safe flight.")},
    ]

def match_intent(intents, ctx: Ctx):
    best, best_score = None, 0
    for it in intents:
        score = 0
        for k in it["kw"]:
            if strip_diacritics(k) in ctx.norm:
                score += len(k.split())
        if score > best_score:
            best_score, best = score, it
    return best if best_score > 0 else None

# ---------------------------------------------------------- Silnik
class Engine:
    def __init__(self, cfg):
        self.cfg = cfg
        self.fs = None
        self.turns = []
        self.turn_idx = 0
        self.intents = []
        self.stats = {"total": 0, "first_try": 0, "retries": 0}
        self.attempted = False
        self.turn_attempts = 0

    # helpers
    def is_en(self):
        return self.fs["lang"] == "en"

    def L(self, pl, en):
        return en if self.is_en() else pl

    def current_station(self):
        if self.cfg["mode"] == "free":
            return self.fs["apt"]["info_en"] if self.is_en() else self.fs["apt"]["info"]
        if 0 <= self.turn_idx < len(self.turns):
            t = self.turns[self.turn_idx]
            return t["station"]["en"] if self.is_en() else t["station"]["pl"]
        return "ATC"

    def _t(self, obj):
        return obj["en"] if self.is_en() else obj["pl"]

    # start
    def start(self):
        self.fs = new_flight_state(self.cfg)
        self.turn_idx = 0
        self.stats = {"total": 0, "first_try": 0, "retries": 0}
        self.attempted = False
        self.intents = build_intents(self.fs)
        msgs = []
        if self.cfg["mode"] == "free":
            msgs.append(("sys", self.L(
                "Tryb swobodny. Mow w dowolnej kolejnosci; kontroler odpowiada na intencje.",
                "Free mode. Speak in any order; the controller responds to your intent."), "sys"))
            status = self.L(f"{self.current_station()} - swobodna rozmowa",
                            f"{self.current_station()} - free conversation")
            return {"messages": msgs, "status": status, "finished": False}
        else:
            self.turns = build_scenario(self.fs, self.cfg["scenario"])
            msgs.append(("sys", self.L(
                "Tryb Lekcja. Do sluzb ATC nadajesz od razu; do Informacji (FIS) wywolujesz i czekasz na odzew.",
                "Lesson mode. To ATC transmit directly; to Information (FIS) call and wait for reply."), "sys"))
            lead_msgs, status = self._begin_turn()
            msgs.extend(lead_msgs)
            return {"messages": msgs, "status": status, "finished": False}

    def _begin_turn(self):
        msgs = []
        self.turn_attempts = 0
        t = self.turns[self.turn_idx]
        if t["lead"]:
            msgs.append(("atc", self._t(t["lead"]), ""))
        if t["kind"] == "readback":
            kind = self.L("Powtorz (readback) instrukcje ATC.", "Read back the ATC instruction.")
        elif t["kind"] == "report":
            kind = self.L("Zglos wymagana informacje.", "Report the required information.")
        else:
            kind = self.L("Nadaj wywolanie do stacji.", "Make your call to the station.")
        status = f"{self.current_station()} - {kind}"
        return msgs, status

    # evaluate
    def _eval_turn(self, turn, ctx):
        missing_crit, missing_style = [], []
        for e in turn["required"]:
            if not e["test"](ctx):
                (missing_crit if e["critical"] else missing_style).append(self._t(e))
        return missing_crit, missing_style

    def handle_pilot(self, text, llm=None):
        if self.cfg["mode"] == "free":
            return self._handle_free(text, llm)
        return self._handle_lesson(text, llm)

    def _handle_lesson(self, text, llm):
        if self.turn_idx >= len(self.turns):
            return {"messages": [], "status": "", "finished": True}
        turn = self.turns[self.turn_idx]
        ctx = Ctx(text)
        self.stats["total"] += 1
        missing_crit, missing_style = self._eval_turn(turn, ctx)

        # twardy warunek: liczby bezpieczenstwa
        if missing_crit:
            self.attempted = True
            self.stats["retries"] += 1
            self.turn_attempts += 1
            miss = ", ".join(missing_crit)
            # wentyl: po 2 nietrafionych probach przyjmij, pokaz wzorzec i lec dalej
            # (chroni przed zapetleniem, gdy STT przekreci cyfre albo mowisz inaczej)
            if self.turn_attempts >= 2:
                wzor = self._t(turn["hint"])
                msgs = [("sys", self.L(
                    "Przyjmuje. Wzorzec poprawnego zgloszenia (do nasladowania): ",
                    "Accepted. Correct phrasing to model: ") + wzor, "warn")]
                followup = self._t(turn["followup"])
                if followup:
                    msgs.append(("atc", followup, ""))
                self.attempted = False
                self.turn_idx += 1
                if self.turn_idx >= len(self.turns):
                    return {"messages": msgs, "status": self.L("Lot zakonczony.", "Flight complete."), "finished": True}
                lead_msgs, status = self._begin_turn()
                msgs.extend(lead_msgs)
                return {"messages": msgs, "status": status, "finished": False}
            ask = self.L(f"{self.fs['call']}, potwierdz: {miss}.", f"{self.fs['call']}, confirm: {miss}.")
            msgs = [("sys", self.L("Brakuje elementu bezpieczenstwa: ", "Missing safety element: ") + miss
                     + self.L("  (mozesz tez kliknac 'Podpowiedz' lub 'Pomin krok')",
                              "  (you can also use 'Hint' or 'Skip step')"), "bad"),
                    ("atc", ask, "")]
            status = self.L(f"Powtorz - brakuje: {miss}", f"Say again - missing: {miss}")
            return {"messages": msgs, "status": status, "finished": False}

        # przeszlo twardy warunek -> opcjonalny LLM
        feedback, atc_override = None, None
        if llm:
            res = llm(text, turn)
            if res:
                feedback = res.get("informacja_zwrotna_dla_pilota")
                atc_override = res.get("odpowiedz_kontrolera")

        msgs = []
        if missing_style:
            msgs.append(("sys", feedback or self.L(
                "Drobna uwaga: warto dodac " + ", ".join(missing_style) + ". Kontynuujemy.",
                "Minor note: consider adding " + ", ".join(missing_style) + ". Continuing."), "warn"))
        elif feedback:
            msgs.append(("sys", feedback, "good"))
        else:
            msgs.append(("sys", self.L("Poprawnie.", "Correct."), "good"))

        if not self.attempted:
            self.stats["first_try"] += 1
        self.attempted = False

        followup = atc_override or self._t(turn["followup"])
        if followup:
            msgs.append(("atc", followup, ""))
        self.turn_idx += 1
        if self.turn_idx >= len(self.turns):
            return {"messages": msgs, "status": self.L("Lot zakonczony.", "Flight complete."), "finished": True}
        lead_msgs, status = self._begin_turn()
        msgs.extend(lead_msgs)
        return {"messages": msgs, "status": status, "finished": False}

    def _handle_free(self, text, llm):
        ctx = Ctx(text)
        msgs = []
        reply = None
        if llm:
            res = llm(text, None)
            if res:
                if res.get("informacja_zwrotna_dla_pilota") and res.get("ocena") != "poprawna":
                    cls = "bad" if res.get("ocena") == "niezrozumiala" else "warn"
                    msgs.append(("sys", res["informacja_zwrotna_dla_pilota"], cls))
                reply = res.get("odpowiedz_kontrolera")
        if not reply:
            it = match_intent(self.intents, ctx)
            if it:
                reply = it["respond"]()
            else:
                reply = self.L(f"{self.fs['call']}, powtorz, nie zrozumialem. Potwierdz znak wywolawczy.",
                               f"{self.fs['call']}, say again, not understood. Confirm your callsign.")
                msgs.append(("sys", self.L("Nie rozpoznano intencji - kontroler prosi o powtorzenie.",
                                           "Intent not recognised - controller asks to say again."), "warn"))
        msgs.append(("atc", reply, ""))
        return {"messages": msgs, "status": self.L(f"{self.current_station()} - swobodna rozmowa",
                                                    f"{self.current_station()} - free conversation"),
                "finished": False}

    def skip(self):
        if self.cfg["mode"] != "lesson" or self.turn_idx >= len(self.turns):
            return {"messages": [], "status": "", "finished": self.turn_idx >= len(self.turns)}
        t = self.turns[self.turn_idx]
        msgs = [("sys", self.L("Pominieto krok (z podpowiedzia). ", "Step skipped (with hint). ") + self._t(t["hint"]), "warn")]
        self.attempted = False
        fu = self._t(t["followup"])
        if fu:
            msgs.append(("atc", fu, ""))
        self.turn_idx += 1
        if self.turn_idx >= len(self.turns):
            return {"messages": msgs, "status": self.L("Lot zakonczony.", "Flight complete."), "finished": True}
        lead_msgs, status = self._begin_turn()
        msgs.extend(lead_msgs)
        return {"messages": msgs, "status": status, "finished": False}

    # render data
    def get_strips(self):
        if self.cfg["mode"] == "free":
            return [("cur", self.current_station())]
        out = []
        for i, t in enumerate(self.turns):
            state = "done" if i < self.turn_idx else "cur" if i == self.turn_idx else ""
            out.append((state, t["station"]["en"] if self.is_en() else t["station"]["pl"]))
        return out

    def get_instruments(self):
        A = self.fs["apt"]
        if self.cfg["mode"] == "free":
            freq = A["freq_info"]
        elif 0 <= self.turn_idx < len(self.turns):
            st = self.turns[self.turn_idx]["station"]["pl"]
            freq = A["freq_tower"] if "Wieza" in st else A["freq_info"] if "Informacja" in st else A["freq_delivery"]
        else:
            freq = A["freq_delivery"]
        return {"Czestotliwosc": freq, "Squawk": self.fs["squawk"], "QNH": self.fs["qnh"],
                "Wiatr": f"{self.fs['wind']['dir']}/{self.fs['wind']['spd']}kt",
                "Pas": self.fs["rwy"], "ATIS": self.fs["atis"]}

    def get_hint(self):
        if self.cfg["mode"] == "free":
            s = self.fs
            base = [self.L(f"Poznan Informacja, {s['call']}, nad {s['point']}, {s['alt']} stop, QNH {s['qnh']}",
                           f"Poznan Information, {s['call']}, overhead {s['point']}, {s['alt']} ft, QNH {s['qnh']}"),
                    self.L("Prosze o aktualna pogode / QNH.", "Request present weather / QNH."),
                    self.L("Prosze o informacje o ruchu.", "Request traffic information."),
                    self.L("Zmieniam wysokosc na 2000 stop.", "Changing level to 2000 feet."),
                    self.L("Koncze lacznosc, dziekuje.", "Closing, thank you.")]
            return "\n".join("- " + b for b in base)
        if self.turn_idx >= len(self.turns):
            return ""
        t = self.turns[self.turn_idx]
        if self.cfg["lang"] == "both":
            return "PL: " + t["hint"]["pl"] + "\n\nEN: " + t["hint"]["en"]
        return self._t(t["hint"])
