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
             # [pet_She] queda en el borde; la IA ve "rubs ⟦0⟧ head." y omite ⟦0⟧ = [pet_her]
             lambda t, s: "frota su cabeza." if t == "rubs ⟦0⟧ head." else "pierde")
caso("palabra del jugador omitida: pasa", e[0]["traduccion"], "[pet_She] frota su cabeza.")
e = traducir(["Room Decor"], lambda t, s: "Deco cuarto" if s == 13 else "Decoración de habitación",
             tipo="texto")
caso("botón largo: intento extra abreviando", e[0]["traduccion"], "Deco cuarto")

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
caso("¿ con \\n a mitad de frase",
     nucleo._abrir_preguntas("Por qué te \\nmolestaste?", "x?"), "¿Por qué te \\nmolestaste?")
caso("opción sin '1. <'", nucleo._reponer_opcion("2. <My wrist?>", "¿Mi muñeca?>"), "2. <¿Mi muñeca?>")
caso("opción con código en el borde: no se toca",
     nucleo._reponer_opcion("1. <{i}Delete.{/i}>", "{i}Borrar.{/i}>"), "{i}Borrar.{/i}>")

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

print("\n%d fallos" % len(fallos) if fallos else "\nTodo OK")
sys.exit(1 if fallos else 0)
