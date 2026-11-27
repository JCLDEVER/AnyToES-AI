"""Protección de códigos (paso 2) y validación + restauración (paso 4).

La IA nunca ve los códigos del juego: cada uno se cambia por una marca ⟦0⟧, ⟦1⟧…
Al volver, la traducción debe traer exactamente las mismas marcas, en el mismo
orden. Si no, la línea no pasa (regla de seguridad: no se inyecta).
"""
import re

# Códigos que no se traducen nunca (orden: lo más largo/específico primero).
PATRONES = [
    r"\{[^{}]*\}",            # etiquetas de texto: {i} {/i} {w} {color=#f00} {#month}
    r"\[(?:[^\[\]]|\[[^\[\]]*\])*\]",  # interpolación: [name] [text] [respuesta[0]!t]
    r"\\[nt\"'\\]",           # escapes: \n \t \" \' \\
    r"%\([A-Za-z_]\w*\)[sdif]|%[sdif%]",  # formato: %(name)s %s %d %%
]
CODIGO = re.compile("|".join("(?:%s)" % p for p in PATRONES))
MARCA = re.compile(r"⟦(\d+)⟧")


# Flechas de navegación al borde ("< Gallery", "Music >"): se conservan tal cual.
FLECHAS = r"[<>«»←→↑↓]"
# Puntos suspensivos al inicio ("… What?"): la IA tiende a quedarse solo con ellos o a
# borrarlos; se separan y se conservan tal cual.
SUSPENSIVOS = r"…|\.\.\."
# Número de opción antes de "<" ("1. <Texto>"): la IA se comía el "<" de casi todas.
NUMERO_OPCION = r"\d{1,2}\.(?=\s*[<«])"
BORDE_IZQ = re.compile(r"^(?:\s|%s|%s|%s|%s)+" % (CODIGO.pattern, NUMERO_OPCION, FLECHAS,
                                                   SUSPENSIVOS))
# Ícono: UNA letra con una fuente de símbolos ("{font=gui/starthings.ttf}a{/font}"). Al final
# de una opción ("3. <Texto> {font=…}a{/font}") la IA perdía el ">" que va antes.
# Ícono: una letra con fuente propia, con o sin más etiquetas adentro
# ("{font=gui/Kembang.ttf}{size=30}o{/size}{/font}").
ICONO = r"\{font=[^{}]*\}(?:\{[a-z]+=[^{}]*\})*[^{}\s](?:\{/[a-z]+\})*\{/font\}"
BORDE_DER = re.compile(r"(?:\s|%s|%s|%s)+$" % (ICONO, CODIGO.pattern, FLECHAS))


def separar_bordes(texto):
    """Separa espacios y códigos del inicio y del fin, que nunca cambian de lugar:
    '{#weekday}Monday ' -> ('{#weekday}', 'Monday', ' '). La IA solo ve el centro."""
    m = BORDE_IZQ.match(texto)
    izq = m.group(0) if m else ""
    resto = texto[len(izq):]
    m = BORDE_DER.search(resto)
    der = m.group(0) if m else ""
    centro = resto[:len(resto) - len(der)]
    if not centro:  # solo códigos/espacios: nada que traducir
        return texto, "", ""
    # Una etiqueta que abre al borde y cierra adentro ("{i}Killing{/i} you...") va con el
    # centro: separada, la IA ve "Killing⟦0⟧ you..." y pierde la marca.
    for m in ETIQUETA.finditer(izq):
        if m.group(1) != "/" and "{/%s}" % m.group(2) in centro:
            izq, centro = izq[:m.start()], izq[m.start():] + centro
            break
    for m in reversed(list(ETIQUETA.finditer(der))):
        if m.group(1) == "/" and re.search(r"\{%s\b" % re.escape(m.group(2)), centro):
            centro, der = centro + der[:m.end()], der[m.end():]
            break
    # Una variable pegada a una palabra ("[name]'s", "[pet_She]'s so fluffy") es parte de
    # la frase: va con el centro. Separada, la IA no la ve y la traducción queda pegada
    # ("[pet_She]es tan esponjoso").
    m = re.search(r"(?:%s)$" % VARIABLE, izq)
    if m and re.match(r"[\w'’]", centro):
        izq, centro = izq[:m.start()], izq[m.start():] + centro
    m = re.match(VARIABLE, der)
    if m and re.search(r"[\w'’]$", centro):
        centro, der = centro + der[:m.end()], der[m.end():]
    return izq, centro, der


VARIABLE = PATRONES[1]   # interpolación: [name] [pet_She] [respuesta[0]!t]


# Etiqueta de texto de Ren'Py: {i} {/i} {color=#f00} -> grupos ("/" o "", nombre).
ETIQUETA = re.compile(r"\{(/?)([A-Za-z_]\w*)[^{}]*\}")


def proteger(texto):
    """Devuelve (texto_con_marcas, lista_de_codigos)."""
    codigos = []

    def cambiar(m):
        codigos.append(m.group(0))
        return "⟦%d⟧" % (len(codigos) - 1)

    return CODIGO.sub(cambiar, texto), codigos


def validar(traducido, codigos, opcionales=()):
    """Devuelve None si las marcas están completas y en orden; si no, el motivo.
    `opcionales`: marcas que pueden faltar (nunca repetirse ni cambiar de orden)."""
    encontradas = [int(n) for n in MARCA.findall(traducido)]
    esperadas = list(range(len(codigos)))
    if len(set(encontradas)) != len(encontradas) or not set(encontradas) <= set(esperadas):
        return "marcas perdidas o repetidas (esperadas %s, llegaron %s)" % (esperadas, encontradas)
    esperadas = [i for i in esperadas if i not in opcionales or i in encontradas]
    if sorted(encontradas) != esperadas:
        return "marcas perdidas o repetidas (esperadas %s, llegaron %s)" % (esperadas, encontradas)
    if encontradas != esperadas:
        return "marcas en otro orden (%s)" % encontradas
    if "⟦" in MARCA.sub("", traducido) or "⟧" in MARCA.sub("", traducido):
        return "marca rota"
    return None


def restaurar(traducido, codigos):
    return MARCA.sub(lambda m: codigos[int(m.group(1))], traducido)
