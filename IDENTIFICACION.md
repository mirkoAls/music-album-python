# Identificar por huella acustica

`scan --online`, `portadas` y `MUSICA.bat` pueden reconocer la grabacion por su
audio cuando faltan datos o la busqueda por texto no logra confirmarla.
Chromaprint lee el archivo local. A AcoustID solo se envian la huella y la
duracion. Si hay varias grabaciones con resultados cercanos, quedan sin
identificar. Para una coincidencia clara, MusicBrainz aporta los metadatos de
la grabacion. El album depende de las ediciones que tenga catalogadas.

**Con `MUSICA.exe`** basta el boton **Fuentes**: pega ahi las dos claves de AcoustID
y tu correo para MusicBrainz. Chromaprint ya va dentro.

**Desde la consola o con `MUSICA.bat`:**

1. Descarga [Chromaprint](https://acoustid.org/chromaprint) y pon `fpcalc.exe`
   en la carpeta `bin` del proyecto o en el PATH, o guarda su ruta en `FPCALC`.
2. Configura `MUSICBRAINZ_CONTACT` con tu correo de contacto para MusicBrainz.
3. Guarda tu [clave de aplicacion](https://acoustid.org/webservice#api-keys)
   en `ACOUSTID_API_KEY` y tu clave personal en `ACOUSTID_USER_KEY`.
   La clave personal es obligatoria para consultas desde enero de 2027.
   Configuralas como variables de entorno de Windows para que `MUSICA.bat`
   las reciba. Sin la aplicacion configurada o sin `fpcalc`, se sigue usando
   la busqueda por texto.
4. Prueba una carpeta en modo informe:

   ```powershell
   .venv\Scripts\python.exe main.py scan --online --consenso --carpeta pop --limit 20
   ```

   Busca la fuente `acoustid` en el CSV. Agrega `--apply` cuando quieras
   escribir los cambios en tus archivos.
