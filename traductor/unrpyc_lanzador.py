"""Corre unrpyc (herramientas/unrpyc) con el Python del proyecto.

Uso: python unrpyc_lanzador.py <carpeta de unrpyc> [argumentos de unrpyc...]

unrpyc 2.0.3 crea paquetes falsos con un cargador que solo tiene load_module(); Python
3.15 ya no usa ese método y falla al importar. Aquí se le agregan create_module() y
exec_module() sin tocar el clon (así se puede actualizar unrpyc con git pull).
"""
import importlib.util
import os
import sys

carpeta = os.path.abspath(sys.argv[1])
sys.argv = [os.path.join(carpeta, "unrpyc.py")] + sys.argv[2:]
sys.path.insert(0, carpeta)

spec = importlib.util.spec_from_file_location(
    "decompiler.magic", os.path.join(carpeta, "decompiler", "magic.py"))
magic = importlib.util.module_from_spec(spec)
sys.modules["decompiler.magic"] = magic
spec.loader.exec_module(magic)

Cargador = magic.FakePackageLoader
if not hasattr(Cargador, "exec_module"):
    Cargador.create_module = lambda self, spec: magic.FakePackage(spec.name)
    Cargador.exec_module = lambda self, module: None

import unrpyc  # noqa: E402  (después del arreglo de arriba)


def _en_serie(worker, common_args, private_args, parallelism):
    """Mismo trabajo que unrpyc.run_workers, en un solo proceso: en Windows los procesos
    hijos de multiprocessing no heredan el arreglo de arriba y se quedan colgados."""
    resultados = []
    for privado in private_args:
        r = worker((common_args, privado))
        resultados.append(r)
        for linea in r.log_contents:
            print(linea)
    return resultados


unrpyc.run_workers = _en_serie
sys.exit(unrpyc.main())
