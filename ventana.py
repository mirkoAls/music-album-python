"""Ventana de Music Album. Es lo que hay dentro de MUSICA.exe.

La ventana no toca la musica: lanza el programa de siempre (main.py) en otro
proceso, lee lo que va imprimiendo y lo ensena. Ese otro proceso es este mismo
archivo con argumentos, los mismos que main.py:

    MUSICA.exe                               abre la ventana
    MUSICA.exe todo --root D:\\Musica --apply  hace el trabajo, sin ventana
"""

import ctypes
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from concurrent.futures import Future, wait
from pathlib import Path

from tagger.genres import FOLDER_GENRES, NON_GENRE_FOLDERS
from tagger.rutas import carpeta_del_programa
from tagger.text import norm

DATOS = carpeta_del_programa()
AJUSTES = DATOS / "cache" / "ventana.json"
CLAVES = DATOS / "cache" / "fuentes.json"
ICONO = Path(__file__).resolve().parent / "scripts" / "MUSICA.ico"
AVISO_DETENER = "MUSICA_AVISO_DETENER"
INTENTOS = 3
LINEAS_MAX = 4000

# Variable de entorno que ya lee cada fuente, nombre, ayuda y donde se consigue.
FUENTES = (
    ("MUSICBRAINZ_CONTACT", "MusicBrainz",
     "Tu correo. Lo piden para responder. Es la que más canciones encuentra.",
     ""),
    ("LASTFM_API_KEY", "Last.fm", "Clave de API.",
     "https://www.last.fm/api/account/create"),
    ("ACOUSTID_API_KEY", "AcoustID, aplicación",
     "Reconoce la canción por su sonido cuando faltan datos.",
     "https://acoustid.org/new-application"),
    ("ACOUSTID_USER_KEY", "AcoustID, personal",
     "Va junto con la de aplicación.",
     "https://acoustid.org/api-key"),
)

BARRA = re.compile(rb"\s*\[[#-]+\]\s+(\d+)% (\d+)/(\d+) \| \S+ / ~(\S+) \| (.*)")
PASO = re.compile(r"#\s+(\d/5\s+.+)")
CARPETA = re.compile(r"#\s+CARPETA (\d+/\d+: .+)")
RAYA = re.compile(r"[#=]{20,}")


# ---------------------------------------------------------------------------
# El trabajo (proceso aparte, sin ventana)
# ---------------------------------------------------------------------------

class Salida:
    """La tuberia hacia la ventana, a prueba de que la ventana muera.

    Sin nadie al otro lado, cada print da error, y saltaria justo antes de
    guardar las copias para deshacer. Aqui se ignora y se manda parar.
    """

    def __init__(self, flujo, al_romperse):
        self._flujo = flujo
        self._al_romperse = al_romperse

    def write(self, texto):
        try:
            return self._flujo.write(texto)
        except (OSError, ValueError):
            self._al_romperse()
            return len(texto)

    def flush(self):
        try:
            self._flujo.flush()
        except (OSError, ValueError):
            self._al_romperse()

    def __getattr__(self, nombre):
        return getattr(self._flujo, nombre)


def trabajar(argumentos):
    """main.py tal cual, mas un "Detener" que llega desde la ventana."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = sys.stdout
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)

    import main

    aviso = os.environ.get(AVISO_DETENER)
    detener = _atender_detener(main, Path(aviso)) if aviso else None
    sys.argv = ["main.py", *argumentos]
    try:
        codigo = main.main()
    except KeyboardInterrupt:
        print("\n  Detenido. Lo hecho se conserva.")
        codigo = 1
    except Exception:
        # Sin esto, el .exe ensena el fallo en un cuadro de dialogo y se queda
        # esperando a que alguien lo cierre.
        traceback.print_exc()
        codigo = 1
    if detener is not None and detener.is_set():
        # Ya esta todo guardado. Un final normal esperaria a las consultas que
        # se soltaron, aunque su servidor no conteste nunca.
        sys.stdout.flush()
        os._exit(1)
    return codigo


def _abrir_proceso(pid):
    if sys.platform != "win32":
        return None
    abrir = ctypes.windll.kernel32.OpenProcess
    abrir.restype = ctypes.c_void_p
    return abrir(0x00100000, False, pid)        # SYNCHRONIZE: solo esperarlo


def _ha_muerto(proceso):
    return bool(proceso) and ctypes.windll.kernel32.WaitForSingleObject(
        ctypes.c_void_p(proceso), 0) == 0


def _atender_detener(main, aviso):
    """Para en el acto, pero nunca mientras se guarda.

    Un Ctrl+C cae en cualquier sitio, tambien al escribir las copias para
    deshacer. Aqui la orden solo se mira donde no hay nada a medias, y
    main.py la recibe como el Ctrl+C que ya sabe tratar. Devuelve la senal.
    """
    from tagger.providers import Providers

    detener = threading.Event()

    def comprobar():
        if detener.is_set():
            raise KeyboardInterrupt

    def entre_pasos(funcion):
        def paso(*args, **kwargs):
            comprobar()
            resultado = funcion(*args, **kwargs)
            comprobar()
            return resultado
        return paso

    def soltable(funcion):
        """Para lo que solo LEE: si llega la orden, no se espera a que acabe.

        Hay consultas que no tienen limite de tiempo (MusicBrainz) y dejarian
        el boton esperando a un servidor que no contesta.
        """
        funcion = entre_pasos(funcion)

        def llamada(*args, **kwargs):
            if threading.current_thread() is not threading.main_thread():
                return funcion(*args, **kwargs)
            futuro = Future()

            def correr():
                try:
                    futuro.set_result(funcion(*args, **kwargs))
                except BaseException as error:
                    futuro.set_exception(error)

            threading.Thread(target=correr, daemon=True).start()
            while not futuro.done():
                comprobar()
                wait([futuro], timeout=0.2)
            return futuro.result()
        return llamada

    # Tags y portadas guardan lo hecho y devuelven 0 al cortarlas: sin mirar la
    # orden despues, la cadena seguiria con el paso siguiente.
    for nombre in ("run_names", "run_artists", "run_compat", "run_scan",
                   "run_covers", "identity_for"):
        setattr(main, nombre, entre_pasos(getattr(main, nombre)))
    for nombre in ("contexto_biblioteca", "analizar_en_paralelo"):
        setattr(main, nombre, soltable(getattr(main, nombre)))
    for nombre in ("lookup", "consensus_lookup", "fingerprint_lookup",
                   "fetch_artwork"):
        setattr(Providers, nombre, soltable(getattr(Providers, nombre)))

    en_pausa = Providers._source_paused
    Providers._source_paused = (
        lambda self, nombre: detener.is_set() or en_pausa(self, nombre))

    cerrar = Providers.close

    def close(self):
        if not detener.is_set():
            return cerrar(self)
        # Cerrar normal espera a todas las consultas. Se guarda la cache de las
        # fuentes libres; de la que este colgada se pierde lo ultimo, que solo
        # cuesta volver a preguntarlo.
        fuentes = [("deezer", self.deezer), ("itunes", self.itunes),
                   ("lastfm", self.lastfm), ("musicbrainz", self.musicbrainz),
                   ("musicbrainz", self.coverart)]
        for nombre, fuente in fuentes:
            cerrojo = self._source_locks[nombre]
            if fuente is None or not cerrojo.acquire(timeout=0.5):
                continue
            try:
                getattr(fuente, "cache", fuente).flush()
            except Exception:
                # Despues de esto main.py escribe las copias para deshacer: una
                # cache que no se deja guardar no puede impedirlo.
                traceback.print_exc()
            finally:
                cerrojo.release()

    Providers.close = close

    barra = main.progress_bar

    def progress_bar(hechas, total, inicio, actual=""):
        # Con una ruta va a empezar otra cancion. Con un texto ("Terminado") ya
        # se esta guardando, y ahi no se corta.
        if isinstance(actual, Path):
            comprobar()
        barra(hechas, total, inicio, actual)

    main.progress_bar = progress_bar

    heredar = main.heredar_portadas

    def heredar_portadas(files, root, suspects, touched, *args, **kwargs):
        # Al volver de aqui se escribe el registro para deshacer portadas, asi
        # que el corte se queda dentro. "touched" ya lleva las puestas.
        antes = len(touched)
        if kwargs.get("foto_artista"):
            kwargs["foto_artista"] = soltable(kwargs["foto_artista"])
        try:
            comprobar()
            return heredar(files, root, suspects, touched, *args, **kwargs)
        except KeyboardInterrupt:
            return len(touched) - antes, [], 0

    main.heredar_portadas = heredar_portadas

    # Un archivo y no la entrada estandar: ffmpeg y fpcalc la heredan, y en
    # Windows se quedan colgados si otro hilo la esta leyendo.
    # El nombre del aviso acaba en el numero de proceso de la ventana: si ella
    # muere tambien se para, aunque en ese momento no haya nada que imprimir.
    def esperar():
        ventana = _abrir_proceso(int(aviso.name.rsplit("-", 1)[1]))
        while not aviso.exists() and not _ha_muerto(ventana):
            time.sleep(0.3)
        detener.set()

    sys.stdout = Salida(sys.stdout, detener.set)
    sys.stderr = Salida(sys.stderr, detener.set)
    threading.Thread(target=esperar, daemon=True).start()
    return detener


# ---------------------------------------------------------------------------
# De la carpeta elegida a los argumentos de main.py
# ---------------------------------------------------------------------------

def _es_de_biblioteca(nombre):
    clave = norm(nombre)
    return clave in FOLDER_GENRES or clave in NON_GENRE_FOLDERS


def raiz_y_carpeta(elegida):
    """De "D:/Musica/cumbia/x" saca ("D:/Musica", "cumbia/x").

    El programa deduce genero y artista de la ruta contando desde la raiz. Si
    la raiz fuera la carpeta elegida, los artistas de "cumbia" pasarian por
    generos. La raiz de un disco nunca vale: habria que leerlo entero.
    """
    elegida = Path(elegida)
    raiz = None
    for sitio in (elegida, *elegida.parents):
        padre = sitio.parent
        if padre != Path(sitio.anchor) and _es_de_biblioteca(sitio.name):
            raiz = padre
    if raiz is None:
        return elegida, ""
    return raiz, str(elegida.relative_to(raiz))


def orden_para(carpeta, escribir):
    raiz, dentro = raiz_y_carpeta(carpeta)
    orden = [sys.executable]
    if not getattr(sys, "frozen", False):
        orden.append(str(Path(__file__).resolve()))
    orden += ["todo", "--root", str(raiz)]
    if dentro:
        orden += ["--carpeta", dentro]
    if escribir:
        orden.append("--apply")
    return orden


class Tarea(threading.Thread):
    """Recorre las carpetas, una por turno, y cuenta lo que pasa por una cola."""

    def __init__(self, carpetas, escribir, avisos):
        super().__init__(daemon=True)
        self.carpetas = carpetas
        self.escribir = escribir
        self.avisos = avisos
        self.detenida = False
        self._aviso = DATOS / "cache" / ("detener-%d" % os.getpid())
        self._aviso.unlink(missing_ok=True)

    def detener(self):
        self.detenida = True
        self._aviso.touch()

    def run(self):
        fallos = []
        for carpeta in self.carpetas:
            if self.detenida:
                break
            self.avisos.put(("carpeta", carpeta))
            try:
                error = self._una(carpeta)
            except Exception as fallo:
                error = str(fallo)
            if error and not self.detenida:
                fallos.append("%s (%s)" % (carpeta, error))
        self._aviso.unlink(missing_ok=True)
        self.avisos.put(("fin", fallos))

    def _una(self, carpeta):
        if not Path(carpeta).is_dir():
            return "no existe"
        # 0 y 1 son finales normales. Cualquier otro codigo es que el proceso
        # murio de golpe: repetir sale barato, lo resuelto ya esta apuntado.
        for intento in range(1, INTENTOS + 1):
            if intento > 1:
                self.avisos.put(("linea", "Reintento %d de %d. Lo ya hecho se "
                                          "conserva." % (intento, INTENTOS)))
            codigo = self._lanzar(orden_para(carpeta, self.escribir))
            if codigo in (0, 1) or self.detenida:
                break
        if codigo == 0:
            return ""
        return "error, mira el detalle" if codigo == 1 else "codigo %d" % codigo

    def _lanzar(self, orden):
        entorno = dict(os.environ, **leer_claves(),
                       **{AVISO_DETENER: str(self._aviso), "PYTHONUTF8": "1"})
        proceso = subprocess.Popen(
            orden, cwd=str(DATOS), env=entorno, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        resto = b""
        while True:
            trozo = proceso.stdout.read1(65536)
            if not trozo:
                break
            *lineas, resto = re.split(rb"\r?\n|\r", resto + trozo)
            for linea in lineas:
                self._contar(linea)
            # La barra se escribe sin salto de linea al final: sin esto iria
            # siempre una cancion por detras.
            if BARRA.fullmatch(resto):
                self._contar(resto)
                resto = b""
        if resto:
            self._contar(resto)
        return proceso.wait()

    def _contar(self, linea):
        barra = BARRA.fullmatch(linea)
        if barra:
            _, hechas, total, falta, nombre = (
                x.decode("utf-8", "replace") for x in barra.groups())
            self.avisos.put(("barra", (int(hechas), int(total), falta,
                                       nombre.strip())))
            return
        texto = linea.decode("utf-8", "replace").rstrip()
        if RAYA.fullmatch(texto.strip()):
            return
        for tipo, patron in (("paso", PASO), ("subcarpeta", CARPETA)):
            hallado = patron.fullmatch(texto)
            if hallado:
                self.avisos.put((tipo, hallado.group(1)))
                return
        self.avisos.put(("linea", texto))


# ---------------------------------------------------------------------------
# La ventana
# ---------------------------------------------------------------------------

def leer_ajustes():
    try:
        with open(AJUSTES, encoding="utf-8") as handle:
            guardado = json.load(handle)
        return {str(ruta): bool(marcada)
                for ruta, marcada in guardado["carpetas"].items()}
    except (OSError, ValueError, KeyError, AttributeError):
        return {}


def guardar_ajustes(carpetas):
    AJUSTES.parent.mkdir(parents=True, exist_ok=True)
    temporal = AJUSTES.with_suffix(".tmp")
    with open(temporal, "w", encoding="utf-8") as handle:
        json.dump({"carpetas": carpetas}, handle, ensure_ascii=False, indent=1)
    os.replace(temporal, AJUSTES)


def leer_claves():
    """Solo las que se rellenaron: una vacia taparia la del sistema."""
    try:
        with open(CLAVES, encoding="utf-8") as handle:
            guardado = json.load(handle)
        return {variable: guardado[variable].strip()
                for variable, *_ in FUENTES
                if (guardado.get(variable) or "").strip()}
    except (OSError, ValueError, AttributeError):
        return {}


def guardar_claves(claves):
    CLAVES.parent.mkdir(parents=True, exist_ok=True)
    temporal = CLAVES.with_suffix(".tmp")
    with open(temporal, "w", encoding="utf-8") as handle:
        json.dump(claves, handle, ensure_ascii=False, indent=1)
    os.replace(temporal, CLAVES)


def abrir_ventana():
    import tkinter as tk
    from tkinter import filedialog, messagebox

    import customtkinter as ctk

    GRIS = ("gray40", "gray65")

    class Ventana(ctk.CTk):
        def __init__(self):
            super().__init__()
            self.title("Music Album")
            self.iconbitmap(str(ICONO))
            self.geometry("820x680")
            self.minsize(640, 520)
            self.avisos = queue.Queue()
            self.tarea = None
            self.cerrar_al_acabar = False
            self.carpetas = {ruta: tk.BooleanVar(self, marcada)
                             for ruta, marcada in leer_ajustes().items()}
            self._montar()
            self._pintar_carpetas()
            self._activar(False)
            self.protocol("WM_DELETE_WINDOW", self._cerrar)

        def _montar(self):
            self.grid_columnconfigure(0, weight=1)
            self.grid_rowconfigure(4, weight=1)

            arriba = ctk.CTkFrame(self, fg_color="transparent")
            arriba.grid(row=0, column=0, sticky="ew", padx=20, pady=(18, 8))
            arriba.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(arriba, text="Carpetas",
                         font=ctk.CTkFont(size=20, weight="bold")
                         ).grid(row=0, column=0, sticky="w")
            self.b_anadir = ctk.CTkButton(arriba, text="+ Añadir carpeta",
                                          height=34, command=self._anadir)
            self.b_anadir.grid(row=0, column=2)
            self.b_fuentes = ctk.CTkButton(
                arriba, text="Fuentes", height=34, width=90, border_width=1,
                fg_color="transparent", text_color=("gray10", "gray90"),
                hover_color=("gray80", "gray28"), command=self._fuentes)
            self.b_fuentes.grid(row=0, column=1, padx=(0, 10))

            self.lista = ctk.CTkScrollableFrame(self, height=150)
            self.lista.grid(row=1, column=0, sticky="ew", padx=20)
            self.lista.grid_columnconfigure(0, weight=1)

            botones = ctk.CTkFrame(self, fg_color="transparent")
            botones.grid(row=2, column=0, sticky="ew", padx=20, pady=14)
            botones.grid_columnconfigure(2, weight=1)
            self.b_arreglar = ctk.CTkButton(
                botones, text="Arreglar", height=38,
                font=ctk.CTkFont(size=14, weight="bold"),
                command=lambda: self._empezar(True))
            self.b_arreglar.grid(row=0, column=0, padx=(0, 10))
            self.b_revisar = ctk.CTkButton(
                botones, text="Solo revisar", height=38, border_width=1,
                fg_color="transparent", text_color=("gray10", "gray90"),
                hover_color=("gray80", "gray28"),
                command=lambda: self._empezar(False))
            self.b_revisar.grid(row=0, column=1)
            self.b_detener = ctk.CTkButton(
                botones, text="Detener", height=38, fg_color="#b3372f",
                hover_color="#8f2a24", command=self._detener)
            self.b_detener.grid(row=0, column=3)

            avance = ctk.CTkFrame(self, fg_color="transparent")
            avance.grid(row=3, column=0, sticky="ew", padx=20)
            avance.grid_columnconfigure(0, weight=1)
            self.l_paso = ctk.CTkLabel(avance, text="", anchor="w",
                                       font=ctk.CTkFont(weight="bold"))
            self.l_paso.grid(row=0, column=0, sticky="ew")
            self.l_cuenta = ctk.CTkLabel(avance, text="", anchor="e",
                                         text_color=GRIS)
            self.l_cuenta.grid(row=0, column=1, sticky="e")
            self.barra = ctk.CTkProgressBar(avance, height=10)
            self.barra.set(0)
            self.barra.grid(row=1, column=0, columnspan=2, sticky="ew", pady=4)
            self.l_archivo = ctk.CTkLabel(avance, text="", anchor="w",
                                          text_color=GRIS)
            self.l_archivo.grid(row=2, column=0, columnspan=2, sticky="ew")

            self.detalle = ctk.CTkTextbox(
                self, wrap="none", state="disabled",
                font=ctk.CTkFont(family="Consolas", size=12))
            self.detalle.grid(row=4, column=0, sticky="nsew", padx=20,
                              pady=(8, 20))

        # ------------------------------------------------------- carpetas

        def _pintar_carpetas(self):
            for hijo in self.lista.winfo_children():
                hijo.destroy()
            self.de_lista = []
            if not self.carpetas:
                ctk.CTkLabel(self.lista, text_color=GRIS,
                             text="Añade la carpeta donde tienes tu música."
                             ).grid(row=0, column=0, pady=20)
                return
            for fila, (ruta, marcada) in enumerate(self.carpetas.items()):
                casilla = ctk.CTkCheckBox(self.lista, text=ruta,
                                          variable=marcada,
                                          command=self._guardar)
                casilla.grid(row=fila, column=0, sticky="w", pady=4, padx=4)
                quitar = ctk.CTkButton(
                    self.lista, text="Quitar", width=70, height=26,
                    fg_color="transparent", text_color=GRIS,
                    hover_color=("gray80", "gray28"),
                    command=lambda r=ruta: self._quitar(r))
                quitar.grid(row=fila, column=1, padx=4)
                self.de_lista += [casilla, quitar]

        def _guardar(self):
            guardar_ajustes({r: v.get() for r, v in self.carpetas.items()})

        def _anadir(self):
            elegida = filedialog.askdirectory(
                parent=self, title="Elige una carpeta con música",
                mustexist=True)
            if not elegida:
                return
            ruta = str(Path(elegida))
            if ruta in self.carpetas:
                self.carpetas[ruta].set(True)
            else:
                self.carpetas[ruta] = tk.BooleanVar(self, True)
            self._guardar()
            self._pintar_carpetas()

        def _quitar(self, ruta):
            del self.carpetas[ruta]
            self._guardar()
            self._pintar_carpetas()

        # -------------------------------------------------------- fuentes

        def _fuentes(self):
            cuadro = ctk.CTkToplevel(self)
            cuadro.title("Fuentes")
            cuadro.resizable(False, False)
            cuadro.transient(self)
            cuadro.geometry("+%d+%d" % (self.winfo_rootx() + 90,
                                        self.winfo_rooty() + 60))
            # CustomTkinter pone su propio icono 200 ms despues de abrir.
            cuadro.after(300, lambda: cuadro.iconbitmap(str(ICONO)))
            ctk.CTkLabel(
                cuadro, justify="left", anchor="w", wraplength=560,
                text="Todas son gratuitas y opcionales: Deezer e iTunes "
                     "funcionan sin poner nada. Lo que escribas se guarda "
                     "solo en esta PC, en la carpeta del programa."
                ).grid(row=0, column=0, columnspan=2, sticky="w",
                       padx=20, pady=(18, 6))
            guardadas, campos = leer_claves(), {}
            for i, (variable, nombre, ayuda, pagina) in enumerate(FUENTES):
                fila = 1 + i * 3
                ctk.CTkLabel(cuadro, text=nombre, anchor="w",
                             font=ctk.CTkFont(weight="bold")
                             ).grid(row=fila, column=0, sticky="w",
                                    padx=20, pady=(10, 0))
                if pagina:
                    ctk.CTkButton(
                        cuadro, text="Conseguir clave", width=120, height=24,
                        fg_color="transparent", text_color=GRIS,
                        hover_color=("gray80", "gray28"),
                        command=lambda p=pagina: webbrowser.open(p)
                        ).grid(row=fila, column=1, sticky="e",
                               padx=20, pady=(10, 0))
                ctk.CTkLabel(cuadro, text=ayuda, anchor="w", text_color=GRIS
                             ).grid(row=fila + 1, column=0, columnspan=2,
                                    sticky="w", padx=20)
                campo = ctk.CTkEntry(cuadro, width=560)
                campo.insert(0, guardadas.get(variable, ""))
                campo.grid(row=fila + 2, column=0, columnspan=2, padx=20)
                campos[variable] = campo

            def guardar():
                claves = {v: campo.get().strip() for v, campo in campos.items()}
                correo = claves["MUSICBRAINZ_CONTACT"]
                if correo and "@" not in correo:
                    messagebox.showinfo(
                        "Fuentes", parent=cuadro,
                        message="Para MusicBrainz escribe tu correo completo.")
                    return
                guardar_claves(claves)
                cuadro.destroy()

            ctk.CTkButton(cuadro, text="Guardar", height=36, command=guardar
                          ).grid(row=100, column=0, columnspan=2, sticky="e",
                                 padx=20, pady=18)
            cuadro.wait_visibility()
            cuadro.grab_set()

        # -------------------------------------------------------- trabajo

        def _activar(self, trabajando):
            normal = "disabled" if trabajando else "normal"
            for boton in (self.b_anadir, self.b_fuentes, self.b_arreglar,
                          self.b_revisar, *self.de_lista):
                boton.configure(state=normal)
            self.b_detener.configure(
                state="normal" if trabajando else "disabled",
                fg_color="#b3372f" if trabajando else ("gray75", "gray30"))

        def _empezar(self, escribir):
            elegidas = [r for r, v in self.carpetas.items() if v.get()]
            if not elegidas:
                messagebox.showinfo("Music Album", parent=self,
                                    message="Marca al menos una carpeta.")
                return
            if escribir and not messagebox.askyesno(
                    "Arreglar", parent=self,
                    message="Se van a corregir nombres, etiquetas y portadas "
                            "en:\n\n%s\n\nPuede tardar horas si hay muchos "
                            "archivos. ¿Empezamos?" % "\n".join(elegidas)):
                return
            self.escribir = escribir
            self.detalle.configure(state="normal")
            self.detalle.delete("1.0", "end")
            self.detalle.configure(state="disabled")
            self._avance("Preparando...")
            self._activar(True)
            self.tarea = Tarea(elegidas, escribir, self.avisos)
            self.tarea.start()
            self.after(80, self._atender)

        def _detener(self):
            self.b_detener.configure(state="disabled")
            self.l_paso.configure(text="Deteniendo, guardando lo hecho...")
            self.tarea.detener()

        def _avance(self, paso, cuenta="", archivo="", parte=0.0):
            self.l_paso.configure(text=paso)
            self.l_cuenta.configure(text=cuenta)
            self.l_archivo.configure(text=archivo)
            self.barra.set(parte)

        def _atender(self):
            lineas, barra, fallos = [], None, None
            while True:
                try:
                    tipo, dato = self.avisos.get_nowait()
                except queue.Empty:
                    break
                if tipo == "linea":
                    lineas.append(dato)
                elif tipo == "barra":
                    barra = dato
                elif tipo == "fin":
                    fallos = dato
                else:
                    barra = None
                    lineas += ["", "== %s" % dato]
                    if not self.tarea.detenida:
                        self._avance(dato)
            if lineas:
                self._escribir(lineas)
            if barra:
                hechas, total, falta, nombre = barra
                self.barra.set(hechas / total if total else 0)
                self.l_cuenta.configure(
                    text="%d de %d, faltan ~%s" % (hechas, total, falta))
                self.l_archivo.configure(text=nombre)
            if fallos is None:
                self.after(80, self._atender)
            else:
                self._terminar(fallos)

        def _escribir(self, lineas):
            abajo = self.detalle.yview()[1] >= 0.999
            self.detalle.configure(state="normal")
            self.detalle.insert("end", "\n".join(lineas) + "\n")
            sobran = int(self.detalle.index("end-1c").split(".")[0]) - LINEAS_MAX
            if sobran > 0:
                self.detalle.delete("1.0", "%d.0" % (sobran + 1))
            self.detalle.configure(state="disabled")
            if abajo:
                self.detalle.see("end")

        def _terminar(self, fallos):
            detenida = self.tarea.detenida
            self.tarea = None
            if self.cerrar_al_acabar:
                self.destroy()
                return
            self._activar(False)
            if detenida:
                self._avance("Detenido. Lo hecho se conserva.")
            elif fallos:
                self._avance("Terminado con errores", parte=1.0,
                             archivo="; ".join(fallos))
            elif self.escribir:
                self._avance("Terminado", parte=1.0,
                             archivo="Dile a tu reproductor que vuelva a leer "
                                     "la biblioteca.")
            else:
                self._avance("Revisión terminada. No se modificó tu música.",
                             parte=1.0,
                             archivo="Informes en %s" % (DATOS / "informes"))

        def _cerrar(self):
            if self.tarea is None:
                self.destroy()
            elif messagebox.askyesno(
                    "Music Album", parent=self,
                    message="Todavía está trabajando. ¿Detener y salir?\n\n"
                            "La ventana se cierra en cuanto guarde lo hecho."):
                if self.tarea is None:
                    self.destroy()
                    return
                self.cerrar_al_acabar = True
                self._detener()

    try:
        guardar_ajustes(leer_ajustes())
    except OSError:
        raiz = tk.Tk()
        raiz.withdraw()
        messagebox.showerror(
            "Music Album",
            "No se puede escribir en:\n%s\n\nMueve MUSICA.exe a una carpeta "
            "tuya, por ejemplo en Documentos. Ahí guarda sus copias para "
            "deshacer." % DATOS)
        return 1
    Ventana().mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(trabajar(sys.argv[1:]) if len(sys.argv) > 1 else abrir_ventana())
