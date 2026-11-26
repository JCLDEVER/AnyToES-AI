"""Glosario por juego (JSON editable por el autor).

{
  "protagonista": {"genero": "?"},           # "m", "f" o "?" (neutro: evitar marcar género)
  "personajes": {
    "m": {"nombre": "Marlowe", "traducir_nombre": false, "genero": "?", "trato": "tú"}
  },
  "terminos": {"Naegleria fowleri": "Naegleria fowleri"}   # se respetan tal cual
}
"""
import hashlib
import io
import json
import os
import re


def plantilla(personajes):
    return {
        "protagonista": {"genero": "?"},
        "personajes": {clave: {"nombre": nombre, "traducir_nombre": False,
                               "genero": "?", "trato": "tú"}
                       for clave, nombre in personajes.items()},
        "terminos": {},
    }


PRONOMBRE_M = {"he", "him", "his", "himself"}
PRONOMBRE_F = {"she", "her", "hers", "herself"}
PRONOMBRE = re.compile(r"\b(?:he|him|his|himself|she|her|hers|herself)\b", re.IGNORECASE)
# Mínimo de pistas para sugerir un género, y qué parte deben ser del mismo género.
GENERO_MIN_PISTAS = 3
GENERO_MAYORIA = 0.75


def _vocativo(texto, m):
    """El nombre se usa para hablarle al personaje ("It hurts, Marlowe." / "Marlowe, you're
    weak"): el pronombre que sigue suele ser de quien habla, no de él."""
    antes = re.sub(r"\{[^}]*\}", "", texto[:m.start()]).rstrip(" \"'“‘")
    despues = re.sub(r"\{[^}]*\}", "", texto[m.end():]).lstrip(" ")
    return (not antes or antes[-1] in ",.!?…") and (not despues or despues[0] in ",.!?…;")


def sugerir_generos(personajes, entradas):
    """Sugiere el género de cada personaje leyendo los textos: el primer he/him/his o
    she/her que aparece después de su nombre (en la misma línea o en la siguiente del
    mismo archivo), si antes no aparece otro personaje. No cuentan las líneas que dice
    el propio personaje (ahí "she" es otra persona).
    personajes: {clave: nombre}. Devuelve {clave: (genero, pistas_m, pistas_f)}, con
    genero "m", "f" o "?" (pocas pistas o mezcladas)."""
    patrones = {c: re.compile(r"(?<![\w\[])%s(?![\w\]])" % re.escape(n))
                for c, n in personajes.items() if n and len(n) >= 2}
    cuenta = {c: [0, 0] for c in personajes}
    dialogos = [e for e in entradas if e.get("tipo") == "dialogo"]
    for i, e in enumerate(dialogos):
        texto = e.get("original", "")
        for clave, patron in patrones.items():
            if e.get("quien") == clave:
                continue
            m = next((m for m in patron.finditer(texto) if not _vocativo(texto, m)), None)
            if not m:
                continue
            resto = texto[m.end():]
            sig = dialogos[i + 1] if i + 1 < len(dialogos) else None
            if sig is not None and sig["archivo"] == e["archivo"] and sig.get("quien") != clave:
                resto += "\n" + sig.get("original", "")
            p = PRONOMBRE.search(resto)
            if not p:
                continue
            # Otro personaje nombrado antes del pronombre: no se sabe a quién se refiere.
            if any(o != clave and op.search(resto[:p.start()]) for o, op in patrones.items()):
                continue
            cuenta[clave][0 if p.group(0).lower() in PRONOMBRE_M else 1] += 1
    salida = {}
    for clave, (nm, nf) in cuenta.items():
        total = nm + nf
        genero = "?"
        if total >= GENERO_MIN_PISTAS:
            if nm >= GENERO_MAYORIA * total:
                genero = "m"
            elif nf >= GENERO_MAYORIA * total:
                genero = "f"
        salida[clave] = (genero, nm, nf)
    return salida


def cargar(ruta):
    with io.open(ruta, encoding="utf-8") as f:
        return json.load(f)


def guardar(glosario, ruta):
    with io.open(ruta, "w", encoding="utf-8", newline="\n") as f:
        json.dump(glosario, f, ensure_ascii=False, indent=2)
        f.write("\n")


def firma(glosario):
    """Huella de TODO el glosario (solo para migrar datos viejos)."""
    crudo = json.dumps(glosario, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha1(crudo).hexdigest()[:12]


def firma_entrada(glosario, original, quien):
    """Huella de la parte del glosario que afecta a UNA línea: protagonista, quién habla y
    personajes que aparecen en el texto. Si cambia otra parte del glosario, esta línea no se
    vuelve a traducir.
    Los términos no van en la huella: se comprueban en el texto (la traducción debe llevar
    la traducción fija de cada término que aparece; si no, se retraduce). Así, fijar un
    término nuevo no retraduce las líneas que ya lo traducían así."""
    crudo = json.dumps(_parte_firma(glosario, original, quien), ensure_ascii=False,
                       sort_keys=True).encode("utf-8")
    return "2" + hashlib.sha1(crudo).hexdigest()[:11]


def firma_entrada_v1(glosario, original, quien):
    """Huella vieja (con términos), solo para reconocer lo traducido antes del cambio.
    Sin los términos fijados automáticamente ("terminos_vistos"): esos llegaron después."""
    parte = _parte_firma(glosario, original, quien)
    auto = set(glosario.get("terminos_vistos", []))
    parte["terminos"] = {o: t for o, t in glosario.get("terminos", {}).items()
                         if o not in auto and aparece_termino(glosario, o, original)}
    crudo = json.dumps(parte, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha1(crudo).hexdigest()[:12]


def _parte_firma(glosario, original, quien):
    pjs = glosario.get("personajes", {})
    return {"protagonista": glosario.get("protagonista"),
            "personajes": {c: p for c, p in pjs.items()
                           if c == quien or p.get("nombre", "\0") in original}}


def nombre_de(glosario, quien):
    if quien is None:
        return None
    p = glosario["personajes"].get(quien)
    return p["nombre"] if p else quien


def instrucciones(glosario, textos, quienes):
    """Solo la parte del glosario que aparece en el lote."""
    lineas = []
    g = glosario["protagonista"]["genero"]
    if g == "m":
        lineas.append("- El protagonista (\"you\") es hombre: usa género masculino al referirte a él.")
    elif g == "f":
        lineas.append("- La protagonista (\"you\") es mujer: usa género femenino al referirte a ella.")
    else:
        lineas.append("- El género del protagonista (\"you\") no está definido: evita marcarlo cuando se pueda.")
    todo = " ".join(textos)
    for clave, p in glosario["personajes"].items():
        if clave in quienes or p["nombre"] in todo:
            datos = []
            if not p.get("traducir_nombre"):
                datos.append("el nombre no se traduce: escríbelo tal cual, \"%s\"" % p["nombre"])
            if p.get("genero") in ("m", "f"):
                datos.append("es %s" % ("hombre" if p["genero"] == "m" else "mujer"))
            if p.get("trato"):
                datos.append("al protagonista lo trata de %s" % p["trato"])
            lineas.append("- %s: %s." % (p["nombre"], ", ".join(datos)))
    for original, traduccion in glosario.get("terminos", {}).items():
        if aparece_termino(glosario, original, todo):
            lineas.append("- \"%s\" se traduce siempre como \"%s\"." % (original, traduccion))
    return "\n".join(lineas)


def aparece_termino(glosario, termino, texto):
    """¿El término del glosario está en el texto como palabra completa (sin importar
    mayúsculas), fuera de un nombre o término más largo? "reaper" no aparece en
    "the Grim Reaper" si "Grim Reaper" es un personaje o un término."""
    largos = [n for n in [p.get("nombre") or "" for p in glosario.get("personajes", {}).values()]
              + list(glosario.get("terminos", {}))
              if len(n) > len(termino) and termino.lower() in n.lower()]
    tapado = set()
    for n in largos:
        for m in re.finditer(re.escape(n), texto, re.IGNORECASE):
            tapado.update(range(m.start(), m.end()))
    patron = r"(?<!\w)%s(?!\w)" % re.escape(termino)
    return any(m.start() not in tapado and not _en_direccion(texto, m.start())
               for m in re.finditer(patron, texto, re.IGNORECASE))


def _en_direccion(texto, pos):
    """¿La posición cae dentro de un correo, una web o una ruta ("x@reaper.org")? Ahí el
    término no es una palabra de la frase y no se traduce."""
    ini = max(texto.rfind(" ", 0, pos), texto.rfind("\n", 0, pos)) + 1
    fin = min([i for i in (texto.find(" ", pos), texto.find("\n", pos)) if i != -1] or [len(texto)])
    token = texto[ini:fin]
    return bool(re.search(r"@|://|www\.|\.(?:com|org|net|io)\b|[/\\]\w", token))


def _es_nombre_propio(nombre, original):
    """¿`nombre` aparece en `original` como nombre propio y no como palabra común?
    Un nombre de varias palabras ("Grim Reaper") siempre; uno de una palabra solo si va con
    mayúscula a mitad de frase ("I saw Marlowe"; no "Nobody knows", que es palabra común)."""
    palabras = re.findall(r"[^\W\d_]+", re.sub(r"\{[^{}]*\}|\[[^\[\]]*\]", " ", original))
    # Frase En Mayúscula Cada Palabra ("I Am Picking Up Nobody!"): la mayúscula no dice nada.
    titulo = len(palabras) >= 3 and sum(p[0].isupper() for p in palabras) >= 0.7 * len(palabras)
    varias = " " in nombre.strip()
    # Un nombre de varias palabras vale también en minúscula ("the grim reaper": hay
    # personajes que escriben todo en minúsculas); uno de una palabra, no ("reaper").
    for m in re.finditer(r"(?<![\w\[])%s(?![\w\]])" % re.escape(nombre), original,
                         re.IGNORECASE if varias else 0):
        if varias:
            return True
        if titulo:
            continue
        antes = original[:m.start()].rstrip(" \"'“‘")
        if antes and (antes[-1].isalnum() or antes[-1] in ",;"):
            return True
    return False


def fijos(glosario, original):
    """Textos que la traducción de `original` debe llevar tal cual: los nombres de personajes
    que no se traducen y la traducción de cada término del glosario que aparece."""
    salida = []
    for p in glosario.get("personajes", {}).values():
        nombre = p.get("nombre") or ""
        if (not p.get("traducir_nombre") and nombre.strip("? ") and "[" not in nombre
                and _es_nombre_propio(nombre, original)):
            salida.append(nombre)
    for o, t in glosario.get("terminos", {}).items():
        if aparece_termino(glosario, o, original) and t not in salida:
            salida.append(t)
    return salida


def ruta_por_defecto(json_textos):
    base, _ = os.path.splitext(json_textos)
    return base + "_glosario.json"
