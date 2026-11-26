"""Formato común (JSON) entre el extractor y el inyector de cada motor.

Estructura:
{
  "version": 1,
  "motor": "renpy",
  "idioma": "spanish",
  "juego": "<ruta del juego>",
  "entradas": [
    {
      "archivo": "day1.rpy",      # ruta relativa dentro de la carpeta de traducción
      "linea": 7,                 # línea (desde 0) donde está el texto
      "parte": "texto" | "nombre",  # en una línea puede haber nombre ("Boy") y texto
      "id": "day1_fe95873b",      # identificador estable de la entrada
      "tipo": "dialogo" | "texto" | "nombre",
      "quien": "m" | null,        # quién habla (solo diálogos)
      "original": "...",          # texto tal como está entre comillas en el archivo
      "traduccion": null          # null = sin traducir (se inyecta el original)
      # Opcionales: "firma", "revisar" (motivo), "manual": true (traducción del autor),
      # "largo_libre": true (sin límite de interfaz), "nota" (pista para la IA).
    }
  ],
  "avisos": ["..."]              # líneas que el extractor no supo leer
}
"""
import io
import json

VERSION = 1


def nuevo(motor, idioma, juego):
    return {"version": VERSION, "motor": motor, "idioma": idioma, "juego": juego,
            "entradas": [], "avisos": []}


def guardar(datos, ruta):
    with io.open(ruta, "w", encoding="utf-8", newline="\n") as f:
        json.dump(datos, f, ensure_ascii=False, indent=2)
        f.write("\n")


DEL_TRADUCTOR = ("traduccion", "firma", "revisar", "manual", "concordancia")


def combinar(nuevos, viejos):
    """Pasa a una extracción nueva lo ya traducido en la vieja (misma ubicación y mismo
    original). Así una plantilla con archivos nuevos no obliga a empezar de cero.
    Devuelve cuántas entradas se conservaron."""
    previas = {(e["archivo"], e["linea"], e.get("parte", "texto"), e["original"]): e
               for e in viejos["entradas"]}
    # Si la línea se movió (se agregaron líneas antes), se busca por archivo y texto,
    # solo cuando ese texto aparece una vez en el archivo (si no, sería adivinar).
    sin_linea = {}
    for e in viejos["entradas"]:
        k = (e["archivo"], e.get("parte", "texto"), e["original"])
        sin_linea[k] = None if k in sin_linea else e
    conservadas = 0
    for e in nuevos["entradas"]:
        v = previas.get((e["archivo"], e["linea"], e.get("parte", "texto"), e["original"]))
        if v is None:
            v = sin_linea.get((e["archivo"], e.get("parte", "texto"), e["original"]))
        if v is None:
            continue
        for campo in DEL_TRADUCTOR:
            if campo in v:
                e[campo] = v[campo]
        conservadas += 1
    return conservadas


def cargar(ruta):
    with io.open(ruta, encoding="utf-8") as f:
        datos = json.load(f)
    if datos.get("version") != VERSION:
        raise ValueError("Versión de formato no soportada: %r" % datos.get("version"))
    return datos
