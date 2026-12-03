"""Construye la extensión de Chrome EntradasRM en dist/EntradasRM y la empaqueta en dist/EntradasRM-Chrome.zip.

Copia la lógica de la página desde android/app/src/main/assets/auto.js (la misma que usa la app
del móvil y la de Windows) dentro de content.js.
Uso:  python extension/construir.py
"""
import re
import shutil
import zipfile
from pathlib import Path

AQUI = Path(__file__).resolve().parent
AUTO = AQUI.parent / "android" / "app" / "src" / "main" / "assets" / "auto.js"
DIST = AQUI / "dist" / "EntradasRM"


def main():
    auto = AUTO.read_text(encoding="utf-8").strip()
    auto = re.sub(r"^\s*//.*\n", "", auto, flags=re.M).strip()  # sin los comentarios de cabecera
    if not auto.startswith("(function") or not auto.endswith(")"):
        raise SystemExit("auto.js no tiene el formato esperado: (function (cfg) { ... })")
    plantilla = (AQUI / "content.plantilla.js").read_text(encoding="utf-8")
    content = plantilla.replace("/*AUTO_JS*/", auto)

    if DIST.exists():
        shutil.rmtree(DIST)
    (DIST / "iconos").mkdir(parents=True)
    for f in ("manifest.json", "popup.html", "popup.js", "telegram.js", "fondo.js"):
        shutil.copy(AQUI / f, DIST / f)
    for f in (AQUI / "iconos").glob("*.png"):
        shutil.copy(f, DIST / "iconos" / f.name)
    (DIST / "content.js").write_text(content, encoding="utf-8")

    zip_path = DIST.parent / "EntradasRM-Chrome.zip"
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(DIST.rglob("*")):
            if f.is_file():
                z.write(f, Path("EntradasRM") / f.relative_to(DIST))
    print("Extensión lista:", zip_path)


if __name__ == "__main__":
    main()
