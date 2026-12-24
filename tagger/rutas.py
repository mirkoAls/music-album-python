"""Carpeta donde viven los datos: cache, copias, logs, informes y correcciones.

Dentro de MUSICA.exe, __file__ apunta a una carpeta temporal que se borra al
cerrar: ahi se perderian las copias para deshacer. En ese caso vale la carpeta
donde esta el .exe.
"""

import sys
from pathlib import Path


def carpeta_del_programa():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def sin_pisar(ruta):
    """La misma ruta o, si ya existe, terminada en -2, -3...

    Las copias para deshacer llevan la fecha hasta el segundo. En una carpeta
    pequena dos pasos caen en el mismo, y la segunda borraba la primera.
    """
    libre, numero = ruta, 2
    while libre.exists():
        libre = ruta.with_name("%s-%d%s" % (ruta.stem, numero, ruta.suffix))
        numero += 1
    return libre
