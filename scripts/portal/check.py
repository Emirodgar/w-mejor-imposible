#!/usr/bin/env python3
"""Revisa las páginas generadas del portal: enlaces internos, JSON-LD, títulos, h1, hreflang e ids duplicados.

Uso:  python scripts/portal/check.py
Sale con código 1 si encuentra problemas.
"""
import functools
import json
import os
import re
import sys
from html.parser import HTMLParser

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build  # noqa: E402  (solo para leer PUBLISHED y la lista de páginas; no escribe nada)

SITE = build.SITE


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links, self.ids, self.h1, self.ld, self.alternates = [], [], 0, [], {}
        self.title, self.desc, self.lang, self.robots, self.canonical = '', '', '', '', ''
        self._in_title = self._in_ld = False
        self._buf = ''

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if 'id' in a:
            self.ids.append(a['id'])
        if tag == 'html':
            self.lang = a.get('lang', '')
        if tag == 'h1':
            self.h1 += 1
        if tag in ('a', 'link') and a.get('href'):
            if tag == 'link' and a.get('rel') == 'alternate' and a.get('hreflang'):
                self.alternates[a['hreflang']] = a['href']
            elif tag == 'link' and a.get('rel') == 'canonical':
                self.canonical = a['href']
            elif tag == 'a':
                self.links.append(a['href'])
        if tag in ('img', 'script', 'source') and a.get('src'):
            self.links.append(a['src'])
        if tag == 'link' and a.get('rel') in ('stylesheet', 'icon') and a.get('href'):
            self.links.append(a['href'])
        if tag == 'meta':
            if a.get('name') == 'description':
                self.desc = a.get('content', '')
            if a.get('name') == 'robots':
                self.robots = a.get('content', '')
        if tag == 'title':
            self._in_title = True
        if tag == 'script' and a.get('type') == 'application/ld+json':
            self._in_ld = True
            self._buf = ''

    def handle_endtag(self, tag):
        if tag == 'title':
            self._in_title = False
        if tag == 'script' and self._in_ld:
            self._in_ld = False
            self.ld.append(self._buf)

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        if self._in_ld:
            self._buf += data


def file_for(url):
    """Ruta de archivo para un enlace interno (None si es externo o de otro tipo)."""
    url = url.split('#')[0].split('?')[0]
    if not url.startswith('/'):
        return None
    p = os.path.join(ROOT, *url.strip('/').split('/'))
    if url.endswith('/') or os.path.isdir(p):
        return os.path.join(p, 'index.html')
    return p if os.path.splitext(p)[1] else p + '.html'


def check_atributos():
    """Valida el bloque "atributos" de las fichas contra data/portal/atributos.json."""
    out = []
    cat_ = build.ATR
    for ref, it in build.ITEMS.items():
        atr = it.get('atributos')
        if not atr:
            continue
        grupo = cat_['categorias'].get(it['categoria'])
        if not grupo:
            out.append(f'{ref}: la categoría {it["categoria"]} no tiene catálogo de atributos')
            continue
        defs = {d['clave']: d for d in cat_['grupos'][grupo]}
        for k, v in atr.items():
            d = defs.get(k)
            if not d:
                out.append(f'{ref}: atributo desconocido {k!r}')
                continue
            val = v.get('valor')
            if d['tipo'] == 'si_no' and val not in cat_['estados']:
                out.append(f'{ref}.{k}: valor {val!r} (debe ser si, no o sin_confirmar)')
            if d['tipo'] == 'numero' and not (isinstance(val, int) and val > 0):
                out.append(f'{ref}.{k}: valor {val!r} (debe ser un entero positivo)')
            if d['tipo'] == 'precio' and val != 'sin_confirmar' and not (
                    isinstance(val, dict) and set(val) <= {'desde', 'hasta'} and isinstance(val.get('desde'), int)
                    and val['desde'] > 0 and (val.get('hasta') is None or (isinstance(val['hasta'], int) and val['hasta'] > val['desde']))):
                out.append(f'{ref}.{k}: valor {val!r} (debe ser {{"desde": euros, "hasta"?: euros}} o sin_confirmar)')
            if d['tipo'] == 'texto' and not (isinstance(val, dict) and val.get('es')):
                out.append(f'{ref}.{k}: valor {val!r} (debe ser {{"es": ...}})')
            if v.get('verificacion') not in cat_['verificacion']:
                out.append(f'{ref}.{k}: verificacion {v.get("verificacion")!r}')
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(v.get('fecha', ''))):
                out.append(f'{ref}.{k}: fecha {v.get("fecha")!r} (AAAA-MM-DD)')
            # "sin_confirmar" no necesita fuente; cualquier dato afirmado, sí
            if val != 'sin_confirmar' and not str(v.get('fuente', '')).startswith('http'):
                out.append(f'{ref}.{k}: falta la fuente (URL)')
            if 'detalle' in v and not (isinstance(v['detalle'], dict) and v['detalle'].get('es')):
                out.append(f'{ref}.{k}: detalle debe ser {{"es": ...}}')
            extra = set(v) - {'valor', 'detalle', 'fuente', 'verificacion', 'fecha'}
            if extra:
                out.append(f'{ref}.{k}: campos desconocidos {sorted(extra)}')
    return out


def check_editorial():
    """Valida el bloque "editorial" («¿Es para ti?») de las fichas."""
    out = []
    es = lambda x: isinstance(x, dict) and bool(x.get('es'))
    for ref, it in build.ITEMS.items():
        for n, ed in enumerate(it.get('editorial', [])):
            tag = f'{ref}.editorial[{n}]'
            if build.ATR['categorias'].get(it['categoria']) not in build.ED['grupos']:
                out.append(f'{tag}: la categoría {it["categoria"]} no tiene textos en editorial.json')
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(ed.get('revisado', ''))):
                out.append(f'{tag}: revisado {ed.get("revisado")!r} (AAAA-MM-DD)')
            for k in ('para_quien', 'diferencia', 'epoca'):
                if k in ed and not es(ed[k]):
                    out.append(f'{tag}.{k}: debe ser {{"es": ...}}')
            if 'no_ideal' in ed and not (isinstance(ed['no_ideal'], list) and all(es(x) for x in ed['no_ideal'])):
                out.append(f'{tag}.no_ideal: debe ser una lista de {{"es": ...}}')
            for a in ed.get('alternativas', []):
                if a.get('ref') not in build.ITEMS or a.get('ref') == ref:
                    out.append(f'{tag}.alternativas: ref {a.get("ref")!r} no existe o es la propia ficha')
                if not es(a.get('motivo')):
                    out.append(f'{tag}.alternativas: falta motivo en {a.get("ref")!r}')
            if not all(str(x).startswith('http') for x in ed.get('fuentes', [])):
                out.append(f'{tag}.fuentes: deben ser URL')
            extra = set(ed) - {'revisado', 'para_quien', 'diferencia', 'no_ideal', 'epoca', 'alternativas', 'fuentes'}
            if extra:
                out.append(f'{tag}: campos desconocidos {sorted(extra)}')
    return out


def check_acceso():
    """Valida el bloque "acceso" («Cómo se accede») de las fichas."""
    out = []
    textos = set(build.AC['preguntas'])
    for ref, it in build.ITEMS.items():
        for n, ac in enumerate(it.get('acceso', [])):
            tag = f'{ref}.acceso[{n}]'
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(ac.get('revisado', ''))):
                out.append(f'{tag}: revisado {ac.get("revisado")!r} (AAAA-MM-DD)')
            if not any(k in ac for k in textos):
                out.append(f'{tag}: no responde a ninguna pregunta')
            for k in textos & set(ac):
                if not (isinstance(ac[k], dict) and ac[k].get('es')):
                    out.append(f'{tag}.{k}: debe ser {{"es": ...}}')
            if not ac.get('fuentes') or not all(str(x).startswith('http') for x in ac['fuentes']):
                out.append(f'{tag}.fuentes: hace falta al menos una URL')
            extra = set(ac) - textos - {'revisado', 'telefono', 'email', 'url_reserva', 'fuentes'}
            if extra:
                out.append(f'{tag}: campos desconocidos {sorted(extra)}')
    return out


def check_voces():
    """Valida el bloque "voces" («Lo cuenta quien lo conoce») de las fichas."""
    out = []
    es = lambda x: isinstance(x, dict) and bool(x.get('es'))
    for ref, it in build.ITEMS.items():
        for n, v in enumerate(it.get('voces', [])):
            tag = f'{ref}.voces[{n}]'
            if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(v.get('fecha', ''))):
                out.append(f'{tag}: fecha {v.get("fecha")!r} (AAAA-MM-DD)')
            if not str(v.get('nombre', '')).strip():
                out.append(f'{tag}: falta nombre')
            for k in ('cargo', 'texto'):
                if not es(v.get(k)):
                    out.append(f'{tag}.{k}: debe ser {{"es": ...}}')
            if v.get('relacion') not in build.VO['relacion']:
                out.append(f'{tag}.relacion: {v.get("relacion")!r} (propia | externa)')
            if v.get('relacion') == 'externa' and not v.get('organizacion'):
                out.append(f'{tag}: una voz externa necesita organizacion')
            if v.get('medio') not in build.VO['medio']:
                out.append(f'{tag}.medio: {v.get("medio")!r} ({" | ".join(build.VO["medio"])})')
            if 'entrevista' in v and not str(v['entrevista']).startswith('/'):
                out.append(f'{tag}.entrevista: debe ser una ruta del portal (/entrevistas/...)')
            extra = set(v) - {'fecha', 'nombre', 'cargo', 'organizacion', 'relacion', 'medio', 'texto', 'entrevista'}
            if extra:
                out.append(f'{tag}: campos desconocidos {sorted(extra)}')
    return out


def check_agencias():
    """Valida el bloque "agencias" («Quién vende aquí») de las fichas."""
    out = []
    fecha = lambda x: bool(re.fullmatch(r'\d{4}-\d{2}-\d{2}', str(x or '')))
    es = lambda x: isinstance(x, dict) and bool(x.get('es'))
    for ref, it in build.ITEMS.items():
        for n, a in enumerate(it.get('agencias', [])):
            tag = f'{ref}.agencias[{n}]'
            if not fecha(a.get('alta')):
                out.append(f'{tag}: alta {a.get("alta")!r} (AAAA-MM-DD)')
            if not str(a.get('nombre', '')).strip():
                out.append(f'{tag}: falta nombre')
            if a.get('tipo') not in build.AG['tipos']:
                out.append(f'{tag}.tipo: {a.get("tipo")!r} ({" | ".join(build.AG["tipos"])})')
            if not str(a.get('web', '')).startswith('https://'):
                out.append(f'{tag}.web: debe ser una url https')
            for k in ('oficina', 'nota'):
                if not es(a.get(k)):
                    out.append(f'{tag}.{k}: debe ser {{"es": ...}}')
            if 'desde' in a and not (isinstance(a['desde'], int) and 1800 < a['desde'] < 2100):
                out.append(f'{tag}.desde: {a["desde"]!r} (año)')
            if not a.get('fuentes'):
                out.append(f'{tag}: faltan fuentes')
            if 'baja' in a and (not fecha(a['baja']) or not es(a.get('motivo_baja'))):
                out.append(f'{tag}: una baja necesita fecha AAAA-MM-DD y motivo_baja {{"es": ...}}')
            extra = set(a) - {'alta', 'nombre', 'tipo', 'web', 'oficina', 'desde', 'nota', 'fuentes', 'baja', 'motivo_baja'}
            if extra:
                out.append(f'{tag}: campos desconocidos {sorted(extra)}')
    return out


@functools.lru_cache(maxsize=None)
def check_hoteles_ciudad():
    """Valida data/portal/hoteles-ciudad.json: nombres de Michelin, fichas, fuentes y enlaces {{Nombre}}."""
    out = []
    llaves = {h['nombre'] for h in build.load('michelin/llaves-2026.json')['hoteles']}
    for c in build.HC['ciudades']:
        nombres, grupos = {h['nombre'] for h in c['hoteles']}, {g['id'] for g in c['grupos']}
        for h in c['hoteles']:
            tag = f'hoteles-ciudad.{c["destino"]}.{h["nombre"]}'
            if not h.get('sin_llave') and h['nombre'] not in llaves:
                out.append(f'{tag}: no está en llaves-2026.json')
            if h.get('ref') and h['ref'] not in build.ITEMS:
                out.append(f'{tag}: ficha inexistente {h["ref"]}')
            if not h.get('ref') and not (h.get('fuentes') and (h.get('web_oficial') or h.get('web_alt'))):
                out.append(f'{tag}: faltan fuentes o enlace')
            if h['grupo'] not in grupos:
                out.append(f'{tag}: grupo {h["grupo"]!r} desconocido')
        for m in re.findall(r'\{\{(.+?)\}\}', json.dumps([c['resumen'], c['elegir'], c['faq']], ensure_ascii=False)):
            if m not in nombres:
                out.append(f'hoteles-ciudad.{c["destino"]}: enlace a {m!r}, que no está en la lista')
    return out


def ids_de(f):
    """Ids de una página; en caché, porque muchas páginas enlazan a las mismas anclas."""
    t = Page()
    t.feed(open(f, encoding='utf-8').read())
    return frozenset(t.ids)


def main():
    problems = check_atributos() + check_editorial() + check_acceso() + check_voces() + check_agencias() + check_hoteles_ciudad()
    pages = {}
    for lang in build.PUBLISHED:
        for path in build.PAGE_PATHS:
            rel = (build.prefix(lang) + path).strip('/')
            f = os.path.join(ROOT, *rel.split('/')) if rel else ROOT
            if path.endswith('/'):
                f = os.path.join(f, 'index.html')
            pages[(lang, path)] = f
    for c in build.HC['ciudades']:  # solo en español
        path = build.hc_path(c)
        build.ES_ONLY.add(path)
        pages[('es', path)] = os.path.join(ROOT, *path.strip('/').split('/'), 'index.html')
    for lang in build.PUBLISHED:
        for g in build.cargar_solo_idioma(lang):
            pages[(lang, g['ruta'])] = os.path.join(ROOT, lang, *g['ruta'].strip('/').split('/'), 'index.html')
    for (lang, path), f in pages.items():
        name = f'{lang}:{path}'
        if not os.path.exists(f):
            problems.append(f'{name}: no existe {os.path.relpath(f, ROOT)}')
            continue
        p = Page()
        p.feed(open(f, encoding='utf-8').read())
        if p.lang != lang:
            problems.append(f'{name}: lang="{p.lang}"')
        if p.h1 != 1:
            problems.append(f'{name}: {p.h1} etiquetas h1')
        if not 10 <= len(p.title) <= 70:
            problems.append(f'{name}: título de {len(p.title)} caracteres ({p.title!r})')
        if not 50 <= len(p.desc) <= 200:
            problems.append(f'{name}: descripción de {len(p.desc)} caracteres')
        dup = {i for i in p.ids if p.ids.count(i) > 1}
        if dup:
            problems.append(f'{name}: ids duplicados {sorted(dup)}')
        for raw in p.ld:
            try:
                json.loads(raw)
            except ValueError as ex:
                problems.append(f'{name}: JSON-LD inválido ({ex})')
        if (build.NOINDEX or path in build.NOINDEX_PATHS) != ('noindex' in p.robots):
            problems.append(f'{name}: robots={p.robots!r} no coincide con NOINDEX={build.NOINDEX}')
        want = {c: SITE + build.prefix(c) + path for c in build.idiomas_de(path)}
        if path not in build.SOLO_IDIOMA:
            want['x-default'] = SITE + path
        if p.alternates != want:
            problems.append(f'{name}: hreflang distinto del esperado')
        if p.canonical != SITE + build.prefix(lang) + path:
            problems.append(f'{name}: canonical {p.canonical}')
        for link in p.links:
            target = file_for(link)
            if target and not os.path.exists(target):
                problems.append(f'{name}: enlace roto {link}')
            if target and '#' in link:
                anchor = link.split('#')[1]
                if anchor and os.path.exists(target) and target.endswith('.html') and target != f:
                    if anchor not in ids_de(target):
                        problems.append(f'{name}: ancla inexistente {link}')
            if link.startswith('#') and len(link) > 1 and link[1:] not in p.ids:
                problems.append(f'{name}: ancla interna inexistente {link}')
    for p in problems:
        print('PROBLEMA', p)
    print(f'{len(pages)} páginas revisadas, {len(problems)} problemas')
    return 1 if problems else 0


if __name__ == '__main__':
    sys.exit(main())
