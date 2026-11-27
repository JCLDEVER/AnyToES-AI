"""Ren'Py: ancho disponible para los textos de las pantallas (botones y rótulos).

Lee las pantallas (`screen`) del juego y, para cada `text`, `textbutton` y `label` con un
texto fijo, busca:
- el ancho: `xsize`, `xmaximum`, `xysize`, `maximum` o `area` del propio texto o del
  contenedor más cercano que lo tenga. Si en el camino hay un hbox/grid (el ancho se
  reparte entre varios) no se sabe y no se usa. Un contenedor ubicado con `xpos N` (sin
  alinear) deja hasta el borde de la pantalla, con un tope de 3 veces el original
  (al menos 8 veces el tamaño de la letra, para palabras muy cortas como "On").
- la fuente y el tamaño: los del propio texto, su estilo (`style`/`text_style` o el de
  su `style_prefix`) o los de gui.rpy.
Solo se usa si el texto original cabe en una línea en ese ancho (si ya se partía en
varias, el ancho no limita el largo).

Devuelve {texto original crudo: {"px", "fuente", "tam"}} para el núcleo (medida.py).
"""
import io
import os
import re

from .. import medida

LITERAL = r'"((?:[^"\\]|\\.)*)"'
TEXTO = re.compile(r'^(textbutton|text|label)\s+(?:_\(\s*)?' + LITERAL + r'(.*)$')
DEFINE_GUI = re.compile(r'^define\s+gui\.(\w+)\s*=\s*(.+?)\s*(?:#.*)?$')
GUI_INIT = re.compile(r'gui\.init\(\s*(\d+)\s*,\s*(\d+)\s*\)')
ESTILO = re.compile(r'^style\s+(\w+)(?:\s+is\s+(\w+))?')
# Propiedades que interesan (las demás líneas hijas son otros elementos de la pantalla).
PROPIEDADES = {"xsize", "xmaximum", "xysize", "maximum", "area", "xpos", "pos", "xalign",
               "align", "xanchor", "anchor", "xcenter", "size", "font", "style",
               "text_style", "text_size", "text_font", "style_prefix", "properties"}
# Contenedores que reparten su ancho entre varios hijos.
REPARTEN = {"hbox", "grid", "vpgrid", "side"}
TOPE_BORDE = 3.0   # sin ancho fijo, hasta el borde de la pantalla pero no más de 3x el original
TOPE_BORDE_MIN = 8   # ...ni menos de 8 veces el tamaño de la letra


def _lineas(texto):
    """[(sangría, texto sin sangría)] sin líneas vacías ni comentarios."""
    salida = []
    for l in texto.splitlines():
        s = l.strip()
        if s and not s.startswith("#"):
            salida.append((len(l) - len(l.lstrip()), s))
    return salida


def _propiedades(lineas, i):
    """Texto con las propiedades del elemento de la línea i: su propia línea y sus líneas
    hijas directas que son propiedades."""
    sang, texto = lineas[i]
    partes = [texto]
    hija = None
    for s, t in lineas[i + 1:]:
        if s <= sang:
            break
        hija = hija or s
        if s == hija and t.split()[0] in PROPIEDADES:
            partes.append(t)
    return " ".join(partes)


def _valor(props, nombre):
    m = re.search(r'(?:^|\s)%s\s+(\([^()]*\)|"[^"]*"|[\w.\-]+)' % nombre, props)
    return m.group(1) if m else None


class _Juego:
    def __init__(self, juego, fuentes_rpy, fuentes_ttf, carpeta_fuentes):
        self.juego = juego
        self.ttf = fuentes_ttf
        self.carpeta = carpeta_fuentes
        self.gui = {}
        self.estilos = {}   # nombre: (padre, props)
        self.pantalla = 1920
        for rel, texto in fuentes_rpy:
            m = GUI_INIT.search(texto)
            if m:
                self.pantalla = int(m.group(1))
            lineas = _lineas(texto)
            for i, (s, t) in enumerate(lineas):
                d = DEFINE_GUI.match(t)
                if d:
                    self.gui[d.group(1)] = d.group(2)
                e = ESTILO.match(t) if s == 0 else None
                if e:
                    self.estilos[e.group(1)] = (e.group(2), _propiedades(lineas, i))
        self.abiertas = {}

    def resolver(self, valor, prof=0):
        """Número, texto o referencia a gui.X; None si es otra expresión."""
        if valor is None or prof > 10:
            return None
        valor = valor.strip()
        if re.fullmatch(r"-?\d+", valor):
            return int(valor)
        if re.fullmatch(r'"[^"]*"', valor):
            return valor[1:-1]
        m = re.fullmatch(r"gui\.(\w+)", valor)
        if m and m.group(1) in self.gui:
            return self.resolver(self.gui[m.group(1)], prof + 1)
        return None

    def de_estilo(self, nombre, prop):
        vistos = set()
        while nombre and nombre not in vistos and nombre in self.estilos:
            vistos.add(nombre)
            padre, props = self.estilos[nombre]
            v = self.resolver(_valor(props, prop))
            if v is not None:
                return v
            nombre = padre
        return None

    def ancho(self, props):
        for nombre in ("xsize", "xmaximum"):
            v = self.resolver(_valor(props, nombre))
            if isinstance(v, int) and v > 0:
                return v
        for nombre, pos in (("xysize", 0), ("maximum", 0), ("area", 2)):
            v = _valor(props, nombre)
            if v and v.startswith("("):
                trozos = [self.resolver(x) for x in v[1:-1].split(",")]
                if len(trozos) > pos and isinstance(trozos[pos], int) and trozos[pos] > 0:
                    return trozos[pos]
        return None

    def fuente(self, ruta):
        """Ruta en disco de una fuente del juego (se copia desde el .rpa si hace falta)."""
        if ruta in self.abiertas:
            return self.abiertas[ruta]
        leer = self.ttf.get(ruta) or next(
            (l for r, l in self.ttf.items() if os.path.basename(r) == os.path.basename(ruta)), None)
        destino = None
        if leer is not None:
            os.makedirs(self.carpeta, exist_ok=True)
            destino = os.path.join(self.carpeta, os.path.basename(ruta))
            if not os.path.exists(destino):   # ya copiada en otra corrida
                with io.open(destino, "wb") as f:
                    f.write(leer())
        else:   # fuentes que trae el motor (DejaVuSans.ttf)
            motor = os.path.join(self.juego, "renpy", "common", os.path.basename(ruta))
            destino = motor if os.path.exists(motor) else None
        self.abiertas[ruta] = destino
        return destino


def _medida(j, clase, propias, prefijo):
    """(fuente, tamaño) con que se dibuja el texto."""
    if clase == "text":
        tam, fuente, estilo = _valor(propias, "size"), _valor(propias, "font"), _valor(propias, "style")
        sufijo, base = "text", ("text", "interface_text")
    elif clase == "textbutton":
        tam, fuente = _valor(propias, "text_size"), _valor(propias, "text_font")
        estilo, sufijo, base = _valor(propias, "text_style"), "button_text", ("button_text", "interface_text", "text")
    else:
        tam, fuente, estilo = None, None, None
        sufijo, base = "label_text", ("label_text", "interface_text", "text")
    tam, fuente = j.resolver(tam), j.resolver(fuente)
    estilos = [x.strip('"') for x in (estilo,) if x] + (["%s_%s" % (prefijo, sufijo)] if prefijo else [])
    for e in estilos + [sufijo]:
        if tam is None:
            tam = j.de_estilo(e, "size")
        if fuente is None:
            fuente = j.de_estilo(e, "font")
    for b in base:
        if tam is None:
            tam = j.resolver("gui.%s_size" % b)
        if fuente is None:
            fuente = j.resolver("gui.%s_font" % b)
    if fuente is None:
        fuente = j.resolver("gui.text_font") or "DejaVuSans.ttf"
    if not isinstance(tam, int) or not isinstance(fuente, str):
        return None
    ruta = j.fuente(fuente)
    return (ruta, tam) if ruta else None


def _disponible(j, lineas, i, clase, propias):
    """(ancho, es_borde) o (None, False)."""
    w = j.ancho(propias)
    if w:
        return w, False
    sang = lineas[i][0]
    for k in range(i - 1, -1, -1):
        s, t = lineas[k]
        if s >= sang:
            continue
        sang = s
        palabra = re.split(r"[\s:(]", t, 1)[0]
        if s == 0 or palabra in REPARTEN:
            return None, False
        props = _propiedades(lineas, k)
        w = j.ancho(props)
        if w:
            return w, False
        xpos = j.resolver(_valor(props, "xpos"))
        alineado = any(_valor(props, p) for p in ("xalign", "align", "xanchor", "anchor",
                                                  "xcenter", "pos"))
        if isinstance(xpos, int) and 0 <= xpos < j.pantalla and not alineado:
            return j.pantalla - xpos, True
    return None, False


def _prefijo(lineas, i):
    sang = lineas[i][0]
    for k in range(i, -1, -1):
        s, t = lineas[k]
        if k != i and s >= sang:
            continue
        sang = s
        v = _valor(_propiedades(lineas, k), "style_prefix")
        if v:
            return v.strip('"')
        if s == 0:
            return None
    return None


def anchos(juego, fuentes_rpy, fuentes_ttf, carpeta_fuentes):
    """fuentes_rpy: [(ruta relativa, texto)]; fuentes_ttf: {ruta relativa: función que da
    los bytes}. Devuelve {original crudo: {"px", "fuente", "tam"}} (el menor ancho si el
    mismo texto aparece en varios lugares)."""
    j = _Juego(juego, fuentes_rpy, fuentes_ttf, carpeta_fuentes)
    salida = {}
    for rel, texto in fuentes_rpy:
        lineas = _lineas(texto)
        pantalla = False
        for i, (s, t) in enumerate(lineas):
            if s == 0:
                pantalla = t.startswith("screen ")
                continue
            m = TEXTO.match(t)
            if not pantalla or not m:
                continue
            clase, original = m.group(1), m.group(2)
            if not original.strip():
                continue
            propias = _propiedades(lineas, i)
            w, borde = _disponible(j, lineas, i, clase, propias)
            if not w:
                continue
            medida_ = _medida(j, clase, propias, _prefijo(lineas, i))
            if medida_ is None:
                continue
            fuente, tam = medida_
            ocupa = medida.ancho_px(original, fuente, tam)
            if not ocupa or ocupa > w:
                continue   # ya se partía en varias líneas, o no se puede medir
            if borde:
                w = min(w, int(max(ocupa * TOPE_BORDE, tam * TOPE_BORDE_MIN)))
            if original not in salida or w < salida[original]["px"]:
                salida[original] = {"px": int(w), "fuente": fuente, "tam": tam}
    return salida
