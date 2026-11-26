"""Revisión manual en Excel: exportar los textos, que el autor corrija, e importar.

- exportar(): crea revision.xlsx (una hoja por JSON). La columna "Traducción" es la que
  se edita; las demás son de consulta. Amarillo = para revisar (quedó en el original),
  verde = traducción manual del autor.
- importar(): cada celda de "Traducción" que cambió pasa al JSON como traducción manual
  ("manual": true: la IA nunca la reemplaza). Una celda vacía no cambia nada.
  Regla de seguridad: si la corrección no trae los mismos códigos del original ({i},
  [name], \\n, %s…) en el mismo orden, o deja llaves/corchetes/barras sueltos, se
  rechaza (podría crashear el juego) y se informa la fila.
"""
import os

from . import formato, marcas

COLUMNAS = [("clave", 4), ("Archivo", 18), ("Línea", 7), ("Tipo", 9), ("Quién", 10),
            ("Original", 60), ("Traducción", 60), ("Estado", 34)]
COL_TRAD = 7   # columna "Traducción" (1 = A)


def _clave(e):
    return "%s|%s|%s" % (e["archivo"], e.get("linea", ""), e.get("parte", "texto"))


def _estado(e):
    if e.get("revisar"):
        return "REVISAR: " + e["revisar"]
    if e.get("manual"):
        return "manual"
    if e.get("concordancia"):
        return "MIRAR concordancia (%s)" % e["concordancia"]
    return ""


def exportar(hojas, ruta):
    """hojas: [(nombre de hoja, ruta del JSON)]. Escribe revision.xlsx."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    amarillo = PatternFill("solid", fgColor="FFF2B3")
    verde = PatternFill("solid", fgColor="D5F0D5")
    naranja = PatternFill("solid", fgColor="FFD9B3")   # se inyectó; mirar la concordancia
    libro = Workbook()
    libro.remove(libro.active)
    for nombre, ruta_json in hojas:
        datos = formato.cargar(ruta_json)
        h = libro.create_sheet(nombre)
        h.append([c for c, _ in COLUMNAS])
        for celda in h[1]:
            celda.font = Font(bold=True)
        for e in datos["entradas"]:
            fila = [_clave(e), e["archivo"], (e["linea"] + 1) if "linea" in e else "",
                    e["tipo"], e.get("quien") or "", e["original"], e.get("traduccion") or "",
                    _estado(e)]
            h.append(fila)
            relleno = (amarillo if e.get("revisar") else verde if e.get("manual")
                       else naranja if e.get("concordancia") and e.get("traduccion") else None)
            if relleno:
                for celda in h[h.max_row]:
                    celda.fill = relleno
        for i, (_, ancho) in enumerate(COLUMNAS, 1):
            h.column_dimensions[get_column_letter(i)].width = ancho
        h.column_dimensions["A"].hidden = True
        for fila in h.iter_rows(min_row=2):
            for celda in (fila[5], fila[6]):
                celda.alignment = Alignment(wrap_text=True, vertical="top")
            fila[6].number_format = "@"   # texto: que Excel no lo convierta en fecha o número
        h.freeze_panes = "B2"
        h.auto_filter.ref = h.dimensions
    info = libro.create_sheet("_info")
    for nombre, ruta_json in hojas:
        info.append([nombre, os.path.abspath(ruta_json)])
    info.sheet_state = "hidden"
    libro.save(ruta)


def _limpiar(valor):
    """Texto de la celda tal como va al juego (un salto de línea real = \\n del juego)."""
    if valor is None:
        return ""
    texto = str(valor)
    return texto.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\\n").replace("\t", " ")


def problema(original, traduccion):
    """None si la corrección es segura; si no, el motivo."""
    if marcas.CODIGO.findall(original) != marcas.CODIGO.findall(traduccion):
        return ("los códigos no coinciden: el original lleva %s y la corrección %s"
                % (marcas.CODIGO.findall(original) or "ninguno",
                   marcas.CODIGO.findall(traduccion) or "ninguno"))
    resto_o, resto_t = marcas.CODIGO.sub("", original), marcas.CODIGO.sub("", traduccion)
    if "\\" in resto_t:
        return "tiene una barra \\ suelta (usa \\n para salto de línea)"
    for signo in "{}[]%":
        if resto_t.count(signo) > resto_o.count(signo):
            return "tiene un %s suelto que el juego leería como código" % signo
    return None


def importar(ruta):
    """Aplica las correcciones de revision.xlsx a sus JSON. Devuelve (cambiadas, rechazos)."""
    from openpyxl import load_workbook
    libro = load_workbook(ruta, read_only=True)
    jsons = {fila[0]: fila[1] for fila in libro["_info"].iter_rows(values_only=True) if fila[0]}
    cambiadas, rechazos = 0, []
    for nombre, ruta_json in jsons.items():
        if nombre not in libro.sheetnames or not os.path.exists(ruta_json):
            continue
        datos = formato.cargar(ruta_json)
        por_clave = {_clave(e): e for e in datos["entradas"]}
        tocado = False
        for n, fila in enumerate(libro[nombre].iter_rows(min_row=2, values_only=True), 2):
            if not fila or not fila[0]:
                continue
            e = por_clave.get(fila[0])
            nueva = _limpiar(fila[COL_TRAD - 1])
            if e is None or not nueva.strip() or nueva == (e.get("traduccion") or ""):
                continue
            if _limpiar(fila[5]) != e["original"]:
                rechazos.append("%s fila %d: el original cambió desde que se exportó" % (nombre, n))
                continue
            motivo = problema(e["original"], nueva)
            if motivo:
                rechazos.append("%s fila %d (%s:%s): %s" % (nombre, n, e["archivo"], fila[2], motivo))
                continue
            e["traduccion"], e["manual"] = nueva, True
            e.pop("revisar", None)
            cambiadas += 1
            tocado = True
        if tocado:
            formato.guardar(datos, ruta_json)
    libro.close()
    return cambiadas, rechazos
