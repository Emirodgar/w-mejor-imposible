#!/usr/bin/env python3
"""Genera llms.txt, llms-full.txt y feed.xml (Atom).

  llms.txt       índice con una línea por página (front matter de blog/*.md, fichas de modelo y datos del portal).
  llms-full.txt  el contenido completo del portal y de los artículos Porsche en un solo archivo de texto, para
                 que un asistente de IA lo lea sin rastrear página a página.
  feed.xml       entradas con fecha real: artículos Porsche, guías de reserva y fichas de evento.

Uso:  python scripts/llms_y_feed.py [--sin-portal]

  --sin-portal   deja fuera el portal (rankings, planes, eventos, guías). Solo tiene sentido si vuelve a ser borrador.
"""
import datetime
import glob
import html
import json
import os
import re
import sys

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
SITE = 'https://mejorimposible.es'


def front(path):
    """Devuelve el front matter de un archivo como dict de cadenas (solo claves de primer nivel)."""
    txt = open(path, encoding='utf-8').read()
    m = re.match(r'---\r?\n(.*?)\r?\n---', txt, re.S)
    out = {}
    for line in (m.group(1).splitlines() if m else []):
        k = re.match(r'^([A-Za-z_]+):\s*(.*)$', line)
        if k:
            out[k.group(1)] = k.group(2).strip().strip('"\'')
    return out


def posts():
    rows = []
    for f in glob.glob(os.path.join(ROOT, 'blog', '*.md')):
        fm = front(f)
        if fm.get('feed') != '1' or not fm.get('permalink'):
            continue
        rows.append({'title': fm['title'], 'desc': fm.get('description', ''), 'date': fm.get('date', ''),
                     'url': f"{SITE}/{fm['permalink'].strip('/')}", 'tema': fm.get('folder', '')})
    return sorted(rows, key=lambda r: r['date'], reverse=True)


def models():
    rows = []
    for f in sorted(glob.glob(os.path.join(ROOT, 'porsche', 'modelos', '*.html'))):
        fm = front(f)
        rows.append({'title': fm.get('model_name', os.path.basename(f)[:-5]), 'desc': fm.get('description', ''),
                     'url': f"{SITE}/porsche/modelos/{os.path.basename(f)[:-5]}"})
    return rows


def dealers():
    return len(glob.glob(os.path.join(ROOT, 'porsche', 'concesionarios', '*.html')))


def llms(with_portal=True):
    ps, ms = posts(), models()
    out = ['# Mejor Imposible', '',
           '> Rankings independientes de lo mejor de España en hoteles, golf, restaurantes, bodegas, spas, casas, yates y motor, '
           'y una guía en español para comprar y mantener un Porsche en España (modelos, fiabilidad, costes, segunda mano, '
           'concesionarios, comparativas). Nadie paga por aparecer. Idioma principal: español.', '',
           '## Modelos Porsche']
    out += [f"- [{m['title']}]({m['url']}): {m['desc']}" for m in ms]
    out += ['', '## Guías y artículos']
    out += [f"- [{p['title']}]({p['url']}): {p['desc']}" for p in ps]
    out += ['', '## Guía Porsche (' + SITE + '/porsche/)',
            f'- [Concesionarios oficiales Porsche]({SITE}/porsche/concesionarios): {dealers()} centros con dirección, teléfono y valoración media en Google',
            f'- [Comparativas]({SITE}/porsche/comparativas): Porsche frente a sus rivales directos',
            f'- [Tendencias semanales]({SITE}/porsche/tendencias): resumen semanal de noticias sobre la marca']
    if with_portal:
        out += ['', '## Portal de rankings',
                f'- [Cómo elaboramos los rankings]({SITE}/metodologia/): criterios, fuentes y límites',
                f'- [Destinos]({SITE}/destinos/): rankings y planes por zona']
        for slug in sorted(os.listdir(os.path.join(ROOT, 'ranking'))):
            if os.path.isdir(os.path.join(ROOT, 'ranking', slug)):
                out.append(f'- [Ranking: {slug.replace("-", " ")}]({SITE}/ranking/{slug}/)')
        for slug in sorted(os.listdir(os.path.join(ROOT, 'planes'))):
            if os.path.isdir(os.path.join(ROOT, 'planes', slug)):
                out.append(f'- [Plan: {slug.replace("-", " ")}]({SITE}/planes/{slug}/)')
    if with_portal:
        import json
        ev = json.load(open(os.path.join(ROOT, 'data', 'portal', 'eventos.json'), encoding='utf-8'))['eventos']
        ev = [e for e in ev if e.get('publicar')]
        ev.sort(key=lambda e: e.get('inicio') or (e.get('mes_aprox') or '9999-12') + '-01')
        out += ['', '## Eventos de alto standing en España (calendario con ficha por evento)',
                f'- [Calendario de eventos]({SITE}/eventos/): fechas, lugar y novedades de cada evento']
        for e in ev:
            cuando = e.get('inicio') or e.get('mes_aprox') or ''
            out.append(f"- [{e['nombre']}]({SITE}/eventos/{e['id']}/): {e.get('resumen') or e['que_es']} ({cuando}; {e['lugar']})")
    if with_portal:
        gd = os.path.join(ROOT, 'data', 'portal', 'guias')
        if os.path.isdir(gd):
            import json as _json
            gs = [_json.load(open(os.path.join(gd, f), encoding='utf-8')) for f in sorted(os.listdir(gd)) if f.endswith('.json')]
            gs = [g for g in gs if g.get('publicar', True)]
            if gs:
                out += ['', '## Guías de reserva y precios (cómo reservar y cuánto cuesta, con fuente y fecha)', f'- [Todas las guías]({SITE}/guias/): índice']
                out += [f"- [{g['titulo']}]({SITE}/guias/{g['slug']}/): {g['resumen']}" for g in gs]
    out += ['', '## Contexto', '- Sitemap: ' + SITE + '/sitemap-portal.xml',
            '- Contenido completo en un solo archivo de texto: ' + SITE + '/llms-full.txt',
            '- Novedades (guías, eventos y artículos con fecha): ' + SITE + '/feed.xml',
            '- Traducciones del portal: /en/, /fr/, /de/, /it/, /pt/', '']
    return '\n'.join(out)


# ---------------------------------------------------------------- datos del portal
def _t(x):
    """Texto en español de un campo traducible ({"es": ...} o cadena)."""
    return x.get('es', '') if isinstance(x, dict) else (x or '')


def _jl(rel):
    with open(os.path.join(ROOT, 'data', 'portal', *rel.split('/')), encoding='utf-8') as f:
        return json.load(f)


def _guias():
    d = os.path.join(ROOT, 'data', 'portal', 'guias')
    gs = [_jl('guias/' + f) for f in sorted(os.listdir(d)) if f.endswith('.json')] if os.path.isdir(d) else []
    return [g for g in gs if g.get('publicar', True)]


def _eventos():
    ev = [x for x in _jl('eventos.json')['eventos'] if x.get('publicar')]
    ev.sort(key=lambda x: x.get('inicio') or (x.get('mes_aprox') or '9999-12') + '-01')
    return ev


# ---------------------------------------------------------------- llms-full.txt
FICHA = {'tipo': 'Tipo', 'puesto': 'Posición', 'referencia': 'Referencia', 'galardon': 'Galardón', 'estrellas': 'Michelin',
         'llaves': 'Llaves Michelin', 'chef': 'Chef', 'aforo': 'Aforo', 'denominacion': 'Denominación', 'arquitecto': 'Arquitecto',
         'hoyos': 'Hoyos', 'par': 'Par', 'anio': 'Año', 'costa': 'Costa', 'edificio': 'Edificio', 'longitud': 'Longitud',
         'base': 'Base', 'aoc': 'AOC', 'visitantes': 'Visitantes'}


def _cuando(x):
    if x.get('inicio'):
        return x['inicio'] if not x.get('fin') or x['fin'] == x['inicio'] else f"{x['inicio']} a {x['fin']}"
    return f"aprox. {x['mes_aprox']}" if x.get('mes_aprox') else 'fecha por anunciar'


def _full_metodologia():
    m = _jl('metodologia.json')
    out = ['## Metodología: cómo elaboramos los rankings', f'URL: {SITE}/metodologia/', '', _t(m['lead']), '']
    for s in m['secciones']:
        out += [f"### {_t(s['titulo'])}", ''] + [_t(p) + '\n' for p in s.get('parrafos', [])]
    return out


def _full_guias():
    out = ['## Guías de reserva y precios', '']
    for g in _guias():
        out += [f"### {g['titulo']}", f"URL: {SITE}/guias/{g['slug']}/", f"Actualizada: {g.get('actualizado', '')}", '', g['resumen'], '']
        if g.get('pasos'):
            out += ['#### Pasos', ''] + [f"{i}. {p['titulo']}. {p['texto']}" for i, p in enumerate(g['pasos'], 1)] + ['']
        pr = g.get('precios') or {}
        if pr.get('filas'):
            out += ['#### Precios y tarifas', '']
            if pr.get('nota'):
                out += [pr['nota'], '']
            for r in pr['filas']:
                out.append(f"- {r['concepto']}: {r['importe']} ({r['unidad']}; {r['temporada']}). Dato: {r['fecha_dato']}. Fuente: {r['fuente']} ({r['fuente_url']})")
            out.append('')
        if g.get('reservas'):
            out += ['#### Condiciones de reserva por sitio', '']
            for r in g['reservas']:
                partes = [f"{et}: {r[k]}" for k, et in (('como', 'Cómo reservar'), ('antelacion', 'Antelación'), ('politica', 'Política')) if r.get(k)]
                out.append(f"- {r['concepto']}. " + ' '.join(partes))
            out.append('')
        for key, title in (('consejos', 'Consejos'), ('errores_comunes', 'Errores comunes')):
            if g.get(key):
                out += [f'#### {title}', ''] + [f'- {c}' for c in g[key]] + ['']
        if g.get('faq'):
            out += ['#### Preguntas frecuentes', ''] + [f"- {f['p']}\n  {f['r']}" for f in g['faq']] + ['']
        if g.get('huecos'):
            out += ['#### Qué no hemos podido comprobar', ''] + [f'- {h}' for h in g['huecos']] + ['']
        if g.get('fuentes'):
            out += ['#### Fuentes', ''] + [f"- {f['nombre']}: {f['url']}" for f in g['fuentes']] + ['']
    return out


def _items():
    items = {}
    for p in glob.glob(os.path.join(ROOT, 'data', 'portal', 'items', '*', '*.json')):
        with open(p, encoding='utf-8') as f:
            it = json.load(f)
        items[it['id']] = it
    return items


def _full_rankings():
    cats, out = _jl('categorias.json'), ['## Rankings de lo mejor de España', '']
    items = _items()
    for cat, c in cats.items():
        rk = _jl(f'rankings/{cat}.json')
        out += [f"### {_t(c['titulo'])}", f'URL: {SITE}/ranking/{cat}/', f"Actualizado: {_t(rk['actualizado'])}",
                f"Cómo ordenamos: {_t(c['como_ordenamos'])}", '']
        for n, ref in enumerate(rk['items'], 1):
            it = items[ref]
            out += [f"#### {n}. {it['nombre']} ({it['lugar']})", f"URL: {SITE}/ranking/{ref}/", '', _t(it['por_que']), '']
            out += [_t(p) + '\n' for p in it.get('contexto', [])]
            ficha = '; '.join(f"{FICHA.get(k, k)}: {_t(v)}" for k, v in it.get('ficha', {}).items() if v not in ('', None))
            if ficha:
                out += [f'Ficha: {ficha}', '']
            if it.get('web_oficial'):
                out += [f"Web oficial: {it['web_oficial']}", '']
            if it.get('fuentes'):
                out += ['Fuentes: ' + ', '.join(it['fuentes']), '']
        otros = [(items[o['ref']]['nombre'] if o.get('ref') else o['nombre']) for o in rk.get('otros', [])]
        if otros:
            out += ['Otros lugares destacados fuera del top: ' + ', '.join(otros), '']
    return out


def _full_planes():
    out = ['## Planes completos', '']
    items = _items()

    def paso(s):
        it = items.get(s.get('ref'), {})
        nombre = _t(s.get('nombre')) or it.get('nombre', '')
        return f"- {s.get('tipo', '')}: {nombre}. {_t(s.get('por_que')) or _t(it.get('por_que'))}".rstrip()
    for f in sorted(os.listdir(os.path.join(ROOT, 'data', 'portal', 'planes'))):
        p = _jl('planes/' + f)
        out += [f"### {_t(p['titulo'])}", f"URL: {SITE}/planes/{p['slug']}/", f"{_t(p['meta'])}", '', _t(p['lead']), '']
        for d in p['dias']:
            out.append(f"#### {_t(d['titulo'])}")
            out += [paso(s) for s in d['pasos']]
            out.append('')
        if p.get('llegar'):
            nombres = [(_t(l.get('nombre')) or items.get(l.get('ref'), {}).get('nombre', '')) + (f" (a {l['min']} min)" if l.get('min') else '')
                       for l in p['llegar']]
            out += ['Cómo llegar: ' + '; '.join(n for n in nombres if n), '']
    return out


def _full_eventos():
    out = ['## Calendario de eventos de alto standing en España', f'URL: {SITE}/eventos/', '']
    for x in _eventos():
        out += [f"### {x['nombre']}", f"URL: {SITE}/eventos/{x['id']}/",
                f"Cuándo: {_cuando(x)}. Dónde: {x['lugar']}. Fechas: {'confirmadas' if x['confianza'] == 'alta' else 'por confirmar'}.", '',
                x.get('resumen') or x['que_es'], '']
        out += [p + '\n' for p in x.get('consiste', [])]
        datos = {k: v for k, v in (x.get('datos') or {}).items() if v}
        if datos:
            out += ['; '.join(f'{k}: {v}' for k, v in datos.items()), '']
        for f in x.get('faq', []):
            out += [f"- {f['p']}\n  {f['r']}"]
        if x.get('faq'):
            out.append('')
        for n in sorted(x.get('novedades', []), key=lambda n: n['fecha'], reverse=True):
            out.append(f"- Novedad ({n['fecha']}): {n['texto']}")
        out += ['', f"Fuente principal: {x['fuente_url']}", '']
    return out


def _limpia_md(txt):
    """Cuerpo de un artículo Jekyll en texto plano: sin front matter, sin Liquid, sin HTML (las tablas pasan a filas con '|')."""
    txt = re.sub(r'\A---\r?\n.*?\r?\n---\r?\n', '', txt, flags=re.S)
    txt = re.sub(r'\{%.*?%\}|\{\{.*?\}\}', '', txt, flags=re.S)
    txt = re.sub(r'<(script|style)[^>]*>.*?</\1>', '', txt, flags=re.S)
    txt = re.sub(r'</t[hd]>\s*', ' | ', txt)
    txt = re.sub(r'</(tr|p|li|h\d|div|section|figure|table)>|<br\s*/?>', '\n', txt)
    txt = html.unescape(re.sub(r'<[^>]+>', '', txt))
    txt = re.sub(r'[ \t]+\n', '\n', txt)
    txt = txt.replace('](/', f']({SITE}/')                       # enlaces relativos -> absolutos
    return re.sub(r'\n{3,}', '\n\n', txt).strip()


def _full_porsche():
    out = ['## Guía Porsche: artículos y fichas de modelo', f'URL: {SITE}/porsche/', '']
    for m in models():
        out += [f"### {m['title']}", f"URL: {m['url']}", '', m['desc'], '']
    for f in sorted(glob.glob(os.path.join(ROOT, 'blog', '*.md'))):
        fm = front(f)
        if fm.get('feed') != '1' or not fm.get('permalink'):
            continue
        body = _limpia_md(open(f, encoding='utf-8').read())
        body = re.sub(r'\A# .*\n+', '', body)                          # el H1 repite el título de arriba
        body = re.sub(r'^(#{1,4}) ', lambda m: '###' + m.group(1) + ' ', body, flags=re.M)   # cuelgan del título (###)
        out += [f"### {fm['title']}", f"URL: {SITE}/{fm['permalink'].strip('/')}", f"Publicado: {fm.get('date', '')}", '', body, '']
    return out


def llms_full(with_portal=True):
    out = ['# Mejor Imposible: contenido completo', '',
           '> Rankings independientes de lo mejor de España (hoteles, golf, restaurantes, bodegas, spas, casas, yates, motor, '
           'museos, vida nocturna, helicópteros) con guías de reserva y precios, calendario de eventos, planes completos y una guía '
           'en español para comprar y mantener un Porsche. Nadie paga por aparecer. Idioma principal: español.', '',
           f'Este archivo reúne el texto de las páginas en un solo documento. El índice con una línea por página está en {SITE}/llms.txt. '
           f'Cada apartado indica la URL de la página original; los precios y fechas son los de la fecha que consta en cada uno.', '']
    if with_portal:
        for fn in (_full_metodologia, _full_guias, _full_rankings, _full_planes, _full_eventos):
            out += fn() + ['']
    out += _full_porsche()
    return re.sub(r'\n{3,}', '\n\n', '\n'.join(out)).rstrip() + '\n'


# ---------------------------------------------------------------- feed.xml
def feed(with_portal=True):
    rows = [{'title': p['title'], 'desc': p['desc'], 'date': p['date'], 'url': p['url'], 'cat': 'Porsche'} for p in posts()]
    if with_portal:
        for g in _guias():
            rows.append({'title': g['titulo'], 'desc': g['resumen'], 'date': g.get('actualizado') or g.get('publicado') or '',
                         'url': f"{SITE}/guias/{g['slug']}/", 'cat': 'Guías de reserva y precios'})
        for x in _eventos():
            d = x.get('actualizado') or x.get('creado')
            if d:   # solo fichas con fecha real de alta o actualización
                rows.append({'title': x['nombre'], 'desc': x.get('resumen') or x['que_es'], 'date': d,
                             'url': f"{SITE}/eventos/{x['id']}/", 'cat': 'Eventos'})
    rows = sorted([r for r in rows if r['date']], key=lambda r: r['date'], reverse=True)
    upd = (rows[0]['date'] if rows else datetime.date.today().isoformat()) + 'T00:00:00Z'
    e = html.escape
    ents = ''.join(
        f"\n  <entry>\n    <title>{e(r['title'])}</title>\n    <link href=\"{r['url']}\"/>\n    <id>{r['url']}</id>\n"
        f"    <updated>{r['date']}T00:00:00Z</updated>\n    <category term=\"{e(r['cat'])}\"/>\n    <summary>{e(r['desc'])}</summary>\n"
        f"    <author><name>Emilio Rodríguez García</name><uri>https://emirodgar.com/emilio-rodriguez</uri></author>\n  </entry>" for r in rows)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<feed xmlns="http://www.w3.org/2005/Atom" xml:lang="es">\n'
            f'  <title>Mejor Imposible: novedades</title>\n  <subtitle>Guías de reserva y precios, eventos y artículos sobre Porsche en España</subtitle>\n'
            f'  <link href="{SITE}/feed.xml" rel="self"/>\n  <link href="{SITE}/"/>\n  <id>{SITE}/</id>\n'
            f'  <updated>{upd}</updated>{ents}\n</feed>\n')


def escribir_todo(with_portal=True):
    for name, content in (('llms.txt', llms(with_portal)), ('llms-full.txt', llms_full(with_portal)), ('feed.xml', feed(with_portal))):
        with open(os.path.join(ROOT, name), 'w', encoding='utf-8', newline='\n') as f:
            f.write(content)
        print('escrito', name, f'({len(content.encode("utf-8")) // 1024} KB)')


if __name__ == '__main__':
    escribir_todo('--sin-portal' not in sys.argv)
