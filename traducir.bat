@echo off
rem Traductor de videojuegos. Uso: traducir "<carpeta del juego>"
"%~dp0.venv\Scripts\python.exe" "%~dp0traducir.py" %*
