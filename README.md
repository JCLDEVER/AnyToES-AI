# AnyToES-AI

Traduce videojuegos y novelas visuales del inglés al español con un solo comando, usando
una IA que corre en tu propia PC. Gratis, sin cuentas ni servicios de pago, y sin mandar el
texto del juego a internet. Por ahora funciona con juegos hechos en Ren'Py.

```
.\traducir "<carpeta del juego>"
```

## ¿Por qué?

Muchos juegos, sobre todo novelas visuales independientes, nunca llegan al español.
Traducirlos a mano lleva meses, y las herramientas automáticas suelen romper el juego:
borran códigos, desarman el formato o dejan líneas que lo hacen crashear. Esta herramienta
busca lo contrario: **traducir todo lo posible sin romper nada.**

## Cómo funciona

1. **Extraer**: saca el texto del juego a un formato común (JSON).
2. **Proteger**: cambia los códigos del juego (`{i}`, `[nombre]`, `\n`, `%s`…) por marcas
   que la IA no puede tocar.
3. **Traducir**: antes de empezar, los nombres de lugares, objetos y títulos que se repiten
   reciben una traducción fija en el glosario: la que el juego ya usa o, en un juego nuevo,
   la que sale al traducir unas líneas de muestra. Después la IA traduce por lotes, con un
   glosario de personajes (género, tú/usted) y una memoria que evita repetir trabajo. Como
   contexto ve las 8 líneas anteriores con su traducción y las 2 siguientes.
4. **Revisar**: valida cada línea (marcas, largo, persona gramatical, restos de la IA).
   En los botones con ancho conocido, mide la traducción en píxeles con la fuente del
   juego; si no cabe, pide una forma corta y, si hace falta, la abrevia.
   Una línea que no pasa **nunca se inyecta**: queda en el idioma original y se marca
   para revisar.
5. **Inyectar**: devuelve el texto al juego, con respaldo previo.

## Seguridad primero

- El juego original nunca se toca: se trabaja sobre una copia.
- Antes de cada cambio se guarda un respaldo.
- Al final se verifica la copia con el propio motor del juego. Si aparece un error nuevo,
  la traducción se deshace sola.
- El texto dibujado en imágenes se reescribe en una copia aparte, con el mismo tamaño y
  sin salirse de la figura original, con la fuente del juego que más se parece (en negrita
  si el original lo está). Si el texto en español no cabe, la imagen se queda como estaba.

## Qué soporta

| Motor | Estado |
|---|---|
| Ren'Py (probado con 7.6.1 y 8.2.1) | ✅ Textos, menús, nombres, texto en imágenes, preguntas que el jugador responde escribiendo, juegos que solo traen scripts compilados (`.rpyc`) |
| KiriKiri / TyranoBuilder | 🔜 Próximo |
| Unity (vía XUnity.AutoTranslator) | 🔜 Planeado |

Además:

- **Revisión manual en Excel.** Corriges ahí, guardas, y la próxima corrida aplica tus
  cambios, con la misma validación de seguridad.
- **Fuentes sin ñ ni acentos.** Si una fuente del juego no tiene alguna letra del español,
  solo esa letra se dibuja con otra fuente; el resto conserva la original.
- **Juegos actualizados.** Si el juego cambia (versión nueva), se hace una copia nueva y lo
  ya traducido sale de la memoria, sin volver a pedírselo a la IA.

## Limitaciones actuales

La herramienta está en desarrollo y se ha probado completa con pocos juegos. Conviene jugar
la traducción y corregir lo que haga falta.

- **Calidad:** es traducción automática con un modelo pequeño. Puede equivocar el sentido,
  el humor o el género (sobre todo el de la persona a quien se le habla y cuando el jugador
  elige sus pronombres).
- **Texto que no cabe:** el ancho se mide en los botones donde se puede saber; no en los
  cuadros de diálogo ni en botones dentro de `hbox` o `grid`.
- **Textos armados por código** (con `%` o `.format()`) pueden quedar en inglés.
- **Imágenes:** solo las pequeñas (hasta unos 800×400 píxeles de superficie) y se omiten las
  que llevan `logo` en la ruta.

## Requisitos

- Windows 10/11, y la versión para Windows del juego (con su carpeta `lib`)
- [Python](https://www.python.org/downloads/) 3.9 o más nuevo
- [Git](https://git-scm.com/downloads)
- [Ollama](https://ollama.com) con el modelo `gemma4:e4b-it-qat` (6,1 GB; se recomienda una
  GPU con 8 GB de VRAM)
- [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) (opcional, para el
  texto en imágenes; instalado en la ruta por defecto, `C:\Program Files\Tesseract-OCR`)

## Instalación

En una terminal, dentro de la carpeta donde quieras la herramienta:

```
git clone https://github.com/JCLDEVER/AnyToES-AI TraductorJuegos
cd TraductorJuegos
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
git clone --branch v2.0.4 https://github.com/CensoredUsername/unrpyc herramientas\unrpyc
ollama pull gemma4:e4b-it-qat
```

`unrpyc` solo hace falta para juegos que no traen sus scripts `.rpy`.

Para comprobar la instalación (no necesita Ollama ni ningún juego; debe terminar en
`Todo OK`):

```
.venv\Scripts\python.exe -I pruebas\prueba_nucleo.py
```

**Más velocidad (opcional):** para que Ollama traduzca 4 lotes a la vez (con 8 GB de VRAM
caben de sobra: el modelo ocupa ~3,3 GB; ~1,45× más rápido que 2 lotes, misma calidad; la
herramienta manda tantos lotes a la vez como diga esta variable), en PowerShell:

```
[Environment]::SetEnvironmentVariable('OLLAMA_NUM_PARALLEL','4','User')
```

Luego cierra Ollama (clic derecho en su ícono junto al reloj → Quit) y ábrelo de nuevo
desde el menú Inicio.

## Uso

1. Abre Ollama.
2. En una terminal, dentro de la carpeta de la herramienta, corre:

   ```
   .\traducir "C:\ruta\al\juego"
   ```

3. La primera vez propone el género de cada personaje leyendo el juego (he/she cerca de
   su nombre) y te pregunta el del protagonista y de cada personaje, con la propuesta como
   respuesta por defecto (Enter). Sin consola, usa las propuestas.
4. Al terminar, deja un acceso directo en el escritorio: **"<nombre del juego> (ES)"** y el
   parche listo para compartir (ver abajo).

Si se corta a mitad de camino, vuelve a correr el mismo comando: retoma donde quedó.

**Por bloques:** un juego grande puede tardar más de una hora. Con `--limite` se traducen
solo N textos por corrida; el resto queda en el idioma original y el juego ya se puede
probar. Cada corrida sigue donde quedó la anterior:

```
.\traducir "C:\ruta\al\juego" --limite 1000
```

**Corregir sin avanzar:** cuando la herramienta mejora sus reglas, `--solo-revisar` vuelve a
pasar lo ya traducido: reintenta las líneas que quedaron a revisar y las que no cumplen las
reglas nuevas, sin traducir textos nuevos:

```
.\traducir "C:\ruta\al\juego" --solo-revisar
```

**Rehacer con otro modelo:** `--rehacer` vuelve a traducir todo lo ya traducido con el modelo
actual (`--modelo`, o el que trae la herramienta). Lo corregido a mano se respeta y, si la
traducción nueva no pasa la revisión, queda la anterior. Antes guarda una copia en
`_traductor\textos_antes_de_rehacer.json`. Si se corta, vuelve a correrlo: retoma.

```
.\traducir "C:\ruta\al\juego" --rehacer
```

**Otras opciones:**

| Opción | Para qué |
|---|---|
| `--sin-imagenes` | No traducir el texto de las imágenes |
| `--glosario <archivo.json>` | Usar un glosario ya preparado en vez de preguntar los géneros |
| `--modelo <nombre>` | Usar otro modelo de Ollama |

### Compartir la traducción (parche)

Cada corrida que termina bien crea el parche sola. Para rehacerlo a mano:

```
.venv\Scripts\python.exe traducir.py parche "trabajo\<carpeta del juego>"
```

Es `_traductor\<juego>_parche_spanish.zip` con la carpeta `game\tl\spanish` y el archivo
que activa el idioma, más un `LEEME_traduccion.txt` con las instrucciones. Se descomprime
sobre el juego original: no reemplaza ningún archivo, solo agrega. Sirve también con una
traducción a medias (lo que falta sale en el idioma original).

### Dónde queda todo

La copia traducida queda en `trabajo\<carpeta del juego>`. Dentro:

| Ruta | Qué es |
|---|---|
| `_traductor\textos.json` | Todos los textos, con su traducción |
| `_traductor\glosario.json` | Personajes, géneros, trato y términos fijos. Edítalo y vuelve a correr: solo se retraducen las líneas afectadas |
| `_traductor\revision.xlsx` | Revisión manual (ver abajo) |
| `_traductor\imagenes_propuestas\_antes_despues.png` | Las imágenes traducidas, junto a las originales |
| `game\tl\spanish\` | La traducción que usa el juego |
| `_respaldos_traductor\` | Los 3 últimos respaldos |

### Revisión manual

Abre `_traductor\revision.xlsx`. Las filas en amarillo quedaron en el idioma original, las
naranjas están traducidas pero conviene revisar su concordancia (llevan palabras que elige el
jugador, como sus pronombres) y las verdes son correcciones tuyas. Cambia la columna
**Traducción**, guarda y vuelve a correr `traducir`. Tus correcciones nunca se reemplazan. Si una corrección borra o cambia un código
del juego (`{i}`, `[nombre]`, `\n`…), se rechaza, y la consola te dice la fila y el motivo.

La hoja **Coherencia** lista las palabras que la IA tradujo de varias formas (por ejemplo,
"face" como "cara" y como "rostro"). Si quieres una sola, escríbela en **Fijar como**: al
volver a correr se agrega al glosario y se retraducen solo esas líneas.

Los términos fijados automáticamente se muestran en la consola y quedan en
`glosario.json` → `terminos`. Si no te gusta uno, cámbialo ahí: se retraducen solo las líneas
que lo usan. Cada término se propone una sola vez (`terminos_vistos`); si borras uno de
`terminos`, no se vuelve a fijar.

### Deshacer

- **Volver al juego en inglés:** borra `game\traductor_idioma.rpy` en la copia.
- **Quitar una imagen traducida:** borra su archivo en `game\tl\spanish\`.
- **Todo:** borra la copia en `trabajo\`. El juego original nunca se modificó.

## Uso responsable

Esta herramienta no incluye ni distribuye archivos de ningún juego. Úsala con juegos que
tengas legalmente y respeta los términos de cada autor: muchos permiten traducciones de
fans, pero no todos permiten redistribuir archivos modificados. Si vas a compartir una
traducción, pide permiso al desarrollador.

## Licencia

[MIT](LICENSE).

## Créditos

- [unrpyc](https://github.com/CensoredUsername/unrpyc) para decompilar scripts de Ren'Py.
- [Ollama](https://ollama.com) y el modelo [Gemma 4](https://ollama.com/library/gemma4) de Google.
- [Tesseract OCR](https://github.com/tesseract-ocr/tesseract) para leer el texto de las imágenes.
