"""Memoria de traducción (SQLite).

Guarda cada texto ya traducido. Una línea repetida no se vuelve a mandar a la IA,
y si el proceso se corta se retoma sin perder nada.
La clave es (texto original, tipo, idioma de origen, firma del glosario): si el
glosario cambia, las líneas afectadas se traducen de nuevo.
"""
import sqlite3
import time


class Memoria:
    def __init__(self, ruta):
        self.con = sqlite3.connect(ruta)
        self.con.execute("""CREATE TABLE IF NOT EXISTS traducciones (
            original TEXT NOT NULL,
            tipo TEXT NOT NULL,
            firma TEXT NOT NULL,
            traduccion TEXT NOT NULL,
            modelo TEXT,
            fecha TEXT,
            PRIMARY KEY (original, tipo, firma))""")
        self.con.commit()

    def buscar(self, original, tipo, firma):
        fila = self.con.execute(
            "SELECT traduccion FROM traducciones WHERE original=? AND tipo=? AND firma=?",
            (original, tipo, firma)).fetchone()
        return fila[0] if fila else None

    def guardar(self, original, tipo, firma, traduccion, modelo):
        self.con.execute(
            "INSERT OR REPLACE INTO traducciones VALUES (?,?,?,?,?,?)",
            (original, tipo, firma, traduccion, modelo, time.strftime("%Y-%m-%d %H:%M:%S")))
        self.con.commit()

    def cerrar(self):
        self.con.close()
