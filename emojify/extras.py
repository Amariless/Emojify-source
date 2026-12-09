"""Kaomoji and symbols: the picker's other two sections, searchable like the emojis.

Each entry becomes an `Emoji` (char = the text inserted), so the same search index, favorites,
recents and custom words work for them. Names and keywords are Spanish and English; other
search languages fall back to English.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

from .emojidata import Emoji
from .i18n import N_

KAOMOJI, SYMBOLS = "kaomoji", "symbols"


@dataclass(frozen=True)
class ExtraGroup:
    title: str  # Spanish source string, translated with _() when shown
    icon: str  # text on the category button
    icon_is_emoji: bool


@dataclass
class Section:
    key: str
    title: str
    groups: list[ExtraGroup]
    items: list[Emoji] = field(default_factory=list)
    texts: set[str] = field(default_factory=set)


# -- kaomoji: (text, Spanish name, English name, more Spanish words, more English words) -------------

_KAOMOJI: list[tuple[ExtraGroup, str, str, list[tuple[str, str, str, str, str]]]] = [
    (ExtraGroup(N_("Alegría"), "😊", True), "feliz alegre contento sonrisa", "happy joy smile", [
        ("(◕‿◕)", "cara feliz", "happy face", "", ""),
        ("(＾▽＾)", "sonrisa grande", "big smile", "", "grin"),
        ("٩(◕‿◕)۶", "celebrando", "celebrating", "fiesta yupi", "party yay"),
        ("(≧▽≦)", "muy feliz", "very happy", "risa", "laugh"),
        ("ヽ(・∀・)ﾉ", "brazos arriba", "cheering", "celebrar", "cheer"),
        ("(✿◠‿◠)", "sonrisa con flor", "smile with flower", "tierno", "cute"),
        ("(๑˃ᴗ˂)ﻭ", "emocionado", "excited", "ánimo", "pumped"),
        ("\\(^o^)/", "yupi", "yay", "celebrar", "hooray"),
        ("(^_^)", "sonrisa simple", "simple smile", "", ""),
        ("(*^‿^*)", "feliz sonrojado", "blushing happy", "tímido", "shy"),
        ("(☆▽☆)", "ojos de estrella", "starry eyes", "emoción", "amazed"),
        ("(〃＾▽＾〃)", "risa tímida", "shy laugh", "", "giggle"),
        ("o(≧▽≦)o", "eufórico", "ecstatic", "", ""),
        ("( ˘▽˘)っ♨", "disfrutando", "enjoying", "café comida", "coffee food"),
    ]),
    (ExtraGroup(N_("Amor"), "😍", True), "amor cariño corazón enamorado", "love heart crush affection", [
        ("(♥ω♥*)", "enamorado", "in love", "", ""),
        ("(｡♥‿♥｡)", "ojos de corazón", "heart eyes", "", ""),
        ("(づ｡◕‿‿◕｡)づ", "abrazo", "hug", "abrazar", "cuddle"),
        ("(っ´▽`)っ♥", "mandando amor", "sending love", "", ""),
        ("( ˘ ³˘)♥", "beso", "kiss", "besito", "smooch"),
        ("(*˘︶˘*).｡.:*♡", "soñando con amor", "dreamy love", "", ""),
        ("♡(｡- ω -)", "cariño", "affection", "", ""),
        ("(◍•ᴗ•◍)❤", "corazón tierno", "sweet heart", "", "cute"),
        ("(´｡• ᵕ •｡`) ♡", "ternura", "tenderness", "", "aww"),
        ("(つ≧▽≦)つ", "abrazo emocionado", "excited hug", "abrazar", "cuddle"),
    ]),
    (ExtraGroup(N_("Tristeza"), "😢", True), "triste llorar pena lágrimas", "sad cry tears", [
        ("(╥﹏╥)", "llorando", "crying", "", ""),
        ("(ಥ﹏ಥ)", "llanto", "sobbing", "", "sob"),
        ("(；へ：)", "triste", "sad", "", ""),
        ("(´；ω；`)", "lágrimas", "tears", "", ""),
        ("( ╥ω╥ )", "pucheros", "pouting tears", "", ""),
        ("(ノ_<。)", "secándose las lágrimas", "wiping tears", "", ""),
        ("(个_个)", "llorando a mares", "crying rivers", "", ""),
        ("(｡•́︿•̀｡)", "decepcionado", "disappointed", "", ""),
        ("(︶︹︺)", "deprimido", "gloomy", "", ""),
        ("o(〒﹏〒)o", "llanto desesperado", "wailing", "", ""),
    ]),
    (ExtraGroup(N_("Enojo"), "😠", True), "enojado bravo rabia furia", "angry mad rage", [
        ("(╬ Ò﹏Ó)", "furioso", "furious", "", ""),
        ("(ಠ益ಠ)", "rabia", "rage", "", ""),
        ("(ノಠ益ಠ)ノ", "explotando de rabia", "raging", "", ""),
        ("(｀Д´)", "gritando", "yelling", "", ""),
        ("(￣^￣)", "indignado", "indignant", "orgullo", "hmph"),
        ("(¬_¬)", "mirada de reojo", "side-eye", "sospecha", "suspicious"),
        ("ಠ_ಠ", "mirada de desaprobación", "look of disapproval", "", ""),
        ("(・`ω´・)", "molesto", "annoyed", "", ""),
        ("٩(╬ʘ益ʘ╬)۶", "furia total", "total fury", "", ""),
    ]),
    (ExtraGroup(N_("Sorpresa"), "😲", True), "sorpresa asombro nervios", "surprise shock nervous", [
        ("(⊙_⊙)", "asombrado", "astonished", "", ""),
        ("(°o°)", "sorprendido", "surprised", "", ""),
        ("Σ(°△°|||)", "en shock", "shocked", "", ""),
        ("(O_O;)", "nervioso", "nervous", "", ""),
        ("(・_・;)", "incómodo", "awkward", "", ""),
        ("(；・∀・)", "sudando", "sweating", "", ""),
        ("(゜ロ゜)", "boquiabierto", "jaw drop", "", ""),
        ("w(°ｏ°)w", "impactado", "amazed", "", "wow"),
        ("(⊙﹏⊙✿)", "asustado", "scared", "miedo", "fear"),
    ]),
    (ExtraGroup(N_("Saludos"), "👋", True), "saludo hola adiós", "greeting hello hi bye wave", [
        ("(＾▽＾)/", "hola", "hi", "", ""),
        ("ヾ(＾∇＾)", "saludando", "waving", "", ""),
        ("(・ω・)ノ", "hola tímido", "shy hello", "", ""),
        ("(*・ω・)ﾉ", "adiós", "bye", "", ""),
        ("( ´ ▽ ` )ﾉ", "chao", "see you", "", ""),
        ("(￣▽￣)ノ", "qué tal", "hey", "", ""),
        ("(o´▽`o)ﾉ", "buenos días", "good morning", "", ""),
        ("m(_ _)m", "reverencia", "bow", "gracias perdón disculpa", "thanks sorry"),
        ("(｡•̀ᴗ-)✧", "guiño", "wink", "", ""),
    ]),
    (ExtraGroup(N_("Dudas"), "🤷", True), "duda no sé encogerse", "shrug doubt dunno whatever", [
        ("¯\\_(ツ)_/¯", "encogerse de hombros", "shrug", "", ""),
        ("┐(￣ヘ￣)┌", "ni idea", "no idea", "", ""),
        ("╮(─▽─)╭", "qué se le va a hacer", "oh well", "", ""),
        ("┐(´～`)┌", "da igual", "whatever", "", ""),
        ("(・・？)", "confundido", "confused", "", ""),
        ("(￣～￣;)", "pensando", "thinking", "", "hmm"),
        ("(⊙_☉)", "desconcertado", "puzzled", "", ""),
        ("(´-ω-`)", "suspiro", "sigh", "", ""),
        ("┑(￣Д ￣)┍", "en serio", "seriously", "", ""),
    ]),
    (ExtraGroup(N_("Acción"), "🙃", True), "acción", "action", [
        ("(╯°□°)╯︵ ┻━┻", "voltear la mesa", "table flip", "rabia mesa", "flip"),
        ("┬─┬ノ( º _ ºノ)", "poner la mesa en su sitio", "put the table back", "mesa calma", "unflip"),
        ("┻━┻ ︵ヽ(`Д´)ﾉ︵ ┻━┻", "voltear dos mesas", "double table flip", "mesa rabia", "flip"),
        ("(ง'̀-'́)ง", "listo para pelear", "ready to fight", "pelea boxeo", "fight"),
        ("(•̀ᴗ•́)و", "a por ello", "let's go", "ánimo vamos", "go"),
        ("ᕦ(ò_óˇ)ᕤ", "fuerza", "flexing", "músculo gimnasio", "strong gym"),
        ("(⌐■_■)", "con gafas de sol", "deal with it", "lentes", "cool sunglasses"),
        ("( •_•)>⌐■-■", "poniéndose las gafas", "putting on sunglasses", "lentes", "cool"),
        ("┗(＾0＾)┓", "bailando", "dancing", "baile fiesta", "dance party"),
        ("♪┏(・o･)┛♪", "baile con música", "dance with music", "bailar", "dance"),
        ("(－_－) zzZ", "durmiendo", "sleeping", "sueño dormir", "sleep tired"),
        ("φ(．．)", "tomando notas", "taking notes", "escribir", "write"),
    ]),
    (ExtraGroup(N_("Animales"), "🐱", True), "animal", "animal", [
        ("(=^･ω･^=)", "gato", "cat", "", "kitty"),
        ("ฅ^•ﻌ•^ฅ", "gatito", "kitten", "gato", "cat"),
        ("ʕ•ᴥ•ʔ", "oso", "bear", "", ""),
        ("ʕ •̀ ω •́ ʔ", "oso decidido", "determined bear", "", ""),
        ("U・ᴥ・U", "perro", "dog", "", ""),
        ("(V●ᴥ●V)", "perrito", "puppy", "perro", "dog"),
        ("(・⊝・)", "pajarito", "bird", "pollito", "chick"),
        ("(•ㅅ•)", "conejito", "bunny", "conejo", "rabbit"),
        (">°))))彡", "pez", "fish", "", ""),
        ("くコ:彡", "calamar", "squid", "", ""),
        ("~>°)～～～", "serpiente", "snake", "", ""),
    ]),
]

# -- symbols: (text, Spanish name, more Spanish words, more English words) --------------------------

_SYMBOLS: list[tuple[ExtraGroup, str, str, list[tuple[str, str, str, str]]]] = [
    (ExtraGroup(N_("Flechas"), "→", False), "flecha", "arrow", [
        ("→", "flecha a la derecha", "derecha", "right"), ("←", "flecha a la izquierda", "izquierda", "left"),
        ("↑", "flecha hacia arriba", "arriba", "up"), ("↓", "flecha hacia abajo", "abajo", "down"),
        ("↔", "flecha izquierda y derecha", "", ""), ("↕", "flecha arriba y abajo", "", ""),
        ("⇒", "flecha doble a la derecha", "implica entonces", "implies then"),
        ("⇐", "flecha doble a la izquierda", "", ""), ("⇔", "flecha doble en ambos sentidos", "equivale si y solo si", "iff"),
        ("↗", "flecha arriba a la derecha", "diagonal sube", "diagonal"),
        ("↘", "flecha abajo a la derecha", "diagonal baja", "diagonal"),
        ("↙", "flecha abajo a la izquierda", "diagonal", "diagonal"),
        ("↖", "flecha arriba a la izquierda", "diagonal", "diagonal"),
        ("➜", "flecha gruesa a la derecha", "derecha", "right"), ("➤", "punta de flecha", "derecha", "right"),
        ("⟶", "flecha larga a la derecha", "derecha", "right"), ("⟵", "flecha larga a la izquierda", "izquierda", "left"),
        ("↩", "flecha de regreso", "volver responder", "return reply"), ("↪", "flecha curva a la derecha", "", ""),
        ("↻", "girar a la derecha", "recargar repetir", "reload redo"),
        ("↺", "girar a la izquierda", "deshacer", "undo"), ("⇄", "intercambiar", "cambio", "swap"),
        ("⇅", "subir y bajar", "ordenar", "sort"), ("⤴", "flecha curva hacia arriba", "", ""),
        ("⤵", "flecha curva hacia abajo", "", ""),
    ]),
    (ExtraGroup(N_("Matemáticas"), "±", False), "matemáticas", "math", [
        ("−", "signo menos", "restar resta", "minus"), ("±", "más o menos", "", "plus minus"),
        ("×", "multiplicación", "por multiplicar", "times multiply"), ("÷", "división", "dividir", "divide"),
        ("≠", "distinto de", "diferente no igual", "not equal"), ("≈", "aproximadamente igual", "casi", "approx"),
        ("≡", "idéntico a", "equivalente", "identical"), ("≤", "menor o igual que", "", "less or equal"),
        ("≥", "mayor o igual que", "", "greater or equal"), ("∞", "infinito", "", "infinity"),
        ("√", "raíz cuadrada", "raiz", "square root"), ("∛", "raíz cúbica", "raiz", "cube root"),
        ("∑", "sumatoria", "suma sigma", "sum"), ("∏", "productoria", "producto", "product"),
        ("∫", "integral", "", ""), ("∂", "derivada parcial", "", "partial"), ("∆", "incremento", "delta", "delta"),
        ("∇", "nabla", "gradiente", "gradient"), ("∈", "pertenece a", "conjunto", "element of set"),
        ("∉", "no pertenece a", "conjunto", "not element set"), ("⊂", "subconjunto", "", "subset"),
        ("⊃", "superconjunto", "", "superset"), ("∪", "unión", "conjunto", "union set"),
        ("∩", "intersección", "conjunto", "intersection set"), ("∀", "para todo", "", "for all"),
        ("∃", "existe", "", "exists"), ("∅", "conjunto vacío", "vacio", "empty set"),
        ("∧", "y lógico", "", "and"), ("∨", "o lógico", "", "or"), ("¬", "negación", "no", "not"),
        ("∝", "proporcional a", "", "proportional"), ("∠", "ángulo", "", "angle"),
        ("⊥", "perpendicular", "", ""), ("∥", "paralelo", "", "parallel"),
        ("°", "grados", "grado temperatura ángulo", "degree"), ("′", "prima", "minutos pies", "prime minutes feet"),
        ("″", "doble prima", "segundos pulgadas", "seconds inches"), ("‰", "por mil", "", "per mille"),
        ("µ", "micro", "", "micro"), ("∴", "por lo tanto", "", "therefore"),
        ("∵", "porque", "", "because"),
    ]),
    (ExtraGroup(N_("Números"), "½", False), "número", "number", [
        *[(ch, f"superíndice {n}", "exponente potencia" + (" al cuadrado" if n == 2 else " al cubo" if n == 3 else ""),
           "superscript power" + (" squared" if n == 2 else " cubed" if n == 3 else ""))
          for n, ch in enumerate("⁰¹²³⁴⁵⁶⁷⁸⁹")],
        ("ⁿ", "superíndice n", "exponente", "superscript"),
        *[(ch, f"subíndice {n}", "", "subscript") for n, ch in enumerate("₀₁₂₃₄")],
        ("½", "un medio", "mitad fracción", "half fraction"), ("⅓", "un tercio", "fracción", "third fraction"),
        ("⅔", "dos tercios", "fracción", "fraction"), ("¼", "un cuarto", "fracción", "quarter fraction"),
        ("¾", "tres cuartos", "fracción", "fraction"), ("⅕", "un quinto", "fracción", "fifth fraction"),
        ("⅛", "un octavo", "fracción", "eighth fraction"),
        *[(ch, f"número romano {r}", "romano", "roman") for ch, r in
          zip("ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅬⅭⅮⅯ", ["1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "50", "100", "500", "1000"])],
        *[(ch, f"número {n} en círculo", "", "circled") for n, ch in enumerate("①②③④⑤⑥⑦⑧⑨⑩", 1)],
        ("№", "numeral", "número", "number"), ("º", "ordinal masculino", "primero grado", "ordinal"),
        ("ª", "ordinal femenino", "primera", "ordinal"),
    ]),
    (ExtraGroup(N_("Monedas"), "€", False), "moneda dinero", "currency money", [
        ("€", "euro", "", ""), ("£", "libra esterlina", "", "pound"), ("¥", "yen o yuan", "", "yen yuan"),
        ("¢", "centavo", "céntimo", "cent"), ("₿", "bitcoin", "", ""), ("₽", "rublo", "", "ruble"),
        ("₹", "rupia india", "", "rupee"), ("₩", "won", "", ""), ("₪", "séquel", "", "shekel"),
        ("₺", "lira turca", "", "lira"), ("₴", "grivna", "", "hryvnia"), ("₱", "peso filipino", "", "peso"),
        ("₡", "colón costarricense", "", "colon"), ("₲", "guaraní", "", "guarani"), ("₫", "dong", "", ""),
        ("฿", "baht", "", ""), ("₦", "naira", "", ""), ("¤", "signo de moneda", "", "currency sign"),
    ]),
    (ExtraGroup(N_("Puntuación"), "«", False), "puntuación tipografía", "punctuation typography", [
        ("«", "comillas latinas de apertura", "comillas angulares", "guillemet quote"),
        ("»", "comillas latinas de cierre", "comillas angulares", "guillemet quote"),
        ("“", "comillas inglesas de apertura", "comillas", "quote"), ("”", "comillas inglesas de cierre", "comillas", "quote"),
        ("‘", "comilla simple de apertura", "comillas", "quote"), ("’", "comilla simple de cierre", "apóstrofo", "apostrophe"),
        ("„", "comillas bajas", "", "low quote"), ("‹", "comilla angular simple de apertura", "", ""),
        ("›", "comilla angular simple de cierre", "", ""), ("¿", "signo de interrogación de apertura", "pregunta", "question"),
        ("¡", "signo de exclamación de apertura", "", "exclamation"), ("…", "puntos suspensivos", "", "ellipsis"),
        ("—", "raya", "guion largo", "em dash"), ("–", "semirraya", "guion medio", "en dash"),
        ("•", "viñeta", "punto lista", "bullet"), ("·", "punto medio", "", "middle dot"),
        ("¶", "calderón", "párrafo", "pilcrow paragraph"), ("§", "sección", "párrafo", "section"),
        ("†", "cruz", "daga obelisco", "dagger"), ("‡", "doble cruz", "", "double dagger"),
        ("※", "marca de referencia", "", "reference mark"), ("‽", "interrobang", "", ""),
        ("⁂", "asterismo", "", "asterism"), ("‖", "doble barra", "", "double bar"),
    ]),
    (ExtraGroup(N_("Signos"), "©", False), "signo", "sign", [
        ("©", "copyright", "derechos de autor", ""), ("®", "marca registrada", "", "registered"),
        ("™", "marca comercial", "", "trademark tm"), ("℃", "grados Celsius", "temperatura", "celsius"),
        ("℉", "grados Fahrenheit", "temperatura", "fahrenheit"), ("⚠", "advertencia", "peligro cuidado", "warning"),
        ("☢", "radiactivo", "", "radioactive"), ("☣", "riesgo biológico", "", "biohazard"),
        ("♀", "femenino", "mujer", "female woman"), ("♂", "masculino", "hombre", "male man"),
        ("☮", "paz", "", "peace"), ("☯", "yin yang", "", ""), ("☠", "calavera", "peligro", "skull"),
        ("♻", "reciclaje", "reciclar", "recycle"), ("⚓", "ancla", "", "anchor"), ("☎", "teléfono", "", "phone"),
        ("✉", "sobre", "correo carta", "mail envelope"), ("✂", "tijeras", "cortar", "scissors cut"),
        ("✎", "lápiz", "editar", "pencil edit"), ("✈", "avión", "", "plane"),
        ("⌘", "tecla comando", "mac", "command key"), ("⌥", "tecla opción", "mac alt", "option key"),
        ("⇧", "tecla mayúsculas", "shift", "shift key"), ("⌫", "borrar", "retroceso", "backspace delete"),
        ("⏎", "tecla intro", "enter", "return enter"), ("⌀", "diámetro", "", "diameter"),
    ]),
    (ExtraGroup(N_("Formas"), "★", False), "forma marca", "shape mark", [
        ("✓", "visto", "check correcto hecho", "check tick done"), ("✔", "visto grueso", "check correcto", "check tick"),
        ("✗", "equis", "incorrecto no", "cross wrong"), ("✘", "equis gruesa", "incorrecto", "cross"),
        ("★", "estrella", "", "star"), ("☆", "estrella vacía", "", "star outline"), ("✦", "estrella de cuatro puntas", "brillo", "sparkle"),
        ("✧", "destello", "brillo", "sparkle"), ("♥", "corazón", "", "heart"), ("♡", "corazón vacío", "", "heart outline"),
        ("♦", "diamante", "rombo", "diamond"), ("♣", "trébol", "", "club"), ("♠", "pica", "", "spade"),
        ("●", "círculo negro", "punto", "circle dot"), ("○", "círculo vacío", "", "circle"),
        ("◉", "ojo de buey", "círculo", "fisheye"), ("■", "cuadrado negro", "", "square"),
        ("□", "cuadrado vacío", "", "square"), ("▪", "cuadrado pequeño", "", "small square"),
        ("▲", "triángulo arriba", "", "triangle up"), ("△", "triángulo vacío", "", "triangle"),
        ("▼", "triángulo abajo", "", "triangle down"), ("▶", "triángulo derecha", "play", "play"),
        ("◀", "triángulo izquierda", "", "triangle left"), ("◆", "rombo negro", "", "diamond"),
        ("◇", "rombo vacío", "", "diamond"), ("❖", "rombo con cruz", "", ""),
        ("☐", "casilla vacía", "checkbox", "checkbox"), ("☑", "casilla marcada", "checkbox", "checked box"),
        ("☒", "casilla con equis", "checkbox", "crossed box"), ("♪", "nota musical", "música", "music note"),
        ("♫", "notas musicales", "música", "music notes"), ("☀", "sol", "", "sun"), ("☁", "nube", "", "cloud"),
        ("☂", "paraguas", "lluvia", "umbrella"), ("☃", "muñeco de nieve", "", "snowman"),
        ("☾", "luna", "", "moon"), ("⚡", "rayo", "", "lightning"), ("✿", "flor", "", "flower"),
        ("❄", "copo de nieve", "", "snowflake"),
    ]),
    (ExtraGroup(N_("Griego"), "Ω", False), "griego letra", "greek letter", [
        *[(ch, f"{name} minúscula", "", "") for ch, name in zip(
            "αβγδεζηθικλμνξοπρστυφχψω",
            ["alfa", "beta", "gamma", "delta", "épsilon", "zeta", "eta", "theta", "iota", "kappa", "lambda", "mu",
             "nu", "xi", "ómicron", "pi", "rho", "sigma", "tau", "ípsilon", "fi", "ji", "psi", "omega"])],
        *[(ch, f"{name} mayúscula", "", "") for ch, name in zip(
            "ΓΔΘΛΞΠΣΦΨΩ", ["gamma", "delta", "theta", "lambda", "xi", "pi", "sigma", "fi", "psi", "omega"])],
    ]),
]


# What people type when the symbol isn't on their keyboard: found by typing it exactly.
ASCII_FORMS = {
    "→": ["->"], "←": ["<-"], "↔": ["<->"], "⇒": ["=>"], "⇔": ["<=>"], "⟶": ["-->"], "⟵": ["<--"],
    "≠": ["!=", "=/="], "≤": ["<="], "≥": [">="], "±": ["+-", "+/-"], "≈": ["~="], "×": ["*"], "÷": ["/"],
    "½": ["1/2"], "¼": ["1/4"], "¾": ["3/4"], "⅓": ["1/3"], "⅔": ["2/3"], "²": ["^2"], "³": ["^3"],
    "©": ["(c)"], "®": ["(r)"], "™": ["(tm)"], "…": ["..."], "—": ["---"], "–": ["--"], "•": ["*"],
    "°": ["deg"], "✓": ["v"], "✗": ["x"], "♥": ["<3"], "€": ["eur"],
}


def _english_name(text: str) -> str:
    try:
        return unicodedata.name(text).lower() if len(text) == 1 else ""
    except ValueError:
        return ""


@lru_cache(maxsize=1)
def sections() -> dict[str, Section]:
    out: dict[str, Section] = {}
    kao = Section(KAOMOJI, N_("Kaomoji"), [g for g, *_rest in _KAOMOJI])
    for gi, (_g, kw_es, kw_en, entries) in enumerate(_KAOMOJI):
        for text, es, en, more_es, more_en in entries:
            kao.items.append(Emoji(text, gi, 0.0, len(kao.items), {"es": es, "en": en},
                                   {"es": (*more_es.split(), *kw_es.split()), "en": (*more_en.split(), *kw_en.split())},
                                   emoticons=[text]))
    sym = Section(SYMBOLS, N_("Símbolos"), [g for g, *_rest in _SYMBOLS])
    for gi, (_g, kw_es, kw_en, entries) in enumerate(_SYMBOLS):
        for text, es, more_es, more_en in entries:
            en = _english_name(text) or es
            sym.items.append(Emoji(text, gi, 0.0, len(sym.items), {"es": es, "en": en},
                                   {"es": (*more_es.split(), *kw_es.split()), "en": (*more_en.split(), *kw_en.split())},
                                   emoticons=[text, *ASCII_FORMS.get(text, [])]))
    for section in (kao, sym):
        section.texts = {e.char for e in section.items}
        out[section.key] = section
    return out


def codepoints(text: str) -> str:
    return " ".join(f"U+{ord(c):04X}" for c in text)
