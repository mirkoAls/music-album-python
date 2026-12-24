# Genera MUSICA.exe en la raiz del proyecto. Se lanza desde ahi:
#   .venv\Scripts\pyinstaller scripts\MUSICA.spec --noconfirm --distpath . --workpath cache\pyinstaller
from pathlib import Path

RAIZ = Path(SPECPATH).parent

a = Analysis(
    [str(RAIZ / "ventana.py")],
    pathex=[str(RAIZ)],
    datas=[(str(RAIZ / "bin" / "fpcalc.exe"), "bin"),
           (str(RAIZ / "scripts" / "MUSICA.ico"), "scripts")],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, name="MUSICA", console=False,
          icon=str(RAIZ / "scripts" / "MUSICA.ico"), upx=False)
