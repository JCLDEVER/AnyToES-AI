"""Términos frecuentes del juego, fijados ANTES de traducir.

La IA traduce de a lotes y no recuerda lo que decidió en otro lote: un lugar, un objeto o un
título que se repite ("Soul Ledger", "Underworld") puede salir de tres formas distintas, y un
nombre propio puede salir traducido en unas líneas y no en otras. Aquí se buscan, sin IA, los
nombres que el juego escribe con mayúscula a mitad de frase y se repiten; después la IA
decide UNA traducción para cada uno (de una vez, viendo líneas de ejemplo y, si ya están
traducidas, cómo se tradujeron: así sigue lo que el juego ya usa) y queda en el
glosario ("terminos"), que el autor puede cambiar.

Solo se proponen términos que casi nunca aparecen en minúscula: el glosario no distingue
mayúsculas, y fijar "Death" -> "Muerte" obligaría a poner "Muerte" también donde dice "death".
"""
import re
from collections import Counter

from . import glosario as glos
from . import marcas

MINIMO_LINEAS = 5      # líneas en que debe aparecer
MAXIMO = 40            # candidatos por corrida (los más frecuentes)
MINUSCULA_MAX = 0.25   # veces en minúscula / veces con mayúscula
EJEMPLOS = 3           # líneas de ejemplo para la IA
EJEMPLO_LARGO = 120    # largo preferido de cada ejemplo (letras)

PALABRA = re.compile(r"[A-Za-zÀ-ÿ]+(?:['’][A-Za-zÀ-ÿ]+)*")
# Palabras que unen las partes de un nombre ("Lord of the Dead").
UNION = {"of", "the", "de", "del", "la", "von", "van"}
# Tratamientos: se traducen solos ("Mister" -> "señor"); el nombre es lo que sigue.
TRATAMIENTO = {"mr", "mrs", "ms", "dr", "mister", "miss", "missus", "sir", "madam", "madame"}
# Con mayúscula siempre, pero no son términos del juego.
NO_TERMINO = {"i", "i'm", "i'll", "i've", "i'd", "ok", "okay", "oh", "tv"}
# Lo que deja la palabra siguiente al principio de una frase.
INICIO = set(".!?:;\"“”«»()[]<>—–-…*~")


def _limpio(texto):
    texto = marcas.CODIGO.sub(lambda m: "\n" if m.group(0) == "\\n" else " ", texto)
    return texto.replace("\\\"", "\"")


def _es_titulo(palabras):
    """Línea En Mayúscula Cada Palabra: ahí la mayúscula no dice nada."""
    return len(palabras) >= 3 and sum(p[0].isupper() for p in palabras) >= 0.7 * len(palabras)


def _mayuscula(p):
    return p[0].isupper() and not (len(p) > 1 and p.isupper())


def _corridas(texto):
    """[(nombre, al_inicio)]: grupos de palabras con mayúscula ("Grim Reaper", "Lord of the
    Dead"). al_inicio: la primera palabra abre una frase (su mayúscula puede ser solo eso)."""
    ms = list(PALABRA.finditer(texto))
    if _es_titulo([m.group(0) for m in ms]):
        return []
    salida, i = [], 0
    while i < len(ms):
        if not _mayuscula(ms[i].group(0)):
            i += 1
            continue
        j = i
        while True:
            k = j + 1
            while k < len(ms) and ms[k].group(0).lower() in UNION and not _mayuscula(ms[k].group(0)):
                k += 1
            pegado = k < len(ms) and re.fullmatch(r"\s+", texto[ms[k - 1].end():ms[k].start()])
            if k < len(ms) and _mayuscula(ms[k].group(0)) and pegado \
                    and all(re.fullmatch(r"\s+", texto[ms[x].end():ms[x + 1].start()])
                            for x in range(j, k)):
                j = k
            else:
                break
        antes = texto[:ms[i].start()].rstrip()
        salida.append((texto[ms[i].start():ms[j].end()], not antes or antes[-1] in INICIO))
        i = j + 1
    return salida


def _quitar_extremos(nombre, al_inicio, minusculas):
    """Quita el "'s" final, los tratamientos del principio y, si abre la frase, la primera
    palabra cuando es una palabra común ("The", "Your")."""
    nombre = re.sub(r"['’]s$", "", nombre)
    partes = nombre.split()
    while partes and (partes[0].lower().rstrip(".") in TRATAMIENTO
                      or (al_inicio and minusculas[partes[0].lower()] >= 2)):
        partes, al_inicio = partes[1:], False
    while partes and partes[0].lower() in UNION:   # "Is the Soul Archive" -> "the Soul..."
        partes = partes[1:]
    while partes and partes[-1].lower() in UNION:
        partes = partes[:-1]
    return " ".join(partes), al_inicio


def candidatos(entradas, glosario, minimo=MINIMO_LINEAS, maximo=MAXIMO):
    """[(término, líneas, ejemplos)], los más frecuentes primero. ejemplos: hasta
    EJEMPLOS (original, traducción o None). Sin los nombres de
    personajes, los términos del glosario y los ya revisados en otra corrida."""
    textos = {}
    for e in entradas:
        if e.get("parte", "texto") == "texto" and e.get("tipo") in ("dialogo", "texto"):
            t = _limpio(e["original"])
            if t not in textos or (e.get("traduccion") and not textos[t][1]):
                hecha = e.get("traduccion") if e.get("traduccion") != e["original"] else None
                textos[t] = (e["original"], hecha)
    # Veces que cada palabra va en minúscula (para saber si es común o un nombre).
    minusculas = Counter(p for t in textos for p in PALABRA.findall(t) if p.islower())
    lineas, ejemplo = Counter(), {}
    for t, (original, hecha) in textos.items():
        vistos = set()
        for nombre, al_inicio in _corridas(t):
            nombre, al_inicio = _quitar_extremos(nombre, al_inicio, minusculas)
            if not nombre or al_inicio or nombre.lower().replace("’", "'") in NO_TERMINO:
                continue
            if nombre not in vistos:
                vistos.add(nombre)
                lineas[nombre] += 1
                ejemplo.setdefault(nombre, []).append((original, hecha))
    conocidos = {n.lower() for n in glosario.get("terminos", {})}
    conocidos |= {n.lower() for n in glosario.get("terminos_vistos", [])}
    conocidos |= {(p.get("nombre") or "").lower() for p in glosario.get("personajes", {}).values()}
    salida = []
    for nombre, n in lineas.most_common():
        if n < minimo or len(salida) >= maximo:
            break
        if nombre.lower() in conocidos or len(nombre) < 3:
            continue
        # En minúscula también (palabra común con mayúscula de título): no se fija.
        bajas = sum(len(re.findall(r"(?<![\w'’])%s(?![\w'’])" % re.escape(nombre.lower()), t))
                    for t in textos)
        if bajas > MINUSCULA_MAX * n:
            continue
        # Ejemplos de largo medio: una línea muy corta ("Jump to Beyond the Bet") no dice qué es.
        ejs = sorted(ejemplo[nombre], key=lambda x: abs(len(x[0]) - EJEMPLO_LARGO))
        salida.append((nombre, n, ejs[:EJEMPLOS]))
    return salida


def _valida(termino, traduccion):
    t = (traduccion or "").strip().strip("\"'«»“”")
    if not t or "⟦" in t or "\n" in t or len(t) > 3 * len(termino) + 12:
        return None
    return t


# Decisión desde lo ya traducido (juego a medias): la forma que más se usa.
MIN_TRADUCIDAS = 3     # líneas ya traducidas con el término para decidir sin IA
COBERTURA = 0.4        # parte de esas líneas que debe llevar la forma elegida
PROPIA = 0.5           # la forma casi solo aparece junto al término (no es palabra común)
PALABRA_ES = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")
BORDE_ES = {"de", "del", "la", "el", "los", "las", "un", "una", "y", "a", "en", "al", "lo",
            "que", "su", "sus", "tu", "tus", "mi", "mis", "con", "por", "para"}
# Palabras comunes: una forma hecha solo de estas no es la traducción de un término (con pocas
# líneas de muestra, "no" o "más" pueden repetirse por casualidad).
COMUNES_ES = set("""
ahora aquí allí algo alguien bien cada casi como cómo cosa cuando cuándo desde donde dónde
ella ellos eres esta está estás este esto estoy esos esas fuera gente hace hacer hasta hola
luego mejor menos mismo mucho muchos mucha muy nada nadie nunca otra otro otros pero poco
porque puede puedes puedo quiero quieres sabes sobre solo sólo también tanto tengo tiene
tienes todo todos toda vamos verdad veces cosas entonces bueno buena claro gracias tiempo
""".split())


def _ngramas(texto, n_max=6):
    ps = PALABRA_ES.findall(_limpio(texto))
    salida = {}
    for n in range(1, n_max + 1):
        for i in range(len(ps) - n + 1):
            g = ps[i:i + n]
            if g[0].lower() in BORDE_ES or g[-1].lower() in BORDE_ES:
                continue
            if not any(len(p) >= 4 and p.lower() not in COMUNES_ES for p in g):
                continue
            salida.setdefault(" ".join(g).lower(), " ".join(g))
    return salida


def _de_lo_traducido(termino, con, todas):
    """La traducción que el juego ya usa para el término, o None si no hay una clara.
    con: traducciones de las líneas con el término; todas: Counter de n-gramas de todas.
    Gana el original tal cual (nombre que no se traduce) o la forma que más líneas cubre."""
    if not con:
        return None
    grams = [_ngramas(t) for t in con]
    cuenta = Counter(g for gs in grams for g in gs)
    mejor = None
    for g, c in cuenta.items():
        if c < COBERTURA * len(con) or c < PROPIA * todas[g]:
            continue
        # A igual cobertura gana la forma más larga: "Más allá de la apuesta", no "Más".
        clave = (g == termino.lower(), c, len(g.split()))
        if mejor is None or clave > mejor[0]:
            mejor = (clave, g)
    if mejor is None:
        return None
    g = mejor[1]
    return Counter(gs[g] for gs in grams if g in gs).most_common(1)[0][0]


MUESTRAS = 4           # líneas de muestra que se traducen por término sin datos
MIN_MUESTRAS = 2       # muestras traducidas para decidir con ellas


def _tiene(glosario, t, original):
    return t.lower() in original.lower() and glos.aparece_termino(glosario, t, original)


def proponer(entradas, glosario, cliente, avisar=print, lote=20, traducir=None):
    """Fija una traducción para cada candidato y la agrega al glosario. Devuelve
    [(término, traducción)] agregados. Los candidatos quedan en "terminos_vistos" para no
    volver a proponerlos. Por orden:
    1. La forma que el juego ya usa en lo traducido (juego a medias).
    2. Si no hay datos y se da `traducir(lista de entradas)`: se traducen de verdad unas
       líneas de muestra de cada término (con contexto y validación, como cualquier línea; no
       se pierden) y se elige la forma que usan.
    3. Si no: la IA decide el término suelto (un modelo chico lo hace peor)."""
    cands = candidatos(entradas, glosario)
    agregados = []

    def fijar(t, tr):
        if tr:
            glosario.setdefault("terminos", {})[t] = tr
            agregados.append((t, tr))
        glosario.setdefault("terminos_vistos", []).append(t)

    def decidir(pendientes, minimo):
        # Una vez cada texto (las líneas repetidas no cuentan doble).
        hechas = list({e["original"]: (e["original"], e["traduccion"]) for e in entradas
                       if e.get("traduccion") and e["traduccion"] != e["original"]}.values())
        todas = Counter(g for _, t in hechas for g in _ngramas(t)) if pendientes else Counter()
        quedan = []
        for t, ejs in pendientes:
            con = [tr for o, tr in hechas if _tiene(glosario, t, o)]
            tr = _de_lo_traducido(t, con, todas) if len(con) >= minimo else None
            if tr:
                fijar(t, tr)
            else:
                quedan.append((t, ejs))
        return quedan

    a_ia = decidir([(t, ejs) for t, _, ejs in cands], MIN_TRADUCIDAS)
    if a_ia and traducir:
        muestras, vistas = [], set()
        for t, _ in a_ia:
            elegidas = {}   # una por texto (las repetidas no dicen nada nuevo)
            for e in entradas:
                if (e.get("traduccion") is None and e.get("parte", "texto") == "texto"
                        and e["original"] not in vistas and _tiene(glosario, t, e["original"])):
                    elegidas.setdefault(e["original"], e)
            orden = sorted(elegidas.values(), key=lambda e: abs(len(e["original"]) - EJEMPLO_LARGO))
            for e in orden[:MUESTRAS]:
                vistas.add(e["original"])
                muestras.append(e)
        if muestras:
            avisar("Términos: traduciendo %d líneas de muestra para decidir %d términos..."
                   % (len(muestras), len(a_ia)))
            traducir(muestras)
            a_ia = decidir(a_ia, MIN_MUESTRAS)
    for i in range(0, len(a_ia), lote):
        parte = a_ia[i:i + lote]
        try:
            respuesta = cliente.traducir_terminos([(t, [o for o, _ in ejs]) for t, ejs in parte])
        except Exception as err:   # sin IA no se fija nada; se reintenta en la próxima corrida
            avisar("Términos: la IA no respondió (%s); se intenta en la próxima corrida." % err)
            return agregados
        for t, _ in parte:
            fijar(t, _valida(t, respuesta.get(t)))
    return agregados
