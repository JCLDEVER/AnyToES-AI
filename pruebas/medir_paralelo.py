"""Mide si Ollama atiende 2 lotes a la vez (OLLAMA_NUM_PARALLEL >= 2).

Uso: python pruebas/medir_paralelo.py <textos.json de un juego ya extraído>

Manda 2 lotes de 24 diálogos seguidos y luego a la vez, directo a Ollama (sin memoria),
y muestra cuánto más rápido es a la vez (x1.0 = Ollama los atiende de a uno).
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from traductor import ia, marcas  # noqa: E402

if len(sys.argv) != 2:
    sys.exit(__doc__)
with open(sys.argv[1], encoding="utf-8") as f:
    d = json.load(f)
dialogos = [e for e in d["entradas"] if e["tipo"] == "dialogo"][:48]
if len(dialogos) < 48:
    sys.exit("Hacen falta al menos 48 diálogos en %s." % sys.argv[1])
lotes = []
for k in (0, 24):
    lotes.append([{"id": str(i), "texto": marcas.proteger(marcas.separar_bordes(e["original"])[1])[0]}
                  for i, e in enumerate(dialogos[k:k + 24])])
cli = ia.Ollama()
cli.traducir_lote(lotes[0][:2], "")   # calentar (modelo cargado)

t = time.time()
for lote in lotes:
    cli.traducir_lote(lote, "")
seguidos = time.time() - t

t = time.time()
with ThreadPoolExecutor(2) as h:
    list(h.map(lambda lote: cli.traducir_lote(lote, ""), lotes))
a_la_vez = time.time() - t
print("seguidos %.1f s | a la vez %.1f s | x%.2f" % (seguidos, a_la_vez, seguidos / a_la_vez))
