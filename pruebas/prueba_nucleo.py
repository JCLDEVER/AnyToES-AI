"""Pruebas automáticas del núcleo, sin IA ni juego (una IA falsa responde).

Cada caso es un error real que apareció traduciendo un juego y ya se arregló en el código
general. Si una prueba falla, una regla dejó de funcionar.

    .venv\\Scripts\\python.exe pruebas\\prueba_nucleo.py
"""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from traductor import glosario as gl  # noqa: E402
from traductor import marcas, nucleo  # noqa: E402

GLOSARIO = {"protagonista": {"genero": "?"}, "terminos": {}, "personajes": {
    "GR": {"nombre": "Grim Reaper", "traducir_nombre": False, "genero": "m", "trato": "tú"},
    "O": {"nombre": "Nobody", "traducir_nombre": False, "genero": "?", "trato": "tú"}}}


class Memoria:
    def buscar(self, *a):
        return None

    def guardar(self, *a):
        pass


class IAFalsa:
    """Responde con `responder(texto, semilla)`; por defecto devuelve el texto tal cual."""
    modelo = "falsa"

    def __init__(self, responder=None):
        self.responder = responder or (lambda t, s: t)

    def traducir_lote(self, lineas, instr, contexto, semilla=1):
        return {l["id"]: self.responder(l["texto"], semilla) for l in lineas}


def traducir(originales, responder, tipo="dialogo", **kw):
    entradas = [{"archivo": "a.rpy", "linea": i, "id": str(i), "tipo": tipo, "original": o,
                 "traduccion": None} for i, o in enumerate(originales)]
    nucleo.traducir({"entradas": entradas}, GLOSARIO, Memoria(), IAFalsa(responder), **kw)
    return entradas


traducir_e = traducir   # (más abajo "import traducir" tapa el nombre)

fallos = []


def caso(nombre, obtenido, esperado):
    ok = obtenido == esperado
    print("%s %s" % ("OK  " if ok else "FALLA", nombre))
    if not ok:
        print("      esperado: %r\n      obtenido: %r" % (esperado, obtenido))
        fallos.append(nombre)


sin_marcas = lambda t, s=1: re.sub(r"⟦\d+⟧", "", t)   # la IA se come todas las marcas

# --- marcas y bordes
caso("variable con índice es un código",
     marcas.CODIGO.findall("[day1_flag1_response[0]!t]"), ["[day1_flag1_response[0]!t]"])
caso("'1. <' de una opción es borde",
     marcas.separar_bordes("1. <It's strange.>"), ("1. <", "It's strange.", ">"))
caso("ícono al final es borde",
     marcas.separar_bordes("3. <Please?> {font=gui/s.ttf}a{/font}"),
     ("3. <", "Please?", "> {font=gui/s.ttf}a{/font}"))
caso("una palabra con fuente no es ícono",
     marcas.separar_bordes("Hi {font=x.ttf}ok{/font}")[2], "")
caso("marca opcional puede faltar", marcas.validar("Hola", ["[girl]"], {0}), None)
caso("marca opcional no puede repetirse",
     marcas.validar("⟦0⟧⟦0⟧", ["[girl]"], {0}) is not None, True)

# --- último recurso cuando la IA pierde marcas
e = traducir(["I {i}am{/i} the reaper."],
             lambda t, s: sin_marcas(t).replace("I am the reaper.", "Yo soy la parca."))
caso("cursiva perdida: pasa sin el énfasis", e[0]["traduccion"], "Yo soy la parca.")
e = traducir(["It seems you have some sense \\nburied in your head."],
             lambda t, s: sin_marcas(t).replace("It seems you have some sense buried in your head.",
                                                "Parece que tienes algo de sentido enterrado en tu cabeza."))
caso("salto \\n perdido: se repone",
     e[0]["traduccion"], "Parece que tienes algo de sentido \\nenterrado en tu cabeza.")
e = traducir(["Nope. {color=FF0000}{i}Message not sent.{/i}{/color}"],
             lambda t, s: "Pierde marcas" if "⟦" in t else {"Nope.": "No.",
                                                             "Message not sent.": "Mensaje no enviado."}[t])
caso("muchos códigos: por partes",
     e[0]["traduccion"], "No. {color=FF0000}{i}Mensaje no enviado.{/i}{/color}")
e = traducir(["[playername] rubs [pet_name] little head."], sin_marcas)
caso("trozos sin sentido: a revisar", e[0]["traduccion"], None)
e = traducir(["[pet_She] rubs [pet_her] head."],
             # [pet_She] va con el centro (es palabra del jugador); la IA omite ⟦1⟧ = [pet_her]
             lambda t, s: "⟦0⟧ frota su cabeza." if t == "⟦0⟧ rubs ⟦1⟧ head." else "pierde")
caso("palabra del jugador omitida: pasa", e[0]["traduccion"], "[pet_She] frota su cabeza.")
caso("palabra del jugador al inicio: se marca la concordancia",
     e[0].get("concordancia", "").startswith(nucleo.CONCORDANCIA), True)
caso("palabra del jugador al borde va al centro",
     nucleo._bordes("[pet_Her] skin is soft."), ("", "[pet_Her] skin is soft.", ""))
caso("variable pegada a una palabra va al centro",
     marcas.separar_bordes("[name]'s room."), ("", "[name]'s room.", ""))
caso("mayúscula después de la variable inicial: se repara",
     nucleo._minuscula_tras_variable("[pet_name] Se frota la cabeza.", "[pet_name] rubs her head."),
     "[pet_name] se frota la cabeza.")
caso("mayúscula en el original después de la variable: no se toca",
     nucleo._minuscula_tras_variable("[name] Marlowe saluda.", "[name] Marlowe waves."),
     "[name] Marlowe saluda.")
e = traducir(["[pet_name] is still on your bed."], lambda t, s: "Aún está en tu cama.")
caso("variable al borde: la traducción sigue en minúscula", e[0]["traduccion"],
     "[pet_name] aún está en tu cama.")
caso("variable suelta al borde sigue en el borde",
     marcas.separar_bordes("[name] waves."), ("[name] ", "waves.", ""))
e = traducir(["Room Decor"], lambda t, s: "Deco cuarto" if s == 13 else "Decoración de habitación",
             tipo="texto")
caso("botón largo: intento extra abreviando", e[0]["traduccion"], "Deco cuarto")
# La IA no abrevia: se abrevia sin IA (frases conocidas, artículos, palabra más larga).
e = traducir(["Desk Decor"], lambda t, s: "Decoración de escritorio", tipo="texto")
caso("botón largo: se corta la palabra más larga", e[0]["traduccion"], "Decor. de escritorio")
e = traducir(["After Choices"], lambda t, s: "Después de las elecciones", tipo="texto")
caso("botón largo: abreviatura conocida", e[0]["traduccion"], "Tras las elecciones")
caso("botón largo: el nombre fijo no se abrevia",
     nucleo._abreviar("Habitación del Grim Reaper", lambda t: len(t) <= 22, ["Grim Reaper"]),
     "Habit. del Grim Reaper")

# --- ancho real de botones (en píxeles, con la fuente del juego)
from traductor import medida  # noqa: E402
ARIAL = r"C:\Windows\Fonts\arial.ttf"
if os.path.exists(ARIAL):
    px = int(medida.ancho_px("Encendido", ARIAL, 28)) + 2
    ancho = {"px": px, "fuente": ARIAL, "tam": 28}
    caso("cabe en píxeles", medida.no_cabe("Encendido", ancho), None)
    caso("no cabe en píxeles", medida.no_cabe("Encendido siempre", ancho) is not None, True)
    caso("códigos no ocupan lugar", medida.no_cabe("{b}Encendido{/b}", ancho), None)
    caso("salto \\n protegido parte la línea al medir",
         nucleo._revisar("Encendido ⟦0⟧Encendido", ["\\n"], None, "On \\nOn", (), ancho), None)

    def con_ancho(original, traduccion, responder):
        es = [{"archivo": "a", "linea": 0, "id": "0", "tipo": "texto", "original": original,
               "traduccion": traduccion, "firma": gl.firma_entrada(GLOSARIO, original, None),
               "ancho": ancho}]
        nucleo.traducir({"entradas": es}, GLOSARIO, Memoria(), IAFalsa(responder))
        return es[0]["traduccion"]
    # "On" (2 letras) con límite por letras daría 12; en píxeles cabe "Encendido" (9).
    caso("botón con ancho: no cuenta letras", con_ancho("On", None, lambda t, s: "Encendido"),
         "Encendido")
    caso("botón con ancho: ya traducido que no cabe se retraduce",
         con_ancho("On", "Encendido siempre", lambda t, s: "Sí"), "Sí")

    import tempfile  # noqa: E402
    from traductor.motores import renpy_anchos  # noqa: E402
    PANTALLA = """define gui.text_font = "arial.ttf"
define gui.text_size = 30
style chico:
    size 20
screen prueba():
    frame:
        area (0, 0, 300, 50)
        text _("Desk Decor") size 40
    frame:
        xsize 400
        text "Small" style "chico"
    hbox:
        xsize 500
        textbutton _("In hbox")
    vbox:
        xpos 1800
        textbutton _("Edge")
"""
    with tempfile.TemporaryDirectory() as tmp:
        r = renpy_anchos.anchos(tmp, [("screens.rpy", PANTALLA)],
                                {"arial.ttf": lambda: open(ARIAL, "rb").read()}, tmp)
        caso("ancho desde area del contenedor", (r["Desk Decor"]["px"], r["Desk Decor"]["tam"]),
             (300, 40))
        caso("tamaño desde el estilo", r["Small"]["tam"], 20)
        caso("dentro de hbox: ancho desconocido", "In hbox" in r, False)
        caso("ubicado con xpos: hasta el borde", r["Edge"]["px"], 120)

    # Negrita en imágenes: "Installed:" en negrita salía como "Instalado:" normal.
    import numpy as np  # noqa: E402
    from PIL import ImageFont  # noqa: E402
    from traductor import imagenes as im  # noqa: E402

    def elegida(trazo):
        t = im._tinta("Installed:", ImageFont.truetype(ARIAL, 40), trazo)
        m = np.zeros((t.shape[0] + 10, t.shape[1] + 10), bool)
        m[5:5 + t.shape[0], 5:5 + t.shape[1]] = t
        caja = (5, 4 + t.shape[0], 5, 4 + t.shape[1])
        return im.es_negrita(im.elegir_fuente([ARIAL], ["Installed:"], m, [caja])[0])
    caso("imagen: texto en negrita usa variante gruesa", elegida(2), True)
    caso("imagen: texto normal sigue normal", elegida(0), False)

# --- imágenes .webp (el juego 2 trae 1894)
import numpy as np  # noqa: E402
import tempfile  # noqa: E402
from traductor import imagenes as im  # noqa: E402
caso("webp: se detecta", "gui/b_idle.webp".endswith(im.EXTENSIONES), True)
caso("webp: estados agrupados", im.grupo_de("gui/b_hover.webp"), "gui/b.webp")
rng = np.random.default_rng(1)
arr = rng.integers(0, 256, (20, 30, 4), dtype=np.uint8)
arr[:5, :, 3] = 0   # transparente con color debajo
with tempfile.TemporaryDirectory() as tmp:
    ruta = os.path.join(tmp, "x.webp")
    im.guardar(arr, ruta)
    with open(ruta, "rb") as f:
        caso("webp: se guarda sin pérdida (píxel a píxel)", np.array_equal(im.abrir(f.read()), arr), True)

# --- textos de pantalla sin _() (Ren'Py los traduce al mostrarlos)
from traductor.motores import renpy as rp  # noqa: E402
PANT = '''screen lingo():
    text "Rules" size 40
    textbutton "Play again" action Function(g)
    text "7:55PM"
    text "6/11/20XX"
    text "https://www.site.com"
    text "(" + who + ")"
    text "[playername]"
    textbutton "x" action Hide("lingo")
    text "{font=gui/a.ttf}日本語{/font}"
    text "Púca, gifti3, Maelstrom Voice, Shy"
    text "Rules"
screen _editor():
    text "Start"
screen credits():
    text "{b}Developed by{/b}"
    text "Kia"
    text "Ravenlilli and Shii, The Muffin Man"
    text "This game is dedicated to our beautiful cat."
label inicio:
    $ renpy.notify("Saved!")
'''
_viejo = rp.fuentes
rp.fuentes = lambda juego: {"lingo.rpy": lambda: PANT.encode("utf-8")}
try:
    caso("pantalla: solo textos visibles con palabras", rp.textos_pantalla("x"),
         [("Rules", "lingo"), ("Play again", "lingo"), ("{b}Developed by{/b}", "credits"),
          ("This game is dedicated to our beautiful cat.", "credits"), ("Saved!", "lingo")])
finally:
    rp.fuentes = _viejo

# --- huella del juego original
import traducir  # noqa: E402
caso("huella: .rpyc con su _ren.py no cuenta",
     traducir._recompilable("g", "glitch.rpyc", ["glitch.rpyc", "glitch_ren.py"]), True)
caso("huella: .rpyc con su .rpy no cuenta",
     traducir._recompilable("g", "script.rpyc", ["script.rpyc", "script.rpy"]), True)
caso("huella: .rpyc solo (sin fuente) cuenta",
     traducir._recompilable("g", "script.rpyc", ["script.rpyc"]), False)

# --- géneros sugeridos
dlg = lambda o, q=None, a="a": {"archivo": a, "tipo": "dialogo", "original": o, "quien": q}
sug = gl.sugerir_generos({"n": "Niall", "m": "Marlowe"}, [
    dlg("Niall smiles. He looks happy."), dlg("Niall waves."), dlg("He is tired."),
    dlg("I saw Niall yesterday, his hair was wet."),
    dlg("It hurts, Marlowe.", "n"), dlg("He looks away."),      # vocativo: no cuenta
    dlg("Marlowe, you're weak.", "n"), dlg("She sighs."),
    dlg("Marlowe looks at Niall. He nods."),                   # otro nombre antes: no cuenta
])
caso("género sugerido: hombre", sug["n"][0], "m")
caso("género sugerido: vocativos no cuentan", sug["m"], ("?", 0, 0))

# --- contexto del lote: anteriores con su traducción y las que siguen
ents = [{"archivo": "a", "tipo": "dialogo", "original": "L%d" % i, "quien": None,
         "traduccion": ("T%d" % i if i < 10 else None)} for i in range(14)]
ents.insert(3, {"archivo": "a", "tipo": "nombre", "parte": "nombre", "original": "Boy",
                "traduccion": None, "quien": None})
ctx = nucleo._contexto(ents[11:13], ents, {id(e): i for i, e in enumerate(ents)}, GLOSARIO)
caso("contexto: anteriores con su traducción", ctx["antes"][-2:], ["L8  →  T8", "L9  →  T9"])
caso("contexto: sin nombres de personaje", any("Boy" in l for l in ctx["antes"]), False)
caso("contexto: las que siguen al lote", ctx["despues"], ["L12", "L13"])

# --- validación de contenido
caso("frase cortada", nucleo._dudosa("The alchemist slowly dipped one set of fingertips into the water.",
                                     "Lo había hecho.") is not None, True)
caso("comentario de la IA", nucleo._dudosa("There is one sculpture of a coin on the wall.",
                                           "Espero que estas traducciones sean de ayuda.") is not None, True)
caso("vosotros", nucleo._dudosa("Come say goodbye to your grandfather.",
                                "Venid a despediros de vuestro abuelo.") is not None, True)
caso("signo ⟩ falso", nucleo._dudosa("4. <Fun.>", "4. <Divertido.⟩") is not None, True)
caso("< perdido", nucleo._dudosa("1. <Strange.>", "1. Extraño.>") is not None, True)
caso("emoticón con paréntesis anchos",
     nucleo._revisar("Qué alegría (≧▽≦)", [], None, "so happy （≧▽≦）"), None)
caso("comillas simples pasadas a dobles",
     nucleo._revisar("Sí, “escuelas”.", [], None, "Yes, 'schools'."), None)
caso("'i' minúscula es primera persona",
     nucleo._revisar("Tú y yo somos distintos.", [], None, "you and i are different."), None)

# --- reparaciones sin IA
caso("¿ de apertura", nucleo._abrir_preguntas("Bueno... quieres venir?", "x?"), "Bueno... ¿quieres venir?")
caso("¿ con puntos suspensivos", nucleo._abrir_preguntas("Para...?", "x?"), "¿Para...?")
caso("¡ de apertura", nucleo._abrir_preguntas("Ayúdanos a financiar el DLC!", "Help us!"),
     "¡Ayúdanos a financiar el DLC!")
caso("¡ no se suma en ?!", nucleo._abrir_preguntas("¿Qué?!", "What?!"), "¿Qué?!")
caso("¡ con dos frases", nucleo._abrir_preguntas("Hola. Basta ya!!", "Hi. Stop!!"),
     "Hola. ¡Basta ya!!")
caso("variable renombrada por la IA",
     nucleo._dudosa("[playername]: [day1_flag1_response[0]!t]",
                    "[playername]: [respuesta_bandera1_día1[0]!t]") is not None, True)
caso("variable perdida", nucleo._dudosa("Hi [name], how are you?", "Hola, ¿cómo estás?") is not None,
     True)
caso("énfasis perdido por el último recurso: se acepta",
     nucleo._dudosa("I {i}am{/i} the reaper.", "Yo soy el segador."), None)
caso("¿ con \\n a mitad de frase",
     nucleo._abrir_preguntas("Por qué te \\nmolestaste?", "x?"), "¿Por qué te \\nmolestaste?")

# --- palabras del jugador
caso("valor fijo 'girl'", nucleo._valor_genero("girl", GLOSARIO), "chica")
caso("valor fijo con mayúscula", nucleo._valor_genero("Her", GLOSARIO), "Ella")
caso("[girl] opcional en frase", nucleo._opcionales(["[girl]"], "a random [girl]."), {0})
caso("[she]/[her] en lista: obligatorias", nucleo._opcionales(["[she]", "[her]"], "use [she]/[her]."), set())

# --- nombres fijos
caso("nombre de varias palabras", gl.fijos(GLOSARIO, "I Am The Grim Reaper."), ["Grim Reaper"])
caso("nombre de varias palabras en minúscula", gl.fijos(GLOSARIO, "the grim reaper is like..."),
     ["Grim Reaper"])
caso("palabra común al inicio", gl.fijos(GLOSARIO, "Nobody knows."), [])
caso("palabra común En Título", gl.fijos(GLOSARIO, "I Am Picking Up Nobody!"), [])
caso("nombre traducido se rechaza",
     nucleo._revisar("Soy el Creador de la Muerte.", [], None, "I Am The Grim Reaper.",
                     ["Grim Reaper"]) is not None, True)

G2 = dict(GLOSARIO, terminos={"reaper": "segador"})
caso("término como palabra completa", gl.aparece_termino(G2, "reaper", "I am the Reaper."), True)
caso("término dentro de un nombre más largo", gl.aparece_termino(G2, "reaper", "the grim reaper"), False)
caso("término en plural no cuenta", gl.aparece_termino(G2, "reaper", "reapers"), False)
caso("término dentro de un correo no cuenta",
     gl.aparece_termino(G2, "reaper", "Mail me at TheGrim123@reaper.org"), False)
caso("término y nombre en la misma línea", gl.fijos(G2, "Grim Reaper is a reaper."),
     ["Grim Reaper", "segador"])

# --- coherencia
from traductor import coherencia  # noqa: E402
lin = lambda o, t: {"original": o, "traduccion": t}
datos_c = ([lin("That was funny %d." % i, "Eso fue gracioso %d." % i) for i in range(6)]
           + [lin("So funny, %d." % i, "Muy divertido, %d." % i) for i in range(6)]
           + [lin("A blood promise %d." % i, "Una promesa de sangre %d." % i) for i in range(12)]
           + [lin("Other line %d here." % i, "Otra línea %d aquí." % i) for i in range(100)])
avisos = {p: v for p, _, v in coherencia.analizar(datos_c, minimo=8)}
caso("coherencia: sinónimos que se excluyen", [v for v, _ in avisos.get("funny", [])],
     ["gracioso", "divertido"])
caso("coherencia: palabras que van juntas no avisan", "blood" in avisos, False)

# --- corregir sin avanzar
firma = lambda o: gl.firma_entrada(GLOSARIO, o, None)
entradas = [
    {"archivo": "a", "linea": 0, "id": "0", "tipo": "dialogo", "original": "Fine line here.",
     "traduccion": "Línea bien.", "firma": firma("Fine line here.")},
    {"archivo": "a", "linea": 1, "id": "1", "tipo": "dialogo", "original": "Brand new line.",
     "traduccion": None},
    {"archivo": "a", "linea": 2, "id": "2", "tipo": "dialogo", "original": "Bad line.",
     "traduccion": None, "revisar": "x"},
]
nucleo.traducir({"entradas": entradas}, GLOSARIO, Memoria(), IAFalsa(lambda t, s: "Mala línea."),
                solo_revisar=True)
caso("--solo-revisar: no traduce lo nuevo", entradas[1]["traduccion"], None)
caso("--solo-revisar: reintenta lo malo", entradas[2]["traduccion"], "Mala línea.")
caso("--solo-revisar: deja lo bueno", entradas[0]["traduccion"], "Línea bien.")

# --- rehacer con otro modelo
entradas = [
    {"archivo": "a", "linea": 0, "id": "0", "tipo": "dialogo", "original": "Old line one.",
     "traduccion": "Vieja uno.", "firma": firma("Old line one.")},
    {"archivo": "a", "linea": 1, "id": "1", "tipo": "dialogo", "original": "Hand made.",
     "traduccion": "Hecha a mano.", "firma": firma("Hand made."), "manual": True},
    {"archivo": "a", "linea": 2, "id": "2", "tipo": "dialogo", "original": "Fails now.",
     "traduccion": "Vieja dos.", "firma": firma("Fails now.")},
]
nucleo.traducir({"entradas": entradas}, GLOSARIO, Memoria(),
                IAFalsa(lambda t, s: "" if t == "Fails now." else "Nueva."), rehacer=True)
caso("--rehacer: retraduce lo hecho", entradas[0]["traduccion"], "Nueva.")
caso("--rehacer: respeta lo manual", entradas[1]["traduccion"], "Hecha a mano.")
caso("--rehacer: si la nueva falla, queda la anterior",
     (entradas[2]["traduccion"], entradas[2].get("revisar")), ("Vieja dos.", None))

# --- códigos que rompían el lint
e = traducir_e(["more like a tiger than a {i}lamb{/i}."],
             lambda t, s: "más un tigre que un ⟦0⟧cordero⟦1⟧{/i}." if s == 1 else
             "más un tigre que un ⟦0⟧cordero⟦1⟧.")
caso("código escrito por la IA: no pasa", e[0]["traduccion"], "más un tigre que un {i}cordero{/i}.")
caso("'%' que el original no trae: dudosa",
     nucleo._dudosa("They are 100 percent worse.", "Son un 100% peores.") is not None, True)
caso("'%' que el original trae: pasa", nucleo._dudosa("100% sure.", "100% seguro."), None)
from traductor.motores import renpy as rp  # noqa: E402
caso("lint: error del original con otro texto citado no es nuevo",
     rp.clave_lint('game/tl/spanish/a.rpy:9 Close text tag \'{/}\' does not match. (in "no {i}coquetea{/}.")'),
     rp.clave_lint('game/tl/spanish/a.rpy:9 Close text tag \'{/}\' does not match. (in "not {i}flirt{/}.")'))

# --- las 16 a revisar del juego 2 rehecho con gemma4
e = traducir_e(["you think a little bit on your shared history."],
               lambda t, s: "piensas un poco en vuestra historia compartida.")
caso("«vuestra» se repara a «su»", e[0]["traduccion"], "piensas un poco en su historia compartida.")
caso("abreviatura: el ¿ va al inicio de la frase",
     nucleo._abrir_preguntas("Y por qué, Sr. Segador?", "And why, Mr Reaper?"), "¿Y por qué, Sr. Segador?")
caso("ícono con {size} adentro es borde",
     marcas.separar_bordes("1. <Hey.> {font=gui/K.ttf}{size=30}o{/size}{/font}"),
     ("1. <", "Hey.", "> {font=gui/K.ttf}{size=30}o{/size}{/font}"))
e = traducir_e(["2. <Yo.>"], lambda t, s: "Yo.", tipo="texto")
caso("palabra copiada del original no es primera persona", e[0]["traduccion"], "2. <Yo.>")
e = traducir_e(["Because you liiiiike me."], lambda t, s: "Porque te ⟦0⟧gusta ⟦1⟧.")
caso("marcas inventadas por la IA: se quitan", e[0]["traduccion"], "Porque te gusta.")
e = traducir_e(["3. <I've already been kicked out of that one.>"],
               lambda t, s: "Ya me echaron de ese.", tipo="texto")
caso("largo: el borde '3. <…>' no cuenta", e[0]["traduccion"], "3. <Ya me echaron de ese.>")

G_REAPER = dict(GLOSARIO, terminos={"Grim Reaper": "Grim Reaper", "reaper": "segador"})
ent = [{"archivo": "a", "linea": 0, "id": "0", "tipo": "dialogo", "traduccion": None,
        "original": "Why did you pick it, Mr Reaper?"}]
nucleo.traducir({"entradas": ent}, G_REAPER, Memoria(),
                IAFalsa(lambda t, s: "¿Por qué lo elegiste, Sr. Reaper?"))
caso("término que la IA dejó en inglés: se pone el fijo", ent[0]["traduccion"],
     "¿Por qué lo elegiste, Sr. Segador?")
caso("término dentro de un nombre más largo: no se toca",
     gl.poner_termino(G_REAPER, "reaper", "segador", "Hola, Grim Reaper."), "Hola, Grim Reaper.")
PARRAFO = "'Sent here? Why?' there's genuine confusion in their voice. They don't sound scared, just... confused."
TROZOS = {"'Sent here?": "'¿Enviado aquí?",
          "Why?' there's genuine confusion in their voice.": "¿Por qué?' hay una confusión genuina en su voz.",
          "They don't sound scared, just... confused.": "No suena asustade, solo... confundide."}
e = traducir_e([PARRAFO], lambda t, s: TROZOS.get(t, "¿Aquí? ¿Por qué?"))
caso("párrafo traducido a medias: oración por oración", e[0]["traduccion"],
     "'¿Enviado aquí? ¿Por qué?' hay una confusión genuina en su voz. No suena asustade, solo... confundide.")

# --- espacio por dentro de una etiqueta de estilo
caso("espacio antes de {/i}: se quita",
     nucleo._espacios_codigo("un {i}diez {/i}!?", "a solid {i}ten{/i}!?"), "un {i}diez{/i}!?")
caso("espacio antes de {/i} entre palabras: sale afuera",
     nucleo._espacios_codigo("{i}Tú {/i}eres", "{i}You{/i} are"), "{i}Tú{/i} eres")
caso("espacio después de {i}: sale afuera",
     nucleo._espacios_codigo("Me {i} disculpas{/i}", "{i}Excuse{/i} me"), "Me {i}disculpas{/i}")
caso("espacio que el original sí tiene: se queda",
     nucleo._espacios_codigo("Hola {w} chau", "Hi {w} bye"), "Hola {w} chau")

# --- términos frecuentes fijados antes de traducir
from traductor import terminos  # noqa: E402
txt = lambda o: {"tipo": "dialogo", "original": o}
ents_t = ([txt("We went to the Soul Archive today, %d." % i) for i in range(6)]
          + [txt("Death is near, %d." % i) for i in range(6)]
          + [txt("I fear death, %d." % i) for i in range(4)]
          + [txt("Ask Grim Reaper about it, %d." % i) for i in range(6)]
          + [txt("Hey. Okay. Wow, %d." % i) for i in range(6)]
          + [txt("A Nice Title Line Here %d" % i) for i in range(6)])
cands = [t for t, _, _ in terminos.candidatos(ents_t, GLOSARIO)]
caso("términos: nombre con mayúscula a mitad de frase", cands, ["Soul Archive"])


class IATerminos:
    def traducir_terminos(self, lista):
        return {t: "Archivo de Almas" for t, _ in lista}


g_t = {"protagonista": {"genero": "?"}, "personajes": {}, "terminos": {}}
caso("términos: la IA fija la traducción",
     terminos.proponer(ents_t, g_t, IATerminos()), [("Soul Archive", "Archivo de Almas")])
caso("términos: no se vuelven a proponer", terminos.candidatos(ents_t, g_t), [])
# Juego a medias: se usa la forma que ya llevan las traducciones, sin IA.
FRASES_T = [("We went to the Soul Archive today", "Hoy fuimos al Archivo de Almas"),
            ("Is the Soul Archive open", "¿Está abierto el Archivo de Almas"),
            ("I hate the Soul Archive", "Odio el Archivo de Almas"),
            ("The books in the Soul Archive are old", "Los libros del Archivo de Almas son viejos"),
            ("Meet me at the Soul Archive", "Nos vemos en el Archivo de Almas")]
hechas_t = ([{"tipo": "dialogo", "original": "%s, %d." % (o, i), "traduccion": "%s, %d." % (t, i)}
             for i, (o, t) in enumerate(FRASES_T)]
            + [{"tipo": "dialogo", "original": "Casper is here, %d. Hi, Casper." % i,
                "traduccion": "Casper está aquí, %d. Hola, Casper." % i} for i in range(5)]
            + [{"tipo": "dialogo", "original": "Other line %d here." % i,
                "traduccion": "Otra línea %d de almas aquí." % i} for i in range(30)])
g_t3 = {"protagonista": {"genero": "?"}, "personajes": {}, "terminos": {}}
caso("términos: desde lo ya traducido (sin IA)",
     sorted(terminos.proponer(hechas_t, g_t3, None)),
     [("Casper", "Casper"), ("Soul Archive", "Archivo de Almas")])
# Fijar un término no retraduce lo que ya lo traducía así (la huella no lleva términos).
g_t2 = dict(g_t, terminos={})
o_t = "We went to the Soul Archive today, 1."
ya = [{"archivo": "a", "linea": 0, "id": "0", "tipo": "dialogo", "original": o_t,
       "traduccion": "Fuimos al Archivo de Almas hoy, 1.", "firma": gl.firma_entrada(g_t2, o_t, None)},
      {"archivo": "a", "linea": 1, "id": "1", "tipo": "dialogo", "original": o_t.replace("1.", "2."),
       "traduccion": "Fuimos al Archivo del Alma hoy, 2.",
       "firma": gl.firma_entrada(g_t2, o_t.replace("1.", "2."), None)}]
nucleo.traducir({"entradas": ya}, g_t, Memoria(),
                IAFalsa(lambda t, s: "Fuimos al Archivo de Almas hoy, 2."))
caso("términos: lo que ya lo cumple se queda", ya[0]["traduccion"], "Fuimos al Archivo de Almas hoy, 1.")
caso("términos: lo que no lo cumple se retraduce", ya[1]["traduccion"],
     "Fuimos al Archivo de Almas hoy, 2.")

print("\n%d fallos" % len(fallos) if fallos else "\nTodo OK")
sys.exit(1 if fallos else 0)
