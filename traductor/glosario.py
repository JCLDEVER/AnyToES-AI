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
    """Huella de la parte del glosario que afecta a UNA línea: protagonista, quién habla,
    personajes y términos que aparecen en el texto. Si cambia otra parte del glosario,
    esta línea no se vuelve a traducir."""
    parte = {"protagonista": glosario.get("protagonista")}
    pjs = glosario.get("personajes", {})
    parte["personajes"] = {c: p for c, p in pjs.items()
                           if c == quien or p.get("nombre", "\0") in original}
    parte["terminos"] = {o: t for o, t in glosario.get("terminos", {}).items()
                         if aparece_termino(glosario, o, original)}
    crudo = json.dumps(parte, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha1(crudo).hexdigest()[:12]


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
