"""Texto dentro de imágenes: detectar, borrar y reescribir en español.

Seguridad:
- Nunca se modifica la imagen original: la traducida se escribe aparte.
- La imagen traducida conserva el tamaño. La transparencia (alfa) es idéntica,
  salvo en la zona del texto original, donde SOLO puede bajar (para borrar letras
  que se salían de la figura). La forma del botón nunca crece.
- El texto nuevo se escribe solo dentro de la figura opaca.
- Si el texto en español no cabe dentro de la figura sin achicarlo de más,
  NO se genera: el juego sigue mostrando la imagen original.
- Excepción aprobada por el autor (2026-11-25) para texto sobre fondo semitransparente o
  transparente: la opacidad puede SUBIR solo en las letras nuevas, solo dentro de la
  franja del texto original (sus filas, con un margen) y nunca por encima de la opacidad
  de las letras originales ("tope"). Fuera de esa franja y de la zona del texto, el alfa
  queda idéntico.
- Los estados de un mismo botón (idle, hover, insensitive…) comparten fuente,
  tamaño y posición, para que el texto no "salte" al pasar el mouse.
"""
import io
import os
import re

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

DETECTOR = 3           # sube cuando la detección encuentra más casos (se vuelve a detectar)
# Formatos con transparencia que se pueden reescribir en el mismo formato, sin pérdida.
EXTENSIONES = (".png", ".webp")
TAM_MIN = 0.6          # el texto no puede quedar más chico que 60 % del original
MARGEN_ANCHO = 1.8     # tope de ancho (la forma real de la figura es el límite principal)
RADIO_BORRADO = 6      # px alrededor de las letras que se borran (sombra y brillo)
BAJA_ALFA_MIN = 20     # la transparencia solo se toca si baja más que esto (cambio real)
CAMBIO_MAX = 0.10      # al aplicar: como mucho 10 % de píxeles con cambio real de transparencia
ESTADOS = re.compile(r"_(idle|hover|hoversmooth|insensitive|selected_idle|selected_hover|"
                     r"selected|default|infected|ground|foreground|hovered)(?=\.\w+$)")


# ---------- utilidades de máscaras ----------

def _dilatar(m, r):
    if r <= 0:
        return m.copy()
    img = Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(2 * r + 1))
    return np.asarray(img) > 127


def _erosionar(m, r):
    if r <= 0:
        return m.copy()
    img = Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.MinFilter(2 * r + 1))
    return np.asarray(img) > 127


def _lum(rgb):
    return 0.299 * rgb[..., 0] + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]


def _otsu(valores):
    hist, bordes = np.histogram(valores, bins=64, range=(0, 255))
    total = hist.sum()
    suma = (hist * (bordes[:-1] + 2)).sum()
    mejor, umbral, w0, s0 = -1, 128, 0, 0.0
    for i in range(64):
        w0 += hist[i]
        if w0 == 0 or w0 == total:
            continue
        s0 += hist[i] * (bordes[i] + 2)
        m0, m1 = s0 / w0, (suma - s0) / (total - w0)
        var = w0 * (total - w0) * (m0 - m1) ** 2
        if var > mejor:
            mejor, umbral = var, bordes[i + 1]
    return umbral


def mascara_texto(rgba, cuerpo_min=200):
    """Píxeles de texto claro y poco saturado sobre fondo más oscuro.
    cuerpo_min: alfa desde el que un píxel es parte de la figura (200 = botón opaco;
    100 = mancha semitransparente con letras opacas)."""
    rgb = rgba[..., :3].astype(float)
    opaco = rgba[..., 3] > cuerpo_min
    # El texto está dentro de la figura, nunca sobre su contorno (ahí suele haber brillos).
    interior = _erosionar(opaco, 4)
    if interior.sum() < 50:
        return np.zeros(opaco.shape, bool)
    lum = _lum(rgb)
    sat = rgb.max(-1) - rgb.min(-1)
    umbral = max(_otsu(lum[interior]), np.percentile(lum[interior], 50) + 40)
    # alfa > 30: incluye letras que se salen de la figura sobre el borde semitransparente
    candidatos = (rgba[..., 3] > 30) & (lum > umbral) & (sat < 70)
    semilla = interior & candidatos
    # Crece desde el interior hacia los píxeles claros conectados: así entra la letra
    # que toca el borde, pero no un brillo del contorno que no toque el texto.
    m = semilla
    for _ in range(12):
        nuevo = _dilatar(m, 1) & candidatos
        if nuevo.sum() == m.sum():
            break
        m = nuevo
    return m


def lineas(m):
    """Agrupa las filas con texto en líneas: lista de (y0, y1, x0, x1)."""
    filas = np.nonzero(m.sum(1) > 0)[0]
    if not len(filas):
        return []
    grupos, inicio, prev = [], filas[0], filas[0]
    for y in filas[1:]:
        if y - prev > 3:
            grupos.append((inicio, prev))
            inicio = y
        prev = y
    grupos.append((inicio, prev))
    # Descarta ruido (brillos, rayas del fondo): líneas muy bajas o con poca tinta.
    alto_max = max(y1 - y0 + 1 for y0, y1 in grupos)
    tinta_max = max(m[y0:y1 + 1].sum() for y0, y1 in grupos)
    salida = []
    for y0, y1 in grupos:
        if (y1 - y0 + 1) < 0.45 * alto_max or m[y0:y1 + 1].sum() < 0.15 * tinta_max:
            continue
        cols = np.nonzero(m[y0:y1 + 1].sum(0) > 0)[0]
        salida.append((int(y0), int(y1), int(cols.min()), int(cols.max())))
    return salida


def figura(rgba, cuerpo_min=200):
    """Zona opaca del botón con sus huecos interiores rellenados (texturas rayadas)."""
    return _rellenar(rgba[..., 3] > cuerpo_min)


def _rellenar(opaco):
    """Máscara con sus huecos interiores rellenados."""
    h, w = opaco.shape
    img = Image.new("L", (w + 2, h + 2), 0)
    img.paste(Image.fromarray((opaco * 255).astype(np.uint8)), (1, 1))
    ImageDraw.floodfill(img, (0, 0), 128)
    return np.asarray(img)[1:-1, 1:-1] != 128


def _limpiar(m, cajas):
    limpia = np.zeros_like(m)
    for y0, y1, x0, x1 in cajas:
        limpia[y0:y1 + 1, x0:x1 + 1] = m[y0:y1 + 1, x0:x1 + 1]
    return limpia


# ---------- borrar el texto ----------

def zona_texto(m):
    """Única zona donde la transparencia puede cambiar (y solo bajar): las letras
    originales y su sombra/brillo (6 px alrededor)."""
    return _dilatar(m, RADIO_BORRADO)


def _difundir(px, zona, iteraciones):
    borde = _dilatar(zona, 1) & ~zona
    if borde.any():
        px[zona] = px[borde].mean(0)
    for _ in range(iteraciones):
        prom = (np.roll(px, 1, 0) + np.roll(px, -1, 0) + np.roll(px, 1, 1) + np.roll(px, -1, 1)) / 4
        px[zona] = prom[zona]
    return px


def borrar(rgba, m, iteraciones=400, modo="opaco"):
    """Rellena la zona del texto con el fondo de alrededor (difusión).
    El alfa se rellena igual, pero solo puede BAJAR y solo en zona_texto(m)."""
    zona = _dilatar(m, RADIO_BORRADO) & (rgba[..., 3] > 0)   # incluye sombra y brillo de las letras
    px = _difundir(rgba.astype(float).copy(), zona, iteraciones)
    if modo == "semi":
        # Dentro de la mancha, el relleno sale SOLO de la mancha: si no, el borde brillante
        # y lo transparente de afuera entran al hueco (queda una mancha clara o un agujero).
        mancha = figura(np.dstack([rgba[..., :3], np.where(zona, 0, rgba[..., 3])]), CUERPO_SEMI)
        anillo = _dilatar(zona, 1) & ~zona & mancha
        # Cierre del contorno: la muesca que deja una letra que cruzaba el borde (la cola
        # de una "y") vuelve a ser mancha; si no, queda un agujero semitransparente.
        r = RADIO_BORRADO + 2
        mancha = _rellenar(_erosionar(_dilatar(mancha, r), r)) & (rgba[..., 3] > CUERPO_SEMI)
        if anillo.sum() >= 10:
            tmp = rgba.astype(float).copy()
            tmp[~mancha & ~zona] = tmp[anillo].mean(0)
            tmp = _difundir(tmp, zona, iteraciones)
            # figura() rellena los huecos: las letras dentro de la mancha quedan "dentro";
            # las que se salían por el borde, no (ahí la transparencia baja como antes).
            dentro = zona & mancha
            px[dentro] = tmp[dentro]
    salida = rgba.copy()
    salida[..., :3] = np.clip(px[..., :3], 0, 255).astype(np.uint8)
    zt = zona_texto(m)
    rellenado = np.clip(np.round(px[..., 3]), 0, 255).astype(np.int16)
    # Solo bajas reales (> 20 niveles): letras viejas que se salían de la figura.
    # Las microvariaciones del relleno no tocan la transparencia original.
    baja = zt & (rellenado < rgba[..., 3].astype(np.int16) - BAJA_ALFA_MIN)
    salida[..., 3] = np.where(baja, rellenado.astype(np.uint8), rgba[..., 3])
    return salida


# ---------- elegir la fuente ----------

# Negrita: se mide el grosor del trazo (2 x área / borde) de las letras originales y de
# la fuente elegida dibujada igual. Si el original es claramente más grueso, se usa la
# variante gruesa (instancia "Bold" de una fuente variable o trazo agregado, en fracción
# del tamaño) de grosor más parecido. Mucho más grueso no es negrita: la máscara tomó
# una mancha (un recuadro), no letras.
TRAZOS_NEGRITA = (0.02, 0.035, 0.05, 0.07)
NEGRITA_MIN, NEGRITA_MAX = 1.35, 2.2
NEGRITAS = ("Bold", "SemiBold", "ExtraBold", "Black", "Heavy")


def _abrir_fuente(spec, tam):
    """spec = (ruta, variación o None, trazo). Devuelve (fuente, trazo en px)."""
    ruta, variacion, trazo = spec
    fuente = ImageFont.truetype(ruta, tam)
    if variacion:
        fuente.set_variation_by_name(variacion)
    return fuente, int(round(trazo * tam))


def variantes(ruta, negrita=True):
    """La fuente normal y, si negrita, sus variantes gruesas."""
    salida = [(ruta, None, 0.0)]
    if not negrita:
        return salida
    try:
        nombres = [n.decode("utf-8", "replace") if isinstance(n, bytes) else n
                   for n in ImageFont.truetype(ruta, 20).get_variation_names()]
    except Exception:   # no es una fuente variable
        nombres = []
    gruesas = [n for n in NEGRITAS if n in nombres]
    if gruesas:
        salida.append((ruta, gruesas[0], 0.0))
    salida += [(ruta, None, t) for t in TRAZOS_NEGRITA]
    return salida


def es_negrita(spec):
    return bool(spec[1]) or spec[2] > 0


def nombre_fuente(spec):
    ruta, variacion, trazo = spec
    extra = variacion or ("negrita +%d%%" % round(trazo * 100) if trazo else "")
    return os.path.basename(ruta) + (" (%s)" % extra if extra else "")


def _tinta(texto, fuente, trazo=0):
    """Máscara booleana del texto dibujado (recortada a la tinta)."""
    caja = fuente.getbbox(texto, stroke_width=trazo)
    w, h = caja[2] - caja[0] + 4, caja[3] - caja[1] + 4
    img = Image.new("L", (max(w, 1), max(h, 1)), 0)
    ImageDraw.Draw(img).text((2 - caja[0], 2 - caja[1]), texto, font=fuente, fill=255,
                             stroke_width=trazo, stroke_fill=255)
    a = np.asarray(img) > 127
    ys, xs = np.nonzero(a)
    if not len(xs):
        return a
    return a[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def _parecido(a, b):
    h, w = b.shape
    a2 = np.asarray(Image.fromarray((a * 255).astype(np.uint8)).resize((w, h))) > 127
    union = (a2 | b).sum()
    return (a2 & b).sum() / union if union else 0.0


def _puntaje(spec, textos_lineas, m, cajas):
    """(parecido medio, tamaño) de una variante de fuente dibujando el texto original."""
    puntajes, tamanos = [], []
    for texto, (y0, y1, x0, x1) in zip(textos_lineas, cajas):
        t = _tinta(texto, *_abrir_fuente(spec, 100))
        if not t.size:
            return None
        tam = max(6, int(round(100 * (y1 - y0 + 1) / t.shape[0])))
        t = _tinta(texto, *_abrir_fuente(spec, tam))
        r = t.shape[1] / float(x1 - x0 + 1)
        puntajes.append(_parecido(t, m[y0:y1 + 1, x0:x1 + 1]) * min(r, 1 / r))
        tamanos.append(tam)
    return (float(np.mean(puntajes)), int(np.median(tamanos))) if puntajes else None


def grosor(mascara):
    """Grosor medio del trazo en px: 2 x área / píxeles de borde."""
    borde = mascara & ~_erosionar(mascara, 1)
    return 2.0 * mascara.sum() / max(1, borde.sum())


def _grosor_dibujado(spec, textos_lineas, tam):
    return float(np.mean([grosor(_tinta(t, *_abrir_fuente(spec, tam))) for t in textos_lineas]))


def elegir_fuente(fuentes, textos_lineas, m, cajas, negrita=True):
    """La fuente que mejor imita el texto original y, si negrita y el original es más
    grueso, su variante gruesa. Devuelve (spec, puntaje, tamaño); spec = (ruta,
    variación, trazo)."""
    mejor = (None, -1.0, 0)
    for ruta in fuentes:
        spec = (ruta, None, 0.0)
        r = _puntaje(spec, textos_lineas, m, cajas)
        if r and r[0] > mejor[1]:
            mejor = (spec, r[0], r[1])
    if not negrita or mejor[0] is None:
        return mejor
    spec, _, tam = mejor
    original = float(np.mean([grosor(m[y0:y1 + 1, x0:x1 + 1]) for y0, y1, x0, x1 in cajas]))
    normal = _grosor_dibujado(spec, textos_lineas, tam)
    if not NEGRITA_MIN <= original / max(normal, 1e-6) <= NEGRITA_MAX:
        return mejor
    gruesa = min(variantes(spec[0])[1:], key=lambda v: abs(
        np.log(_grosor_dibujado(v, textos_lineas, tam) / original)))
    r = _puntaje(gruesa, textos_lineas, m, cajas)
    # La forma también debe parecerse al menos igual que la normal.
    return (gruesa, r[0], r[1]) if r and r[0] >= mejor[1] else mejor


# ---------- análisis y dibujo ----------

def _repartir(texto, n):
    palabras = texto.split()
    if n <= 1 or len(palabras) <= 1:
        return [texto]
    n = min(n, len(palabras))

    def cortes(ps, k):
        if k == 1:
            yield [" ".join(ps)]
            return
        for i in range(1, len(ps) - k + 2):
            for resto in cortes(ps[i:], k - 1):
                yield [" ".join(ps[:i])] + resto

    return min(cortes(palabras, n), key=lambda op: max(len(l) for l in op))


def _efecto(original, fondo, m, solo_visible=False):
    """Mide el brillo o la sombra alrededor del texto original."""
    anillo = _dilatar(m, 5) & ~_dilatar(m, 1)
    if solo_visible:   # en un fondo (semi)transparente, el color de lo invisible no cuenta
        anillo &= original[..., 3] > CUERPO_SEMI
    if anillo.sum() < 10:
        return None
    o = original[..., :3].astype(float)[anillo].mean(0)
    f = fondo[..., :3].astype(float)[anillo].mean(0)
    delta = _lum(o[None])[0] - _lum(f[None])[0]
    if delta > 6:
        return ("brillo", o, min(1.0, delta / 40.0))
    if delta < -6:
        return ("sombra", o, min(1.0, -delta / 40.0))
    return None


CUERPO_SEMI = 100      # mancha semitransparente: figura = alfa > 100
TINTA_MIN = 30         # fondo transparente: tinta = alfa > 30


def mascara_transparente(rgba):
    """Texto sobre fondo transparente: los píxeles con tinta del color dominante (las
    letras); los adornos de otro color (subrayado, círculo) quedan fuera."""
    tinta = rgba[..., 3] > TINTA_MIN
    solida = rgba[..., 3] > 200
    if solida.sum() < 30 or tinta.mean() > 0.5:
        return np.zeros(tinta.shape, bool)
    color = np.median(rgba[..., :3][solida].astype(float), axis=0)
    distancia = np.abs(rgba[..., :3].astype(float) - color).max(-1)
    return tinta & (distancia < 40)


def _franja(cajas, forma):
    """Filas del texto original con un margen (acentos, colas de letras): única zona
    donde la opacidad puede subir."""
    y0, y1 = min(c[0] for c in cajas), max(c[1] for c in cajas)
    margen = 4 + int(0.15 * (y1 - y0 + 1))
    f = np.zeros(forma, bool)
    f[max(0, y0 - margen):min(forma[0], y1 + margen + 1), 2:max(2, forma[1] - 2)] = True
    return f


def _permitido(o, m, modo, franja):
    """Dónde pueden ir las letras nuevas."""
    if modo == "opaco":
        opaco = figura(o)
        return _erosionar(opaco, 2) | (_dilatar(m, 1) & opaco)
    if modo == "semi":
        cuerpo = figura(o, CUERPO_SEMI)
        return franja & (_erosionar(cuerpo, 3) | (_dilatar(m, 1) & cuerpo))
    # Transparente: en la franja, sin pisar adornos (subrayado, círculo) ni otra tinta.
    adorno = _dilatar((o[..., 3] > TINTA_MIN) & ~zona_texto(m), 2)
    return franja & ~adorno


def analizar(original):
    """Ubica el texto de una imagen. Devuelve dict o None si no hay texto.
    modo: "opaco" (botón opaco), "semi" (letras opacas sobre mancha semitransparente)
    o "transparente" (letras sobre fondo transparente)."""
    for modo in ("opaco", "semi", "transparente"):
        if modo == "transparente":
            m = mascara_transparente(original)
        else:
            m = mascara_texto(original, 200 if modo == "opaco" else CUERPO_SEMI)
        cajas = lineas(m)
        if cajas:
            break
    else:
        return None
    m = _limpiar(m, cajas)
    if modo == "opaco":
        franja, tope = None, None
        xs = np.nonzero(figura(original))[1]
    else:
        franja = _franja(cajas, m.shape)
        tope = int(np.percentile(original[..., 3][m], 90))
        xs = np.nonzero(original[..., 3] > (CUERPO_SEMI if modo == "semi" else TINTA_MIN))[1]
    cx_lineas = [(x0 + x1) / 2.0 for (_, _, x0, x1) in cajas]
    if len(cajas) > 1:
        centrado = (max(cx_lineas) - min(cx_lineas)) < 8
    else:
        izq, der = cajas[0][2] - xs.min(), xs.max() - cajas[0][3]
        centrado = abs(izq - der) < max(10, 0.25 * (izq + der))
    if modo == "transparente":
        centrado = True   # sin figura que lo encierre: se centra donde estaba
    return {"m": m, "cajas": cajas, "centrado": centrado, "modo": modo, "franja": franja,
            "tope": tope, "permitido": _permitido(original, m, modo, franja)}


def _colocar(an, partes, ruta_f, tam, tam0):
    """Posiciones (x, y) de cada línea a este tamaño, o None si no cabe."""
    cajas = an["cajas"]
    alto, ancho = an["m"].shape
    fuente, trazo = _abrir_fuente(ruta_f, tam)
    tintas = [_tinta(p, fuente, trazo) for p in partes]
    inter = (cajas[1][0] - cajas[0][0]) if len(cajas) > 1 else 0
    inter = int(round(inter * tam / float(tam0)))
    bloque = inter * (len(partes) - 1) + tintas[-1].shape[0]
    y0 = int(round((cajas[0][0] + cajas[-1][1]) / 2.0 - bloque / 2.0))
    cx = float(np.mean([(c[2] + c[3]) / 2.0 for c in cajas]))
    x_izq = min(c[2] for c in cajas)
    ancho_max = max(c[3] - c[2] + 1 for c in cajas) * MARGEN_ANCHO
    capa = np.zeros((alto, ancho), bool)
    pos = []
    for i, t in enumerate(tintas):
        x = int(round(cx - t.shape[1] / 2.0)) if an["centrado"] else x_izq
        y = y0 + i * inter
        if t.shape[1] > ancho_max or x < 0 or y < 0 or x + t.shape[1] > ancho or y + t.shape[0] > alto:
            return None
        capa[y:y + t.shape[0], x:x + t.shape[1]] |= t
        pos.append((x, y, t.shape[1]))
    if (capa & ~an["permitido"]).any():
        return None
    return pos


def _dibujar(original, an, partes, pos, ruta_f, tam):
    alto, ancho = original.shape[:2]
    fondo = borrar(original, an["m"], modo=an.get("modo", "opaco"))
    nucleo = _erosionar(an["m"], 1)
    color = np.median(original[..., :3][nucleo if nucleo.any() else an["m"]], axis=0)
    efecto = _efecto(original, fondo, an["m"], an.get("modo", "opaco") != "opaco")

    escala = 4   # se dibuja a 4x y se reduce, para bordes suaves
    lienzo = Image.new("L", (ancho * escala, alto * escala), 0)
    d = ImageDraw.Draw(lienzo)
    f4, trazo4 = _abrir_fuente(ruta_f, tam * escala)
    for p, (x, y, _) in zip(partes, pos):
        caja = f4.getbbox(p, stroke_width=trazo4)
        d.text((x * escala - caja[0], y * escala - caja[1]), p, font=f4, fill=255,
               stroke_width=trazo4, stroke_fill=255)
    alfa_txt = np.asarray(lienzo.resize((ancho, alto), Image.LANCZOS)).astype(float) / 255.0

    rgb = fondo[..., :3].astype(float)
    if efecto:
        tipo, tono, fuerza = efecto
        radio, desp = (3, (0, 0)) if tipo == "brillo" else (1.5, (1, 1))
        blur = Image.fromarray((alfa_txt * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(radio))
        b = np.roll(np.asarray(blur).astype(float) / 255.0, desp, axis=(0, 1))
        a = np.clip(b * fuerza * 1.6, 0, 1)[..., None]
        rgb = rgb * (1 - a) + tono[None, None, :] * a
    rgb_fondo = rgb.copy()   # fondo con el brillo/sombra, antes de la letra
    a = alfa_txt[..., None]
    rgb = rgb * (1 - a) + color[None, None, :] * a

    salida = fondo.copy()
    if an.get("modo", "opaco") != "opaco":
        # Letra sobre fondo semitransparente o transparente: composición "letra encima"
        # (si no, los bordes de la letra se mezclan con el color de un fondo invisible).
        # Tope de opacidad: en la franja, la de las letras originales; fuera, la original.
        ab = fondo[..., 3].astype(float) / 255.0
        al = alfa_txt
        sale = al + ab * (1 - al)
        mezcla = (color[None, None, :] * al[..., None] + rgb_fondo
                  * (ab * (1 - al))[..., None]) / np.maximum(sale, 1e-6)[..., None]
        alfa = np.minimum(np.round(sale * 255), tope_alfa(original, an["franja"], an["tope"]))
        hay = al > 0
        salida[..., :3] = np.where(hay[..., None], np.clip(np.round(mezcla), 0, 255), fondo[..., :3])
        salida[..., 3] = np.where(hay, np.maximum(alfa, fondo[..., 3]), fondo[..., 3]).astype(np.uint8)
        return salida, (efecto[0] if efecto else None)
    salida[..., :3] = np.clip(np.round(rgb), 0, 255).astype(np.uint8)
    # Donde hay letra nueva, la transparencia puede volver a la del original
    # (nunca más opaca que el original): las letras no quedan con agujeros.
    letra = np.minimum(original[..., 3], np.round(alfa_txt * 255).astype(np.uint8))
    salida[..., 3] = np.maximum(fondo[..., 3], letra)
    return salida, (efecto[0] if efecto else None)


def generar_grupo(originales, texto_es, textos_lineas, fuentes):
    """originales: {nombre: array RGBA} con los estados de un mismo botón.
    Devuelve ({nombre: array nuevo}, info) o (None, motivo)."""
    # El texto se ubica UNA vez, en el estado más nítido (idle), y esa misma forma
    # se usa en los demás estados (hover, insensitive…): el texto está en el mismo lugar.
    ref = referencia(originales)
    an_ref = analizar(originales[ref])
    if an_ref is None:
        return None, "%s: no se encontró texto" % ref
    if len(an_ref["cajas"]) != len(textos_lineas):
        return None, "%s: se leyeron %d líneas y la imagen tiene %d" % (
            ref, len(textos_lineas), len(an_ref["cajas"]))
    analisis = {}
    for nombre, o in originales.items():
        if abs(o.shape[0] - an_ref["m"].shape[0]) > 3 or abs(o.shape[1] - an_ref["m"].shape[1]) > 3:
            return None, "%s: tamaño distinto al de %s" % (nombre, ref)
        m = _ajustar(an_ref["m"], o.shape[:2])
        franja = None if an_ref["franja"] is None else _ajustar(an_ref["franja"], o.shape[:2])
        analisis[nombre] = {"m": m, "cajas": an_ref["cajas"], "centrado": an_ref["centrado"],
                            "modo": an_ref["modo"], "franja": franja, "tope": an_ref["tope"],
                            "permitido": _permitido(o, m, an_ref["modo"], franja)}
    ruta_f, puntaje, tam0 = elegir_fuente(fuentes, textos_lineas, an_ref["m"], an_ref["cajas"])
    if ruta_f is None:
        return None, "ninguna fuente sirve"
    partes = _repartir(texto_es, len(textos_lineas))
    # Mismo tamaño para todos los estados: el mayor que quepa en todos.
    tam = tam0
    while tam >= tam0 * TAM_MIN:
        posiciones = {n: _colocar(an, partes, ruta_f, tam, tam0) for n, an in analisis.items()}
        if all(p is not None for p in posiciones.values()):
            break
        tam -= 1
    else:
        return None, "el texto en español no cabe en la imagen"
    nuevas, efectos = {}, {}
    for n, o in originales.items():
        nuevas[n], efectos[n] = _dibujar(o, analisis[n], partes, posiciones[n], ruta_f, tam)
        if not verificar(o, nuevas[n], zona_texto(analisis[n]["m"]),
                         analisis[n]["franja"], analisis[n]["tope"]):
            return None, "%s: falló la verificación de seguridad" % n
    info = {"modo": an_ref["modo"], "fuente": nombre_fuente(ruta_f), "parecido": round(puntaje, 3),
            "tam_original": tam0, "tam_final": tam, "lineas": partes, "efectos": efectos}
    return nuevas, info


def referencia(originales):
    """Estado más nítido para ubicar el texto: idle > default > el primero."""
    nombres = sorted(originales)
    for clave in ("_idle.", "_default.", "idle"):
        for n in nombres:
            if clave in n and "selected" not in n:
                return n
    return nombres[0]


def _ajustar(m, forma):
    """Lleva una máscara a otro tamaño (diferencias de 1-3 px), anclada arriba a la izquierda."""
    salida = np.zeros(forma, bool)
    h, w = min(forma[0], m.shape[0]), min(forma[1], m.shape[1])
    salida[:h, :w] = m[:h, :w]
    return salida


def grupo_de(ruta):
    """'title/title_button_new_hover.png' -> 'title/title_button_new.png'."""
    return ESTADOS.sub("", ruta)


def tope_alfa(original, franja, tope):
    """Opacidad máxima permitida por píxel: la original; en la franja del texto de una
    imagen (semi)transparente, hasta la de las letras originales."""
    if franja is None:
        return original[..., 3]
    return np.where(franja, np.maximum(original[..., 3], tope), original[..., 3])


def verificar(original, nueva, zona, franja=None, tope=None):
    """Regla de seguridad: mismo tamaño; alfa idéntico fuera de la zona del texto original
    (y de la franja, si la hay); dentro, nunca mayor que tope_alfa (la figura no crece
    fuera de la franja ni las letras nuevas son más opacas que las originales)."""
    if original.shape != nueva.shape or original.dtype != nueva.dtype:
        return False
    ao, an = original[..., 3], nueva[..., 3]
    libre = zona if franja is None else (zona | franja)
    return bool(np.array_equal(ao[~libre], an[~libre])
                and np.all(an[libre] <= tope_alfa(original, franja, tope)[libre]))


def limites_grupo(originales):
    """Para imagenes-aplicar: {nombre: (franja, tope)} de cada estado del grupo, calculados
    igual que al generar (el texto se ubica en el estado de referencia)."""
    an = analizar(originales[referencia(originales)])
    if an is None or an["franja"] is None:
        return {n: (None, None) for n in originales}
    return {n: (_ajustar(an["franja"], o.shape[:2]), an["tope"]) for n, o in originales.items()}


TESSERACT = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def ocr(an):
    """Lee el texto de cada línea con Tesseract sobre la máscara limpia (negro sobre blanco).
    Devuelve lista de líneas, o None si Tesseract no está instalado."""
    import subprocess
    import tempfile
    if not os.path.exists(TESSERACT):
        return None
    lineas_txt = []
    for y0, y1, x0, x1 in an["cajas"]:
        recorte = an["m"][y0:y1 + 1, x0:x1 + 1]
        alto = 64.0 / max(1, recorte.shape[0])    # Tesseract lee mejor letras de ~64 px
        img = Image.fromarray(np.where(recorte, 0, 255).astype(np.uint8))
        img = img.resize((max(1, int(recorte.shape[1] * alto)), 64), Image.LANCZOS)
        lienzo = Image.new("L", (img.width + 40, img.height + 40), 255)
        lienzo.paste(img, (20, 20))
        with tempfile.TemporaryDirectory() as tmp:
            ruta = os.path.join(tmp, "l.png")
            lienzo.save(ruta)
            r = subprocess.run([TESSERACT, ruta, "stdout", "--psm", "7", "-l", "eng", "tsv"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace",
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        palabras = []
        for fila in r.stdout.splitlines()[1:]:
            col = fila.split("\t")
            if len(col) >= 12 and col[11].strip():
                palabras.append((col[11].strip(), float(col[10])))
        lineas_txt.append(palabras)
    return lineas_txt


CONF_MIN = 80      # confianza alta del OCR: se acepta directo
PARECIDO_MIN = 0.5  # o bien: el texto leído, dibujado con una fuente del juego, coincide con la imagen


def texto_valido(lineas_palabras, an, fuentes):
    """Descarta lecturas dudosas (íconos o adornos leídos como letras).
    Devuelve (válido, parecido)."""
    palabras = [p for l in lineas_palabras for p in l]
    if not palabras or any(not l for l in lineas_palabras):
        return False, 0.0
    reales = [w for w, _ in palabras
              if sum(ch.isalpha() for ch in w) >= 2 and len(set(w.lower())) > 1]
    if not reales:
        return False, 0.0
    textos = [" ".join(w for w, _ in l) for l in lineas_palabras]
    # Sin variantes gruesas: aquí solo importa si hay texto (y es mucho más rápido).
    parecido = (elegir_fuente(fuentes, textos, an["m"], an["cajas"], negrita=False)[1]
                if fuentes else 0.0)
    conf = np.mean([c for _, c in palabras])
    return bool(conf >= CONF_MIN or parecido >= PARECIDO_MIN), parecido


def detectar(archivos, fuentes, ignorar=()):
    """archivos: {ruta: función que da bytes}. Agrupa estados, ubica texto y lo lee.
    Devuelve (grupos, avisos). grupos: lista de dicts para el JSON común."""
    por_grupo = {}
    for ruta in sorted(archivos):
        if ruta.lower().endswith(EXTENSIONES) and not any(i in ruta for i in ignorar):
            por_grupo.setdefault(grupo_de(ruta), []).append(ruta)
    grupos, avisos = [], []
    for g, rutas in sorted(por_grupo.items()):
        try:
            origs = {r: abrir(archivos[r]()) for r in rutas}
        except Exception as err:
            avisos.append("%s: no se pudo abrir (%s)" % (g, err))
            continue
        if max(o.shape[0] * o.shape[1] for o in origs.values()) > 800 * 400:
            continue   # fondos e ilustraciones grandes: fuera de alcance por ahora
        ref = referencia(origs)
        an = analizar(origs[ref])
        if an is None:
            continue
        leido = ocr(an)
        if leido is None:
            avisos.append("Tesseract no está instalado: no se puede leer el texto de las imágenes")
            break
        valido, _ = texto_valido(leido, an, fuentes)
        if not valido:
            continue
        texto = [" ".join(w for w, _ in l) for l in leido]
        grupos.append({"archivo": g, "linea": 0, "parte": "imagen", "id": g, "tipo": "imagen",
                       "quien": None, "original": " ".join(texto), "lineas_original": texto,
                       "estados": rutas, "traduccion": None})
    return grupos, avisos


def abrir(datos):
    return np.asarray(Image.open(io.BytesIO(datos)).convert("RGBA")).copy()


def guardar(arr, ruta):
    os.makedirs(os.path.dirname(ruta), exist_ok=True)
    img = Image.fromarray(arr, "RGBA")
    if ruta.lower().endswith(".webp"):
        # Sin pérdida y con el color exacto también bajo lo transparente: la imagen
        # guardada es idéntica, píxel a píxel, a la que pasó la verificación.
        img.save(ruta, lossless=True, exact=True, quality=100, method=6)
    else:
        img.save(ruta, optimize=True)
