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


PRIMERA_EN = re.compile(r"\bI\b|\b(?i:me|my|mine|myself|we|us|our|ours)\b")
PRIMERA_ES = re.compile(r"\b(yo|mi|mis|mí|conmigo)\b", re.IGNORECASE)


def _revisar(traducido, codigos, maximo, original=""):
    motivo = marcas.validar(traducido, codigos)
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
        if e.get("traduccion") is not None and e.get("firma") == firma:
            resumen["ya_hechas"] += 1
            continue
        e.pop("revisar", None)
        if not LETRAS.search(marcas.CODIGO.sub("", e["original"])):
            e["traduccion"], e["firma"] = e["original"], firma
            resumen["sin_letras"] += 1
            continue
        guardada = memoria.buscar(e["original"], e["tipo"], firma)
        if guardada is not None:
            e["traduccion"], e["firma"] = guardada, firma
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
            for semilla in (1, 7):
                otra = _consultar(ia, [p], pista, None, resultados, semilla)
                if not otra:
                    break
                motivo = otra[0][1]
            else:
                resultados.append((p, None, motivo))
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
        # Bordes (espacios y códigos al inicio/fin) tal cual el original.
        izq, der = p["bordes"]
        resultados.append((p, izq + marcas.restaurar(t, p["codigos"]).strip(" ") + der, None))
    return fallidas
