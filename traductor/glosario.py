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
    parte["terminos"] = {o: t for o, t in glosario.get("terminos", {}).items() if o in original}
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
                datos.append("el nombre no se traduce")
            if p.get("genero") in ("m", "f"):
                datos.append("es %s" % ("hombre" if p["genero"] == "m" else "mujer"))
            if p.get("trato"):
                datos.append("al protagonista lo trata de %s" % p["trato"])
            lineas.append("- %s: %s." % (p["nombre"], ", ".join(datos)))
    for original, traduccion in glosario.get("terminos", {}).items():
        if original in todo:
            lineas.append("- \"%s\" se traduce siempre como \"%s\"." % (original, traduccion))
    return "\n".join(lineas)


def ruta_por_defecto(json_textos):
    base, _ = os.path.splitext(json_textos)
    return base + "_glosario.json"
