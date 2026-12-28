"""Avisa a Bing y a los demás buscadores de IndexNow de las páginas que han cambiado.

Uso:  python scripts/indexnow.py [--desde COMMIT] [--enviar]
Sin --desde toma todo el sitemap; con él, solo las páginas del sitemap cuyo
HTML ha cambiado desde ese commit. Sin --enviar solo muestra la lista.
"""
import argparse
import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

HOST = "mejorimposible.es"
BASE = f"https://{HOST}/"
RAIZ = Path(__file__).resolve().parent.parent


def clave():
    # El protocolo exige un archivo público <clave>.txt cuyo contenido sea la propia clave.
    claves = [p.stem for p in RAIZ.glob("*.txt")
              if re.fullmatch(r"[0-9a-f]{32}", p.stem) and p.read_text().strip() == p.stem]
    if len(claves) != 1:
        sys.exit(f"Se esperaba un archivo de clave en la raíz y hay {len(claves)}")
    return claves[0]


def urls_sitemap():
    return re.findall(r"<loc>(.*?)</loc>", (RAIZ / "sitemap-portal.xml").read_text(encoding="utf-8"))


def urls_cambiadas(commit):
    salida = subprocess.run(
        ["git", "-c", "core.quotepath=off", "diff", "--name-only", "--no-renames", commit, "HEAD"],
        cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", check=True).stdout
    return {BASE + f[:-len("index.html")] for f in salida.splitlines()
            if f == "index.html" or f.endswith("/index.html")}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--desde", default="")
    ap.add_argument("--enviar", action="store_true")
    a = ap.parse_args()

    k = clave()
    urls = urls_sitemap()
    if a.desde:
        cambiadas = urls_cambiadas(a.desde)
        urls = [u for u in urls if u in cambiadas]
    print(f"{len(urls)} URL")
    print("\n".join(urls))
    if not urls or not a.enviar:
        return

    ubicacion = f"{BASE}{k}.txt"
    pide = urllib.request.Request(ubicacion, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(pide, timeout=20) as r:
        if r.read().decode().strip() != k:
            sys.exit("La clave publicada no coincide")
    datos = json.dumps({"host": HOST, "key": k, "keyLocation": ubicacion, "urlList": urls}).encode()
    envio = urllib.request.Request("https://api.indexnow.org/indexnow", data=datos,
                                   headers={"Content-Type": "application/json; charset=utf-8"})
    # Un 4xx/5xx lanza HTTPError y deja el workflow en rojo: la siguiente pasada reintenta esas URL.
    with urllib.request.urlopen(envio, timeout=30) as r:
        print("IndexNow responde", r.status)


if __name__ == "__main__":
    main()
