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
