# Music Album

Un programa para Windows que ordena tu música descargada de YouTube. Limpia los nombres de los MP3, corrige artista y título, completa álbum, fecha y género, y pone la portada del disco. Antes de cambiar nada guarda una copia de los datos para poder deshacerlo.

**[⬇ Descargar MUSICA.exe](https://github.com/mirkoAls/music-album-python/releases/latest/download/MUSICA.exe)** · Windows 10 u 11 de 64 bits · gratis

![Elegir la carpeta](capturas/elegir-carpeta.png)

## Qué arregla

Un ejemplo real, con un archivo preparado como los que salen de un conversor de YouTube:

| | Antes | Después |
|---|---|---|
| **Archivo** | `Evanescence - Bring Me To Life (Official Music Video).mp3` | `Evanescence - Bring Me To Life.mp3` |
| **Artista** | EvanescenceVEVO | Evanescence |
| **Título** | Evanescence - Bring Me To Life (Official Music Video) | Bring Me To Life |
| **Álbum** | vacío | Fallen |
| **Fecha** | vacía | 2003-03-04 |
| **Género** | Music | Rock |
| **Portada** | no tenía | la del disco |

## Instalar

1. Descarga `MUSICA.exe` y ponlo en una carpeta propia, por ejemplo `Documentos\Music Album`. Ahí mismo guarda sus informes y las copias para deshacer. No necesitas instalar nada más.
2. Ábrelo con doble clic. Windows puede mostrar «Windows protegió su PC», porque el programa no tiene firma digital. Pulsa **Más información** y luego **Ejecutar de todos modos**.
3. Añade la carpeta de tu música y empieza con **Solo revisar**.

## Cómo funciona

**1. Elige tu carpeta.** Pulsa **+ Añadir carpeta** y marca las que quieras ordenar. Se quedan guardadas para la próxima vez.

**2. Mira antes de tocar.** **Solo revisar** no modifica tu música: deja en la carpeta `informes` una lista con lo que cambiaría.

**3. Arregla.** **Arreglar** recorre la carpeta en cinco pasos: nombres de archivo, artistas mal escritos, compatibilidad de las etiquetas, datos de cada canción y portadas. Con **Detener** paras cuando quieras; lo hecho se conserva y la próxima vez sigue con lo que falta.

![Trabajando](capturas/trabajando.png)

**4. Listo.** Al terminar ves el resumen y dónde quedaron las copias para deshacer. Pide a tu reproductor que vuelva a leer la biblioteca para ver los cambios.

![Terminado](capturas/terminado.png)

## De dónde salen los datos

Funciona sin configurar nada, con **Deezer** e **iTunes**. Con el botón **Fuentes** puedes sumar más. Todas son gratuitas y cada persona usa sus propias claves:

| Fuente | Qué aporta | Qué te pide |
|---|---|---|
| MusicBrainz y Cover Art Archive | Es la que más canciones encuentra, y da más portadas | Un correo de contacto |
| Last.fm | Una fuente más para contrastar el álbum | Una clave de API |
| AcoustID | Reconoce la canción por su sonido cuando faltan datos | Una clave de aplicación y otra personal ([más información](IDENTIFICACION.md)) |

![Fuentes](capturas/fuentes.png)

Un álbum que ya estaba puesto solo se cambia cuando las fuentes coinciden o la comprobación es muy clara. Si falta, basta con una fuente.

## Bueno saber

- **Empieza con pocas canciones.** Prueba primero con una carpeta pequeña y con **Solo revisar**. Una biblioteca grande puede tardar horas.
- **Las fuentes también se equivocan.** A veces dan la fecha de una reedición en lugar de la original.
- **Una carpeta por género ayuda.** En `Musica\rock\cancion.mp3`, el nombre `rock` se usa como género.
- **Respeta tus portadas.** Si una canción ya tiene una portada cuadrada y de buen tamaño que no puso el programa, la conserva. Cambia las que faltan, las diminutas y las miniaturas de video.
- **Tu música no sale de tu equipo.** Solo se envían datos de búsqueda, como artista y título. Si activas AcoustID, también la huella del audio y su duración.
- **Tus claves se quedan en tu PC**, en `cache\fuentes.json`. Si le pasas el programa a alguien, dale solo `MUSICA.exe`, no la carpeta entera.
- **Actualizar:** descarga el `MUSICA.exe` nuevo y reemplaza el anterior en la misma carpeta. Tus carpetas, claves y copias se conservan.
- **Todo se guarda en la carpeta del programa:** `backups` y `logs` para deshacer, `informes` con los resultados y `cache` para no repetir consultas. No los borres si quieres poder volver atrás.

## Deshacer

Se deshace en este orden, del último cambio al primero. Abre PowerShell en la carpeta del programa y usa los archivos de la pasada que quieras revertir, que llevan la fecha en el nombre:

```powershell
# 1. Portadas
.\MUSICA.exe deshacer logs\portadas\portadas-FECHA.json | Out-Host

# 2. Etiquetas: artista, título, álbum, fecha y género
.\MUSICA.exe restaurar backups\tags-backup-FECHA.json | Out-Host

# 3. Nombres de archivo
.\MUSICA.exe deshacer logs\renombrados\renombrados-FECHA.json | Out-Host
```

Si hay varias copias de etiquetas de la misma pasada, restáuralas todas, de la más reciente a la más antigua. Cuando dos llevan la misma hora, la que termina en `-2` es la más reciente.

## Para desarrolladores

Con [Python 3.12](https://www.python.org/downloads/), la versión con la que está probado:

```powershell
git clone https://github.com/mirkoAls/music-album-python.git
cd music-album-python
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python ventana.py
```

| Qué | Para qué sirve |
|---|---|
| `ventana.py` | La ventana |
| `main.py` | El mismo trabajo desde la consola: `python main.py --help` |
| `tagger\` | Las fuentes, la limpieza de textos, las etiquetas y las portadas |
| `tests\` | Las pruebas |
| `scripts\` | La receta y el icono para crear el `.exe` |
| `MUSICA.bat`, `MUSICA.ps1`, `procesar.ps1` | Lanzadores sin ventana; la carpeta de música se escribe dentro |

Desde la consola, ningún comando modifica tus archivos si no añades `--apply`:

```powershell
.venv\Scripts\python main.py scan --root "D:\Musica" --carpeta rock --online --consenso
```

**Crear `MUSICA.exe`.** Antes pon `fpcalc.exe`, de [Chromaprint](https://acoustid.org/chromaprint), en una carpeta `bin`:

```powershell
.venv\Scripts\pyinstaller scripts\MUSICA.spec --noconfirm --distpath . --workpath cache\pyinstaller
```

**Pasar las pruebas.** `test_musicbrainz.py` necesita que `MUSICBRAINZ_CONTACT` tenga un correo:

```powershell
.venv\Scripts\python tests\test_extras.py
.venv\Scripts\python tests\test_identificacion.py
.venv\Scripts\python tests\test_musicbrainz.py
```

## Licencia

[GPL-3.0](LICENSE): puedes usar, copiar y modificar el programa. Si repartes una versión tuya, comparte también su código con la misma licencia.

`MUSICA.exe` incluye, entre otros componentes:

- [FFmpeg 7.1](https://github.com/FFmpeg/FFmpeg/tree/n7.1), GPL-3.0, compilado por [gyan.dev](https://www.gyan.dev/ffmpeg/builds/)
- [mutagen](https://github.com/quodlibet/mutagen), GPL-2.0 o posterior
- [Chromaprint 1.6.2](https://github.com/acoustid/chromaprint/releases/tag/v1.6.2), LGPL-2.1
