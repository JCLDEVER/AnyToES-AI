"""Módulo Ren'Py.

Usa el sistema oficial de traducción de Ren'Py: los textos viven en
game/tl/<idioma>/*.rpy (generados con `renpy translate <idioma>`).
Los .rpy originales del juego nunca se tocan.

Dos tipos de bloque en esos archivos:
  translate spanish day1_fe95873b:      -> diálogo
      # m "Hello"                        (comentario con el original: no se toca)
      m "Hello"                          <- se reemplaza el texto entre comillas
  translate spanish strings:            -> textos de interfaz y menús
      old "Save"                         (no se toca)
      new "Save"                         <- se reemplaza el texto entre comillas
"""
import io
import os
import re
import shutil
import time

from .. import formato
from .. import marcas

# Literal de cadena de Ren'Py entre comillas dobles (respeta \" y \\).
CADENA = re.compile(r'"((?:[^"\\]|\\.)*)"')
IDENT = re.compile(r"[A-Za-z_]\w*")

# Primeras palabras de líneas que NO son diálogo aunque lleven comillas.
NO_DIALOGO = {
    "voice", "play", "queue", "stop", "show", "hide", "scene", "with", "window",
    "pause", "nvl", "python", "call", "jump", "return", "pass", "image", "define",
    "default", "init", "label", "menu", "if", "elif", "else", "while", "renpy",
}


def carpeta_tl(juego, idioma):
    return os.path.join(juego, "game", "tl", idioma)


def _leer(ruta):
    """Devuelve (bom, lineas) conservando los finales de línea exactos."""
    with io.open(ruta, "rb") as f:
        crudo = f.read()
    bom = crudo.startswith(b"\xef\xbb\xbf")
    texto = crudo[3:].decode("utf-8") if bom else crudo.decode("utf-8")
    return bom, texto.splitlines(True)


def _escribir(ruta, bom, lineas):
    datos = "".join(lineas).encode("utf-8")
    with io.open(ruta, "wb") as f:
        if bom:
            f.write(b"\xef\xbb\xbf")
        f.write(datos)


def _ubicar_nombre(linea):
    """Para `"Nombre" "texto"`: (inicio, fin) del nombre entre comillas, o None."""
    s = linea.lstrip()
    if not s.startswith('"'):
        return None
    primera = CADENA.match(s)
    if not primera or not CADENA.match(s[primera.end():].lstrip()):
        return None
    sangria = len(linea) - len(s)
    return sangria + primera.start(1), sangria + primera.end(1)


def _ubicar_dialogo(linea):
    """Busca el texto de un diálogo. Devuelve (inicio, fin, quien) del contenido
    entre comillas, o None si la línea no es un diálogo."""
    s = linea.lstrip()
    sangria = len(linea) - len(s)
    if s.startswith('"'):
        primera = CADENA.match(s)
        if not primera:
            return None
        resto = s[primera.end():]
        segunda = CADENA.match(resto.lstrip())
        if segunda:  # "Nombre" "texto": la primera cadena es quien habla
            desplaz = primera.end() + (len(resto) - len(resto.lstrip()))
            return (sangria + desplaz + segunda.start(1), sangria + desplaz + segunda.end(1),
                    primera.group(1))
        return sangria + primera.start(1), sangria + primera.end(1), None
    ident = IDENT.match(s)
    if not ident or ident.group(0) in NO_DIALOGO:
        return None
    resto = s[ident.end():]
    cadena = CADENA.match(resto.lstrip())
    if not cadena or not resto[:1].isspace():
        return None
    desplaz = ident.end() + (len(resto) - len(resto.lstrip()))
    return sangria + desplaz + cadena.start(1), sangria + desplaz + cadena.end(1), ident.group(0)


def _ubicar_new(linea):
    s = linea.lstrip()
    if not s.startswith("new "):
        return None
    sangria = len(linea) - len(s)
    cadena = CADENA.match(s[4:].lstrip())
    if not cadena:
        return None
    desplaz = 4 + (len(s[4:]) - len(s[4:].lstrip()))
    return sangria + desplaz + cadena.start(1), sangria + desplaz + cadena.end(1)


def _recorrer(lineas):
    """Genera (num_linea, tipo, id, inicio, fin, quien, parte) por cada texto
    traducible, y (num_linea, "aviso", texto) por cada línea que no se supo leer.
    parte = "texto" (lo que se dice) o "nombre" (quien habla escrito entre comillas)."""
    bloque = None
    id_bloque = None
    for n, linea in enumerate(lineas):
        s = linea.strip()
        if linea.startswith("translate "):
            partes = s.rstrip(":").split()
            id_bloque = partes[2] if len(partes) >= 3 else None
            bloque = "texto" if id_bloque == "strings" else "dialogo"
            if id_bloque in ("python", "style"):   # código por idioma: nada que traducir
                bloque = None
            continue
        if s and linea[:1] not in (" ", "\t", "#", "﻿"):
            bloque = None   # otra instrucción a nivel 0 (init python…): terminó el bloque
        if not s or s.startswith("#") or s.startswith("﻿#") or bloque is None:
            continue
        if bloque == "texto":
            if s.startswith("old "):
                continue
            pos = _ubicar_new(linea)
            if pos:
                yield n, "texto", None, pos[0], pos[1], None, "texto"
            else:
                yield n, "aviso", s
        else:
            pos = _ubicar_dialogo(linea)
            if pos:
                nom = _ubicar_nombre(linea)
                if nom:
                    yield n, "nombre", id_bloque + ":nombre", nom[0], nom[1], None, "nombre"
                yield n, "dialogo", id_bloque, pos[0], pos[1], pos[2], "texto"
            elif s != "pass":
                yield n, "aviso", s


def _archivos(carpeta):
    for raiz, _, nombres in os.walk(carpeta):
        for nombre in sorted(nombres):
            if nombre.endswith(".rpy"):
                ruta = os.path.join(raiz, nombre)
                yield os.path.relpath(ruta, carpeta).replace("\\", "/"), ruta


def carpeta_plantilla(juego, idioma):
    """Copia sin traducir de tl/<idioma> (la que genera el SDK). Va FUERA de game/
    para que Ren'Py no la cargue. Extraer e inyectar siempre parten de aquí."""
    return os.path.join(juego, "_traductor_plantilla", idioma)


def asegurar_plantilla(juego, idioma):
    """Crea la plantilla la primera vez (tl/<idioma> recién generado, sin traducir)."""
    plantilla = carpeta_plantilla(juego, idioma)
    if not os.path.isdir(plantilla):
        tl = carpeta_tl(juego, idioma)
        if not os.path.isdir(tl):
            raise FileNotFoundError("No existe %s. Hay que generarla con `renpy translate %s`."
                                    % (tl, idioma))
        shutil.copytree(tl, plantilla, ignore=shutil.ignore_patterns("*.rpyc"))
    return plantilla


def extraer(juego, idioma="spanish"):
    carpeta = asegurar_plantilla(juego, idioma)
    datos = formato.nuevo("renpy", idioma, juego)
    for rel, ruta in _archivos(carpeta):
        _, lineas = _leer(ruta)
        for item in _recorrer(lineas):
            if item[1] == "aviso":
                datos["avisos"].append("%s:%d: %s" % (rel, item[0] + 1, item[2]))
                continue
            n, tipo, ident, ini, fin, quien, parte = item
            e = {
                "archivo": rel, "linea": n, "parte": parte,
                "id": ident if ident else "%s:%d" % (rel, n),
                "tipo": tipo, "quien": quien,
                "original": lineas[n][ini:fin], "traduccion": None,
            }
            if rel == "common.rpy":
                # Textos del propio motor (accesibilidad, consola, sincronización):
                # no van en botones apretados del juego.
                e["largo_libre"] = True
            if rel == ARCHIVO_EXTRA and n >= 2 and lineas[n - 2].strip() == MARCA_CLAVE:
                e["nota"] = NOTA_CLAVE
            if (rel == ARCHIVO_EXTRA and n >= 2
                    and lineas[n - 2].strip().startswith(MARCA_PANTALLA.strip())):
                e["nota"] = NOTA_PANTALLA % lineas[n - 2].strip()[len(MARCA_PANTALLA.strip()):].strip()
            datos["entradas"].append(e)
    # Botones y rótulos con ancho conocido: la traducción debe caber en píxeles.
    medidas = anchos_pantallas(juego)
    for e in datos["entradas"]:
        if e["tipo"] == "texto" and not e.get("largo_libre") and e["original"] in medidas:
            e["ancho"] = medidas[e["original"]]
    return datos


def anchos_pantallas(juego):
    """{texto original: {"px", "fuente", "tam"}} de los textos de pantallas con ancho conocido."""
    from . import renpy_anchos
    rpy = [(rel, leer().decode("utf-8-sig", "replace"))
           for rel, leer in sorted(fuentes(juego).items()) if not _es_tl(rel)]
    try:
        return renpy_anchos.anchos(juego, rpy, archivos_juego(juego, (".ttf", ".otf")),
                                   os.path.join(juego, "_traductor", "_fuentes"))
    except Exception as err:   # sin medidas se usa el límite por letras de siempre
        print("Aviso: no se pudo medir el ancho de los botones (%s); se cuentan letras." % err)
        return {}


# ------------------------------------------------- textos en Python sin _() (renpy.input)

ARCHIVO_EXTRA = "traductor_extra.rpy"
MARCA_CLAVE = "# palabra clave"
NOTA_CLAVE = ("palabra clave que el jugador escribe en un cuadro de texto: tradúcela como "
              "la escribiría un jugador en español (breve, sin artículo; no la dejes en inglés)")
_LITERAL = r"""(['"])((?:(?!\{q})[^\\\n])*)\{q}"""
ENTRADA = re.compile(r"(?:(\w+)\s*=\s*)?renpy\.input\(\s*" + _LITERAL.format(q=2) + r"(.*)$", re.M)
DEFECTO = re.compile(r"default\s*=\s*" + _LITERAL.format(q=1))
OLD = re.compile(r'^\s*old\s+"((?:[^"\\]|\\.)*)"', re.M)


def _cadena_ok(s):
    return bool(s.strip()) and "\\" not in s and '"' not in s


def textos_python(juego):
    """Preguntas de renpy.input escritas sin _() (el motor no las pone en tl/) y las
    palabras con que el juego compara la respuesta ('vomit' in search_query).
    Devuelve [(pregunta, defecto o None, [palabras])] en orden de aparición."""
    salida = []
    vistas = set()
    for rel, leer in sorted(fuentes(juego).items()):
        if _es_tl(rel):
            continue
        texto = leer().decode("utf-8", "replace")
        for m in ENTRADA.finditer(texto):
            var, pregunta, resto = m.group(1), m.group(3), m.group(4)
            if not _cadena_ok(pregunta) or pregunta in vistas:
                continue
            vistas.add(pregunta)
            d = DEFECTO.search(resto)
            defecto = d.group(2) if d and _cadena_ok(d.group(2)) else None
            palabras = []
            if var:
                v = re.escape(var)
                patrones = (_LITERAL.format(q=1) + r"\s+in\s+" + v + r"\b",
                            r"\b" + v + r"(?:\.\w+\(\))*\s*==\s*" + _LITERAL.format(q=1))
                for p in patrones:
                    for k in re.finditer(p, texto):
                        if _cadena_ok(k.group(2)) and k.group(2) not in palabras:
                            palabras.append(k.group(2))
            salida.append((pregunta, defecto, palabras))
    return salida


# Textos de pantalla escritos sin _() (text "Continue", textbutton "Quit", Notify("…")):
# el motor no los pone en tl/, pero Ren'Py traduce todo texto al mostrarlo
# (substitute -> translate_string), así que basta con su old/new en "translate strings".
MARCA_PANTALLA = "# pantalla "
NOTA_PANTALLA = ("texto de la pantalla «%s» del juego. Si son nombres propios (personas, "
                 "estudios, marcas) déjalos tal cual")
_LIT = r'"((?:[^"\\\n]|\\.)*)"'
# El literal no debe ser parte de una expresión ("(" + who + ")", "{}".format(x), "%d" % n).
_SOLO = r'(?!\s*(?:\+|%|\.format|\[|if\b))'
PANTALLA = [
    re.compile(r'^[ \t]+(?:text|textbutton|label)\s+' + _LIT + _SOLO, re.M),
    re.compile(r'(?<![\w.])Notify\(\s*' + _LIT + r'\s*\)'),
    re.compile(r'renpy\.notify\(\s*' + _LIT + r'\s*\)'),
    re.compile(r'\btooltip\s+' + _LIT + _SOLO),
    re.compile(r'renpy\.say\(\s*\w+\s*,\s*' + _LIT + r'\s*[,)]'),
]
_NIVEL0 = re.compile(r'^(?:screen\s+(\w+)|[^\s#])', re.M)


def _es_lista_de_nombres(s):
    """'Púca, gifti3, Maelstrom Voice, Shy' (créditos): se deja tal cual, sin IA."""
    trozos = [t.strip() for t in s.split(",")]
    return (len(trozos) >= 3 and all(t and len(t.split()) <= 3 for t in trozos)
            and not any(w.lower() in PALABRAS_DE_FRASE for t in trozos for w in t.split()))


# Pantallas de créditos y de música (convención de Ren'Py: "credits", "music_room"): casi
# todo son nombres de personas, estudios, canciones y artistas, que no se traducen (la IA
# los traducía: "Kia" -> "Quién", "Ryo Lion" -> "Ryo León"). Ahí solo van los encabezados
# ("{b}Developed by{/b}") y las frases completas ("This game is dedicated to…").
_DE_NOMBRES = re.compile(r"(?i)credit|music")


def _encabezado_o_frase(s):
    visible = marcas.CODIGO.sub("", s).strip()
    if re.match(r"\s*\{(?:b|size|u)\b[^}]*\}", s) and "," not in visible:
        return True
    palabras = visible.split()
    return len(palabras) >= 6 and visible[-1:] in ".!?" and visible.count(",") < 3


# Palabras que delatan una frase (no una lista de nombres).
PALABRAS_DE_FRASE = {"the", "and", "of", "a", "an", "to", "in", "with", "for", "is", "are",
                     "you", "your", "it", "on", "or", "be", "was", "this", "that"}


def textos_pantalla(juego):
    """[(texto crudo, pantalla)] de los textos visibles escritos sin _(), en orden y sin
    repetir. Solo los que tienen palabras (no "x", ni rutas, ni solo variables)."""
    salida, vistos = [], set()
    for rel, leer in sorted(fuentes(juego).items()):
        if _es_tl(rel) or rel == ARCHIVO_EXTRA:
            continue
        texto = leer().decode("utf-8-sig", "replace")
        # Cada sentencia de nivel 0 abre un bloque: "screen x" o cualquier otra (label…).
        pantallas = [(m.start(), m.group(1)) for m in _NIVEL0.finditer(texto)]
        hallados = sorted((m.start(), m.group(1)) for p in PANTALLA for m in p.finditer(texto))
        for pos, s in hallados:
            visible = marcas.CODIGO.sub("", s)
            pantalla = next((n for p, n in reversed(pantallas) if p < pos), None)
            # Sin una palabra de verdad ("7:55PM", "20XX", "x"), rutas, webs, listas de
            # nombres y pantallas internas del motor o de sus herramientas ("_editor").
            if (s in vistos or not re.search(r"(?<!\w)[A-Za-zÀ-ÿ]{2,}(?!\w)", visible)
                    or re.fullmatch(r"[\w./-]+\.\w{2,4}", s)
                    or re.match(r"\s*(?:https?://|www\.)", visible)
                    or _es_lista_de_nombres(visible) or (pantalla or "").startswith("_")
                    or (_DE_NOMBRES.search(pantalla or "") and not _encabezado_o_frase(s))):
                continue
            vistos.add(s)
            salida.append((s, pantalla or os.path.splitext(os.path.basename(rel))[0]))
    return salida


def _contenido_extra(juego, idioma, carpeta):
    """Texto de traductor_extra.rpy, o None si el juego no lo necesita."""
    entradas = textos_python(juego)
    de_pantalla = textos_pantalla(juego)
    if not entradas and not de_pantalla:
        return None
    # Una cadena con dos traducciones crashea el juego: solo las que nadie tradujo ya.
    existentes = set()
    for rel, ruta in _archivos(carpeta):
        if rel != ARCHIVO_EXTRA:
            existentes.update(OLD.findall("".join(_leer(ruta)[1])))
    claves = ["        u\"%s\": [%s]," % (p, ", ".join("u\"%s\"" % k for k in ks))
              for p, _, ks in entradas if ks]
    l = ["# Generado por el traductor (se rehace en cada corrida: no lo edites).",
         "# Textos que el juego escribe sin _() y el motor no pone en tl/: preguntas de",
         "# renpy.input (y las palabras que compara con lo que escribe el jugador: si escribe",
         "# la palabra traducida, el juego recibe además la original) y textos de pantalla.",
         "# Borrarlo no rompe el juego.",
         ""]
    envolver = [
         "init 999 python:",
         "    def _traductor_envolver_input():",
         "        claves = {"] + claves + [
         "        }",
         "        original = renpy.input",
         "",
         "        def normal(s):",
         "            s = s.lower().strip()",
         "            for a, b in ((u\"\\u00e1\", u\"a\"), (u\"\\u00e9\", u\"e\"), (u\"\\u00ed\", u\"i\"),",
         "                         (u\"\\u00f3\", u\"o\"), (u\"\\u00fa\", u\"u\"), (u\"\\u00fc\", u\"u\")):",
         "                s = s.replace(a, b)",
         "            return s",
         "",
         "        def parecida(escrito, clave):",
         "            # Cada palabra de la clave (de 4+ letras) aparece por su raíz:",
         "            # 'vomitar' acepta 'vómito', 'vómitos'.",
         "            palabras = escrito.replace(u\"-\", u\" \").split()",
         "            raices = [w[:max(4, len(w) - 3)] for w in clave.replace(u\"-\", u\" \").split()",
         "                      if len(w) > 3]",
         "            return bool(raices) and all(any(p.startswith(r) for p in palabras) for r in raices)",
         "",
         "        cadena = (type(u\"\"), type(\"\"))   # Ren'Py 7 (Python 2) y 8 (Python 3)",
         "",
         "        def entrada(prompt, *args, **kwargs):",
         "            if args and isinstance(args[0], cadena):",
         "                args = (__(args[0]),) + args[1:]",
         "            elif isinstance(kwargs.get(\"default\"), cadena):",
         "                kwargs[\"default\"] = __(kwargs[\"default\"])",
         "            r = original(prompt, *args, **kwargs)",
         "            if not isinstance(r, cadena):",
         "                return r",
         "            escrito, extra = normal(r), []",
         "            for k in claves.get(prompt, ()):",
         "                es = normal(__(k))",
         "                if not es or es == normal(k):",
         "                    continue",
         "                if escrito == es:",
         "                    return k",
         "                if es in escrito or parecida(escrito, es):",
         "                    extra.append(k)",
         "            return r + u\" \" + u\" \".join(extra) if extra else r",
         "",
         "        renpy.input = entrada",
         "",
         "    _traductor_envolver_input()",
         ""]
    if entradas:
        l += envolver
    l.append("translate %s strings:" % idioma)
    agregadas = set()
    for pregunta, defecto, palabras in entradas:
        for texto, marca in ([(pregunta, "# pregunta")] + ([(defecto, "# texto inicial")] if defecto else [])
                             + [(k, MARCA_CLAVE) for k in palabras]):
            if texto in existentes or texto in agregadas:
                continue
            agregadas.add(texto)
            l += ["", "    " + marca, "    old \"%s\"" % texto, "    new \"%s\"" % texto]
    for texto, pantalla in de_pantalla:
        if texto in existentes or texto in agregadas:
            continue
        agregadas.add(texto)
        l += ["", "    " + MARCA_PANTALLA + pantalla, "    old \"%s\"" % texto,
              "    new \"%s\"" % texto]
    return "\n".join(l) + "\n"


def asegurar_extra(juego, idioma):
    """Crea o actualiza traductor_extra.rpy en la plantilla (de ahí lo copia la inyección
    a tl/). Devuelve (preguntas de renpy.input, textos de pantalla) que agregó."""
    carpeta = asegurar_plantilla(juego, idioma)
    ruta = os.path.join(carpeta, ARCHIVO_EXTRA)
    contenido = _contenido_extra(juego, idioma, carpeta)
    if contenido is None:
        for r in (ruta, os.path.join(carpeta_tl(juego, idioma), ARCHIVO_EXTRA)):
            if os.path.exists(r):
                os.remove(r)
        return 0, 0
    if not os.path.exists(ruta) or "".join(_leer(ruta)[1]) != contenido:
        _escribir(ruta, False, contenido.splitlines(True))
    return len(textos_python(juego)), contenido.count("\n    " + MARCA_PANTALLA)


# ------------------------------------------------ fuentes sin letras del español

ARCHIVO_FUENTES = "traductor_fuentes.rpy"
LETRAS_ES = "áéíóúÁÉÍÓÚñÑüÜ¿¡"
FUENTE_RESPALDO = "DejaVuSans.ttf"   # viene con todo juego Ren'Py (renpy/common)


def letras_faltantes(datos_fuente, letras):
    """Letras de `letras` que la fuente (bytes de un .ttf/.otf) no puede dibujar.
    None si no se pudo leer la fuente."""
    import io as _io
    try:
        from fontTools.ttLib import TTFont
        mapa = TTFont(_io.BytesIO(datos_fuente), lazy=True, fontNumber=0).getBestCmap() or {}
    except Exception:
        return None
    return "".join(c for c in letras if ord(c) not in mapa)


def revisar_fuentes(juego, textos=()):
    """{fuente (ruta relativa a game/): letras que le faltan} para las fuentes del juego a
    las que les falta alguna letra del español o de las traducciones."""
    letras = set(LETRAS_ES)
    for t in textos:
        letras.update(c for c in t if ord(c) > 127)
    letras = "".join(sorted(letras))
    salida = {}
    for rel, leer in sorted(archivos_juego(juego, (".ttf", ".otf")).items()):
        faltan = letras_faltantes(leer(), letras)
        if faltan:
            salida[rel] = faltan
    return salida


def asegurar_fuentes(juego, idioma, textos=()):
    """Crea o quita traductor_fuentes.rpy en la plantilla (la inyección lo copia a tl/):
    las letras que le faltan a una fuente del juego se dibujan con DejaVuSans; todo lo
    demás sigue con la fuente original (FontGroup + config.font_name_map; en un Ren'Py
    sin font_name_map, la fuente entera se reemplaza). Devuelve {fuente: letras que faltan}."""
    carpeta = asegurar_plantilla(juego, idioma)
    ruta = os.path.join(carpeta, ARCHIVO_FUENTES)
    faltan = revisar_fuentes(juego, textos)
    if not faltan:
        for r in (ruta, os.path.join(carpeta_tl(juego, idioma), ARCHIVO_FUENTES)):
            if os.path.exists(r):
                os.remove(r)
        return faltan
    pares = ["        (u\"%s\", u\"%s\")," % (f, "".join("\\u%04x" % ord(c) for c in l))
             for f, l in sorted(faltan.items())]
    contenido = "\n".join([
        "# Generado por el traductor (se rehace en cada corrida: no lo edites).",
        "# A estas fuentes del juego les faltan letras del español: solo esas letras se",
        "# dibujan con %s (viene con Ren'Py); el resto sigue con la fuente original." % FUENTE_RESPALDO,
        "# Borrarlo no rompe el juego (esas letras saldrían como cuadritos).",
        "",
        "init 999 python:",
        "    def _traductor_fuentes():",
        "        faltan = ["] + pares + [
        "        ]",
        "        for fuente, letras in faltan:",
        "            if hasattr(config, \"font_name_map\"):",
        "                grupo = FontGroup()",
        "                for c in letras:",
        "                    grupo.add(\"%s\", c, c)" % FUENTE_RESPALDO,
        "                grupo.add(fuente, None, None)",
        "                config.font_name_map[fuente] = grupo",
        "            else:   # Ren'Py antiguo: la fuente entera se reemplaza",
        "                for negrita in (False, True):",
        "                    for cursiva in (False, True):",
        "                        config.font_replacement_map[fuente, negrita, cursiva] = (",
        "                            \"%s\", negrita, cursiva)" % FUENTE_RESPALDO,
        "",
        "    _traductor_fuentes()",
        ""])
    if not os.path.exists(ruta) or "".join(_leer(ruta)[1]) != contenido:
        _escribir(ruta, False, contenido.splitlines(True))
    return faltan


def _indice_rpa(ruta):
    """Índice de un archivo .rpa (RPA-3.0 y RPA-2.0): {nombre: (offset, largo, prefijo)}."""
    import pickle
    import zlib
    with io.open(ruta, "rb") as f:
        cab = f.readline().decode("utf-8", "replace").split()
        if not cab or cab[0] not in ("RPA-3.0", "RPA-2.0"):
            return {}
        offset = int(cab[1], 16)
        clave = int(cab[2], 16) if cab[0] == "RPA-3.0" else 0
        f.seek(offset)
        crudo = pickle.loads(zlib.decompress(f.read()), encoding="bytes")
    indice = {}
    for nombre, partes in crudo.items():
        n = nombre.decode("utf-8") if isinstance(nombre, bytes) else nombre
        p = partes[0]
        pre = p[2] if len(p) > 2 else b""
        if isinstance(pre, str):
            pre = pre.encode("latin-1")
        indice[n] = (p[0] ^ clave, p[1] ^ clave, pre)
    return indice


def archivos_juego(juego, extensiones):
    """Archivos del juego con esas extensiones, sueltos o dentro de .rpa (solo lectura).
    Devuelve {ruta relativa a game/: función que da los bytes}. Ignora tl/, saves/, cache/."""
    base = os.path.join(juego, "game")
    salida = {}
    for raiz, dirs, nombres in os.walk(base):
        dirs[:] = [d for d in dirs if d not in ("tl", "saves", "cache")]
        for n in nombres:
            ruta = os.path.join(raiz, n)
            rel = os.path.relpath(ruta, base).replace("\\", "/")
            if n.lower().endswith(".rpa"):
                for nombre, (off, largo, pre) in _indice_rpa(ruta).items():
                    if nombre.lower().endswith(extensiones) and nombre not in salida:
                        def leer(r=ruta, o=off, l=largo, p=pre):
                            with io.open(r, "rb") as f:
                                f.seek(o)
                                return p + f.read(l - len(p))
                        salida[nombre] = leer
            elif n.lower().endswith(extensiones):
                salida[rel] = (lambda r=ruta: io.open(r, "rb").read())
    return salida


# ---------------------------------------------------------------- preparación del juego

def es_renpy(juego):
    """Un juego Ren'Py trae game/ y el motor renpy/ (o al menos scripts/archivos de Ren'Py)."""
    base = os.path.join(juego, "game")
    if not os.path.isdir(base):
        return False
    if os.path.isdir(os.path.join(juego, "renpy")):
        return True
    for _, _, nombres in os.walk(base):
        if any(n.lower().endswith((".rpa", ".rpyc", ".rpy")) for n in nombres):
            return True
    return False


def motor_del_juego(juego):
    """(python.exe, lanzador .py) del propio juego: misma versión exacta de Ren'Py,
    sin bajar el SDK. None si el juego no trae el motor para Windows."""
    lanzadores = [n for n in os.listdir(juego) if n.lower().endswith(".py")
                  and os.path.isfile(os.path.join(juego, n))]
    exes = {os.path.splitext(n)[0].lower() for n in os.listdir(juego) if n.lower().endswith(".exe")}
    lanzadores.sort(key=lambda n: os.path.splitext(n)[0].lower() not in exes)
    pythons = [os.path.join(juego, "lib", d, "python.exe")
               for d in ("py3-windows-x86_64", "py2-windows-x86_64", "windows-x86_64",
                         "py3-windows-i686", "py2-windows-i686", "windows-i686")]
    pythons = [p for p in pythons if os.path.exists(p)]
    if not lanzadores or not pythons:
        return None
    return pythons[0], os.path.join(juego, lanzadores[0])


def correr_motor(juego, *args, timeout=1800):
    """Corre un comando del motor del juego (translate, lint). Devuelve (código, salida)."""
    import subprocess
    motor = motor_del_juego(juego)
    if motor is None:
        return None, "El juego no trae el motor de Ren'Py para Windows (lib/ + .py)."
    python, lanzador = motor
    r = subprocess.run([python, "-O", lanzador, os.path.abspath(juego)] + list(args),
                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                       timeout=timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    salida = r.stdout + ("\n" + r.stderr if r.stderr.strip() else "")
    lint_txt = os.path.join(juego, "lint.txt")   # algunas versiones escriben aquí
    if "lint" in args and os.path.exists(lint_txt):
        with io.open(lint_txt, encoding="utf-8", errors="replace") as f:
            salida += "\n" + f.read()
    return r.returncode, salida


def desempacar_scripts(juego):
    """Saca de los .rpa SOLO los scripts (.rpy/.rpym) y sus compilados (.rpyc/.rpymc) que
    no estén sueltos: el motor solo genera tl/ para scripts sueltos, y el compilado va con
    su fuente para que el juego cargue cada script UNA vez (si no, duplica los IDs de
    traducción). Imágenes y audio se quedan dentro del .rpa.
    Devuelve (sacados, solo_compilados): los .rpyc sin .rpy necesitan descompilador."""
    base = os.path.abspath(os.path.join(juego, "game"))
    sacados = 0
    for rel, leer in archivos_juego(juego, (".rpy", ".rpym", ".rpyc", ".rpymc")).items():
        destino = os.path.abspath(os.path.join(base, rel))
        # Seguridad: un nombre como "../x" no puede escribir fuera de game/.
        if not destino.startswith(base + os.sep):
            raise ValueError("Nombre peligroso dentro del .rpa: %r" % rel)
        if os.path.exists(destino):
            continue
        os.makedirs(os.path.dirname(destino), exist_ok=True)
        with io.open(destino, "wb") as f:
            f.write(leer())
        sacados += 1
    fuentes = {r.rsplit(".", 1)[0] for r in archivos_juego(juego, (".rpy",))}
    # Ren'Py 8: "x_ren.py" también es fuente y se compila a "x.rpyc". Ese .rpyc no se
    # decompila: un x.rpy al lado del x_ren.py hace que el juego no arranque ("conflict").
    fuentes |= {r[:-len("_ren.py")] for r in archivos_juego(juego, ("_ren.py",))}
    solo_compilados = sorted(r for r in archivos_juego(juego, (".rpyc",))
                             if r.rsplit(".", 1)[0] not in fuentes)
    return sacados, solo_compilados


# ------------------------------------------------ scripts solo compilados (unrpyc)

PROYECTO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
UNRPYC = os.path.join(PROYECTO, "herramientas", "unrpyc")
LANZADOR_UNRPYC = os.path.join(PROYECTO, "traductor", "unrpyc_lanzador.py")


def carpeta_fuentes(juego):
    """Scripts decompilados (FUERA de game/: el juego sigue usando sus .rpyc originales)."""
    return os.path.join(juego, "_traductor_fuentes")


def _es_tl(rel):
    """Archivo de una traducción que el juego ya trae (game/tl/<idioma>/..., o una
    carpeta tl/ dentro de otra, como 3D/tl/chinese/): no es texto original."""
    return "tl" in rel.replace("\\", "/").split("/")[:-1]


def fuentes(juego):
    """Todos los scripts .rpy del juego: sueltos, dentro de .rpa y los decompilados.
    {ruta relativa a game/: función que da los bytes}."""
    salida = archivos_juego(juego, (".rpy",))
    base = carpeta_fuentes(juego)
    for raiz, dirs, nombres in os.walk(base):
        dirs[:] = [d for d in dirs if d != "_rpyc_originales"]
        for n in nombres:
            if n.endswith(".rpy"):
                ruta = os.path.join(raiz, n)
                rel = os.path.relpath(ruta, base).replace("\\", "/")
                salida.setdefault(rel, lambda r=ruta: io.open(r, "rb").read())
    return salida


def descompilar(juego, compilados):
    """Decompila los .rpyc (rutas relativas a game/) con unrpyc, dejando el .rpy al lado
    (el motor solo genera tl/ para scripts .rpy). Antes respalda los .rpyc originales.
    Devuelve (los que no se pudieron decompilar, salida de unrpyc)."""
    import subprocess
    import sys
    base = os.path.join(juego, "game")
    respaldo = os.path.join(carpeta_fuentes(juego), "_rpyc_originales")
    for rel in compilados:
        destino = os.path.join(respaldo, rel)
        if not os.path.exists(destino):
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            shutil.copy2(os.path.join(base, rel), destino)
    salida = ""
    for i in range(0, len(compilados), 40):   # de a 40: la línea de comandos tiene límite
        r = subprocess.run([sys.executable, "-I", LANZADOR_UNRPYC, UNRPYC]
                           + [os.path.join(base, rel) for rel in compilados[i:i + 40]],
                           capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=1800)
        salida += r.stdout + r.stderr
    fallas = [rel for rel in compilados if not os.path.exists(os.path.join(base, rel[:-1]))]
    return fallas, salida


def restaurar_compilados(juego, compilados):
    """Después de generar tl/: los .rpy decompilados salen de game/ (a _traductor_fuentes)
    y vuelven los .rpyc originales (el motor los recompiló desde el .rpy decompilado).
    Así el juego corre su código original, no el decompilado."""
    base = os.path.join(juego, "game")
    respaldo = os.path.join(carpeta_fuentes(juego), "_rpyc_originales")
    for rel in compilados:
        rpy = os.path.join(base, rel[:-1])
        if os.path.exists(rpy):
            destino = os.path.join(carpeta_fuentes(juego), rel[:-1])
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            shutil.move(rpy, destino)
        shutil.copy2(os.path.join(respaldo, rel), os.path.join(base, rel))


_COMANDO_IDS = '''# Temporal del traductor: lista los diálogos sin bloque en tl/<idioma>.
init -1500 python:
    def _traductor_faltan():
        import io, os
        ap = renpy.arguments.ArgumentParser()
        ap.add_argument("idioma")
        ap.add_argument("salida")
        a = ap.parse_args()
        t = renpy.game.script.translator
        try:
            vacio = renpy.translation.generation.is_empty_extend
        except Exception:
            vacio = lambda n: False
        faltan = [i for i, n in t.default_translates.items()
                  if (i, a.idioma) not in t.language_translates and not vacio(n)]
        with io.open(a.salida, "w", encoding="utf-8") as f:
            f.write(u"%d %d\\n" % (len(t.default_translates), len(faltan)))
            for i in sorted(faltan)[:20]:
                f.write(u"%s\\n" % i)
        return False

    renpy.arguments.register_command("traductor_faltan", _traductor_faltan)
'''


def faltan_en_tl(juego, idioma):
    """Con los .rpyc ORIGINALES cargados: cuántos diálogos no tienen bloque en tl/<idioma>
    (si el decompilado no es fiel, sus IDs no coinciden con los del juego).
    Devuelve (total, faltan, ejemplos) o None si no se pudo comprobar."""
    base = os.path.join(juego, "game")
    temporal = os.path.join(base, "_traductor_faltan.rpy")
    salida = os.path.join(juego, "_traductor_faltan.txt")
    with io.open(temporal, "w", encoding="utf-8", newline="\n") as f:
        f.write(_COMANDO_IDS)
    try:
        if os.path.exists(salida):
            os.remove(salida)
        correr_motor(juego, "traductor_faltan", idioma, salida)
        if not os.path.exists(salida):
            return None
        with io.open(salida, encoding="utf-8") as f:
            lineas = f.read().split("\n")
        total, faltan = (int(x) for x in lineas[0].split())
        return total, faltan, [l for l in lineas[1:] if l]
    finally:
        for r in (temporal, temporal + "c", salida):
            if os.path.exists(r):
                os.remove(r)


def generar_tl(juego, idioma):
    """Genera tl/<idioma> sin traducir con el motor del juego. Devuelve (ok, salida)."""
    codigo, salida = correr_motor(juego, "translate", idioma)
    tl = carpeta_tl(juego, idioma)
    ok = codigo == 0 and os.path.isdir(tl)
    return ok, salida


def errores_lint(salida):
    """Líneas de problemas de lint (las que señalan un archivo de game/)."""
    return {l.strip() for l in salida.splitlines() if l.strip().startswith("game/")}


def clave_lint(linea):
    """El aviso sin el texto citado al final ("(in "...")"): un error que el juego ya traía
    en esa línea (una etiqueta mal cerrada del original, "{i}flirt{/}") sigue en la
    traducción con otro texto citado, pero no es nuevo."""
    return re.sub(r"\s*\(in .*\)\s*$", "", linea.strip())


ARCHIVO_IDIOMA = "traductor_idioma.rpy"


def activar_idioma(juego, idioma):
    """Hace que el juego arranque en el idioma traducido. Es un archivo aparte
    (los .rpy originales no se tocan); borrarlo devuelve el juego a su idioma."""
    ruta = os.path.join(juego, "game", ARCHIVO_IDIOMA)
    contenido = ("# Generado por el traductor. Borra este archivo para volver al idioma original.\n"
                 "define config.language = \"%s\"\n" % idioma)
    with io.open(ruta, "w", encoding="utf-8", newline="\n") as f:
        f.write(contenido)
    return ruta


def personajes(juego):
    """Lee los `define x = Character("Nombre")` del juego. Para DynamicCharacter("var")
    toma el último valor asignado a esa variable que no sea "???"."""
    texto = "".join(leer().decode("utf-8-sig", "replace") for rel, leer in sorted(fuentes(juego).items())
                    if not _es_tl(rel))
    salida = {}
    for clave, nombre in re.findall(
            r'(?:define|default)\s+(\w+)\s*=\s*Character\(\s*(?:__?\(\s*)?"([^"]*)"', texto):
        var = re.match(r'^\[(\w+)(?:![a-z]+)?\]$', nombre)
        if var:
            # Nombre en una variable ("[grim_reaper_name!t]"): se toma su valor inicial.
            # Si el jugador la escribe (input), es el protagonista: no va como personaje.
            v = re.escape(var.group(1))
            if re.search(r'''VariableInputValue\(\s*["']%s["']|\b%s\s*=\s*renpy\.input''' % (v, v), texto):
                continue
            valores = [x for x in re.findall(
                r'(?:define|default)\s+%s\s*=\s*(?:__?\(\s*)?"([^"]*)"' % v, texto) if x.strip("?")]
            if not valores:
                continue
            nombre = valores[-1]
        salida[clave] = nombre
    for clave, var in re.findall(r'define\s+(\w+)\s*=\s*DynamicCharacter\(\s*"(\w+)"', texto):
        valores = [v for v in re.findall(r'\b%s\s*=\s*"([^"]*)"' % re.escape(var), texto)
                   if v.strip("?")]
        salida[clave] = valores[-1] if valores else var
    return salida


def _escapar_comillas(texto):
    """Escapa las comillas que no lo estén, para no cerrar la cadena antes de tiempo."""
    salida = []
    i = 0
    while i < len(texto):
        c = texto[i]
        if c == "\\" and i + 1 < len(texto):
            salida.append(texto[i:i + 2])
            i += 2
            continue
        salida.append('\\"' if c == '"' else c)
        i += 1
    return "".join(salida)


def inyectar(juego, datos, destino=None, respaldar=True):
    """Escribe las traducciones en tl/<idioma>, partiendo SIEMPRE de la plantilla
    sin traducir (se puede reinyectar las veces que haga falta).

    destino: carpeta donde escribir (por defecto tl/<idioma>).
    Antes de escribir comprueba que la plantilla sigue igual que al extraer;
    si algo no coincide, no escribe nada."""
    if datos["motor"] != "renpy":
        raise ValueError("El JSON es del motor %r, no de renpy." % datos["motor"])
    tl = carpeta_tl(juego, datos["idioma"])
    carpeta = asegurar_plantilla(juego, datos["idioma"])
    destino = destino or tl

    por_archivo = {}
    for e in datos["entradas"]:
        por_archivo.setdefault(e["archivo"], []).append(e)

    # 1) Preparar todo en memoria y validar.
    resultados = {}
    for rel, ruta in _archivos(carpeta):
        bom, lineas = _leer(ruta)
        ubicaciones = {(item[0], item[6]): item for item in _recorrer(lineas) if item[1] != "aviso"}
        # Dentro de una línea se reemplaza de derecha a izquierda (el nombre va antes
        # que el texto), así cambiar un largo no mueve la posición del otro.
        for e in sorted(por_archivo.get(rel, []),
                        key=lambda x: (x["linea"], x.get("parte", "texto") != "texto")):
            item = ubicaciones.get((e["linea"], e.get("parte", "texto")))
            if item is None:
                raise ValueError("%s:%d ya no tiene texto traducible." % (rel, e["linea"] + 1))
            ini, fin = item[3], item[4]
            linea = lineas[e["linea"]]
            if linea[ini:fin] != e["original"]:
                raise ValueError("%s:%d cambió desde la extracción." % (rel, e["linea"] + 1))
            nuevo = e["original"] if e["traduccion"] is None else _escapar_comillas(e["traduccion"])
            lineas[e["linea"]] = linea[:ini] + nuevo + linea[fin:]
        resultados[rel] = (bom, lineas)

    faltan = set(por_archivo) - set(resultados)
    if faltan:
        raise ValueError("Archivos del JSON que no existen: %s" % ", ".join(sorted(faltan)))

    # 2) Respaldo y escritura. El respaldo va FUERA de game/: Ren'Py carga todos
    # los .rpy de game/ y una traducción duplicada crashea el juego.
    # Solo se respalda si algo cambia (sin cambios = respaldo inútil).
    en_sitio = os.path.abspath(destino) == os.path.abspath(tl)
    if en_sitio:
        def _igual(rel, v):
            actual = os.path.join(tl, rel)
            return os.path.exists(actual) and "".join(v[1]) == "".join(_leer(actual)[1])
        resultados = {rel: v for rel, v in resultados.items() if not _igual(rel, v)}
    if respaldar and en_sitio and resultados:
        respaldo = os.path.join(juego, "_respaldos_traductor",
                                "%s_%s" % (datos["idioma"], time.strftime("%Y%m%d_%H%M%S")))
        shutil.copytree(tl, respaldo, ignore=shutil.ignore_patterns("*.rpyc"))
        # Solo los 3 últimos (el original sin traducir siempre está en la plantilla).
        dir_r = os.path.dirname(respaldo)
        viejos = sorted(d for d in os.listdir(dir_r) if d.startswith(datos["idioma"] + "_"))[:-3]
        for d in viejos:
            shutil.rmtree(os.path.join(dir_r, d))
    for rel, (bom, lineas) in resultados.items():
        ruta = os.path.join(destino, rel)
        os.makedirs(os.path.dirname(ruta), exist_ok=True)
        _escribir(ruta, bom, lineas)
    return len(resultados)
