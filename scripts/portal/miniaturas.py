#!/usr/bin/env python3
"""Crea las miniaturas de los listados a partir de las fotos de img/portal/.

Uso:  python scripts/portal/miniaturas.py [categoria/slug ...] [--force]

De cada img/portal/<categoria>/<slug>.jpg sale img/portal/mini/<categoria>/<slug>.webp (480x320, recorte centrado).
Sin argumentos crea solo las que faltan; con categoria/slug o --force las rehace (hace falta si se cambia
una foto a mano: photos.py e ingest_photos.py ya la rehacen solos).
"""
import glob
import os
import sys

from PIL import Image, ImageOps

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
BASE = os.path.join(ROOT, 'img', 'portal')
SIZE = (480, 320)


def crear(ref):
    """Crea (o rehace) la miniatura de 'categoria/slug'."""
    dest = os.path.join(BASE, 'mini', *ref.split('/')) + '.webp'
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with Image.open(os.path.join(BASE, *ref.split('/')) + '.jpg') as im:
        ImageOps.fit(im.convert('RGB'), SIZE, Image.LANCZOS).save(dest, 'WEBP', quality=74, method=6)


def main():
    force = '--force' in sys.argv
    only = [a for a in sys.argv[1:] if not a.startswith('--')]
    n = 0
    for f in sorted(glob.glob(os.path.join(BASE, '*', '*.jpg'))):
        ref = os.path.relpath(f, BASE).replace(os.sep, '/')[:-4]
        if only and ref not in only:
            continue
        if only or force or not os.path.exists(os.path.join(BASE, 'mini', *ref.split('/')) + '.webp'):
            crear(ref)
            n += 1
    print(f'{n} miniaturas creadas')


if __name__ == '__main__':
    main()
