"""Prueba de marcas sobre un JSON real: proteger + restaurar debe devolver el
texto original exacto en todas las entradas, y validar() debe detectar fallos."""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from traductor import formato, marcas  # noqa: E402

datos = formato.cargar(sys.argv[1])
fallos = 0
con_codigos = 0
for e in datos["entradas"]:
    protegido, codigos = marcas.proteger(e["original"])
    if codigos:
        con_codigos += 1
    if marcas.validar(protegido, codigos) is not None or marcas.restaurar(protegido, codigos) != e["original"]:
        fallos += 1
        print("FALLA:", e["archivo"], e["linea"], repr(e["original"]))
print("Entradas: %d | con códigos: %d | fallos: %d" % (len(datos["entradas"]), con_codigos, fallos))

# Ejemplos y casos que deben fallar.
ej = next(e["original"] for e in datos["entradas"] if "{i}" in e["original"])
p, c = marcas.proteger(ej)
print("\nEjemplo original :", ej)
print("Ejemplo protegido:", p)
casos = {
    "marca perdida": p.replace("⟦1⟧", ""),
    "orden cambiado": p.replace("⟦0⟧", "#A#").replace("⟦1⟧", "⟦0⟧").replace("#A#", "⟦1⟧"),
    "marca repetida": p + " ⟦0⟧",
}
for nombre, t in casos.items():
    print("%-15s -> %s" % (nombre, marcas.validar(t, c)))
sys.exit(1 if fallos else 0)
