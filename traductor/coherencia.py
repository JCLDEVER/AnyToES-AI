"""Coherencia: palabras del original que salen traducidas de varias formas.

La IA traduce línea por línea; una palabra que se repite mucho ("reaper") puede salir
"segador" en una línea, "cosechador" en otra y "parca" en otra. Esto no rompe el juego,
pero se lee mal. Aquí se detectan, sin IA: para cada palabra frecuente del original se
buscan las palabras del español que aparecen mucho más en sus traducciones que en el
resto. Si hay dos o más fuertes, se avisa para que el autor fije una en el glosario
("terminos").
"""
import math
import re
import unicodedata
from collections import Counter

from . import marcas

PALABRA = re.compile(r"[^\W\d_]{4,}", re.UNICODE)

# Palabras que no vale la pena revisar: muy comunes, gramaticales o de interfaz.
COMUNES_EN = set("""
about above after again against all also always another any anyone anything around away back
because been before being below between both bring call came cannot come could does doing done
down each even ever every from going gonna good have having here into just know last like look
made make many maybe more most much must need never next nothing only other over please pretty
quite really right said same should since some something still such sure take than thank thanks
that their them then there these they thing things think this those though through time today
told very want wanna well were what when where which while will with without would yeah your
yours you're it's don't didn't i'm that's what's can't won't isn't okay
""".split())


def _base(palabra):
    """Forma simple para comparar: minúsculas, sin acentos, sin plural."""
    p = unicodedata.normalize("NFD", palabra.lower())
    p = "".join(c for c in p if unicodedata.category(c) != "Mn")
    for fin in ("es", "s"):
        if len(p) > 5 and p.endswith(fin):
            return p[:-len(fin)]
    return p


def _palabras(texto):
    return {_base(p) for p in PALABRA.findall(marcas.CODIGO.sub(" ", texto))}


def analizar(entradas, glosario=None, minimo=8, maximo_avisos=20):
    """Devuelve [(palabra, líneas, [(variante, porcentaje), ...])], las más dudosas primero.
    Solo palabras con `minimo` líneas traducidas o más; ignora las fijadas en el glosario.

    Dos traducciones de una misma palabra casi nunca van juntas en una línea (o se escribe
    "segador" o "cosechador"); las palabras que solo la acompañan ("blood" -> "sangre",
    "promesa") sí. Por eso solo se avisa de variantes que se excluyen entre sí."""
    hechas = [e for e in entradas if e.get("traduccion") and e["traduccion"] != e["original"]]
    if not hechas:
        return []
    fijadas = set()
    if glosario:
        fijadas |= {_base(o) for o in glosario.get("terminos", {}) if " " not in o.strip()}
        fijadas |= {_base(p.get("nombre") or "") for p in glosario.get("personajes", {}).values()}
    en = [_palabras(e["original"]) for e in hechas]
    # Forma real más común de cada base ("choices" para "choic"): es la que se muestra y la
    # que se usa como término del glosario.
    formas = {}
    for e in hechas:
        for p in PALABRA.findall(marcas.CODIGO.sub(" ", e["original"])):
            formas.setdefault(_base(p), Counter())[p.lower()] += 1
    formas_es = {}
    for e in hechas:
        for p in PALABRA.findall(marcas.CODIGO.sub(" ", e["traduccion"])):
            formas_es.setdefault(_base(p), Counter())[p.lower()] += 1
    es = [_palabras(e["traduccion"]) for e in hechas]
    total_es = Counter(p for ps in es for p in ps)
    n = len(hechas)
    por_palabra = Counter(p for ps in en for p in ps)
    avisos = []
    for palabra, cuantas in por_palabra.items():
        if cuantas < minimo or palabra in COMUNES_EN or palabra in fijadas:
            continue
        lineas = [i for i, ps in enumerate(en) if palabra in ps]
        cerca = Counter(p for i in lineas for p in es[i])
        # Variantes: mucho más frecuentes con esta palabra que en el resto del juego.
        # Se agrupan las formas de una misma palabra (pequeño/pequeña, guardar/guardado).
        grupos = {}
        for v, c in cerca.items():
            dentro, fuera = c / len(lineas), total_es[v] / n
            if dentro >= 0.12 and dentro / fuera >= 6 and v != palabra:
                g = grupos.setdefault(v[:5], {"nombre": v, "c": 0, "lineas": set()})
                if c > g["c"]:
                    g["nombre"], g["c"] = v, c
                g["lineas"] |= {i for i in lineas if v in es[i]}
        gs = sorted(grupos.values(), key=lambda g: -len(g["lineas"]))
        excluyentes = []
        for g in gs:
            if all(len(g["lineas"] & o["lineas"]) <= 0.15 * min(len(g["lineas"]), len(o["lineas"]))
                   for o in excluyentes):
                excluyentes.append(g)
        if len(excluyentes) < 2:
            continue
        cubre = len(set().union(*(g["lineas"] for g in excluyentes))) / len(lineas)
        segunda = len(excluyentes[1]["lineas"]) / len(lineas)
        if cubre >= 0.5 and segunda >= 0.12:
            avisos.append((segunda * math.log(cuantas), formas[palabra].most_common(1)[0][0], cuantas,
                           [(formas_es[g["nombre"]].most_common(1)[0][0],
                             int(round(100 * len(g["lineas"]) / len(lineas))))
                            for g in excluyentes[:4]]))
    avisos.sort(key=lambda a: -a[0])
    return [(p, c, v) for _, p, c, v in avisos[:maximo_avisos]]


def texto_aviso(avisos):
    """Líneas para la consola."""
    salida = []
    for palabra, cuantas, variantes in avisos:
        salida.append("  %-14s %4d líneas: %s" % (
            palabra, cuantas, ", ".join("%s %d %%" % (v, p) for v, p in variantes)))
    return salida
