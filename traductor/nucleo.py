"""Núcleo: pasos 2 a 4 (proteger -> traducir -> revisar), igual para todos los motores.

Regla de seguridad: una línea que no pasa la revisión nunca recibe traducción
(se queda en el idioma original) y se marca con "revisar": "<motivo>".
"""
import collections
import math
import re

from . import glosario as glos
from . import marcas
from . import medida

LETRAS = re.compile(r"[^\W\d_]", re.UNICODE)
LARGO_INTERFAZ = 30   # textos cortos (botones, menús): se controla el largo


def _limite(entrada, protegido):
    visible = len(marcas.MARCA.sub("", protegido))
    if entrada.get("ancho"):
        return None   # botón con ancho conocido: se mide en píxeles (medida.py), no en letras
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
# Español de España: el proyecto traduce a español latino neutro.
VOSOTROS = re.compile(r"(?i)\b(vosotr[oa]s|vuestr[oa]s?|os|venid|\w+[áé]is)\b")
# Paréntesis anchos (emoticones japoneses): la IA suele cambiarlos por los normales.
ANCHOS = str.maketrans("（）［］", "()[]")

# Palabras que elige el jugador y el juego guarda en una variable (store.she = __("she"),
# store.girl = __("girl")…). Ren'Py traduce cada palabra suelta, sin la frase: la IA
# elegía mal ("girl" -> "niña", "her" -> "suya"). Se usa una traducción fija, la que mejor
# funciona sola y dentro de una frase. Los adjetivos, cuando se puede, son invariables.
# El glosario ("terminos") puede cambiar cualquiera.
GENERO = {
    "she": "ella", "he": "él", "they": "elle",
    "her": "ella", "him": "él", "them": "elle",
    "his": "su", "their": "su", "hers": "suya", "theirs": "suyo",
    "girl": "chica", "guy": "chico", "boy": "chico", "person": "persona",
    "woman": "mujer", "man": "hombre", "women": "mujeres", "men": "hombres",
    "people": "personas", "wife": "esposa", "husband": "esposo", "partner": "pareja",
    "girlfriend": "novia", "boyfriend": "novio",
    "female": "femenino", "male": "masculino", "nb": "no binario",
    "pretty": "linda", "cute": "lindo", "beautiful": "hermosa", "handsome": "guapo",
    "captivating": "cautivante", "divine": "sublime",
}
# Variables con una de esas palabras: [she] [her2] [Girl] [pet_her]…
VAR_GENERO = re.compile(r"(?i)^\[(?:\w+_)?(%s)\d?(?:![a-z]+)?\]$" % "|".join(GENERO))


def _valor_genero(original, glosario):
    """Traducción fija si el texto es SOLO una de las palabras de GENERO (con su mayúscula)."""
    palabra = original.strip()
    fijo = glosario.get("terminos", {}).get(palabra)
    if fijo is not None and palabra.lower() in GENERO:
        return fijo
    t = GENERO.get(palabra.lower())
    if t is None or not palabra.isalpha():
        return None
    return t[0].upper() + t[1:] if palabra[0].isupper() else t


# Texto de la marca "concordancia". Si cambia la pista de género para la IA, cambia este
# texto y las líneas marcadas con el anterior se retraducen con la pista nueva.
CONCORDANCIA = "palabra del jugador: "


def _marcar_concordancia(e, codigos):
    """La línea lleva palabras del jugador: se inyecta, pero el Excel la muestra para que
    el autor revise la concordancia (la IA no sabe si quedará femenino o masculino)."""
    vars_ = [c for c in codigos if VAR_GENERO.match(c)]
    if vars_:
        e["concordancia"] = CONCORDANCIA + " ".join(vars_)


def _bordes(original):
    """separar_bordes, pero una palabra del jugador al borde ("[pet_Her] skin is…") va con
    el centro: la IA tiene que armar la frase con ella (y recibe la pista de género). Al
    borde, la IA traducía "skin is…" sola ("[pet_Her] la piel es…")."""
    izq, centro, der = marcas.separar_bordes(original)
    if not centro:
        return izq, centro, der
    m = re.search(r"(%s)(\s*)$" % marcas.VARIABLE, izq)
    if m and VAR_GENERO.match(m.group(1)):
        izq, centro = izq[:m.start()], izq[m.start():] + centro
    m = re.match(r"(\s*)(%s)" % marcas.VARIABLE, der)
    if m and VAR_GENERO.match(m.group(2)):
        centro, der = centro + der[:m.end()], der[m.end():]
    return izq, centro, der


def _nota_genero(codigos):
    """Pista para la IA sobre las marcas que son palabras elegidas por el jugador."""
    vars_ = ["⟦%d⟧ = %s" % (i, c) for i, c in enumerate(codigos) if VAR_GENERO.match(c)]
    if not vars_:
        return None
    return ("%s: palabra que elige el jugador (pronombre o sustantivo; puede ser femenino, "
            "masculino o neutro). La frase debe servir con cualquiera: sin artículo ni adjetivo "
            "con género pegado a la marca. Si queda más natural, puedes omitir esa marca y usar "
            "una forma neutra (\"a random ⟦0⟧\" -> \"alguien al azar\"; \"proud of ⟦0⟧\" -> "
            "\"orgullo de esa persona\")" % ", ".join(vars_))


def _dudosa(original, traducido, es_centro=False):
    """Fallas de contenido que también se buscan en lo ya traducido (corridas viejas):
    la IA resumió/cortó un párrafo largo o agregó un comentario suyo.
    es_centro: `traducido` es solo el centro (sin los bordes que se pegan después)."""
    # Con es_centro, el largo del original es el del centro: el borde "3. <…>" no se traduce.
    vo = len(marcas.CODIGO.sub("", marcas.separar_bordes(original)[1] if es_centro
                               else original).strip())
    vt = len(marcas.MARCA.sub("", marcas.CODIGO.sub("", traducido)).strip())
    # El español casi nunca sale a menos de la mitad del inglés.
    if vo >= 40 and vt < 0.5 * vo:
        return ("demasiado corta (%d caracteres para un original de %d): falta parte del "
                "texto; traduce TODO el texto, sin resumir" % (vt, vo))
    if CHARLA.search(traducido) and not CHARLA.search(original):
        return "agregó un comentario propio: devuelve solo la traducción del texto"
    # "<" y ">" marcan las opciones en algunos juegos ("1. <Texto>"): ni perderlos ni sumarlos.
    # (Al validar, la IA solo traduce el centro, sin los bordes "1. <" que se pegan después.)
    vo_, vt_ = marcas.CODIGO.sub("", original), marcas.MARCA.sub("", marcas.CODIGO.sub("", traducido))
    if es_centro:
        vo_ = marcas.CODIGO.sub("", marcas.separar_bordes(original)[1])
    for signo in "<>":
        if vt_.count(signo) != vo_.count(signo):
            return ("el original tiene %d «%s» y la traducción %d: copia los signos < > tal "
                    "cual" % (vo_.count(signo), signo, vt_.count(signo)))
    # Signos parecidos a las marcas ⟦0⟧: la IA a veces cambia "<" ">" por "⟨" "⟩".
    # Códigos: ninguno nuevo o cambiado ("[day1_flag1_response[0]!t]" ->
    # "[respuesta_bandera1_día1[0]!t]": esa variable no existe y el juego se cae al mostrar
    # la línea) y ninguna variable perdida (salvo palabras del jugador, que pueden omitirse).
    # Las etiquetas de estilo ({i}, \n) sí pueden faltar (último recurso, _simplificar).
    if not es_centro:
        o_cod = collections.Counter(marcas.CODIGO.findall(original))
        t_cod = collections.Counter(marcas.CODIGO.findall(traducido))
        nuevo = next(iter(t_cod - o_cod), None)
        if nuevo:
            return "cambió o agregó el código «%s»: copia los códigos tal cual" % nuevo
        perdida = next((c for c in o_cod - t_cod
                        if c.startswith("[") and not VAR_GENERO.match(c)), None)
        if perdida:
            return "falta la variable «%s»: cópiala tal cual" % perdida
    # "100 percent" -> "100%": en Ren'Py (y otros motores) "%" es código de formato ("% p"
    # rompe el lint). Si el original no lo trae, va con letras.
    if (marcas.CODIGO.sub("", marcas.MARCA.sub("", traducido)).count("%")
            > marcas.CODIGO.sub("", original).count("%")):
        return "agregó el signo «%» (es un código del juego): escribe «por ciento» con letras"
    raros = [c for c in "⟨⟩⟦⟧〈〉" if c in marcas.MARCA.sub("", traducido) and c not in original]
    if raros:
        return ("cambió un signo del original por «%s»: copia los signos < > tal cual"
                % raros[0])
    m = VOSOTROS.search(marcas.MARCA.sub(" ", marcas.CODIGO.sub(" ", traducido)))
    if m and not VOSOTROS.search(original):
        return ("usó «%s» (español de España): usa español latino, con «ustedes» o «tú»"
                % m.group(0))
    return None


# Variable al inicio y la primera letra que sigue.
TRAS_VARIABLE = re.compile(r"^(%s) +([^\W\d_])" % marcas.VARIABLE)


def _minuscula_tras_variable(texto, original):
    """"[pet_name] rubs…" -> "[pet_name] Se frota…": la IA traduce el centro como si la
    frase empezara ahí (la variable va al borde). Si en el original sigue minúscula, en la
    traducción también ("[pet_name] se frota…"). Sin IA."""
    o, t = TRAS_VARIABLE.match(original), TRAS_VARIABLE.match(texto)
    if o and t and o.group(1) == t.group(1) and o.group(2).islower() and t.group(2).isupper():
        i = t.start(2)
        return texto[:i] + texto[i].lower() + texto[i + 1:]
    return texto


CIERRE = re.compile(r"[ \t]+(\{/[a-z]+\})")
APERTURA = re.compile(r"(\{[a-z]+(?:=[^{}]*)?\})[ \t]+")


def _espacios_codigo(texto, original):
    """"un {i}diez {/i}" -> "un {i}diez{/i}": la IA deja un espacio por dentro de una
    etiqueta ({i} {b} {color=…}). Si en el original esa etiqueta nunca lleva espacio por
    dentro, se saca afuera ("{i}Tú {/i}eres" -> "{i}Tú{/i} eres") o se quita si afuera ya
    hay espacio o puntuación. Sin IA."""
    def cierre(m):
        if re.search(r"\s" + re.escape(m.group(1)), original):
            return m.group(0)
        despues = texto[m.end():m.end() + 1]
        return m.group(1) + (" " if despues.isalnum() else "")

    def apertura(m):
        if re.search(re.escape(m.group(1)) + r"\s", original):
            return m.group(0)
        antes = texto[m.start() - 1:m.start()] if m.start() else ""
        return (" " if antes.isalnum() else "") + m.group(1)

    texto = CIERRE.sub(cierre, texto)
    return APERTURA.sub(apertura, texto)


def _abrir_preguntas(texto, original):
    """Agrega el "¿" y el "¡" que faltan al inicio de cada pregunta y exclamación ("Eres de
    día?" -> "¿Eres de día?", "Ayúdanos!" -> "¡Ayúdanos!")."""
    for cierre, apertura in (("?", "¿"), ("!", "¡")):
        texto = _abrir(texto, original, cierre, apertura)
    return texto


# Abreviaturas con punto que van antes de un nombre: el punto no termina la frase.
ABREVIATURAS_NOMBRE = r"Sr|Sra|Srta|Sres|Dr|Dra|Lic|Ing|Prof|Profa|Mr|Mrs|Ms|St"
ABREVIATURA = re.compile(r"(?<!\w)(?:%s)\.$" % ABREVIATURAS_NOMBRE)
# Posesivos de "vosotros": la IA los repite aunque se le pida español latino. En latino
# es "su/sus" ("vuestra historia" -> "su historia"). Sin IA.
VUESTRO = re.compile(r"\b([Vv])uestr[oa](s?)\b")


def _latino(texto, original):
    if VUESTRO.search(original):
        return texto
    return VUESTRO.sub(lambda m: ("S" if m.group(1) == "V" else "s") + "u" + m.group(2), texto)


def _sin_marcas_inventadas(texto, n_codigos):
    """La IA a veces pone marcas que no existen para el énfasis ("liiiiike" ->
    "te ⟦0⟧gusta ⟦1⟧"). Una marca con número que no está en la línea no es ningún código:
    se quita, con los espacios que deja."""
    limpio = re.sub(r"⟦(\d+)⟧", lambda m: m.group(0) if int(m.group(1)) < n_codigos else "",
                    texto)
    if limpio == texto:
        return texto
    limpio = re.sub(r" {2,}", " ", limpio)
    return re.sub(r" +([.,!?;:…])", r"\1", limpio).strip()


def _abrir(texto, original, cierre, apertura):
    """La frase empieza después del último . ! ? … ¡ ¿; se saltan espacios, comillas y
    códigos. Un salto \\n no corta la frase: en este juego parte frases a la mitad. Solo si
    el original también lleva ese signo. "¿Qué?!" no suma un "¡" (el "!" va pegado al "?")."""
    if cierre not in original or cierre not in texto:
        return texto
    codigo = set()
    for patron in (marcas.CODIGO, marcas.MARCA):
        for m in patron.finditer(texto):
            codigo.update(range(m.start(), m.end()))
    inserciones = []
    for i, c in enumerate(texto):
        if c != cierre or i in codigo:
            continue
        j = i - 1
        while j >= 0 and texto[j] in ".…":   # "Para...?": esos puntos son de la frase
            j -= 1
        while j >= 0:
            if j in codigo or texto[j] not in ".!?…¡¿":
                j -= 1
            elif texto[j] == "." and ABREVIATURA.search(texto[:j + 1]):
                j -= 1   # "Sr. Segador?": el punto de "Sr." no termina la frase
            else:
                break
        if j >= 0 and texto[j] == apertura:
            continue   # ya tiene su ¿ o ¡
        k = j + 1
        while k < i and (k in codigo or texto[k] in " \"'“”‘’«<(-—*"):
            k += 1
        if k < i:
            inserciones.append(k)
    for k in reversed(inserciones):
        texto = texto[:k] + apertura + texto[k:]
    return texto


def _opcionales(codigos, original):
    """Palabras del jugador que la IA puede omitir para que la frase quede neutra ("a random
    [girl]" -> "alguien al azar"). No si van en una lista como "[she]/[her]"."""
    return {i for i, c in enumerate(codigos)
            if VAR_GENERO.match(c) and "/" + c not in original and c + "/" not in original}


def _falta_fijo(traducido, fijos):
    """El primer nombre/término fijo que no aparece en la traducción (sin importar
    mayúsculas), o None."""
    visible = marcas.MARCA.sub("", traducido).lower()
    return next((f for f in fijos if f.lower() not in visible), None)


def _revisar(traducido, codigos, maximo, original="", fijos=(), ancho=None):
    motivo = marcas.validar(traducido, codigos, _opcionales(codigos, original))
    if motivo:
        return motivo
    # La IA ve solo marcas ⟦0⟧: un código escrito por ella ("cordero⟦1⟧{/i}") es nuevo y
    # puede romper el juego (etiqueta cerrada dos veces).
    crudo = marcas.CODIGO.search(marcas.MARCA.sub("", traducido))
    if crudo:
        return ("escribió el código «%s» por su cuenta: usa solo las marcas ⟦0⟧, ⟦1⟧… del "
                "texto" % crudo.group(0))
    motivo = _dudosa(original, traducido, es_centro=True)
    if motivo:
        return motivo
    falta = _falta_fijo(traducido, fijos)
    if falta:
        return "falta «%s»: es un nombre o término fijo, escríbelo tal cual" % falta
    # Una palabra copiada tal cual del original no cuenta ("Yo." es un saludo en inglés).
    copiadas = {w.lower() for w in re.findall(r"\w+", original)}
    primera = next((m.group(0) for m in PRIMERA_ES.finditer(marcas.MARCA.sub("", traducido))
                    if m.group(0).lower() not in copiadas), None)
    if not PRIMERA_EN.search(original) and primera:
        return ("cambió a primera persona (\"%s\"): el original no dice I/my/me; "
                "traduce en segunda persona (tú)" % primera)
    if not traducido.strip():
        return "traducción vacía"
    limpio_o = marcas.CODIGO.sub("", original).translate(ANCHOS)
    limpio_t = marcas.MARCA.sub("", traducido).translate(ANCHOS)
    # Comillas simples del original ('schools'): la IA puede pasarlas a dobles.
    simples_o = len(re.findall(r"(?:(?<=\s)|^)['‘]|['’](?=[\s.,!?;:]|$)", limpio_o))
    for nombre, signos, extra in (("comillas", '"“”«»', simples_o), ("paréntesis o corchetes", "()[]", 0)):
        if sum(limpio_t.count(c) for c in signos) > sum(limpio_o.count(c) for c in signos) + extra:
            return "agregó %s que el original no tiene: devuelve solo la traducción" % nombre
    if (LETRAS.search(marcas.CODIGO.sub("", original))
            and not LETRAS.search(marcas.MARCA.sub("", traducido))):
        return "se perdieron todas las palabras (quedó solo puntuación): traduce el texto completo"
    if maximo is not None and len(marcas.MARCA.sub("", traducido)) > maximo:
        return ("demasiado largo: «%s» tiene %d caracteres y el máximo es %d; usa una forma "
                "más corta" % (marcas.MARCA.sub("", traducido),
                               len(marcas.MARCA.sub("", traducido)), maximo))
    # Con los códigos restaurados: un \n (marca ⟦0⟧) parte la línea al medir.
    no_cabe = medida.no_cabe(marcas.restaurar(traducido, codigos), ancho) if ancho else None
    if no_cabe:
        return ("demasiado largo: «%s» no cabe en el botón (ocupa %d px y caben %d); usa una "
                "forma más corta" % (marcas.MARCA.sub("", traducido), no_cabe[0], no_cabe[1]))
    return None


# Contexto de cada lote (mismo archivo): las líneas anteriores, con su traducción si ya la
# tienen (la IA sigue los mismos términos y el mismo tono), y las que siguen al lote (para
# entender a qué responde la última línea).
CONTEXTO_ANTES = 8
CONTEXTO_DESPUES = 2
CONTEXTO_LARGO = 300   # una línea de contexto muy larga se corta


def _contexto(lote, entradas, indice, glosario):
    def linea(e, con_traduccion):
        q = glos.nombre_de(glosario, e.get("quien"))
        texto = ("%s: " % q if q else "") + e["original"][:CONTEXTO_LARGO]
        if con_traduccion and e.get("traduccion") and e["traduccion"] != e["original"]:
            texto += "  →  " + e["traduccion"][:CONTEXTO_LARGO]
        return texto

    def sirve(e):
        return (e["archivo"] == lote[0]["archivo"] and e.get("parte", "texto") == "texto"
                and e["tipo"] in ("dialogo", "texto"))

    i0, i1 = indice[id(lote[0])], indice[id(lote[-1])]
    antes = [linea(e, True) for e in entradas[max(0, i0 - CONTEXTO_ANTES):i0] if sirve(e)]
    despues = [linea(e, False) for e in entradas[i1 + 1:i1 + 1 + CONTEXTO_DESPUES] if sirve(e)]
    return {"antes": antes, "despues": despues}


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
             paralelo=None, solo_revisar=False, rehacer=False):
    """Llena "traduccion" en las entradas de datos. Devuelve un resumen.
    solo_revisar: no traduce líneas nuevas; solo reintenta las que quedaron a revisar y las
    ya traducidas que no pasan las reglas actuales (para corregir sin avanzar).
    rehacer: vuelve a traducir lo ya traducido con el modelo actual (ia.modelo), salvo lo
    puesto a mano. De la memoria solo usa lo de ese modelo: si se corta, retoma. Si la
    traducción nueva no pasa la revisión, se queda la anterior (ya la había pasado).
    paralelo: lotes enviados a la vez a la IA; por defecto, los que la IA atiende a la vez
    (ia.paralelo: OLLAMA_NUM_PARALLEL). Con 1, igual ahorra el tiempo muerto entre lotes."""
    if paralelo is None:
        paralelo = max(2, getattr(ia, "paralelo", 2))
    from concurrent.futures import ThreadPoolExecutor
    resumen = {"memoria": 0, "ia": 0, "sin_letras": 0, "revisar": 0, "ya_hechas": 0}
    entradas = datos["entradas"]

    filtro = (getattr(ia, "modelo", None),) if rehacer else ()   # memoria: solo este modelo
    anteriores = {}  # rehacer: id(entrada) -> traducción anterior que pasaba la revisión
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
        # Palabra suelta que elige el jugador ("girl", "her"): traducción fija.
        fija = _valor_genero(e["original"], glosario)
        if fija is not None:
            if e.get("traduccion") != fija:
                e["traduccion"], e["firma"] = fija, firma
                e.pop("revisar", None)
                resumen["fijas"] = resumen.get("fijas", 0) + 1
            else:
                resumen["ya_hechas"] += 1
            continue
        # Lo ya traducido (también lo de la memoria) se vuelve a revisar con las reglas de
        # contenido: si una corrida vieja dejó un párrafo cortado, se retraduce.
        # Una línea con palabras del jugador ([girl]) traducida antes de que la IA recibiera
        # la pista de género (sin "concordancia") también se retraduce.
        con_genero = any(VAR_GENERO.match(c) for c in marcas.CODIGO.findall(e["original"]))
        dudosa = (e.get("traduccion") is not None
                  and (_dudosa(e["original"], e["traduccion"]) is not None
                       or (con_genero and not str(e.get("concordancia", "")).startswith(CONCORDANCIA))))
        # Nombres de personajes y términos fijos que una traducción vieja perdió
        # ("Grim Reaper" -> "la Muerte").
        if e.get("traduccion") is not None and not dudosa:
            dudosa = _falta_fijo(e["traduccion"], glos.fijos(glosario, e["original"])) is not None
        # Botón con ancho conocido donde la traducción no cabe (se midió después de traducir).
        if e.get("traduccion") is not None and not dudosa and e.get("ancho"):
            dudosa = medida.no_cabe(e["traduccion"], e["ancho"]) is not None
        # "previa": ya se había trabajado (a revisar, dudosa, o traducida con otro glosario).
        previa = dudosa or bool(e.get("revisar")) or e.get("traduccion") is not None
        if e.get("traduccion") is not None and e.get("firma") == firma and not dudosa:
            e["traduccion"] = _espacios_codigo(_minuscula_tras_variable(
                _abrir_preguntas(e["traduccion"], e["original"]), e["original"]), e["original"])
            if not rehacer:
                resumen["ya_hechas"] += 1
                continue
            anteriores[id(e)] = e["traduccion"]
        e.pop("revisar", None)
        if not LETRAS.search(marcas.CODIGO.sub("", e["original"])):
            e["traduccion"], e["firma"] = e["original"], firma
            resumen["sin_letras"] += 1
            continue
        guardada = memoria.buscar(e["original"], e["tipo"], firma, *filtro)
        if (guardada is not None and not dudosa and _dudosa(e["original"], guardada) is None
                and _falta_fijo(guardada, glos.fijos(glosario, e["original"])) is None):
            e["traduccion"] = _espacios_codigo(_minuscula_tras_variable(
                _abrir_preguntas(guardada, e["original"]), e["original"]), e["original"])
            anteriores.pop(id(e), None)
            e["firma"] = firma
            if con_genero:
                _marcar_concordancia(e, marcas.CODIGO.findall(e["original"]))
            resumen["memoria"] += 1
            continue
        clave = (e["original"], e["tipo"], firma)
        if clave in primeras:
            copias.append((e, primeras[clave]))
            continue
        if solo_revisar and not previa:
            continue
        primeras[clave] = e
        pendientes.append(e)
    if limite is not None:
        pendientes = pendientes[:limite]

    indice = {id(e): i for i, e in enumerate(entradas)}

    def preparar(lote):
        preparadas = []
        for e in lote:
            borde_izq, centro, borde_der = _bordes(e["original"])
            protegido, codigos = marcas.proteger(centro)
            nota = "; ".join(x for x in (e.get("nota"), _nota_genero(codigos)) if x) or None
            preparadas.append({"e": e, "id": str(len(preparadas)), "texto": protegido,
                               "firma": glos.firma_entrada(glosario, e["original"], e.get("quien")),
                               "codigos": codigos, "max": _limite(e, protegido), "tipo": e["tipo"],
                               "ancho": e.get("ancho"),
                               "bordes": (borde_izq, borde_der), "nota": nota,
                               "quien": glos.nombre_de(glosario, e.get("quien")),
                               "fijos": glos.fijos(glosario, centro),
                               "glosario": glosario,
                               # términos con traducción fija distinta que están en la línea
                               "terminos": [(o, t) for o, t in glosario.get("terminos", {}).items()
                                            if o.lower() != t.lower()
                                            and glos.aparece_termino(glosario, o, centro)]})
        contexto = _contexto(lote, entradas, indice, glosario)
        textos = [p["texto"] for p in preparadas]
        quienes = {p["e"].get("quien") for p in preparadas}
        instr = glos.instrucciones(glosario, textos + contexto["antes"] + contexto["despues"],
                                   quienes)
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
                opc = _opcionales(p["codigos"], p["e"]["original"])
                pista += ("\n- La traducción debe llevar exactamente estas marcas, en este orden: %s."
                          % " ".join("⟦%d⟧" % i for i in range(len(p["codigos"]))))
                if opc:
                    pista += (" (%s se puede omitir)" % " ".join("⟦%d⟧" % i for i in sorted(opc)))
            if p.get("fijos"):
                pista += ("\n- Escribe tal cual, sin traducir: %s."
                          % ", ".join("\"%s\"" % f for f in p["fijos"]))
            estilo = _pista_estilo(p["texto"])
            if estilo:
                pista += "\n- " + estilo
            for semilla in (1, 7):
                otra = _consultar(ia, [p], pista, None, resultados, semilla)
                if not otra:
                    break
                motivo = otra[0][1]
            else:
                final = _ultimo_recurso(ia, p, instr, motivo)
                resultados.append((p, final, None if final is not None else motivo))
        return resultados

    # Los resultados se aplican en el hilo principal y en orden (memoria y autoguardado).
    with ThreadPoolExecutor(max(1, paralelo)) as hilos:
        for resultados in hilos.map(trabajar, map(preparar, _lotes(pendientes, tam_lote))):
            for p, final, motivo in resultados:
                e = p["e"]
                if final is None and id(e) in anteriores:   # rehacer: queda la anterior
                    e["traduccion"] = anteriores[id(e)]
                    resumen["se_quedo"] = resumen.get("se_quedo", 0) + 1
                    continue
                if final is None:
                    e["traduccion"], e["revisar"] = None, motivo
                    resumen["revisar"] += 1
                    continue
                e["traduccion"], e["firma"] = final, p["firma"]
                # Con los códigos de TODA la línea (una palabra del jugador puede ir al borde).
                _marcar_concordancia(e, marcas.CODIGO.findall(e["original"]))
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
            if primera.get("concordancia"):
                e["concordancia"] = primera["concordancia"]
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


def _ultimo_recurso(ia, p, instr, motivo):
    """Cuando los reintentos normales fallan. Devuelve la traducción final o None (a revisar).
    Todas las salidas pasan por la misma validación; ninguna pone códigos que no estaban."""
    otra = []
    # 1. Botón o menú demasiado largo: un intento más, pidiendo abreviar; si tampoco cabe,
    #    se abrevia sin IA (_abreviar) la última respuesta.
    if motivo.startswith("demasiado largo") and (p["max"] or p.get("ancho")):
        maximo = p["max"]
        if p.get("ancho"):   # caracteres que caben, aproximado desde el original
            centro = marcas.restaurar(p["texto"], p["codigos"])
            ocupa = medida.ancho_px(centro, p["ancho"]["fuente"], p["ancho"]["tam"]) or 1
            maximo = max(1, int(max(len(l) for l in medida.visible(centro))
                                * p["ancho"]["px"] / ocupa))
        pista = instr + ("\n- Es un botón: la traducción debe tener como MÁXIMO %d caracteres. "
                         "Usa una forma corta o abreviada (por ejemplo, una sola palabra)."
                         % maximo)
        if not _consultar(ia, [p], pista, None, otra, semilla=13):
            return otra[0][1]
        if p["e"]["tipo"] == "dialogo" or p["e"].get("largo_libre") or not p.get("ultimo"):
            return None
        corta = _abreviar(p["ultimo"], lambda t: _revisar_p(p, t) is None, p.get("fijos", ()))
        return _armar(p, corta) if corta is not None else None
    # 1b. Párrafo traducido a medias (la IA traduce solo la frase entre comillas): oración
    #     por oración.
    if motivo.startswith("demasiado corta"):
        final = _por_oraciones(ia, p, instr)
        if final is not None:
            return final
    # 2. La IA suele comerse las marcas de cursiva/negrita de una palabra ("I {i}am{/i} the
    #    reaper") y los saltos de línea manuales (\n). Se pide la línea sin esas etiquetas
    #    (siempre se quitan en pares, así que no puede quedar una abierta) y sin los saltos,
    #    que después se vuelven a poner en la misma proporción del texto. Se pierde solo el
    #    énfasis; el resto de los códigos sigue exigido.
    sin = _simplificar(p)
    if sin is not None and not _consultar(ia, [sin], instr, None, otra):
        return _poner_saltos(otra[0][1], sin["saltos"])
    # 3. Por partes: el texto entre códigos se traduce trozo por trozo y los códigos quedan
    #    exactamente donde estaban ("Nope. {color=…}{i}Message not sent.{/i}{/color}").
    return _por_partes(ia, p, instr)


# Corte entre oraciones: después de . ! ? … (con o sin comilla de cierre) y antes de una
# mayúscula (así "just... confused" no se corta).
ORACION = re.compile(r"(?:(?<=[.!?…])|(?<=[.!?…]['’\"”]))\s+(?=['‘\"“]?[A-Z¿¡])")


def _por_oraciones(ia, p, instr):
    """Solo sin marcas (un corte podría separar un par {i}…{/i}). Cada oración se valida
    sola y la línea entera, unida, pasa la revisión completa."""
    if p["codigos"]:
        return None
    partes = [x for x in ORACION.split(p["texto"]) if x.strip()]
    if len(partes) < 2:
        return None
    lineas = [{"id": str(i), "texto": x, "tipo": p["tipo"], "quien": p.get("quien")}
              for i, x in enumerate(partes)]
    pista = instr + ("\n- Cada texto es una oración de un mismo párrafo. Traduce cada una "
                     "completa, por separado.")
    try:
        respuesta = ia.traducir_lote(lineas, pista, None, semilla=1)
    except Exception:
        return None
    trozos = []
    for i, x in enumerate(partes):
        t = respuesta.get(str(i))
        if t is None or _revisar(t, [], None, x):
            return None
        trozos.append(t.strip())
    unido = " ".join(trozos)
    if _revisar_p(p, unido):
        return None
    return _armar(p, unido)


def _por_partes(ia, p, instr):
    """Solo si cada trozo con letras tiene 3 palabras o más, o es una oración completa
    (trozos sueltos como "rubs" en "[pet_She] rubs [pet_her] head" saldrían sin sentido)."""
    piezas = marcas.MARCA.split(p["texto"])   # [texto, n, texto, n, texto…]
    textos = piezas[0::2]
    con_letras = [i for i, t in enumerate(textos) if LETRAS.search(t)]
    # Un trozo corto vale si es una oración completa ("Nope. {color…}Message not sent.").
    completo = lambda t: len(t.split()) >= 3 or t.strip()[-1:] in ".!?…"
    if len(textos) < 2 or not con_letras or not all(completo(textos[i]) for i in con_letras):
        return None
    lineas = [{"id": str(i), "texto": textos[i].strip(), "tipo": p["tipo"], "quien": p.get("quien")}
              for i in con_letras]
    pista = instr + ("\n- Cada texto es un trozo de una misma frase (entre ellos hay formato del "
                     "juego). Traduce cada trozo por separado, sin agregar nada.")
    try:
        respuesta = ia.traducir_lote(lineas, pista, None, semilla=1)
    except Exception:
        return None
    for i in con_letras:
        t = respuesta.get(str(i))
        if t is None or _revisar(t, [], None, textos[i]):
            return None
        # Espacios de los bordes de cada trozo, tal cual el original.
        izq = textos[i][:len(textos[i]) - len(textos[i].lstrip())]
        der = textos[i][len(textos[i].rstrip()):]
        textos[i] = izq + t.strip() + der
    piezas[0::2] = textos
    unido = "".join(t if k % 2 == 0 else "⟦%s⟧" % t for k, t in enumerate(piezas))
    unido = _abrir_preguntas(unido, p["e"]["original"])
    izq, der = p["bordes"]
    final = _espacios_codigo(_minuscula_tras_variable(
        izq + marcas.restaurar(unido, p["codigos"]).strip(" ") + der, p["e"]["original"]),
        p["e"]["original"])
    if _dudosa(p["e"]["original"], final) or _falta_fijo(final, p.get("fijos", ())):
        return None
    return final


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
        if t is not None:   # reparaciones sin IA antes de revisar
            t = _latino(_sin_marcas_inventadas(t, len(p["codigos"])), p["e"]["original"])
            t = _poner_terminos(t, p)
        motivo = "la IA no devolvió esta línea" if t is None else _revisar_p(p, t)
        if motivo:
            if t is not None:
                p["ultimo"] = t   # para abreviarlo si al final sigue siendo largo
            fallidas.append((p, motivo))
            continue
        resultados.append((p, _armar(p, t), None))
    return fallidas


def _poner_terminos(t, p):
    """Término del glosario que la IA dejó sin traducir ("Mr Reaper" -> "Sr. Reaper",
    aunque se le pida "segador"): se pone la traducción fija. Sin IA."""
    visible = marcas.MARCA.sub("", t).lower()
    for o, tr in p.get("terminos", ()):
        if tr.lower() not in visible:
            t = glos.poner_termino(p["glosario"], o, tr, t)
    return t


def _revisar_p(p, t):
    return _revisar(t, p["codigos"], p["max"], p["e"]["original"], p.get("fijos", ()),
                    p.get("ancho"))


def _armar(p, t):
    """Traducción final: ¿ que falta, códigos restaurados y bordes (espacios y códigos al
    inicio/fin) tal cual el original."""
    t = _abrir_preguntas(t, p["e"]["original"])
    izq, der = p["bordes"]
    return _espacios_codigo(_minuscula_tras_variable(
        izq + marcas.restaurar(t, p["codigos"]).strip(" ") + der, p["e"]["original"]),
        p["e"]["original"])


# Botón que no cabe aunque la IA abrevió: formas cortas comunes de interfaz, sin IA.
# Se prueban en orden, acumulando, hasta que cabe: 1) palabras y frases con abreviatura
# conocida; 2) sin artículo después de preposición ("de las elecciones" -> "de
# elecciones"); 3) la palabra más larga cortada como abreviatura ("Decoración" -> "Decor.").
ABREVIATURAS = [
    ("después de", "tras"), ("configuración", "config."), ("información", "info."),
    ("automático", "auto."), ("automática", "auto."), ("siguiente", "sig."),
    ("anterior", "ant."), ("página", "pág."), ("volumen", "vol."), ("velocidad", "vel."),
    ("número", "n.º"), ("pantalla completa", "pant. completa"),
]
ARTICULO = re.compile(r"(?i)\b(de|a|en|con|para|por|sin) (?:el|la|los|las) ")
VOCAL = set("aeiouáéíóúü")


def _cortar(palabra):
    """Abreviatura de una palabra larga: corta después de la consonante que va antes de
    una vocal, desde la 5.ª letra ("Decoración" -> "Decor.", "escritorio" -> "escrit.")."""
    if len(palabra) < 8 or not palabra.isalpha():
        return None
    for i in range(4, len(palabra) - 2):
        if palabra[i].lower() not in VOCAL and palabra[i + 1].lower() in VOCAL:
            return palabra[:i + 1] + "."
    return None


def _abreviar(t, cabe, fijos=()):
    """Versiones cada vez más cortas de t (texto protegido); la primera que cabe, o None."""
    if cabe(t):
        return t
    for larga, corta in ABREVIATURAS:
        t = re.sub(r"(?i)\b%s\b" % re.escape(larga),
                   lambda m: corta[0].upper() + corta[1:] if m.group(0)[0].isupper() else corta, t)
    if cabe(t):
        return t
    t = ARTICULO.sub(lambda m: m.group(1) + " ", t)
    if cabe(t):
        return t
    fijas = {w.lower() for f in fijos for w in f.split()}
    while True:
        palabras = [w for w in re.findall(r"[^\W\d_]+", t)
                    if w.lower() not in fijas and _cortar(w)]
        if not palabras:
            return None
        larga = max(palabras, key=len)
        t = re.sub(r"\b%s\b" % re.escape(larga), _cortar(larga), t, count=1)
        if cabe(t):
            return t
