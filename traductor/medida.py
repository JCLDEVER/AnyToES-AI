"""Ancho real de un texto en píxeles, con la fuente y el tamaño con que el juego lo dibuja.

Lo usa el núcleo para los botones cuyo ancho se conoce (entrada["ancho"]): la traducción
debe caber en una línea, en vez de contar letras.
entrada["ancho"] = {"px": ancho disponible, "fuente": ruta del .ttf/.otf, "tam": tamaño}
"""
import threading

from . import marcas

_fuentes = {}
_candado = threading.Lock()   # los lotes se validan en hilos; FreeType no es seguro entre hilos


def visible(texto):
    """Lo que se ve: sin marcas ⟦0⟧ ni códigos ({i}, [nombre], \\n…). Una línea por salto."""
    texto = marcas.MARCA.sub("", texto)
    lineas = texto.split("\\n")
    # Los espacios al borde de cada línea no se ven ("texto \ntexto").
    return [marcas.CODIGO.sub("", l).replace('\\"', '"').strip() for l in lineas]


def ancho_px(texto, fuente, tam):
    """Ancho en px de la línea más larga del texto, o None si la fuente no se puede abrir."""
    from PIL import ImageFont
    with _candado:
        clave = (fuente, tam)
        if clave not in _fuentes:
            try:
                _fuentes[clave] = ImageFont.truetype(fuente, tam)
            except OSError:
                _fuentes[clave] = None
        f = _fuentes[clave]
        if f is None:
            return None
        return max(f.getlength(l) for l in visible(texto))


def no_cabe(texto, ancho):
    """(ocupa, caben) si el texto no cabe en ancho["px"]; None si cabe o no se puede medir."""
    ocupa = ancho_px(texto, ancho["fuente"], ancho["tam"])
    if ocupa is None or ocupa <= ancho["px"]:
        return None
    return int(round(ocupa)), int(ancho["px"])
