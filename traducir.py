"""Traductor de videojuegos: extraer -> traducir -> inyectar, sin crasheos.

Uso normal (todo automático):
  traducir "<carpeta del juego>"        (traducir.bat; = python traducir.py todo "<juego>")

Comandos sueltos:
  python traducir.py extraer     <juego> [-o textos.json] [--idioma spanish]
  python traducir.py inyectar     <juego> <textos.json>
  python traducir.py ida-y-vuelta <juego> [--idioma spanish]
  python traducir.py lint         <juego>                    (con el motor del propio juego)
  python traducir.py glosario     <juego> <textos.json>      (crea la plantilla del glosario)
  python traducir.py traducir     <textos.json> [--modelo gemma4:e4b-it-qat] [--lote 24] [--limite N]
  python traducir.py imagenes-detectar <juego> [-o imagenes.json] [--ignorar title_logo ...]
  python traducir.py imagenes-generar  <imagenes.json>   (propuestas + hoja antes/después)
  python traducir.py imagenes-aplicar  <imagenes.json>   (copia las propuestas a game/tl/<idioma>/)
  python traducir.py exportar <juego>   (crea _traductor/revision.xlsx; traducir lo hace solo al final)
  python traducir.py importar <juego>   (aplica revision.xlsx; traducir lo hace solo si lo guardaste)
  python traducir.py parche <copia traducida> [-o parche.zip]  (zip para el juego original)
"""
import argparse
import filecmp
import json
import os
import subprocess
import sys
import tempfile
import time

from traductor import formato, glosario, ia, nucleo
from traductor.memoria import Memoria
from traductor.motores import renpy

RAIZ = os.path.dirname(os.path.abspath(__file__))


def cmd_extraer(a):
    datos = renpy.extraer(a.juego, a.idioma)
    salida = a.salida or os.path.join(os.path.dirname(os.path.abspath(__file__)), "textos.json")
    formato.guardar(datos, salida)
    cuenta = {}
    for e in datos["entradas"]:
        cuenta[e["tipo"]] = cuenta.get(e["tipo"], 0) + 1
    print("Extraídas %d entradas (%s) -> %s" % (
        len(datos["entradas"]), ", ".join("%s: %d" % kv for kv in sorted(cuenta.items())), salida))
    for aviso in datos["avisos"]:
        print("AVISO (no se extrajo):", aviso)


def cmd_inyectar(a):
    datos = formato.cargar(a.json)
    n = renpy.inyectar(a.juego, datos)
    print("Inyectados %d archivos en %s" % (n, renpy.carpeta_tl(a.juego, datos["idioma"])))
    traducidas = sum(1 for e in datos["entradas"] if e.get("traduccion") is not None)
    revisar = sum(1 for e in datos["entradas"] if e.get("revisar"))
    print("Traducidas: %d de %d | para revisar (quedan en el original): %d"
          % (traducidas, len(datos["entradas"]), revisar))
    if traducidas:
        print("Idioma activado:", renpy.activar_idioma(a.juego, datos["idioma"]))


def cmd_ida_y_vuelta(a):
    """Extrae y reinyecta sin traducir en una carpeta temporal: los archivos
    deben salir idénticos byte por byte."""
    datos = renpy.extraer(a.juego, a.idioma)
    for e in datos["entradas"]:
        e["traduccion"] = e["original"]  # pasa por el mismo camino que una traducción real
    carpeta = renpy.asegurar_plantilla(a.juego, a.idioma)
    with tempfile.TemporaryDirectory() as tmp:
        renpy.inyectar(a.juego, datos, destino=tmp, respaldar=False)
        distintos = []
        total = 0
        for raiz, _, nombres in os.walk(carpeta):
            for nombre in nombres:
                if not nombre.endswith(".rpy"):
                    continue
                total += 1
                orig = os.path.join(raiz, nombre)
                copia = os.path.join(tmp, os.path.relpath(orig, carpeta))
                if not os.path.exists(copia) or not filecmp.cmp(orig, copia, shallow=False):
                    distintos.append(os.path.relpath(orig, carpeta))
    print("Entradas: %d | Archivos comparados: %d | Avisos: %d"
          % (len(datos["entradas"]), total, len(datos["avisos"])))
    for aviso in datos["avisos"]:
        print("AVISO (no se extrajo):", aviso)
    if distintos:
        print("FALLA: archivos distintos:", ", ".join(distintos))
        return 1
    print("OK: todos los archivos salieron idénticos.")
    return 0


def cmd_lint(a):
    """lint con el motor que trae el propio juego (el mismo que usa el comando único)."""
    codigo, salida = renpy.correr_motor(a.juego, "lint")
    print(salida)
    return 1 if codigo is None else codigo


def cmd_glosario(a):
    ruta = glosario.ruta_por_defecto(a.json)
    if os.path.exists(ruta):
        print("Ya existe, no se sobrescribe:", ruta)
        return 1
    pjs = renpy.personajes(a.juego)
    g = glosario.plantilla(pjs)
    _preguntar_generos(g, formato.cargar(a.json)["entradas"])
    glosario.guardar(g, ruta)
    print("Glosario creado:", ruta)
    for clave, nombre in pjs.items():
        print("  %s = %s" % (clave, nombre))


def _traducir_json(ruta_json, ruta_g, cliente, lote=24, limite=None, archivo=None,
                   solo_revisar=False, rehacer=False):
    """Traduce un JSON con el núcleo (autoguardado tras cada lote). Devuelve el resumen."""
    datos = formato.cargar(ruta_json)
    g = glosario.cargar(ruta_g)
    mem = Memoria(os.path.join(RAIZ, "memoria.sqlite"))

    def avance(r):
        formato.guardar(datos, ruta_json)  # autoguardado tras cada lote
        print("  IA %d | memoria %d | revisar %d" % (r["ia"], r["memoria"], r["revisar"]), flush=True)

    try:
        r = nucleo.traducir(datos, g, mem, cliente, tam_lote=lote, limite=limite,
                            al_avanzar=avance, archivo=archivo,
                            solo_revisar=solo_revisar, rehacer=rehacer)
    finally:
        formato.guardar(datos, ruta_json)
        mem.cerrar()
    print("Listo: %s" % r)
    for e in datos["entradas"]:
        if e.get("revisar"):
            print("REVISAR %s:%d (%s): %s" % (e["archivo"], e["linea"] + 1, e["revisar"], e["original"]))
    return r


def cmd_traducir(a):
    ruta_g = a.glosario or glosario.ruta_por_defecto(a.json)
    if not os.path.exists(ruta_g):
        print("Falta el glosario. Créalo con: traducir.py glosario <juego> %s" % a.json)
        return 1
    _traducir_json(a.json, ruta_g, ia.Ollama(modelo=a.modelo, origen=a.origen),
                   lote=a.lote, limite=a.limite, archivo=a.archivo)


def _carpeta_propuestas(json_img):
    return os.path.splitext(json_img)[0] + "_propuestas"


def _fuentes_juego(archivos, json_img):
    """Copia las fuentes del juego a _traductor/_fuentes para poder abrirlas (la misma
    carpeta que usa la medida de botones). Una fuente ya copiada no se vuelve a escribir."""
    import io as _io
    dir_f = os.path.join(os.path.dirname(os.path.abspath(json_img)), "_fuentes")
    os.makedirs(dir_f, exist_ok=True)
    fuentes = []
    for r, leer in archivos.items():
        if r.lower().endswith((".ttf", ".otf")):
            destino = os.path.join(dir_f, os.path.basename(r))
            if not os.path.exists(destino):
                with _io.open(destino, "wb") as f:
                    f.write(leer())
            fuentes.append(destino)
    return fuentes


def cmd_imagenes_detectar(a):
    from traductor import imagenes
    salida = a.salida or os.path.join(RAIZ, "imagenes.json")
    archivos = renpy.archivos_juego(a.juego, imagenes.EXTENSIONES + (".ttf", ".otf"))
    fuentes = _fuentes_juego(archivos, salida)
    pngs = {r: f for r, f in archivos.items() if r.lower().endswith(imagenes.EXTENSIONES)}
    grupos, avisos = imagenes.detectar(pngs, fuentes, ignorar=tuple(a.ignorar or ()))
    datos = formato.nuevo("renpy-imagenes", a.idioma, a.juego)
    datos["entradas"], datos["avisos"] = grupos, avisos
    datos["detector"] = imagenes.DETECTOR
    if os.path.exists(salida):   # ya había: se conserva lo traducido (y lo manual)
        formato.combinar(datos, formato.cargar(salida))
    archivos = pngs
    formato.guardar(datos, salida)
    print("Imágenes revisadas: %d | con texto: %d -> %s" % (len(archivos), len(grupos), salida))
    for g in grupos:
        print("  %-55s %s (%d estados)" % (g["archivo"], " / ".join(g["lineas_original"]), len(g["estados"])))
    for av in avisos:
        print("AVISO:", av)
    return 1 if any("Tesseract" in av for av in avisos) else 0


def cmd_imagenes_generar(a):
    from traductor import imagenes
    from PIL import Image
    datos = formato.cargar(a.json)
    juego = datos["juego"]
    carpeta = _carpeta_propuestas(a.json)
    archivos = renpy.archivos_juego(juego, imagenes.EXTENSIONES + (".ttf", ".otf"))
    fuentes = _fuentes_juego(archivos, a.json)
    if not fuentes:
        print("El juego no trae fuentes: no se pueden generar imágenes (se quedan las originales).")
        return 1
    hechas, filas = 0, []
    # Lo ya generado en otra corrida: si no cambió nada (traducción, imágenes originales,
    # fuentes ni el código que dibuja), se reutiliza en vez de volver a dibujarlo.
    import hashlib
    j_hechas = os.path.join(carpeta, "_hechas.json")
    try:
        with open(j_hechas, encoding="utf-8") as f:
            previas = json.load(f)
    except (OSError, ValueError):
        previas = {}
    with open(imagenes.__file__, "rb") as f:
        codigo = hashlib.sha1(f.read()).hexdigest()
    sello_fuentes = [(os.path.basename(f), os.path.getsize(f)) for f in sorted(fuentes)]
    registro = {}
    for e in datos["entradas"]:
        if e.get("traduccion") is None:
            print("SIN TRADUCIR (se queda la original):", e["archivo"], e.get("revisar", ""))
            continue
        if e["traduccion"].strip().lower() == e["original"].strip().lower():
            print("IGUAL EN ESPAÑOL (se usa la original):", e["archivo"], "'%s'" % e["original"])
            continue
        h = hashlib.sha1(json.dumps([codigo, sello_fuentes, e["traduccion"], e["lineas_original"],
                                     e["estados"]], ensure_ascii=False).encode("utf-8"))
        for r in e["estados"]:
            h.update(archivos[r]() if r in archivos else b"")
        clave = h.hexdigest()
        previa = previas.get(e["archivo"])
        if previa and previa.get("clave") == clave and (
                previa["ok"] is False or all(os.path.exists(os.path.join(carpeta, r))
                                             for r in e["estados"])):
            registro[e["archivo"]] = previa
            print(previa["linea"] + " (ya hecha)")
            if previa["ok"]:
                hechas += 1
                for r in e["estados"]:
                    with open(os.path.join(carpeta, r), "rb") as f:
                        filas.append((imagenes.abrir(archivos[r]()), imagenes.abrir(f.read())))
            continue
        # Solo fuentes que tengan todas las letras de la traducción (si no, saldría un cuadrito).
        letras = "".join(sorted(set(e["traduccion"]) - set(" \t")))
        utiles = [f for f in fuentes if renpy.letras_faltantes(open(f, "rb").read(), letras) == ""]
        if not utiles:
            linea = ("NO SE GENERA (se queda la original): %s: ninguna fuente del juego tiene "
                     "todas las letras de '%s'" % (e["archivo"], e["traduccion"]))
            print(linea)
            registro[e["archivo"]] = {"clave": clave, "ok": False, "linea": linea}
            continue
        origs = {r: imagenes.abrir(archivos[r]()) for r in e["estados"]}
        nuevas, info = imagenes.generar_grupo(origs, e["traduccion"], e["lineas_original"], utiles)
        if nuevas is None:
            linea = "NO SE GENERA (se queda la original): %s: %s" % (e["archivo"], info)
            print(linea)
            registro[e["archivo"]] = {"clave": clave, "ok": False, "linea": linea}
            continue
        for r, arr in nuevas.items():
            imagenes.guardar(arr, os.path.join(carpeta, r))
            filas.append((origs[r], arr))
        hechas += 1
        linea = "OK %s: '%s' -> '%s' (%s, tamaño %d->%d)" % (
            e["archivo"], e["original"], e["traduccion"], info["fuente"], info["tam_original"],
            info["tam_final"])
        print(linea)
        registro[e["archivo"]] = {"clave": clave, "ok": True, "linea": linea}
    os.makedirs(carpeta, exist_ok=True)
    with open(j_hechas, "w", encoding="utf-8") as f:
        json.dump(registro, f, ensure_ascii=False, indent=1)
    if filas:
        W = max(o.shape[1] for o, _ in filas) * 2 + 20
        H = sum(o.shape[0] for o, _ in filas) + 6 * len(filas)
        hoja = Image.new("RGBA", (W, H), (110, 110, 110, 255))
        y = 0
        for o, n in filas:
            hoja.alpha_composite(Image.fromarray(o), (0, y))
            hoja.alpha_composite(Image.fromarray(n), (W // 2 + 10, y))
            y += o.shape[0] + 6
        hoja.save(os.path.join(carpeta, "_antes_despues.png"))
    print("Propuestas: %d grupos en %s" % (hechas, carpeta))
    if not getattr(a, "automatico", False):
        print("Revisa %s. Borra las que no te gusten y luego usa imagenes-aplicar."
              % os.path.join(carpeta, "_antes_despues.png"))


def cmd_imagenes_aplicar(a):
    import shutil
    import time
    import numpy as np
    from traductor import imagenes
    datos = formato.cargar(a.json)
    juego = datos["juego"]
    carpeta = _carpeta_propuestas(a.json)
    archivos = renpy.archivos_juego(juego, imagenes.EXTENSIONES)
    tl = renpy.carpeta_tl(juego, datos["idioma"])
    copiadas, rechazadas = 0, 0
    sello = time.strftime("%Y%m%d_%H%M%S")
    grupo_de = {r: e["estados"] for e in datos["entradas"] for r in e.get("estados", [])}
    limites = {}   # franja y tope de opacidad de cada estado, calculados como al generar

    def limite(rel):
        if rel not in limites:
            estados = grupo_de.get(rel, [rel])
            origs = {r: imagenes.abrir(archivos[r]()) for r in estados if r in archivos}
            limites.update(imagenes.limites_grupo(origs))
        return limites.get(rel, (None, None))

    for raiz, dirs, nombres in os.walk(carpeta):
        for n in nombres:
            if not n.lower().endswith(imagenes.EXTENSIONES) or n.startswith("_"):
                continue
            ruta = os.path.join(raiz, n)
            rel = os.path.relpath(ruta, carpeta).replace("\\", "/")
            if rel not in archivos:
                print("RECHAZADA (no existe en el juego):", rel)
                rechazadas += 1
                continue
            o = imagenes.abrir(archivos[rel]())
            with open(ruta, "rb") as f:
                nueva = imagenes.abrir(f.read())
            # Seguridad (de nuevo, por si se editó a mano): mismo tamaño, la figura no crece
            # (la opacidad solo sube en la franja del texto de una imagen transparente, y
            # hasta la de sus letras originales), y el cambio de transparencia es pequeño.
            seguro = o.shape == nueva.shape
            if seguro:
                franja, tope = limite(rel)
                baja = o[..., 3].astype(int) - nueva[..., 3].astype(int)
                seguro = (not np.any(nueva[..., 3] > imagenes.tope_alfa(o, franja, tope))
                          and (baja > imagenes.BAJA_ALFA_MIN).mean() <= imagenes.CAMBIO_MAX)
            if not seguro:
                print("RECHAZADA (no pasa la verificación de seguridad):", rel)
                rechazadas += 1
                continue
            destino = os.path.join(tl, rel)
            if os.path.exists(destino) and filecmp.cmp(ruta, destino, shallow=False):
                continue   # ya está aplicada tal cual
            if os.path.exists(destino):
                resp = os.path.join(juego, "_respaldos_traductor", "imagenes_" + sello, rel)
                os.makedirs(os.path.dirname(resp), exist_ok=True)
                shutil.copy2(destino, resp)
            os.makedirs(os.path.dirname(destino), exist_ok=True)
            shutil.copy2(ruta, destino)
            copiadas += 1
    print("Aplicadas: %d | rechazadas: %d | destino: %s" % (copiadas, rechazadas, tl))
    print("Para quitar una imagen traducida, borra su archivo en tl: el juego vuelve a la original.")


# ------------------------------------------------------------ revisión en Excel

def _rutas_revision(juego):
    d = os.path.join(os.path.abspath(juego), "_traductor")
    return (os.path.join(d, "revision.xlsx"), os.path.join(d, "revision_exportada.txt"),
            [(n, os.path.join(d, j)) for n, j in (("Textos", "textos.json"), ("Imágenes", "imagenes.json"))
             if os.path.exists(os.path.join(d, j))])


def _coherencia(juego):
    """Avisos de coherencia del juego (palabras traducidas de varias formas)."""
    from traductor import coherencia
    d = os.path.join(os.path.abspath(juego), "_traductor")
    j_textos, j_glos = os.path.join(d, "textos.json"), os.path.join(d, "glosario.json")
    if not os.path.exists(j_textos):
        return []
    g = glosario.cargar(j_glos) if os.path.exists(j_glos) else None
    return coherencia.analizar(formato.cargar(j_textos)["entradas"], g)


def _exportar_revision(juego):
    """Crea revision.xlsx y anota su fecha (para saber después si el autor lo editó)."""
    from traductor import revision
    xlsx, sello, hojas = _rutas_revision(juego)
    if not hojas:
        return None
    try:
        revision.exportar(hojas, xlsx, _coherencia(juego))
    except PermissionError:
        print("No pude escribir %s (¿está abierto en Excel?). Ciérralo y vuelve a correr." % xlsx)
        return None
    with open(sello, "w", encoding="utf-8") as f:
        f.write(repr(os.path.getmtime(xlsx)))
    return xlsx


def _importar_revision(juego, forzar=False):
    """Si el autor guardó cambios en revision.xlsx, los aplica.
    Devuelve (aplicadas, rechazadas)."""
    from traductor import revision
    xlsx, sello, _ = _rutas_revision(juego)
    if not os.path.exists(xlsx):
        return 0, 0
    if not forzar and os.path.exists(sello):
        with open(sello, encoding="utf-8") as f:
            if f.read().strip() == repr(os.path.getmtime(xlsx)):
                return 0, 0   # sin cambios desde que se exportó
    cambiadas, rechazos = revision.importar(xlsx)
    for palabra, fijar in revision.importar_coherencia(
            xlsx, os.path.join(os.path.dirname(xlsx), "glosario.json")):
        print("Glosario: \"%s\" se traduce siempre como \"%s\" (desde la hoja Coherencia)."
              % (palabra, fijar))
    print("Revisión en Excel: %d correcciones aplicadas (quedan como 'manual')." % cambiadas)
    for r in rechazos:
        print("  RECHAZADA (no se aplica):", r)
    return cambiadas, len(rechazos)


def cmd_exportar(a):
    xlsx = _exportar_revision(a.juego)
    print("Revisión:", xlsx or "no hay textos extraídos en %s" % a.juego)


def cmd_importar(a):
    _importar_revision(a.juego, forzar=True)
    print("Vuelve a correr traducir \"%s\" para inyectar las correcciones." % a.juego)


LEEME_PARCHE = """Traducción al español: {juego}
{avance}

INSTALAR
1. Cierra el juego.
2. Copia la carpeta "game" de este zip dentro de la carpeta del juego
   (donde está el .exe). Si pregunta, acepta combinar las carpetas.
3. Abre el juego: sale en español.

QUITAR
Borra el archivo game/traductor_idioma.rpy (y su .rpyc, si aparece): el juego vuelve
al idioma original. Para quitarlo del todo, borra también game/tl/{idioma}.

El parche no modifica ningún archivo original del juego: solo agrega archivos nuevos.
"""


def cmd_parche(a):
    """Zip para aplicar la traducción sobre el juego ORIGINAL: game/tl/<idioma>/ (textos,
    imágenes, archivos extra; con los .rpyc ya compilados por el motor del juego, por si
    la carpeta del juego no deja escribir) + game/traductor_idioma.rpy. No lleva nada que
    reemplace un archivo del juego."""
    import zipfile
    juego = os.path.abspath(a.juego)
    tl = renpy.carpeta_tl(juego, a.idioma)
    idioma_rpy = os.path.join(juego, "game", renpy.ARCHIVO_IDIOMA)
    if not os.path.isdir(tl) or not os.path.exists(idioma_rpy):
        print("No hay traducción terminada en %s (corre traducir primero)." % juego)
        return 1
    avance = ""
    j_textos = os.path.join(juego, "_traductor", "textos.json")
    if os.path.exists(j_textos):
        entradas = formato.cargar(j_textos)["entradas"]
        hechas = sum(1 for e in entradas if e.get("traduccion") is not None)
        avance = "Traducido: %d de %d textos (%d %%); lo que falta sale en el original." % (
            hechas, len(entradas), 100 * hechas // max(1, len(entradas)))
    nombre = os.path.basename(juego.rstrip("\\/"))
    destino = a.salida or os.path.join(juego, "_traductor", "%s_parche_%s.zip" % (nombre, a.idioma))
    archivos = 0
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for raiz, _, nombres in os.walk(tl):
            for n in sorted(nombres):
                ruta = os.path.join(raiz, n)
                z.write(ruta, os.path.relpath(ruta, juego).replace("\\", "/"))
                archivos += 1
        z.write(idioma_rpy, "game/" + renpy.ARCHIVO_IDIOMA)
        z.writestr("LEEME_traduccion.txt",
                   LEEME_PARCHE.format(juego=nombre, avance=avance, idioma=a.idioma))
    print("Parche: %s (%d archivos, %.1f MB)" % (destino, archivos + 2,
                                                  os.path.getsize(destino) / 1e6))
    if avance:
        print(avance)


# ------------------------------------------------------------ comando único (autónomo)

GENEROS = {"m": "hombre", "f": "mujer", "?": "no definido"}


def _preguntar_generos(g, entradas):
    """Sugiere el género de cada personaje leyendo los textos (he/she cerca de su nombre).
    Con consola, pregunta con la sugerencia como respuesta por defecto (Enter); sin
    consola, usa la sugerencia. "?" = no definido (la IA evita marcar el género)."""
    sugerido = glosario.sugerir_generos(
        {c: p["nombre"] for c, p in g["personajes"].items()}, entradas)
    for clave, p in g["personajes"].items():
        genero, nm, nf = sugerido[clave]
        p["genero"] = genero
        print("Género sugerido de %s: %s (pistas: %d de hombre, %d de mujer)"
              % (p["nombre"], GENEROS[genero], nm, nf))
    if not sys.stdin or not sys.stdin.isatty():
        print("Glosario: sin consola para preguntar; se usan los géneros sugeridos "
              "(protagonista: no definido). Se pueden cambiar en el glosario.")
        return

    def pedir(texto, defecto):
        while True:
            r = input("%s (m = hombre, f = mujer, ? = no sé; Enter = %s): "
                      % (texto, GENEROS[defecto])).strip().lower()
            if r in ("m", "f", "?", ""):
                return r or defecto

    g["protagonista"]["genero"] = pedir("Género del protagonista", g["protagonista"]["genero"])
    for p in g["personajes"].values():
        p["genero"] = pedir("Género de %s" % p["nombre"], p["genero"])


def _fijar_terminos(ruta_g, ruta_json, cliente):
    """Términos que se repiten (lugares, objetos, nombres): se fija una traducción para cada
    uno antes de traducir, y queda en el glosario. Cada término se propone una sola vez.
    Las líneas de muestra que se traducen para decidir quedan traducidas en el JSON."""
    from traductor import terminos
    g = glosario.cargar(ruta_g)
    datos = formato.cargar(ruta_json)

    def traducir_muestras(muestras):
        mem = Memoria(os.path.join(RAIZ, "memoria.sqlite"))
        try:
            nucleo.traducir({"entradas": muestras}, g, mem, cliente)
        finally:
            mem.cerrar()

    agregados = terminos.proponer(datos["entradas"], g, cliente, traducir=traducir_muestras)
    glosario.guardar(g, ruta_g)
    formato.guardar(datos, ruta_json)
    if agregados:
        print("Términos que se repiten, con traducción fija en el glosario (cámbiala ahí si no "
              "te gusta):")
        for t, tr in agregados:
            print("  %s -> %s" % (t, tr))


def _nombre_juego(juego):
    """config.name del juego (para el acceso directo); si no, el nombre de la carpeta."""
    import re
    patron = re.compile(r'define\s+config\.name\s*=\s*_?\(?\s*"((?:[^"\\]|\\.)+)"')
    for rel, leer in renpy.fuentes(juego).items():
        m = patron.search(leer().decode("utf-8", "replace"))
        if m:
            return m.group(1)
    return os.path.basename(os.path.normpath(juego))


def _acceso_directo(juego, nombre):
    """Acceso directo en el escritorio al .exe de la copia traducida."""
    juego = os.path.abspath(juego)
    motor = renpy.motor_del_juego(juego)
    if motor is None:
        return None
    exe = os.path.splitext(motor[1])[0] + ".exe"
    if not os.path.exists(exe):
        return None
    limpio = "".join(c for c in nombre if c not in '<>:"/\\|?*').strip() or "Juego"
    ps = ("$d=[Environment]::GetFolderPath('Desktop'); $s=(New-Object -ComObject WScript.Shell)"
          ".CreateShortcut((Join-Path $d $env:TJ_NOMBRE)); $s.TargetPath=$env:TJ_EXE; "
          "$s.WorkingDirectory=$env:TJ_DIR; $s.Save(); Join-Path $d $env:TJ_NOMBRE")
    entorno = dict(os.environ, TJ_NOMBRE=limpio + " (ES).lnk", TJ_EXE=exe, TJ_DIR=juego)
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], env=entorno,
                       capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else None


HUELLA_VERSION = 2   # sube si cambia cómo se calcula (la huella vieja no cuenta como cambio)


def _recompilable(raiz, n, nombres):
    """Un .rpyc/.rpymc con su fuente al lado (x.rpy, x_ren.py, x.rpym): el motor lo
    reescribe solo con abrir el juego, así que no indica una versión nueva. Un juego que
    trae solo .rpyc sí cuenta (ahí el motor no los toca)."""
    base, ext = os.path.splitext(n)
    fuentes = {".rpyc": (base + ".rpy", base + "_ren.py"), ".rpymc": (base + ".rpym",)}
    return any(f in nombres for f in fuentes.get(ext.lower(), ()))


def _huella(juego):
    """Huella del juego original: ruta, tamaño y fecha de cada archivo de game/ (sin
    saves/ ni cache/ ni lo que el motor recompila al abrir el juego). Si cambia, el
    juego se actualizó."""
    import hashlib
    h = hashlib.sha1()
    base = os.path.join(juego, "game")
    for raiz, dirs, nombres in os.walk(base):
        dirs[:] = sorted(d for d in dirs if d not in ("saves", "cache"))
        for n in sorted(nombres):
            if _recompilable(raiz, n, nombres):
                continue
            ruta = os.path.join(raiz, n)
            st = os.stat(ruta)
            rel = os.path.relpath(ruta, base).replace("\\", "/")
            h.update(("%s|%d|%d\n" % (rel, st.st_size, int(st.st_mtime))).encode("utf-8"))
    return h.hexdigest()


def cmd_todo(a):
    """traducir "<juego>": copia -> scripts -> tl -> extraer -> glosario -> traducir ->
    inyectar -> imágenes -> lint (si hay errores nuevos, se deshace) -> parche -> acceso
    directo."""
    import argparse as _ap
    import shutil
    origen = os.path.abspath(a.juego)
    trabajo = os.path.join(RAIZ, "trabajo")

    print("== 1/9 Motor")
    if not os.path.isdir(origen) or not renpy.es_renpy(origen):
        print("No reconozco el motor de este juego (por ahora solo Ren'Py).")
        return 1
    if renpy.motor_del_juego(origen) is None:
        print("El juego no trae el motor de Ren'Py para Windows (carpeta lib/ y el .py).")
        return 1
    print("Ren'Py")

    cliente = ia.Ollama(modelo=a.modelo, origen=a.origen)
    error = cliente.comprobar()
    if error:   # antes de copiar nada: sin IA no hay traducción
        print(error)
        return 1

    print("== 2/9 Copia de trabajo (el juego original no se toca)")
    if os.path.normcase(origen).startswith(os.path.normcase(trabajo) + os.sep):
        copia = origen
    else:
        copia = os.path.join(trabajo, os.path.basename(origen))
        j_origen = os.path.join(copia, "_traductor", "origen.json")
        huella = _huella(origen)
        if os.path.exists(copia) and os.path.exists(j_origen):
            with open(j_origen, encoding="utf-8") as f:
                guardado = json.load(f)
            # Huella calculada de otra forma (versión vieja de la herramienta): no se puede
            # comparar; se guarda la nueva y se sigue con la misma copia.
            if guardado.get("huella_version") == HUELLA_VERSION and guardado.get("huella") != huella:
                # El juego cambió (versión nueva): copia nueva. Pasan el glosario y textos.json
                # (combinar conserva lo traducido, lo marcado a revisar y lo manual de cada
                # línea que sigue igual); lo demás sale de la memoria. La copia vieja se
                # aparta, no se borra.
                apartada = "%s (anterior %s)" % (copia, time.strftime("%Y%m%d_%H%M%S"))
                print("El juego original cambió (¿versión nueva?). La copia anterior queda en:\n  %s"
                      % apartada)
                os.rename(copia, apartada)
                os.makedirs(os.path.join(copia, "_traductor"))
                shutil.copytree(origen, copia, dirs_exist_ok=True)
                for n in ("glosario.json", "textos.json"):
                    viejo = os.path.join(apartada, "_traductor", n)
                    if os.path.exists(viejo):
                        shutil.copy2(viejo, os.path.join(copia, "_traductor", n))
        elif not os.path.exists(copia):
            print("Copiando a", copia, "...", flush=True)
            shutil.copytree(origen, copia)
        os.makedirs(os.path.dirname(j_origen), exist_ok=True)
        with open(j_origen, "w", encoding="utf-8") as f:
            json.dump({"origen": origen, "huella": huella, "huella_version": HUELLA_VERSION},
                      f, ensure_ascii=False, indent=2)
    print(copia)
    datos_dir = os.path.join(copia, "_traductor")
    os.makedirs(datos_dir, exist_ok=True)
    j_textos = os.path.join(datos_dir, "textos.json")
    j_glos = os.path.join(datos_dir, "glosario.json")
    j_img = os.path.join(datos_dir, "imagenes.json")
    lint_base = os.path.join(datos_dir, "lint_base.txt")

    print("== 3/9 Scripts")
    sacados, solo_compilados = renpy.desempacar_scripts(copia)
    print("Sacados del .rpa: %d" % sacados)
    tl = renpy.carpeta_tl(copia, a.idioma)
    falta_tl = not os.path.isdir(renpy.carpeta_plantilla(copia, a.idioma)) and not os.path.isdir(tl)
    descompilados = []
    if solo_compilados and falta_tl:
        # El motor solo genera tl/ para scripts .rpy: se decompilan con unrpyc solo para eso.
        print("Scripts solo compilados (.rpyc): %d. Decompilando con unrpyc..." % len(solo_compilados),
              flush=True)
        if not os.path.exists(os.path.join(renpy.UNRPYC, "unrpyc.py")):
            print("Falta unrpyc (este juego no trae sus scripts .rpy). Instálalo con:\n"
                  "  git clone --branch v2.0.4 https://github.com/CensoredUsername/unrpyc \"%s\"\n"
                  "y vuelve a correr traducir." % renpy.UNRPYC)
            return 1
        fallas, salida = renpy.descompilar(copia, solo_compilados)
        descompilados = solo_compilados
        if fallas:
            renpy.restaurar_compilados(copia, descompilados)
            print("unrpyc no pudo decompilar (el juego queda como estaba):")
            for r in fallas[:10]:
                print("  ", r)
            print(salida[-2000:])
            return 1
        print("OK")
    elif solo_compilados:
        print("Scripts solo compilados: %d (ya decompilados antes, en %s)"
              % (len(solo_compilados), renpy.carpeta_fuentes(copia)))

    print("== 4/9 Plantilla de traducción (tl/%s)" % a.idioma)
    if falta_tl:
        try:
            ok, salida = renpy.generar_tl(copia, a.idioma)
        finally:
            # El juego vuelve a sus .rpyc originales; los decompilados salen de game/.
            if descompilados:
                renpy.restaurar_compilados(copia, descompilados)
        if not ok:
            print("El motor no pudo generar tl/%s:\n%s" % (a.idioma, salida[-2000:]))
            return 1
        if descompilados:
            # Verificación: cada diálogo del juego ORIGINAL debe tener su bloque en tl/
            # (si el decompilado no fue fiel, los IDs no coinciden y no se traduciría).
            r = renpy.faltan_en_tl(copia, a.idioma)
            if r is None or r[1]:
                print("Los scripts decompilados no coinciden con el juego original: %s"
                      % ("no se pudo comprobar" if r is None else
                         "%d de %d diálogos sin bloque en tl (ej. %s)" % (r[1], r[0], ", ".join(r[2][:5]))))
                shutil.rmtree(tl)
                return 1
            print("Verificado: los %d diálogos del juego original tienen su bloque en tl/." % r[0])
    renpy.asegurar_plantilla(copia, a.idioma)
    preguntas, de_pantalla = renpy.asegurar_extra(copia, a.idioma)
    if preguntas:
        print("Textos escritos en Python sin _() (renpy.input): %d pregunta(s) -> %s"
              % (preguntas, renpy.ARCHIVO_EXTRA))
    if de_pantalla:
        print("Textos de pantalla sin _() (el motor no los pone en tl/): %d -> %s"
              % (de_pantalla, renpy.ARCHIVO_EXTRA))
    if not os.path.exists(lint_base):   # avisos que el juego ya trae (no son nuestros)
        _, salida = renpy.correr_motor(copia, "lint")
        with open(lint_base, "w", encoding="utf-8") as f:
            f.write("\n".join(sorted(renpy.errores_lint(salida))))
    print("OK")

    print("== 5/9 Extraer textos")
    # Siempre se extrae de nuevo (es rápido) y se conserva lo ya traducido: así entran los
    # textos nuevos de la plantilla (y los datos nuevos del extractor) sin perder nada.
    nuevos = renpy.extraer(copia, a.idioma)
    if os.path.exists(j_textos):
        formato.combinar(nuevos, formato.cargar(j_textos))
    formato.guardar(nuevos, j_textos)
    print("%d textos -> %s" % (len(nuevos["entradas"]), j_textos))
    _, rechazadas = _importar_revision(copia)   # correcciones del autor en revision.xlsx

    print("== 6/9 Glosario")
    if not os.path.exists(j_glos):
        if a.glosario:
            shutil.copy2(a.glosario, j_glos)
        else:
            g = glosario.plantilla(renpy.personajes(copia))
            _preguntar_generos(g, nuevos["entradas"])
            glosario.guardar(g, j_glos)
    _fijar_terminos(j_glos, j_textos, cliente)
    print(j_glos, "(edítalo y vuelve a correr: solo se retraducen las líneas afectadas)")

    print("== 7/9 Traducir textos")
    if a.rehacer:
        # Copia de lo traducido antes de rehacer (una sola: si se corta y se vuelve a
        # correr, no se pisa con la mitad rehecha).
        antes = j_textos[:-len(".json")] + "_antes_de_rehacer.json"
        if not os.path.exists(antes):
            shutil.copy2(j_textos, antes)
        print("Rehacer con %s (copia de lo anterior: %s)" % (cliente.modelo, antes))
    _traducir_json(j_textos, j_glos, cliente, limite=a.limite, solo_revisar=a.solo_revisar,
                   rehacer=a.rehacer)
    if a.limite or a.solo_revisar:
        # Por bloques: lo que falta queda en inglés y se traduce en la próxima corrida.
        faltan = sum(1 for e in formato.cargar(j_textos)["entradas"]
                     if e.get("traduccion") is None and not e.get("revisar"))
        if faltan:
            print("Por bloques (--limite %s): faltan %d textos; quedan en inglés hasta la "
                  "próxima corrida." % (a.limite or 0, faltan))
    from traductor import coherencia
    avisos = _coherencia(copia)
    if avisos:
        print("Coherencia: palabras traducidas de varias formas (para fijar una, escríbela en "
              "la hoja Coherencia de revision.xlsx):")
        for linea in coherencia.texto_aviso(avisos[:8]):
            print(linea)

    # Foto de tl/ y del archivo de idioma: si lint encuentra errores nuevos, se vuelve aquí.
    foto = os.path.join(datos_dir, "_antes_de_inyectar")
    if os.path.exists(foto):
        shutil.rmtree(foto)
    shutil.copytree(tl, foto)
    idioma_rpy = os.path.join(copia, "game", renpy.ARCHIVO_IDIOMA)
    habia_idioma = os.path.exists(idioma_rpy)

    # Fuentes: si a alguna le faltan letras de las traducciones, esas letras se dibujan con
    # otra fuente (si no, el juego mostraría cuadritos).
    # Solo cuentan las letras que trae la traducción y no estaban en el original (las del
    # original, como "⬆" en textos del motor, el juego ya las mostraba igual en inglés).
    nuevas = {c for e in formato.cargar(j_textos)["entradas"] if e.get("traduccion")
              for c in e["traduccion"] if c not in e["original"]}
    faltan = renpy.asegurar_fuentes(copia, a.idioma, ["".join(sorted(nuevas))])
    for fuente, letras in sorted(faltan.items()):
        print("Fuente sin algunas letras (se dibujan con %s): %s -> %s"
              % (renpy.FUENTE_RESPALDO, fuente, " ".join(letras)))

    print("== 8/9 Inyectar textos e imágenes")
    cmd_inyectar(_ap.Namespace(juego=copia, json=j_textos))
    if a.sin_imagenes:
        print("Imágenes: omitidas (--sin-imagenes)")
    else:
        from traductor import imagenes as _img
        # Se detecta la primera vez, y de nuevo si el detector mejoró (encuentra más casos).
        if (not os.path.exists(j_img)
                or formato.cargar(j_img).get("detector", 1) < _img.DETECTOR):
            if cmd_imagenes_detectar(_ap.Namespace(juego=copia, salida=j_img, idioma=a.idioma,
                                                   ignorar=["logo"])):
                print("Imágenes: no se pudo leer su texto; se quedan las originales.")
        if os.path.exists(j_img):
            _traducir_json(j_img, j_glos, cliente)
            cmd_imagenes_generar(_ap.Namespace(json=j_img, automatico=True))
            cmd_imagenes_aplicar(_ap.Namespace(json=j_img))

    print("== 9/9 Verificar (lint)")
    _, salida = renpy.correr_motor(copia, "lint")
    with open(lint_base, encoding="utf-8") as f:
        base = {renpy.clave_lint(l) for l in f.read().splitlines() if l}
    nuevos = sorted(l for l in renpy.errores_lint(salida) if renpy.clave_lint(l) not in base)
    if nuevos:
        print("ERRORES NUEVOS: se deshace la inyección (el juego queda como estaba).")
        for l in nuevos[:20]:
            print("  ", l)
        shutil.rmtree(tl)
        shutil.copytree(foto, tl)
        if not habia_idioma and os.path.exists(idioma_rpy):
            os.remove(idioma_rpy)
        return 1
    shutil.rmtree(foto)
    print("OK: sin errores nuevos (%d avisos que ya traía el juego)." % len(base))
    # Zip listo para aplicar la traducción sobre el juego original (no reemplaza nada).
    cmd_parche(_ap.Namespace(juego=copia, salida=None, idioma=a.idioma))

    lnk = _acceso_directo(copia, _nombre_juego(copia))
    # Con filas rechazadas no se rehace el Excel: se perderían las correcciones del autor.
    xlsx = None if rechazadas else _exportar_revision(copia)
    print("\nListo. Juego traducido en:", copia)
    if lnk:
        print("Acceso directo:", lnk)
    if xlsx:
        print("Revisión: corrige en %s, guarda y vuelve a correr traducir." % xlsx)
    elif rechazadas:
        print("Revisión: hay %d filas rechazadas (arriba). Corrígelas en revision.xlsx, guarda "
              "y vuelve a correr traducir." % rechazadas)
    if os.path.exists(j_img):
        print("Imágenes: revisa %s; para quitar una, borra su archivo en %s."
              % (os.path.join(_carpeta_propuestas(j_img), "_antes_despues.png"), tl))
    return 0


def main():
    # Atajo: `traducir.py "<juego>"` (sin subcomando) = comando único.
    comandos = {"extraer", "inyectar", "ida-y-vuelta", "lint", "glosario", "traducir",
                "imagenes-detectar", "imagenes-generar", "imagenes-aplicar", "todo",
                "exportar", "importar", "parche",
                "-h", "--help"}
    if len(sys.argv) > 1 and sys.argv[1] not in comandos:
        sys.argv.insert(1, "todo")
    p = argparse.ArgumentParser(description="Traductor de videojuegos al español")
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("todo", help="traduce un juego completo (comando único)")
    s.add_argument("juego")
    s.add_argument("--idioma", default="spanish")
    s.add_argument("--glosario", help="usar este glosario (si no, se crea y pregunta géneros)")
    s.add_argument("--modelo", default=ia.MODELO)
    s.add_argument("--origen", default="inglés")
    s.add_argument("--sin-imagenes", action="store_true")
    s.add_argument("--limite", type=int,
                   help="traducir como máximo N textos en esta corrida (por bloques)")
    s.add_argument("--solo-revisar", action="store_true",
                   help="no avanza: solo corrige lo ya traducido (líneas a revisar y las que no pasan las reglas actuales)")
    s.add_argument("--rehacer", action="store_true",
                   help="vuelve a traducir lo ya traducido con el modelo actual (lo puesto a mano se respeta; si la nueva falla, queda la anterior)")
    s.set_defaults(f=cmd_todo)

    s = sub.add_parser("exportar", help="crea _traductor/revision.xlsx para corregir a mano")
    s.add_argument("juego")
    s.set_defaults(f=cmd_exportar)

    s = sub.add_parser("parche", help="zip para aplicar la traducción sobre el juego original")
    s.add_argument("juego", help="la copia traducida (trabajo\\<juego>)")
    s.add_argument("-o", "--salida")
    s.add_argument("--idioma", default="spanish")
    s.set_defaults(f=cmd_parche)

    s = sub.add_parser("importar", help="aplica las correcciones de _traductor/revision.xlsx")
    s.add_argument("juego")
    s.set_defaults(f=cmd_importar)

    s = sub.add_parser("extraer")
    s.add_argument("juego")
    s.add_argument("-o", "--salida")
    s.add_argument("--idioma", default="spanish")
    s.set_defaults(f=cmd_extraer)

    s = sub.add_parser("inyectar")
    s.add_argument("juego")
    s.add_argument("json")
    s.set_defaults(f=cmd_inyectar)

    s = sub.add_parser("ida-y-vuelta")
    s.add_argument("juego")
    s.add_argument("--idioma", default="spanish")
    s.set_defaults(f=cmd_ida_y_vuelta)

    s = sub.add_parser("lint")
    s.add_argument("juego")
    s.set_defaults(f=cmd_lint)

    s = sub.add_parser("glosario")
    s.add_argument("juego")
    s.add_argument("json")
    s.set_defaults(f=cmd_glosario)

    s = sub.add_parser("traducir")
    s.add_argument("json")
    s.add_argument("--glosario")
    s.add_argument("--modelo", default=ia.MODELO)
    s.add_argument("--origen", default="inglés")
    s.add_argument("--lote", type=int, default=24)
    s.add_argument("--limite", type=int)
    s.add_argument("--archivo", help="traducir solo este archivo (ej. day1.rpy)")
    s.set_defaults(f=cmd_traducir)

    s = sub.add_parser("imagenes-detectar")
    s.add_argument("juego")
    s.add_argument("-o", "--salida")
    s.add_argument("--idioma", default="spanish")
    s.add_argument("--ignorar", nargs="*", help="partes de ruta a ignorar (ej. title_logo)")
    s.set_defaults(f=cmd_imagenes_detectar)

    s = sub.add_parser("imagenes-generar")
    s.add_argument("json")
    s.set_defaults(f=cmd_imagenes_generar)

    s = sub.add_parser("imagenes-aplicar")
    s.add_argument("json")
    s.set_defaults(f=cmd_imagenes_aplicar)

    a = p.parse_args()
    sys.exit(a.f(a) or 0)


if __name__ == "__main__":
    main()
