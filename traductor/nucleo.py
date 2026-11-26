"""Núcleo: pasos 2 a 4 (proteger -> traducir -> revisar), igual para todos los motores.

Regla de seguridad: una línea que no pasa la revisión nunca recibe traducción
(se queda en el idioma original) y se marca con "revisar": "<motivo>".
"""
import math
import re

from . import glosario as glos
from . import marcas

LETRAS = re.compile(r"[^\W\d_]", re.UNICODE)
LARGO_INTERFAZ = 30   # textos cortos (botones, menús): se controla el largo


def _limite(entrada, protegido):
    visible = len(marcas.MARCA.sub("", protegido))
    if entrada["tipo"] not in ("texto", "nombre", "imagen") or entrada.get("largo_libre"):
        # Diálogo (y textos sin espacio apretado, "largo_libre"): límite amplio, solo para
        # atrapar a la IA cuando traduce otra línea (la del contexto) en vez de la pedida.
        return max(visible + 20, int(math.ceil(visible * 2.5)))
    if visible > LARGO_INTERFAZ and entrada["tipo"] != "imagen":
        return None
    if entrada["tipo"] == "imagen":   # la imagen además se ajusta al dibujarla (mínimo 60 %)
        return max(visible + 8, int(math.ceil(visible * 1.6)))
    # Botones y menús: el español corto suele salir ~1,8 veces más largo
    # ("Exit to Title" -> "Salir al menú principal").
    return max(visible + 10, int(math.ceil(visible * 1.8)))


# "i" en minúscula también cuenta: hay personajes que escriben todo en minúsculas.
PRIMERA_EN = re.compile(r"\b(?i:i|me|my|mine|myself|we|us|our|ours)\b")
PRIMERA_ES = re.compile(r"\b(yo|mi|mis|mí|conmigo)\b", re.IGNORECASE)


CHARLA = re.compile(r"(?i)traducci|translat")   # "Espero que estas traducciones sean de ayuda."


def _dudosa(original, traducido):
    """Fallas de contenido que también se buscan en lo ya traducido (corridas viejas):
    la IA resumió/cortó un párrafo largo o agregó un comentario suyo."""
    vo = len(marcas.CODIGO.sub("", original).strip())
    vt = len(marcas.MARCA.sub("", marcas.CODIGO.sub("", traducido)).strip())
    # El español casi nunca sale a menos de la mitad del inglés.
    if vo >= 40 and vt < 0.5 * vo:
        return ("demasiado corta (%d caracteres para un original de %d): falta parte del "
                "texto; traduce TODO el texto, sin resumir" % (vt, vo))
    if CHARLA.search(traducido) and not CHARLA.search(original):
        return "agregó un comentario propio: devuelve solo la traducción del texto"
    return None


def _abrir_preguntas(texto, original):
    """Agrega el "¿" que falta al inicio de cada pregunta ("Eres de día?" -> "¿Eres de
    día?"). La pregunta empieza después del último . ! ? … ¡; se saltan espacios, comillas
    y códigos. Un salto \\n no corta la pregunta: en este juego parte frases a la mitad.
    Solo si el original también pregunta."""
    if "?" not in original or "?" not in texto:
        return texto
    codigo = set()
    for patron in (marcas.CODIGO, marcas.MARCA):
        for m in patron.finditer(texto):
            codigo.update(range(m.start(), m.end()))
    inserciones = []
    for i, c in enumerate(texto):
        if c != "?" or i in codigo:
            continue
        j = i - 1
        while j >= 0 and texto[j] in ".…":   # "Para...?": esos puntos son de la pregunta
            j -= 1
        while j >= 0 and (j in codigo or texto[j] not in ".!?…¡¿"):
            j -= 1
        if j >= 0 and texto[j] == "¿":
            continue   # ya tiene su ¿
        k = j + 1
        while k < i and (k in codigo or texto[k] in " \"'“”‘’«<(-—*"):
            k += 1
        if k < i:
            inserciones.append(k)
    for k in reversed(inserciones):
        texto = texto[:k] + "¿" + texto[k:]
    return texto


def _revisar(traducido, codigos, maximo, original=""):
    motivo = marcas.validar(traducido, codigos)
    if motivo:
        return motivo
    motivo = _dudosa(original, traducido)
    if motivo:
        return motivo
    if not PRIMERA_EN.search(original) and PRIMERA_ES.search(marcas.MARCA.sub("", traducido)):
        return ("cambió a primera persona (\"%s\"): el original no dice I/my/me; "
                "traduce en segunda persona (tú)" % PRIMERA_ES.search(traducido).group(0))
    if not traducido.strip():
        return "traducción vacía"
    limpio_o, limpio_t = marcas.CODIGO.sub("", original), marcas.MARCA.sub("", traducido)
    for nombre, signos in (("comillas", '"“”«»'), ("paréntesis o corchetes", "()[]")):
        if sum(limpio_t.count(c) for c in signos) > sum(limpio_o.count(c) for c in signos):
            return "agregó %s que el original no tiene: devuelve solo la traducción" % nombre
    if (LETRAS.search(marcas.CODIGO.sub("", original))
            and not LETRAS.search(marcas.MARCA.sub("", traducido))):
        return "se perdieron todas las palabras (quedó solo puntuación): traduce el texto completo"
    if maximo is not None and len(marcas.MARCA.sub("", traducido)) > maximo:
        return ("demasiado largo: «%s» tiene %d caracteres y el máximo es %d; usa una forma "
                "más corta" % (marcas.MARCA.sub("", traducido),
                               len(marcas.MARCA.sub("", traducido)), maximo))
    return None


def _clave_lote(e):
    # Las imágenes van juntas (cada una es su propio "archivo").
    return "__imagenes__" if e["tipo"] == "imagen" else e["archivo"]


def _lotes(pendientes, tam):
    lote = []
    for e in pendientes:
        if lote and (len(lote) >= tam or _clave_lote(lote[-1]) != _clave_lote(e)):
            yield lote
            lote = []
        lote.append(e)
    if lote:
        yield lote


def traducir(datos, glosario, memoria, ia, tam_lote=24, limite=None, al_avanzar=None, archivo=None,
             paralelo=2):
    """Llena "traduccion" en las entradas de datos. Devuelve un resumen.
    paralelo: lotes enviados a la vez a la IA (Ollama los procesa juntos si tiene
    OLLAMA_NUM_PARALLEL >= 2; si no, igual ahorra el tiempo muerto entre lotes)."""
    from concurrent.futures import ThreadPoolExecutor
    resumen = {"memoria": 0, "ia": 0, "sin_letras": 0, "revisar": 0, "ya_hechas": 0}
    entradas = datos["entradas"]

    pendientes = []
    primeras = {}   # (original, tipo, firma) -> primera entrada pendiente con ese texto
    copias = []     # repetidas: se llenan al final con la traducción de la primera
    for e in entradas:
        if archivo is not None and e["archivo"] != archivo:
            continue
        # Firma por línea: solo la parte del glosario que afecta a esta línea.
        firma = glos.firma_entrada(glosario, e["original"], e.get("quien"))
        # "manual": traducción puesta a mano por el autor; nunca se reemplaza.
        if e.get("manual") and e.get("traduccion") is not None:
            # Decisión del autor: también a la memoria, para que otras corridas la respeten.
            if memoria.buscar(e["original"], e["tipo"], firma) != e["traduccion"]:
                memoria.guardar(e["original"], e["tipo"], firma, e["traduccion"], "manual")
            resumen["ya_hechas"] += 1
            continue
        # Lo ya traducido (también lo de la memoria) se vuelve a revisar con las reglas de
        # contenido: si una corrida vieja dejó un párrafo cortado, se retraduce.
        dudosa = (e.get("traduccion") is not None
                  and _dudosa(e["original"], e["traduccion"]) is not None)
        if e.get("traduccion") is not None and e.get("firma") == firma and not dudosa:
            e["traduccion"] = _abrir_preguntas(e["traduccion"], e["original"])
            resumen["ya_hechas"] += 1
            continue
        e.pop("revisar", None)
        if not LETRAS.search(marcas.CODIGO.sub("", e["original"])):
            e["traduccion"], e["firma"] = e["original"], firma
            resumen["sin_letras"] += 1
            continue
        guardada = memoria.buscar(e["original"], e["tipo"], firma)
        if guardada is not None and not dudosa and _dudosa(e["original"], guardada) is None:
            e["traduccion"], e["firma"] = _abrir_preguntas(guardada, e["original"]), firma
            resumen["memoria"] += 1
            continue
        clave = (e["original"], e["tipo"], firma)
        if clave in primeras:
            copias.append((e, primeras[clave]))
            continue
        primeras[clave] = e
        pendientes.append(e)
    if limite is not None:
        pendientes = pendientes[:limite]

    indice = {id(e): i for i, e in enumerate(entradas)}

    def preparar(lote):
        preparadas = []
        for e in lote:
            borde_izq, centro, borde_der = marcas.separar_bordes(e["original"])
            protegido, codigos = marcas.proteger(centro)
            preparadas.append({"e": e, "id": str(len(preparadas)), "texto": protegido,
                               "firma": glos.firma_entrada(glosario, e["original"], e.get("quien")),
                               "codigos": codigos, "max": _limite(e, protegido), "tipo": e["tipo"],
                               "bordes": (borde_izq, borde_der), "nota": e.get("nota"),
                               "quien": glos.nombre_de(glosario, e.get("quien"))})
        # Contexto: las 3 líneas anteriores del mismo archivo.
        i0 = indice[id(lote[0])]
        contexto = []
        for prev in entradas[max(0, i0 - 3):i0]:
            if prev["archivo"] == lote[0]["archivo"]:
                q = glos.nombre_de(glosario, prev.get("quien"))
                contexto.append(("%s: " % q if q else "") + prev["original"])
        textos = [p["texto"] for p in preparadas]
        quienes = {p["e"].get("quien") for p in preparadas}
        instr = glos.instrucciones(glosario, textos + contexto, quienes)
        return preparadas, instr, contexto

    def trabajar(prep):
        """En un hilo: IA + validación (sin tocar datos ni memoria)."""
        preparadas, instr, contexto = prep
        resultados = []
        fallidas = _consultar(ia, preparadas, instr, contexto, resultados)
        # Reintentos una por una, SIN contexto (sola con contexto, la IA a veces traduce las
        # líneas del contexto). Se le dice qué falló y qué marcas debe llevar; el último
        # intento cambia la semilla (con la misma, repetiría la misma respuesta).
        for p, motivo in fallidas:
            p["id"] = "0"
            pista = instr + "\n- Intento anterior falló: %s. Corrígelo." % motivo
            if p["codigos"]:
                pista += ("\n- La traducción debe llevar exactamente estas marcas, en este orden: %s."
                          % " ".join("⟦%d⟧" % i for i in range(len(p["codigos"]))))
            estilo = _pista_estilo(p["texto"])
            if estilo:
                pista += "\n- " + estilo
            for semilla in (1, 7):
                otra = _consultar(ia, [p], pista, None, resultados, semilla)
                if not otra:
                    break
                motivo = otra[0][1]
            else:
                # Último recurso: la IA suele comerse las marcas de cursiva/negrita de una
                # palabra ("I {i}am{/i} the reaper") y los saltos de línea manuales (\n).
                # Se pide la línea sin esas etiquetas (siempre se quitan en pares, así que
                # no puede quedar una abierta) y sin los saltos, que después se vuelven a
                # poner en la misma proporción del texto. Se pierde solo el énfasis; el
                # resto de los códigos sigue exigido.
                sin = _simplificar(p)
                otra = []
                if sin is None or _consultar(ia, [sin], instr, None, otra):
                    resultados.append((p, None, motivo))
                else:
                    _, final, _ = otra[0]
                    resultados.append((p, _poner_saltos(final, sin["saltos"]), None))
        return resultados

    # Los resultados se aplican en el hilo principal y en orden (memoria y autoguardado).
    with ThreadPoolExecutor(max(1, paralelo)) as hilos:
        for resultados in hilos.map(trabajar, map(preparar, _lotes(pendientes, tam_lote))):
            for p, final, motivo in resultados:
                e = p["e"]
                if final is None:
                    e["traduccion"], e["revisar"] = None, motivo
                    resumen["revisar"] += 1
                    continue
                e["traduccion"], e["firma"] = final, p["firma"]
                memoria.guardar(e["original"], e["tipo"], p["firma"], final,
                                getattr(ia, "modelo", None))
                resumen["ia"] += 1
            if al_avanzar:
                al_avanzar(resumen)

    # Repetidas: misma traducción que su primera aparición (o el mismo motivo de revisión).
    for e, primera in copias:
        if primera.get("traduccion") is not None:
            e["traduccion"], e["firma"] = primera["traduccion"], primera.get("firma")
            e.pop("revisar", None)
            resumen["memoria"] += 1
        elif primera.get("revisar"):
            e["traduccion"], e["revisar"] = None, primera["revisar"]
            resumen["revisar"] += 1
    return resumen


# Etiquetas de solo estilo: si se pierden, el texto se ve igual salvo el énfasis.
ESTILO = re.compile(r"\{/?[ibus]\}")


def _pista_estilo(protegido):
    """Para el reintento: qué palabras van entre cada par de marcas (⟦0⟧am⟦1⟧ ->
    'pon ⟦0⟧ y ⟦1⟧ alrededor de la traducción de «am»')."""
    pares = re.findall(r"(⟦\d+⟧)([^⟦]{1,60})(⟦\d+⟧)", protegido)
    if not pares:
        return ""
    return " ".join("Pon %s y %s alrededor de la traducción de «%s»." % (a, c, b.strip())
                    for a, b, c in pares if b.strip())


SALTO = re.compile(r" *\\n *")


def _simplificar(p):
    """Copia de la línea preparada sin las etiquetas {i} {b} {u} {s} (y sus cierres) y sin
    los saltos \\n; "saltos" guarda dónde iba cada salto (fracción del largo, 0..1).
    None si no tiene nada que quitar."""
    centro = marcas.restaurar(p["texto"], p["codigos"])
    limpio = ESTILO.sub("", centro)
    saltos = [m.start() / max(1, len(limpio)) for m in SALTO.finditer(limpio)]
    limpio = SALTO.sub(" ", limpio)
    if limpio == centro or not LETRAS.search(limpio):
        return None
    protegido, codigos = marcas.proteger(limpio)
    return dict(p, texto=protegido, codigos=codigos, id="0", saltos=saltos)


def _poner_saltos(texto, saltos):
    """Vuelve a poner cada salto \\n en el espacio más cercano a su misma proporción del
    texto, nunca dentro de un código ({...} o [...]). Sin espacios libres, no se pone."""
    if not saltos:
        return texto
    dentro = set()
    for m in marcas.CODIGO.finditer(texto):
        dentro.update(range(m.start(), m.end()))
    libres = [i for i, c in enumerate(texto) if c == " " and i not in dentro]
    elegidos = set()
    for f in saltos:
        opciones = [i for i in libres if i not in elegidos]
        if opciones:
            elegidos.add(min(opciones, key=lambda i: abs(i - f * len(texto))))
    return "".join(" \\n" if i in elegidos else c for i, c in enumerate(texto))


def _consultar(ia, preparadas, instr, contexto, resultados, semilla=1):
    """Pide un lote a la IA y valida. Agrega (p, final, None) a resultados; devuelve las fallidas."""
    try:
        respuesta = ia.traducir_lote(preparadas, instr, contexto, semilla=semilla)
    except Exception as err:  # IA caída o JSON inválido: todo el lote a reintento
        return [(p, "error de la IA: %s" % err) for p in preparadas]
    fallidas = []
    for p in preparadas:
        t = respuesta.get(p["id"])
        motivo = ("la IA no devolvió esta línea" if t is None
                  else _revisar(t, p["codigos"], p["max"], p["e"]["original"]))
        if motivo:
            fallidas.append((p, motivo))
            continue
        t = _abrir_preguntas(t, p["e"]["original"])
        # Bordes (espacios y códigos al inicio/fin) tal cual el original.
        izq, der = p["bordes"]
        resultados.append((p, izq + marcas.restaurar(t, p["codigos"]).strip(" ") + der, None))
    return fallidas
