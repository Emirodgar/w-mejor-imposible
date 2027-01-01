#!/usr/bin/env python3
"""Genera las páginas del portal (home, rankings, planes y directorio) en todos los idiomas publicados.

Uso:  python scripts/portal/build.py

Datos (un archivo por elemento, con referencias cruzadas por id "categoria/slug"):
  data/portal/categorias.json          metadatos de cada ranking
  data/portal/items/<cat>/<slug>.json  un lugar (campo, restaurante...)
  data/portal/rankings/<cat>.json      orden del ranking (lista de ids)
  data/portal/planes/<slug>.json       un plan completo; sus pasos apuntan a ítems por id
  data/portal/fotos-cerca.json         fotos de los sitios sin ficha que salen en "Lo mejor cerca" (img/portal/cerca/)
  data/portal/aeropuertos.json         aeropuertos con coordenadas ("Lo mejor cerca" se calcula con ellas)
Las coordenadas se obtienen con scripts/portal/geocode.py; "Lo mejor cerca" (hotel, restaurante, golf, aeropuerto)
se calcula por distancia a partir de ellas, salvo que el ítem lo fije a mano en "cerca".

Idiomas:
  - Los textos van en español en los datos ({"es": "..."} o cadenas sueltas).
  - data/portal/i18n/ui.json        textos de la interfaz en los 6 idiomas (clave -> {es, en, fr, de, pt, it}).
  - data/portal/i18n/<idioma>.json  traducción del contenido: {"texto en español": "traducción"}.
  - PUBLISHED (abajo) lista los idiomas que se generan. Lo que no está traducido se oculta en ese idioma (ok_tr):
    el bloque de la ficha o del evento no sale, y una guía incompleta redirige a la versión en español. El script
    avisa y escribe las que faltan en data/portal/i18n/_pendiente-<idioma>.json; al traducirlas vuelven a salir.
  - es vive en la raíz; el resto bajo /<idioma>/. Cada página lleva canonical, hreflang y x-default.
  - También se genera sitemap-portal.xml (con alternativas por idioma), referenciado desde robots.txt.
  - HOME y NOINDEX controlan la ruta de la home y si las páginas llevan noindex (borrador).
"""
import datetime
import html
import json
import math
import os
import re
import unicodedata

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA = os.path.join(ROOT, 'data', 'portal')
SITE = 'https://mejorimposible.es'
HOME = '/'                 # la portada del portal vive en la raíz
NOINDEX = False            # True mantiene el portal como borrador (noindex)
NOINDEX_PATHS = {'/buscar/', '/mi-viaje/'}  # herramientas sin contenido propio: noindex, follow y fuera del sitemap
LANGS = [('es', 'ES'), ('en', 'EN'), ('fr', 'FR'), ('de', 'DE'), ('pt', 'PT'), ('it', 'IT')]
PUBLISHED = ['es', 'en', 'fr', 'de', 'pt', 'it']   # idiomas que se generan y aparecen en el selector
LANG = 'es'

ZONE_KEYS = ['todas', 'andalucia', 'cataluna', 'baleares', 'canarias', 'resto']
TONES = ['', ' t3', '', ' t3', '']
STRIP_TONES = ['', ' t2', ' t3', ' t4', '']
LABEL_TIPO = {'Hotel': 'hotel', 'Restaurante': 'restaurante', 'Golf': 'golf', 'Aeropuerto': 'aeropuerto',
              'Spa': 'spa', 'Puerto': 'puerto', 'Bodega': 'bodega'}
CAT_SCHEMA = {'golf': 'GolfCourse', 'restaurantes': 'Restaurant', 'hoteles-de-lujo': 'Hotel',
              'bodegas': 'Winery', 'spas': 'DaySpa', 'vida-nocturna': 'NightClub', 'bares-de-cocteleria': 'BarOrPub', 'alojamientos-historicos': 'Hotel', 'museos': 'Museum', 'helicopteros': 'Organization'}
HOME_STRIPS = [('hoteles-de-lujo', 'hoteles', 'r-hoteles'), ('golf', 'golf', 'r-golf'),
               ('restaurantes', 'restaurantes', 'r-mesas'), ('casas-de-lujo', 'casas', 'r-casas')]
HOME_CHIPS = ['hoteles-de-lujo', 'golf', 'restaurantes', 'casas-de-lujo', 'compras-de-lujo', 'bodegas', 'spas', 'yates-y-calas', 'motor', 'vida-nocturna', 'bares-de-cocteleria', 'alojamientos-historicos', 'helicopteros', 'museos']


def e(s):
    return html.escape(str(s), quote=True)


def load(rel):
    with open(os.path.join(DATA, *rel.split('/')), encoding='utf-8') as f:
        return json.load(f)


def exists(rel):
    return os.path.exists(os.path.join(DATA, *rel.split('/')))


# ---------------- Idiomas ----------------
UI = load('i18n/ui.json')
TEXT = {c: (load(f'i18n/{c}.json') if exists(f'i18n/{c}.json') else {}) for c, _ in LANGS if c != 'es'}
MISSING = {c: set() for c, _ in LANGS}


def ui(key, **kw):
    s = UI[key][LANG]
    return s.format(**kw) if kw else s


def tr(es):
    """Traduce una cadena en español al idioma actual; anota las que faltan."""
    if LANG == 'es' or not es:
        return es
    v = TEXT[LANG].get(es)
    if v is None:
        MISSING[LANG].add(es)
        return es
    return v


def ok_tr(x):
    """¿Se puede publicar este texto en el idioma actual? Si falta la traducción lo anota y devuelve False:
    lo no traducido se oculta en vez de salir en español. En cuanto se traduce, vuelve a salir solo."""
    if LANG == 'es' or not x:
        return True
    if isinstance(x, dict):
        if LANG in x:
            return True
        x = x.get('es', '')
    if x in TEXT[LANG]:
        return True
    MISSING[LANG].add(x)
    return False


def si_tr(x):
    """El texto en el idioma actual, o cadena vacía si no está traducido."""
    return t(x) if ok_tr(x) else ''


def t(x):
    """Texto traducible: {"es": ...} (o {"es": ..., "en": ...}) o cadena suelta -> cadena en el idioma actual."""
    if isinstance(x, dict):
        return x[LANG] if LANG in x else tr(x.get('es', ''))
    return tr(x)


def prefix(lang):
    return '' if lang == 'es' else f'/{lang}'


def u(path):
    """Enlace interno en el idioma actual. Las anclas no cambian."""
    if not path.startswith('/'):
        return path
    return prefix(LANG) + path


def write(path, content):
    if path.endswith('/'):
        path += 'index.html'
    full = os.path.join(ROOT, *(prefix(LANG) + path).strip('/').split('/'))
    os.makedirs(os.path.dirname(full), exist_ok=True)
    with open(full, 'w', encoding='utf-8', newline='\n') as f:
        f.write(content)


CATS = load('categorias.json')
ITEMS = {}
for _cat in os.listdir(os.path.join(DATA, 'items')):
    for _fn in os.listdir(os.path.join(DATA, 'items', _cat)):
        _item = load(f'items/{_cat}/{_fn}')
        ITEMS[_item['id']] = _item
PAGES = []  # rutas (en español) de las páginas generadas, para el sitemap
USED = []   # ítems cuya foto se muestra en la página en curso (para la sección de créditos)


def mini(item):
    """Ruta de la miniatura de la foto (miniaturas.py); si aún no existe, la foto entera; vacía si no tiene foto."""
    src = ((item or {}).get('foto_real') or {}).get('archivo', '')
    m = re.sub(r'^/img/portal/(.+)\.jpg$', r'/img/portal/mini/\1.webp', src)
    return m if m and os.path.exists(os.path.join(ROOT, *m.strip('/').split('/'))) else src


def photo_img(item, eager=False, cls='', alt=None, small=False):
    """Etiqueta <img> de la foto real del ítem (vacía si no tiene) y la anota para los créditos."""
    fr = (item or {}).get('foto_real')
    if not fr:
        return ''
    if item not in USED:
        USED.append(item)
    alt_txt = e(item["nombre"]) + (", " + e(item["lugar"]) if item["lugar"] else "") if alt is None else alt
    return (f'<img{f" class={chr(34)}{cls}{chr(34)}" if cls else ""} src="{e(mini(item) if small else fr["archivo"])}" alt="{alt_txt}" '
            f'{"" if eager else "loading=" + chr(34) + "lazy" + chr(34) + " "}decoding="async">')


def thumb(item):
    """Miniatura de una fila de listado (nada si no hay foto: mejor que un recuadro gris)."""
    img = photo_img(item, alt='', small=True)  # alt vacío: el nombre va al lado
    return f'<span class="thumb">{img}</span>' if img else ''


def ph_box(item, extra=''):
    """Recuadro de foto: con la foto real si existe; si no, un bloque neutro sin texto."""
    img = photo_img(item)
    cls = ' '.join(x for x in ('ph', extra.strip(), 'has-img' if img else '') if x)
    return f'<div class="{cls}"{"" if img else " aria-hidden=" + chr(34) + "true" + chr(34)}>{img}</div>'


def credits_html():
    """Sección de créditos de las fotos usadas en la página; vacía la lista."""
    if not USED:
        return ''
    lis = ''
    for it in sorted(USED, key=lambda x: x['nombre']):
        fr = it['foto_real']
        if fr.get('autor') == 'Unsplash':
            lis += f'\n            <li>{e(it["nombre"])}: <a href="https://unsplash.com/license" rel="noopener">Unsplash</a></li>'
            continue
        if fr.get('origen') == 'propia':
            src = ''
            if fr.get('fuente'):  # mención de la web de la que sale la foto
                host = re.sub(r'^https?://(www\.)?', '', fr['fuente']).split('/')[0]
                src = f' · <a href="{e(fr["fuente"])}" rel="noopener">{e(host)}</a>'
            lis += f'\n            <li>{e(it["nombre"])}: © {e(fr.get("autor") or "Mejor Imposible")}{src}</li>'
            continue
        author = e(fr.get('autor') or 'Wikimedia Commons')
        lic = f'<a href="{e(fr["licencia_url"])}" rel="noopener">{e(fr["licencia"])}</a>' if fr.get('licencia_url') else e(fr['licencia'])
        lis += (f'\n            <li>{e(it["nombre"])}: <a href="{e(fr["fuente"])}" rel="noopener">{author}</a> · {lic}'
                f' · Wikimedia Commons</li>')
    USED.clear()
    return (f'\n<section class="wrap credits" aria-label="{e(ui("credits.h"))}">\n    <details>\n        <summary>{e(ui("credits.h"))}</summary>'
            f'\n        <ul>{lis}\n        </ul>\n    </details>\n</section>\n')


def item_url(ref):
    cat, slug = ref.split('/')
    return u(f'/ranking/{cat}/{slug}/')


def ent_id(ref):
    """@id persistente de la entidad de una ficha: el mismo en todos los idiomas y en todas las páginas que la citan
    (rankings, listas, destinos, intereses, planes), para que se lea como un único establecimiento."""
    cat, slug = ref.split('/')
    return f'{SITE}/ranking/{cat}/{slug}/#entity'


def ent_type(it):
    return it.get('schema') or SCHEMA_OF.get(it['categoria'], 'Place')


def list_entry(n, it):
    """ListItem que apunta a la ficha (url) y a su entidad (@id), sin repetir sus datos."""
    return {"@type": "ListItem", "position": n, "url": SITE + item_url(it['id']), "name": it['nombre'],
            "item": {"@type": ent_type(it), "@id": ent_id(it['id']), "name": it['nombre']}}


# ---------------- Plantilla común ----------------
def idiomas_de(path):
    """Idiomas en los que existe una página: todos los publicados, salvo las que solo están en español y las guías sin traducir."""
    if path in SOLO_IDIOMA:
        return [SOLO_IDIOMA[path]]
    if path in ES_ONLY:
        return ['es']
    return [c for c in PUBLISHED if c == 'es' or path not in guias_ocultas(c)]


def lang_html(path):
    # Dic-2026: las páginas en español no enlazan a las traducciones (foco de rastreo e indexación en es).
    # Las traducciones siguen publicadas, con hreflang en <head> y su selector enlazando de vuelta a es.
    if LANG == 'es' or path in SOLO_IDIOMA:
        return ''
    out = []
    for c, n in LANGS:
        if c not in idiomas_de(path):
            continue
        cur = ' aria-current="true"' if c == LANG else ''
        out.append(f'        <a href="{prefix(c)}{path}" hreflang="{c}" lang="{c}"{cur}>{n}</a>')
    return '\n'.join(out)


def head_links(path):
    out = [f'    <link rel="canonical" href="{SITE}{prefix(LANG)}{path}">']
    for c in idiomas_de(path):
        out.append(f'    <link rel="alternate" hreflang="{c}" href="{SITE}{prefix(c)}{path}">')
    if path not in SOLO_IDIOMA:
        out.append(f'    <link rel="alternate" hreflang="x-default" href="{SITE}{path}">')
    return '\n'.join(out)


HEAD = '''<!DOCTYPE html>
<html lang="@@L@@">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>@@TITLE@@</title>
    <meta name="description" content="@@DESC@@">
@@ROBOTS@@
@@LINKS@@
    <link rel="icon" type="image/svg+xml" href="/assets/favicon.svg">
    <link rel="preconnect" href="https://fonts.googleapis.com">
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
    <link href="https://fonts.googleapis.com/css2?family=Cormorant+Garamond:ital,wght@0,400;0,500;1,400&family=Inter:wght@400;500&display=swap" rel="stylesheet">
    <link rel="stylesheet" href="/assets/portal.css">
@@LD@@
</head>
<body>

<header class="wrap site-header">
    <a class="brand" href="@@HOME@@">mejor imposible</a>
    <nav class="main-nav" aria-label="@@ARIA_MAIN@@">
        <a href="@@HOME@@#rankings">@@N_RANK@@</a>
        <a href="@@HOME@@#planes">@@N_PLANS@@</a>
        <a href="@@DEST@@">@@N_DEST@@</a>
        <a href="@@SEARCH@@">@@N_SEARCH@@</a>
        <a href="@@TRIP@@">@@N_TRIP@@<span class="trip-count" hidden></span></a>
    </nav>
    <div class="lang" aria-label="@@ARIA_LANG@@">
@@LANG@@
    </div>
</header>
'''

FOOT = '''
<footer class="site-footer">
    <div class="wrap">
        <a class="brand" href="@@HOME@@">mejor imposible</a>
        <nav class="footer-links" aria-label="@@ARIA_FOOT@@">
            <a href="@@METHOD@@">@@N_METHOD@@</a>
            <a href="@@EVENTS@@">@@N_EVENTS@@</a>
@@GUIDES@@            <a href="@@CHANGES@@">@@N_CHANGES@@</a>@@FOOT_ES@@
        </nav>
    </div>
    <p class="wrap footer-author">@@AUTHOR@@</p>
</footer>
'''

SCRIPT = '''
<script>
(function () {
    var buttons = document.querySelectorAll('[data-filter]');
    var tops = document.querySelectorAll('.top-item');
    var rests = document.querySelectorAll('.compact-list li');
    var restSection = document.getElementById('rest');
    var emptyTop = document.getElementById('empty-top');
    function apply(zone) {
        var shownTop = 0, shownRest = 0;
        tops.forEach(function (el) { var on = zone === 'todas' || el.dataset.zone === zone; el.hidden = !on; if (on) shownTop++; });
        rests.forEach(function (el) { var on = zone === 'todas' || el.dataset.zone === zone; el.hidden = !on; if (on) shownRest++; });
        restSection.hidden = shownRest === 0;
        emptyTop.hidden = shownTop !== 0;
        buttons.forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.filter === zone)); });
    }
    buttons.forEach(function (b) { b.addEventListener('click', function () { apply(b.dataset.filter); }); });
    var z = new URLSearchParams(location.search).get('zona');
    if (z && document.querySelector('[data-filter="' + z + '"]')) apply(z);
    if (location.hash) {
        var target = document.getElementById(location.hash.slice(1));
        if (target && target.hidden) apply('todas');
        if (target) target.scrollIntoView();
    }
})();
</script>'''


def crumbs(items):
    lis = ''.join(f'<li><a href="{u_}">{e(n)}</a></li>' if u_ else f'<li aria-current="page">{e(n)}</li>' for n, u_ in items)
    return f'<nav class="wrap crumbs" aria-label="{e(ui("aria.crumbs"))}"><ol>{lis}</ol></nav>'


def bc_ld(items):
    return {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, **({"item": SITE + u_} if u_ else {})}
        for i, (n, u_) in enumerate(items)]}


def fit_place(node):
    """schema.org no admite 'award' en un Place a secas: ahí los premios pasan a additionalProperty."""
    if node.get("@type") == "Place" and node.get("award"):
        node.setdefault("additionalProperty", []).extend(
            {"@type": "PropertyValue", "name": "Award", "value": a} for a in node.pop("award"))
    return node


def geo_into(node, c):
    """Coordenadas en un nodo schema.org: 'geo' en lugares y negocios; en una Organization va dentro de 'location' (Place)."""
    gc = {"@type": "GeoCoordinates", "latitude": c[0], "longitude": c[1]}
    if node.get("@type") == "Organization":
        node["location"] = {"@type": "Place", "geo": gc}
    else:
        node["geo"] = gc


ORG_ID = SITE + '/#organization'
SITE_ID = SITE + '/#website'
# Perfiles oficiales de la marca (LinkedIn, Instagram, Wikidata...). Añadirlos aquí los emite en sameAs.
SAME_AS = []
# Entidad del autor: su ficha completa vive solo en emirodgar.com. Aquí solo se referencia (no añadir cargo, sameAs, etc.).
PERSON_ID = 'https://emirodgar.com/#person'
PERSON = {"@type": "Person", "@id": PERSON_ID, "name": "Emilio Rodríguez García", "alternateName": "Emirodgar",
          "url": "https://emirodgar.com/emilio-rodriguez", "image": "https://emirodgar.com/assets/images/emirodgar.jpg"}


def entity_nodes():
    """Sitio web, autor y organización en un único @graph: se emite en todas las páginas para que los @id se resuelvan."""
    org = {"@type": "Organization", "@id": ORG_ID, "name": "Mejor Imposible", "url": SITE + '/',
           "logo": {"@type": "ImageObject", "url": SITE + '/img/logo_mi_transparent.png'}, "founder": {"@id": PERSON_ID}}
    if SAME_AS:
        org["sameAs"] = SAME_AS
    site = {"@type": "WebSite", "@id": SITE_ID, "url": SITE + prefix(LANG) + '/', "name": "Mejor Imposible",
            "description": ui('home.desc'), "inLanguage": LANG,
            "creator": {"@id": PERSON_ID}, "publisher": {"@id": ORG_ID}}
    return [{"@graph": [site, dict(PERSON), org]}]


def webpage(kind, path, name, desc, **extra):
    """Nodo WebPage (o subtipo) de la página, enlazado al sitio y a la organización."""
    return {"@type": kind, "@id": SITE + u(path) + '#webpage', "url": SITE + u(path), "name": name,
            "description": desc, "inLanguage": LANG, "isPartOf": {"@id": SITE_ID}, "publisher": {"@id": ORG_ID},
            "author": {"@id": PERSON_ID}, "dateModified": datetime.date.today().isoformat(), **extra}


def ld(*objs):
    return '\n'.join('    <script type="application/ld+json">\n' + json.dumps(
        {"@context": "https://schema.org", **o}, ensure_ascii=False, indent=4) + '\n    </script>' for o in objs)


# Secciones que solo existen en español: se enlazan desde el pie y la portada de las páginas en español.
SECCIONES_ES = [
    ('/listas/', 'Listas', 'Hoteles que admiten a tu perro, restaurantes con reservado o menús por precio: elige según lo que necesitas.'),
    ('/marcas/', 'Marcas', 'Dónde están las boutiques y los distribuidores oficiales de las grandes marcas, ciudad por ciudad.'),
    ('/observatorio/', 'Observatorio', 'Cuánto cuesta el lujo en España y qué destinos concentran más oferta, en cifras.'),
]


def foot_es():
    if LANG != 'es':
        return ''
    return ''.join(f'\n            <a href="{ruta}">{e(nombre)}</a>' for ruta, nombre, _ in SECCIONES_ES)


def secciones_home():
    if LANG != 'es':
        return ''
    cards = ''.join(f'\n            <a href="{ruta}"><span class="ititle">{e(nombre)}</span><span class="itxt">{e(txt)}</span></a>'
                    for ruta, nombre, txt in SECCIONES_ES)
    return f'''
    <section class="wrap interests" aria-labelledby="secciones-h">
        <h2 id="secciones-h">Para decidir con datos</h2>
        <p class="lead">Listas según lo que buscas, tiendas oficiales y precios comparados.</p>
        <div class="interest-grid">{cards}
        </div>
    </section>
'''


def page(path, title, desc, lds, body):
    """path: ruta de la página en español (con barra inicial); sirve para canonical, hreflang y selector de idioma."""
    if path not in PAGES and path not in NOINDEX_PATHS and path not in SOLO_IDIOMA:
        PAGES.append(path)
    if len(title) > 65:  # los títulos largos pierden la marca para no cortarse en los resultados
        title = title.replace(' · Mejor Imposible', '')
    robots = ('    <!-- Borrador del nuevo portal: no indexar hasta sustituir a index.html -->\n'
              '    <meta name="robots" content="noindex, nofollow">') if NOINDEX else (
        '    <meta name="robots" content="noindex, follow">' if path in NOINDEX_PATHS else '')
    rep = {'@@L@@': LANG, '@@TITLE@@': e(title), '@@DESC@@': e(desc), '@@ROBOTS@@': robots, '@@LINKS@@': head_links(path),
           '@@LD@@': ld(*lds, *entity_nodes()), '@@HOME@@': u(HOME), '@@DEST@@': u('/destinos/'), '@@SEARCH@@': u('/buscar/'), '@@TRIP@@': u('/mi-viaje/'), '@@N_TRIP@@': e(ui('nav.trip')), '@@N_SEARCH@@': e(ui('nav.search')), '@@METHOD@@': u('/metodologia/'), '@@CHANGES@@': u('/novedades/'), '@@EVENTS@@': u('/eventos/'), '@@N_EVENTS@@': e(ui('nav.events')), '@@GUIDES@@': f'            <a href="{u("/guias/")}">{e(ui("nav.guides"))}</a>\n' if cargar_guias() else '', '@@N_CHANGES@@': e(ui('nav.changes')),
           '@@ARIA_MAIN@@': e(ui('aria.main')), '@@ARIA_LANG@@': e(ui('aria.lang')), '@@ARIA_FOOT@@': e(ui('aria.footer')),
           '@@N_RANK@@': e(ui('nav.rankings')), '@@N_PLANS@@': e(ui('nav.plans')), '@@N_DEST@@': e(ui('nav.destinations')),
           '@@FOOT_ES@@': foot_es(), '@@AUTHOR@@': ui('foot.author'), '@@N_METHOD@@': e(ui('nav.method')), '@@LANG@@': lang_html(path)}
    if LANG != 'es':  # párrafos que se quedan vacíos porque su texto aún no está traducido
        body = re.sub(r'\n *<p(?: class="(?:lead-text|why|muted|itxt)")?></p>', '', body)
    h, f = HEAD, FOOT
    for k, v in rep.items():
        h, f = h.replace(k, v), f.replace(k, v)
    f = f.replace('</footer>', credits_html() + '</footer>')  # los créditos de las fotos van dentro del pie
    return h + body + f + (SCRIPT if 'data-zone' in body else '') + '\n<script src="/assets/viaje.js" defer></script>\n</body>\n</html>\n'


# ---------------- Rankings ----------------
def fval(v):
    """Valor de ficha: números con coma decimal en español, punto en otros idiomas; textos traducidos."""
    if isinstance(v, str):
        if re.fullmatch(r'\d+,\d+', v):
            return v if LANG == 'es' else v.replace(',', '.')
        return tr(v)
    return v


def spec_text(cat, ficha):
    """Compone la línea de ficha; omite las partes cuyo dato falte."""
    parts = []
    for tpl in CATS[cat]['ficha']:
        fields = re.findall(r'\{(\w+)\}', tpl)
        if all(f in ficha for f in fields):
            parts.append(tr(tpl).format(**{f: fval(ficha[f]) for f in fields}))
        elif not fields:
            parts.append(tr(tpl))
    return ' · '.join(parts)


def item_extra(cat, f):
    """Propiedades schema.org (premios y datos de ficha) de un lugar, a partir de su ficha."""
    awards, props = [], []

    def prop(name, v, unit=None):
        p = {"@type": "PropertyValue", "name": name, "value": v}
        if unit:
            p["unitCode"] = unit
        props.append(p)

    if f.get('estrellas'):
        awards.append(f"Michelin: {fval(f['estrellas'])}")
    if f.get('llaves'):
        awards.append(f"Michelin: {fval(f['llaves'])}")
    for k in ('galardon', 'puesto'):
        if f.get(k):
            awards.append(fval(f[k]))
    if f.get('hoyos'):
        prop('Holes', f['hoyos'])
    if f.get('par'):
        prop('Par', f['par'])
    if f.get('arquitecto'):
        prop('Architect', f['arquitecto'])
    if f.get('denominacion'):
        prop('Appellation', f['denominacion'])
    if f.get('anio'):
        prop('Year opened', f['anio'])
    if f.get('longitud'):
        prop('Track length', float(str(f['longitud']).replace(',', '.')), 'KMT')
    if f.get('tipo'):
        prop('Type', fval(f['tipo']))
    out = {}
    if awards:
        out["award"] = awards
    if props:
        out["additionalProperty"] = props
    if f.get('chef'):
        out["employee"] = {"@type": "Person", "name": f['chef'], "jobTitle": "Chef"}
    return out


ATR = load('atributos.json')  # catálogo de datos comprobables de las fichas (de momento solo en español)
LODGING = {'Hotel', 'Resort', 'LodgingBusiness', 'BedAndBreakfast', 'Hostel', 'Motel'}


def atr_valor(d, v):
    """Texto de la respuesta de un atributo (sin el detalle)."""
    if d['tipo'] == 'si_no':
        return ATR['estados'][v['valor']]
    if d['tipo'] == 'numero':
        return str(v['valor'])
    if d['tipo'] == 'precio':
        if v['valor'] == 'sin_confirmar':
            return ATR['estados']['sin_confirmar']
        p, tx = v['valor'], ATR['textos']
        f = lambda n: f'{n:,}'.replace(',', '.')
        return tx['precio_rango'].format(d=f(p['desde']), h=f(p['hasta'])) if p.get('hasta') else tx['precio_uno'].format(d=f(p['desde']))
    return t(v['valor'])


def pie_fuentes(vals, metodo):
    """Pie de una tabla de atributos: cada dominio citado una vez y la fecha una sola vez si todas coinciden."""
    tx, fuentes, origen = ATR['textos'], {}, {}  # (dominio, verificación) -> fechas
    for v in vals:
        dom = dominio_corto(v['fuente']) if v.get('fuente') else ''
        if dom:
            origen.setdefault(dom, re.match(r'https?://[^/]+', v['fuente']).group(0) + '/')
        if dom or v['verificacion'] != 'publica':
            fuentes.setdefault((dom, v['verificacion']), set()).add(v['fecha'])
    fechas = set().union(*fuentes.values()) if fuentes else set()
    una_fecha = len(fechas) == 1
    citas = []
    for (dom, ver), fs in fuentes.items():
        c = f'<a href="{e(origen[dom])}" rel="noopener">{e(dom)}</a>' if dom else ''
        nota = [] if (ver == 'publica' and dom) else [ATR['verificacion'][ver]]
        if not una_fecha:
            nota.append(fmt_fecha(max(fs)))
        if nota:
            c = f'{c} ({e(", ".join(nota))})' if c else e(', '.join(nota))
        citas.append(c)
    pie = ((tx['fuente_una'] if len(citas) == 1 else tx['fuente_varias']).format(l=', '.join(citas))
           if citas else '')
    if una_fecha:
        pie += ' ' + e(tx['fuente_fecha'].format(f=fmt_fecha(fechas.pop())))
    return f'<p class="dat-src">{pie} <a href="{u("/metodologia/")}#datos">{e(metodo)}</a></p>'


def atr_block(it, ld_obj):
    """Sección «Antes de reservar», JSON-LD (amenityFeature, petsAllowed, numberOfRooms) y una pregunta frecuente.
    Solo en español mientras el catálogo no esté traducido: en el resto de idiomas devuelve ('', None)."""
    grupo = ATR['categorias'].get(it['categoria'])
    if LANG != 'es' or not grupo or not it.get('atributos'):
        return '', None
    tx, name, rows, hechos, vals = ATR['textos'], it['nombre'], '', [], []
    lodging = ld_obj['@type'] in LODGING
    for d in ATR['grupos'][grupo]:
        v = it['atributos'].get(d['clave'])
        if not v:
            continue
        val = atr_valor(d, v)
        det = f' <span class="dat-det">{e(t(v["detalle"]))}</span>' if v.get('detalle') else ''
        vals.append(v)
        rows += (f'\n                <tr><th scope="row">{e(d["etiqueta"])}</th>'
                 f'<td><strong>{e(val)}</strong>{det}</td></tr>')
        sch, x = d.get('schema'), v['valor']
        if x == 'sin_confirmar' or not sch:
            continue
        if d['tipo'] == 'si_no':
            hechos.append(f"{d['etiqueta']}: {ATR['estados'][x].lower()}." + (f" {t(v['detalle'])}" if v.get('detalle') else ''))
        if sch == 'petsAllowed' and lodging:
            ld_obj['petsAllowed'] = x == 'si'
        elif sch == 'numberOfRooms' and lodging:
            ld_obj['numberOfRooms'] = x
        elif sch == 'priceRange':
            ld_obj['priceRange'] = val
        elif d['tipo'] == 'si_no':
            ld_obj.setdefault('amenityFeature', []).append(
                {"@type": "LocationFeatureSpecification", "name": d['etiqueta'], "value": x == 'si'})
    if not rows:
        return '', None
    en_listas = listas_de_ficha(it)
    lst = ''
    if en_listas:
        lks = ', '.join(f'<a href="{u("/listas/" + x["slug"] + "/")}">{e(x["corto"].lower())}</a>' for x in en_listas)
        lst = f'\n        <p>{e(LISTAS["textos"]["en_ficha"])}: {lks}.</p>'
    hc = hc_de_ficha(it['id'])
    if hc:
        lst += f'\n        <p>{e(HC["textos"]["en_ficha"])} <a href="{u(hc_path(hc))}">{e(hc["corto"])}</a>.</p>'
    # precio comprobado (menú o noche): se compara con el índice de precios del observatorio
    if any(isinstance((it['atributos'].get(k) or {}).get('valor'), dict) for k in ('precio_menu', 'precio_noche')):
        lst += f'\n        <p>{e(tx["indice_txt"])} <a href="/observatorio/indice-de-precios/">{e(OBS["indice"]["titulo"])}</a>.</p>'
    html_ = (f'\n    <section class="wrap prose dat" id="datos">\n        <h2>{e(tx["titulo"])}</h2>'
             f'\n        <div class="guia-tabla dat-tabla">\n            <table>\n                <tbody>{rows}'
             f'\n                </tbody>\n            </table>\n        </div>'
             f'\n        {pie_fuentes(vals, tx["metodo"])}{lst}\n    </section>')
    qa = None
    if hechos:
        qa = (tx['q'].format(n=name), tx['a'].format(n=name, l=' '.join(hechos)), [])
    return html_, qa


ED = load('editorial.json')  # bloque «¿Es para ti?» de las fichas (solo en español)


def ed_block(it):
    """Sección «¿Es para ti?»: para quién, qué lo diferencia, cuándo no, mejor época y alternativas.
    Lista acumulativa de lecturas fechadas en `editorial`; se publica la más reciente. Solo en español.
    Devuelve (html, [(pregunta, respuesta)], fuentes)."""
    grupo = ATR['categorias'].get(it['categoria'])
    if LANG != 'es' or not grupo or grupo not in ED['grupos'] or not it.get('editorial'):
        return '', [], []
    ed, q, name = max(it['editorial'], key=lambda x: x['revisado']), ED['grupos'][grupo], it['nombre']
    html_, qa = '', []
    for k in ('para_quien', 'diferencia', 'no_ideal', 'epoca', 'alternativas'):
        v = ed.get(k)
        if not v:
            continue
        pregunta = q[k].format(n=name)
        if k == 'no_ideal':
            lis = ''.join(f'\n            <li>{e(t(x))}</li>' for x in v)
            cuerpo, resp = f'\n        <ul class="guia-lista">{lis}\n        </ul>', ' '.join(t(x) for x in v)
        elif k == 'alternativas':
            alts = [(ITEMS[a['ref']], t(a['motivo'])) for a in v if a['ref'] in ITEMS]
            lis = ''.join(f'\n            <li><a href="{item_url(x["id"])}">{e(x["nombre"])}</a> ({e(x["lugar"])}). {e(m)}</li>' for x, m in alts)
            cuerpo = f'\n        <ul class="guia-lista">{lis}\n        </ul>'
            resp = ' '.join(f'{x["nombre"]} ({x["lugar"]}): {m}' for x, m in alts)
        else:
            cuerpo, resp = f'\n        <p>{e(t(v))}</p>', t(v)
        html_ += f'\n        <h3>{e(pregunta)}</h3>{cuerpo}'
        qa.append((pregunta, resp))
    if not html_:
        return '', [], []
    fuentes = ed.get('fuentes', [])
    pie = e(ED['revisado'].format(f=fmt_fecha(ed['revisado'])))
    por_dominio = {}  # cada dominio una vez, con la primera URL citada
    for f_ in fuentes:
        por_dominio.setdefault(dominio_corto(f_), f_)
    if por_dominio:
        pie = (e(ED['fuentes']) + ' ' + ', '.join(f'<a href="{e(x)}" rel="noopener">{e(d_)}</a>'
                                                  for d_, x in por_dominio.items()) + '. ' + pie)
    html_ = (f'\n    <section class="wrap prose ed" id="eleccion">\n        <h2>{e(ED["titulo"])}</h2>{html_}'
             f'\n        <p class="dat-src">{pie}</p>\n    </section>')
    return html_, qa, fuentes


AC = load('acceso.json')  # bloque «Cómo se accede» de las fichas (solo en español)


def acceso_block(it):
    """Sección «Cómo se accede»: quién puede ir, cómo se reserva, con cuánta antelación y con qué condiciones.
    Lista acumulativa de lecturas fechadas en `acceso`; se publica la más reciente. Solo en español.
    Devuelve (html, [(pregunta, respuesta)], fuentes)."""
    if LANG != 'es' or not it.get('acceso'):
        return '', [], []
    ac, name = max(it['acceso'], key=lambda x: x['revisado']), it['nombre']
    preguntas = {**AC['preguntas'], **AC['grupos'].get(ATR['categorias'].get(it['categoria']), {})}
    html_, qa = '', []
    for k, q in preguntas.items():
        if ac.get(k):
            html_ += f'\n        <h3>{e(q.format(n=name))}</h3>\n        <p>{e(t(ac[k]))}</p>'
            qa.append((q.format(n=name), t(ac[k])))
    con = []
    if ac.get('telefono'):
        con.append(f'<a href="tel:{e(ac["telefono"].replace(" ", ""))}">{e(ac["telefono"])}</a>')
    if ac.get('email'):
        con.append(f'<a href="mailto:{e(ac["email"])}">{e(ac["email"])}</a>')
    if ac.get('url_reserva'):
        con.append(f'<a href="{e(ac["url_reserva"])}" rel="noopener">{e(AC["reservar"])}</a>')
    if con:
        html_ += f'\n        <p>{e(AC["contacto"])} {" · ".join(con)}</p>'
    pie = pie_fuentes([{'fuente': f_, 'verificacion': 'publica', 'fecha': ac['revisado']} for f_ in ac['fuentes']], ATR['textos']['metodo'])
    return (f'\n    <section class="wrap prose dat" id="acceso">\n        <h2>{e(AC["titulo"])}</h2>{html_}\n        {pie}\n    </section>',
            qa, ac['fuentes'])


VO = load('voces.json')  # bloque «Lo cuenta quien lo conoce» de las fichas (solo en español)


def voces_block(it):
    """Sección «Lo cuenta quien lo conoce»: declaraciones de profesionales obtenidas de primera mano.
    Lista acumulativa `voces`; se publica la más reciente de cada persona, primero las externas. Solo en español.
    Devuelve (html, (pregunta, respuesta) o None)."""
    if LANG != 'es' or not it.get('voces'):
        return '', None
    ult = {}
    for v in sorted(it['voces'], key=lambda x: x['fecha']):
        ult[v['nombre']] = v
    vs = sorted(ult.values(), key=lambda x: x['fecha'], reverse=True)  # las más recientes primero
    vs.sort(key=lambda x: x['relacion'] != 'externa')  # estable: externas delante
    html_, resp = '', []
    for v in vs:
        org = v.get('organizacion') or (it['nombre'] if v['relacion'] == 'propia' else '')
        quien = ', '.join(x for x in (t(v['cargo']), org) if x)
        pie = VO['pie'].format(m=VO['medio'][v['medio']], f=fmt_fecha(v['fecha']))
        enl = (f' <a href="{e(v["entrevista"])}">{e(VO["entrevista"])}</a>' if v.get('entrevista') else '')
        html_ += (f'\n        <figure class="voz voz-{v["relacion"]}">\n            <blockquote><p>{e(t(v["texto"]))}</p></blockquote>'
                  f'\n            <figcaption><strong>{e(v["nombre"])}</strong>, {e(quien)}.'
                  f' <span class="voz-rel">{e(VO["relacion"][v["relacion"]])}.</span>'
                  f'\n                <span class="voz-pie">{e(pie)}{enl}</span></figcaption>\n        </figure>')
        resp.append(f'{v["nombre"]} ({quien}): «{t(v["texto"])}»')
    html_ = (f'\n    <section class="wrap prose voces" id="voces">\n        <h2>{e(VO["titulo"])}</h2>'
             f'\n        <p class="voz-intro">{e(VO["intro"])}</p>{html_}\n    </section>')
    return html_, (VO['pregunta'].format(n=it['nombre']), ' '.join(resp))



AG = load('agencias.json')  # bloque «Quién vende aquí» de las fichas de casas de lujo (solo en español)


def agencias_block(it):
    """Sección «Quién vende aquí»: agencias, consultoras y asesores del comprador comprobados en la zona.
    Lista acumulativa `agencias`; se publican las que no tienen `baja`, por tipo y orden alfabético. Solo en español.
    Devuelve (html, (pregunta, respuesta) o None)."""
    if LANG != 'es' or not it.get('agencias'):
        return '', None
    vivas = [a for a in it['agencias'] if not a.get('baja')]
    if not vivas:
        return '', None
    html_, resp = '', []
    for tipo, titulo in AG['tipos'].items():
        grupo = sorted((a for a in vivas if a['tipo'] == tipo), key=lambda a: a['nombre'].lower())
        if not grupo:
            continue
        nota_t = AG['tipo_nota'].get(tipo)
        lis = ''
        for a in grupo:
            meta = ' · '.join(x for x in (t(a['oficina']), AG['desde'].format(a=a['desde']) if a.get('desde') else '') if x)
            lis += (f'\n            <li><a href="{e(a["web"])}" rel="noopener nofollow">{e(a["nombre"])}</a>. {e(t(a["nota"]))}'
                    f'\n                <span class="ag-meta">{e(meta)}</span></li>')
            resp.append(f'{a["nombre"]}: {t(a["nota"])}')
        html_ += (f'\n        <h3>{e(titulo)}</h3>' + (f'\n        <p class="ag-nota">{e(nota_t)}</p>' if nota_t else '')
                  + f'\n        <ul class="guia-lista ag-lista">{lis}\n        </ul>')
    ult = max(a['alta'] for a in vivas)
    html_ = (f'\n    <section class="wrap prose agencias" id="agencias">\n        <h2>{e(AG["titulo"])}</h2>'
             f'\n        <p class="ag-intro">{e(AG["intro"])} {e(AG["comprobado"].format(f=fmt_fecha(ult)))}</p>{html_}\n    </section>')
    return html_, (AG['pregunta'].format(n=it['nombre']), ' '.join(resp))

LISTAS = load('listas.json')
SOLO_IDIOMA = {}  # ruta -> idioma de las páginas escritas directamente en otro idioma (data/portal/solo-<idioma>/)
ES_ONLY = set()  # rutas que solo existen en español (sin hreflang ni sitemap en otros idiomas)


def lista_datos(x):
    """Fichas del grupo de la lista: (cumplen, no, sin confirmar, revisadas); cada una como (ítem, atributo)."""
    orden_cat = list(ATR['categorias'])
    cats = [c for c, g in ATR['categorias'].items() if g == x['grupo']]
    si, no, sc, total = [], [], [], 0
    for it in ITEMS.values():
        if it['categoria'] not in cats or not it.get('atributos'):
            continue
        total += 1
        v = it['atributos'].get(x['clave'])
        if not v:
            continue
        val = v['valor']
        if val == 'sin_confirmar':
            sc.append((it, v))
        elif x['valor'] == 'dato' or val == x['valor']:
            si.append((it, v))
        elif val == 'no':
            no.append((it, v))
    rank = lambda p: (orden_cat.index(p[0]['categoria']), RANK_POS[p[0]['id']][1] if p[0]['id'] in RANK_POS else 99, p[0]['nombre'])
    si.sort(key=(lambda p: (p[1]['valor']['desde'], p[0]['nombre'])) if x['orden'] == 'precio' else rank)
    no.sort(key=rank)
    sc.sort(key=rank)
    return si, no, sc, total


def listas_de_ficha(it):
    """Listas publicadas en las que aparece una ficha."""
    out = []
    for x in LISTAS_PUB:
        if it['id'] in {p[0]['id'] for p in lista_datos(x)[0]}:
            out.append(x)
    return out


def build_lista(x):
    si, no, sc, total = lista_datos(x)
    T = LISTAS['textos']
    d = next(d for d in ATR['grupos'][x['grupo']] if d['clave'] == x['clave'])
    path = f'/listas/{x["slug"]}/'
    ES_ONLY.add(path)
    nombre_lugar = lambda it: f'{it["nombre"]} ({it["lugar"].split(" · ")[0]})'
    if x['orden'] == 'precio':
        con_precio = lambda p: f'{p[0]["nombre"]} ({atr_valor(d, p[1])[:1].lower()}{atr_valor(d, p[1])[1:]})'
        resumen = x['resumen'].format(total=total, n=len(si), min=con_precio(si[0]), max=con_precio(max(si, key=lambda p: p[1]['valor'].get('hasta') or p[1]['valor']['desde'])))
    else:
        resumen = x['resumen'].format(total=total, n=len(si), l='; '.join(nombre_lugar(p[0]) for p in si))
    rows = ''
    for it, v in si:
        rk = RANK_POS.get(it['id'])
        where = e(it['lugar']) + (f' · {e(ui("dest.rank", n=rk[1], t=rk[2]))} {e(t(CATS[rk[0]]["corto"]).lower())}' if rk else '')
        val = atr_valor(d, v)
        if x['valor'] == 'si' and v.get('detalle'):
            celda = e(t(v['detalle']))  # todas las filas son «Sí»: basta con el detalle
        else:
            det = f'<span class="dat-det">{e(t(v["detalle"]))}</span>' if v.get('detalle') else ''
            celda = f'<strong>{e(val)}</strong>{det}'
        rows += (f'\n                <tr><th scope="row"><div class="con-mini">{thumb(it)}<div><a href="{item_url(it["id"])}">{e(it["nombre"])}</a><span class="dat-det">{where}</span></div></div></th>'
                 f'<td>{celda}</td></tr>')
    extra = ''
    if no:
        extra += f'\n        <p>{e(T["no_fila"].format(l="; ".join(p[0]["nombre"] for p in no)))}</p>'
    if sc:
        extra += f'\n        <p>{e(T["sc_fila"].format(l="; ".join(p[0]["nombre"] for p in sc)))}</p>'
    otras = ''.join(f'\n            <a href="{u("/listas/" + y["slug"] + "/")}">{e(y["corto"])}</a>' for y in LISTAS_PUB if y is not x)
    crumb = [(ui('crumb.home'), u(HOME)), (T['titulo'], u('/listas/')), (x['titulo'], None)]
    title = x['titulo']
    desc = trim(resumen)
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(T['eyebrow'])}</p>
        <h1>{e(title)}</h1>
        <p class="lead-text">{e(x['lead'])}</p>
    </section>
    <section class="wrap prose dat" id="lista">
        <p><strong>{e(resumen)}</strong></p>
        <div class="guia-tabla dat-tabla dat-lista">
            <table>
                <thead><tr><th scope="col">{e(T['col_nombre'])}</th><th scope="col">{e(x.get('col_dato') or (T['col_detalle'] if x['valor'] == 'si' else d['etiqueta']))}</th></tr></thead>
                <tbody>{rows}
                </tbody>
            </table>
        </div>{extra}
        {pie_fuentes([p[1] for p in si], T['metodo'])}
    </section>
    <section class="wrap dir-brand">
        <nav class="chips left" aria-label="{e(T['ver_todas'])}">
            <a href="{u('/listas/')}">{e(T['ver_todas'])}</a>{otras}
        </nav>
    </section>
</main>
'''
    items_ld = {"@type": "ItemList", "name": title, "numberOfItems": len(si), "itemListElement": [
        list_entry(i + 1, it) for i, (it, _) in enumerate(si)]}
    lds = [webpage('CollectionPage', path, title, desc, mainEntity={"@id": SITE + u(path) + '#lista'}), {**items_ld, "@id": SITE + u(path) + '#lista'}, bc_ld(crumb)]
    write(path + 'index.html', page(path, f'{title} · Mejor Imposible', desc, lds, body))


def build_listas_home():
    T = LISTAS['textos']
    path = '/listas/'
    ES_ONLY.add(path)
    cards = ''
    for x in LISTAS_PUB:
        n = len(lista_datos(x)[0])
        cards += (f'\n            <li class="dealer">\n                <p class="city">{e(T["n_lugares"].format(n=n))}</p>'
                  f'\n                <h3><a href="{u("/listas/" + x["slug"] + "/")}">{e(x["titulo"])}</a></h3>'
                  f'\n                <p>{e(x["lead"])}</p>\n            </li>')
    pend = ''.join(f'\n            <li>{e(x["titulo"])}: {e(T["pendiente_fila"].format(n=len(lista_datos(x)[0]), m=LISTAS["minimo"]))}</li>' for x in LISTAS_PEND)
    crumb = [(ui('crumb.home'), u(HOME)), (T['titulo'], None)]
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(T['eyebrow'])}</p>
        <h1>{e(T['titulo'])}</h1>
        <p class="lead-text">{e(T['lead'])}</p>
    </section>
    <section class="wrap dir-brand" aria-labelledby="listas-pub">
        <h2 id="listas-pub">{e(T['publicadas'])}</h2>
        <ul class="dealers">{cards}
        </ul>
    </section>
    <section class="wrap prose" aria-labelledby="listas-pend">
        <h2 id="listas-pend">{e(T['pendientes'])}</h2>
        <ul class="sources">{pend}
        </ul>
        <p><a href="{u('/metodologia/')}#datos">{e(T['metodo'])}</a></p>
    </section>
</main>
'''
    items_ld = {"@type": "ItemList", "name": T['titulo'], "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "url": SITE + u('/listas/' + x['slug'] + '/'), "name": x['titulo']} for i, x in enumerate(LISTAS_PUB)]}
    lds = [webpage('CollectionPage', path, T['titulo'], trim(T['lead'])), items_ld, bc_ld(crumb)]
    write(path + 'index.html', page(path, f'{T.get("titulo_seo") or T["titulo"]} · Mejor Imposible', trim(T['lead']), lds, body))


# ---------------- Hoteles de lujo por ciudad (solo en español) ----------------
HC = load('hoteles-ciudad.json')


def hc_path(c):
    return f'/destinos/{c["destino"]}/hoteles-de-lujo/'


def hc_de_destino(slug):
    return next((c for c in HC['ciudades'] if c['destino'] == slug), None) if LANG == 'es' else None


def hc_de_ficha(ref):
    return next((c for c in HC['ciudades'] if any(h.get('ref') == ref for h in c['hoteles'])), None) if LANG == 'es' else None


def hc_filas(c):
    """Hoteles de la ciudad: los datos de la ficha propia mandan; las Llaves salen siempre de la lista de Michelin."""
    llaves = {r['nombre']: r['llaves'] for r in load('michelin/llaves-2026.json')['hoteles']}
    out = []
    for h in c['hoteles']:
        it = ITEMS.get(h.get('ref'))
        at = (it or {}).get('atributos', {})
        pr = (at.get('precio_noche') or {}).get('valor')
        out.append({**h, 'item': it, 'titulo': it['nombre'] if it else h.get('mostrar') or h['nombre'],
                    'n_llaves': llaves[h['nombre']] if not h.get('sin_llave') else 0,
                    'precio': pr['desde'] if isinstance(pr, dict) else None})
    for h in out:
        h['ancla'] = re.sub(r'[^a-z0-9]+', '-', unicodedata.normalize('NFKD', h['titulo']).encode('ascii', 'ignore').decode().lower()).strip('-')
    out.sort(key=lambda h: (-h['n_llaves'], h['ancla']))
    return out


def build_hoteles_ciudad(c):
    T, path = HC['textos'], hc_path(c)
    ES_ONLY.add(path)
    d = next(x for x in DESTS if x['slug'] == c['destino'])
    hs = hc_filas(c)
    con_llave = [h for h in hs if h['n_llaves']]
    uds = lambda n: T['sin_llave'] if not n else T['llave1'] if n == 1 else T['llaves'].format(n=n)
    miles = lambda n: f'{n:,}'.replace(',', '.')
    dato = lambda x: e(x) if x not in (None, '') else '–'
    rows = ''.join(
        f'\n                <tr><th scope="row"><a href="#{h["ancla"]}">{e(h["titulo"])}</a><span class="dat-det">{e(h["zona"])}</span></th>'
        f'<td data-l="{e(T["col_llaves"])}">{e(uds(h["n_llaves"]))}</td><td data-l="{e(T["col_hab"])}">{dato(h.get("habitaciones"))}</td><td data-l="Spa">{dato(h.get("spa"))}</td><td data-l="Piscina">{dato(h.get("piscina"))}</td></tr>' for h in hs)

    def ficha(h):
        it = h['item']
        nombre = f'<a href="{item_url(h["ref"])}">{e(h["titulo"])}</a>' if it else e(h['titulo'])
        extra = [f'{T["l_rest"]}: {h["restaurante"]}'] if h.get('restaurante') else []
        extra += [f'{h.get("l_temporada") or T["l_temporada"]}: {h["temporada"]}'] if h.get('temporada') else []
        edad = h.get('solo_adultos')
        extra += [f'{T["l_edad"]}: {edad}' if edad[0].isdigit() else edad[0].upper() + edad[1:]] if edad else []
        extra += [(h.get('precio_frase') or T['precio']).format(p=miles(h['precio']))] if h['precio'] else []
        ex = ''.join(f'\n                <p class="muted">{e(x)}{"" if x.endswith(".") else "."}</p>' for x in extra)
        pie = (f'<a href="{item_url(h["ref"])}">{e(T["ver_ficha"].format(n=h["titulo"]))}</a>' if it
               else f'<a href="{e(h.get("web_oficial") or h["web_alt"])}" rel="noopener">{e(T["web" if h.get("web_oficial") else "web_alt"].format(n=h["titulo"]))} <span aria-hidden="true">↗</span></a>')
        foto = f'\n                {ph_box(it, "card-photo")}' if it and it.get('foto_real') else ''
        return (f'\n            <li class="dealer" id="{h["ancla"]}">{foto}\n                <p class="city">{e(h["zona"])} <span class="badge ok">{e(uds(h["n_llaves"]))}</span></p>'
                f'\n                <h3>{nombre}</h3>\n                <p>{e(h["resumen"])}</p>{ex}\n                <p>{pie}</p>\n            </li>')

    secs = ''
    for i, g in enumerate(c['grupos']):
        lis = ''.join(ficha(h) for h in hs if h['grupo'] == g['id'])
        secs += (f'\n    <section class="wrap dir-brand" aria-labelledby="g-{g["id"]}">\n        <h2 id="g-{g["id"]}">{e(g["titulo"])}</h2>'
                 f'\n        <ul class="dealers">{lis}\n        </ul>\n    </section>')
    por_nombre = {h['nombre']: h for h in hs}

    def con_enlaces(txt):  # {{Nombre}} -> enlace a la entrada del hotel en esta página
        return re.sub(r'\{\{(.+?)\}\}', lambda m: f'<a href="#{por_nombre[html.unescape(m.group(1))]["ancla"]}">{e(por_nombre[html.unescape(m.group(1))]["titulo"])}</a>', e(txt))

    def plano(txt):
        return re.sub(r'\{\{(.+?)\}\}', lambda m: por_nombre[m.group(1)]['titulo'], txt)

    elegir = ''.join(f'\n            <li><strong>{e(x["para"])}</strong>: {con_enlaces(x["texto"])}</li>' for x in c['elegir'])
    faq_html = ''.join(f'\n        <h3>{e(q["p"])}</h3>\n        <p>{con_enlaces(q["r"])}</p>' for q in c['faq'])
    # fuentes: un enlace por dominio
    doms = {}
    for h in hs:
        for x in ([h['web_oficial']] if h.get('web_oficial') else []) + h.get('fuentes', []):
            doms.setdefault(dominio_corto(x), re.match(r'https?://[^/]+', x).group(0) + '/')
    mich = load('michelin/llaves-2026.json')
    fuentes = ', '.join(f'<a href="{e(v)}" rel="noopener">{e(k)}</a>' for k, v in sorted(doms.items()) if 'michelin' not in k)
    otras = ''.join(f'\n            <a href="{u(hc_path(x))}">{e(x["corto"])}</a>' for x in HC['ciudades'] if x is not c)
    crumb = [(ui('crumb.home'), u(HOME)), (ui('dest.h1'), u('/destinos/')), (tr(d['nombre']), u(f'/destinos/{d["slug"]}/')), (T['miga'], None)]
    resumen = c['resumen'].replace('{k}', str(len(con_llave)))
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(T['eyebrow'].format(f=fmt_fecha(HC['actualizado'])))}</p>
        <h1>{e(c['titulo'])}</h1>
        <p class="lead-text hc">{con_enlaces(resumen)}</p>
    </section>
    <section class="wrap prose hc" id="cual-elegir">
        <h2>{e(T['h_elegir'])}</h2>
        <ul class="guia-lista">{elegir}
        </ul>
    </section>
    <section class="wrap prose dat" id="comparativa">
        <h2>{e(T['h_tabla'])}</h2>
        <div class="guia-tabla dat-tabla dat-lista hc-tabla">
            <table>
                <thead><tr><th scope="col">Hotel</th><th scope="col">{e(T['col_llaves'])}</th><th scope="col">{e(T['col_hab'])}</th><th scope="col">Spa</th><th scope="col">Piscina</th></tr></thead>
                <tbody>{rows}
                </tbody>
            </table>
        </div>
        <p class="muted">{e(T['nota_tabla'])}</p>
    </section>{secs}
    <section class="wrap prose ev-faq" id="preguntas">
        <h2>{e(ui("ev.page.faq"))}</h2>{faq_html}
    </section>{guias_block(guias_rel(cat='hoteles-de-lujo', dest=d['slug'], limite=3))}
    <section class="wrap prose" id="como-elegimos">
        <h2>{e(T['h_criterio'])}</h2>
        <p>{e(T['criterio'])}{(' ' + e(c['nota_criterio'])) if c.get('nota_criterio') else ''}</p>
        <p class="dat-src">{e(T['fuentes'])}: <a href="{e(mich['fuente'])}" rel="noopener">{e(mich['guia'])}</a>, {e(T['fichas_michelin'])}, {fuentes}. {e(ATR['textos']['fuente_fecha'].format(f=fmt_fecha(HC['actualizado'])))}</p>
    </section>
    <section class="wrap dir-brand">
        <nav class="chips left" aria-label="{e(T['otras'])}">
            <a href="{u(f'/destinos/{d["slug"]}/')}">{e(T['guia_destino'].format(n=tr(d['nombre'])))}</a>
            <a href="{u('/ranking/hoteles-de-lujo/')}">{e(t(CATS['hoteles-de-lujo']['titulo']))}</a>{otras}
        </nav>
    </section>
</main>
'''
    ents = []
    for i, h in enumerate(hs):
        if h['item']:
            ents.append(list_entry(i + 1, h['item']))
        else:
            hotel = {"@type": "Hotel", "@id": SITE + path + '#' + h['ancla'], "name": h['titulo'], **({"url": h['web_oficial']} if h.get('web_oficial') else {}),
                     "description": h['resumen'], "address": {"@type": "PostalAddress", **({"streetAddress": h['direccion']} if h.get('direccion') else {}),
                                                              "addressLocality": h['localidad'], "addressCountry": "ES"}}
            if isinstance(h.get('habitaciones'), int):
                hotel['numberOfRooms'] = h['habitaciones']
            if h['n_llaves']:
                hotel['award'] = f'{uds(h["n_llaves"])} ({mich["guia"]})'
            ents.append({"@type": "ListItem", "position": i + 1, "name": h['titulo'], "item": hotel})
    lista = {"@type": "ItemList", "@id": SITE + path + '#lista', "name": c['titulo'], "numberOfItems": len(hs), "itemListElement": ents}
    faq_ld = {"@type": "FAQPage", "@id": SITE + path + '#faq', "inLanguage": LANG,
              "mainEntity": [{"@type": "Question", "name": q['p'], "acceptedAnswer": {"@type": "Answer", "text": plano(q['r'])}} for q in c['faq']]}
    lds = [webpage('CollectionPage', path, c['titulo'], c['meta'], about={"@id": dest_id(d)}, mainEntity={"@id": SITE + path + '#lista'}), lista, faq_ld, bc_ld(crumb)]
    write(path + 'index.html', page(path, f'{c["titulo"]} · Mejor Imposible', c['meta'], lds, body))


# ---------------- Observatorio, datos abiertos y prensa (solo en español) ----------------
OBS = load('observatorio.json')


def filas_dataset():
    """Una fila por ficha y dato comprobado, en el orden de las categorías y de los grupos de atributos."""
    out = []
    for cat, grupo in ATR['categorias'].items():
        for it in sorted((x for x in ITEMS.values() if x['categoria'] == cat and x.get('atributos')), key=lambda x: x['id']):
            for d in ATR['grupos'][grupo]:
                v = it['atributos'].get(d['clave'])
                if not v:
                    continue
                val = v['valor']
                precio = isinstance(val, dict) and 'desde' in val
                valor = (f"{val['desde']}-{val['hasta']}" if val.get('hasta') else str(val['desde'])) if precio else (t(val) if d['tipo'] == 'texto' and val != 'sin_confirmar' else val)
                fila = {"ficha": it['id'], "nombre": it['nombre'], "categoria": cat, "lugar": it['lugar'], "url": SITE + item_url(it['id']),
                        "atributo": d['clave'], "etiqueta": d['etiqueta'], "tipo": d['tipo'], "valor": valor,
                        "precio_desde": val['desde'] if precio else '', "precio_hasta": val.get('hasta', '') if precio else '',
                        "detalle": t(v['detalle']) if v.get('detalle') else '', "fuente": v.get('fuente', ''), "verificacion": v.get('verificacion', ''), "fecha": v.get('fecha', '')}
                out.append(fila)
    return out


def obs_cifras(filas):
    """Cifras del informe calculadas con las filas del dataset."""
    sn = [f for f in filas if f['tipo'] == 'si_no']
    sc = [f for f in sn if f['valor'] == 'sin_confirmar']
    por = {}
    for f in sn:
        k = (ATR['categorias'][f['categoria']], f['atributo'], f['etiqueta'])
        por.setdefault(k, []).append(f['valor'])
    tasas = sorted(((sum(1 for v in vs if v == 'sin_confirmar') / len(vs), len(vs), k) for k, vs in por.items() if len(vs) >= 10), key=lambda x: (-x[0], -x[1]))
    precios = sorted(f['precio_desde'] for f in filas if f['atributo'] == 'precio_menu' and f['precio_desde'] != '')
    ninos = [f for f in filas if f['atributo'] == 'ninos' and f['valor'] in ('si', 'no')]
    mitad = len(precios) // 2
    return {"fichas": len({f['ficha'] for f in filas}), "datos": len(filas), "sn": len(sn), "sc": len(sc), "pct_sc": round(100 * len(sc) / len(sn)),
            "tasas": tasas, "precios": precios,
            "mediana": (precios[mitad] if len(precios) % 2 else (precios[mitad - 1] + precios[mitad]) / 2) if precios else 0,
            "ninos_no": sum(1 for f in ninos if f['valor'] == 'no'), "ninos": len(ninos),
            "fecha": max(f['fecha'] for f in filas if f['fecha'])}


def obs_num(n):
    return (f'{n:,.0f}' if n == int(n) else f'{n:,.1f}').replace(',', '·').replace('.', ',').replace('·', '.')


def build_datos_abiertos(filas, c):
    """Ficheros CSV y JSON con todos los datos comprobados, y la página que los describe (Dataset)."""
    import csv, io
    T = OBS['datos']
    campos = list(filas[0].keys())
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=campos, lineterminator='\n')
    w.writeheader()
    w.writerows(filas)
    write('/datos/fichas-comprobadas.csv', buf.getvalue())
    write('/datos/fichas-comprobadas.json', json.dumps({"titulo": T['titulo'], "licencia": OBS['licencia']['url'], "fuente": SITE + '/datos/',
                                                         "actualizado": c['fecha'], "filas": filas}, ensure_ascii=False, indent=1) + '\n')
    path = '/datos/'
    ES_ONLY.add(path)
    dic = ''.join(f'\n                <tr><th scope="row"><code>{e(k)}</code></th><td>{e(T["campos"][k])}</td></tr>' for k in campos)
    crumb = [(ui('crumb.home'), u(HOME)), (T['titulo'], None)]
    lic = OBS['licencia']
    body = f"""
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(T['eyebrow'])}</p>
        <h1>{e(T['titulo'])}</h1>
        <p class="lead-text">{e(T['lead'].format(n=c['datos'], f=c['fichas']))}</p>
    </section>
    <section class="wrap prose" id="descarga">
        <h2>{e(T['h_descarga'])}</h2>
        <p class="ev-actions"><a class="ev-btn ev-btn-solid" href="/datos/fichas-comprobadas.csv" download>CSV <span aria-hidden="true">↓</span></a> <a class="ev-btn" href="/datos/fichas-comprobadas.json" download>JSON <span aria-hidden="true">↓</span></a></p>
        <p>{e(T['actualizado'].format(f=fmt_fecha(c['fecha'])))} {e(T['licencia'])} <a href="{e(lic['url'])}" rel="noopener license">{e(lic['nombre'])}</a>.</p>
        <p>{e(T['cita'])} <q>{e(OBS['cita'])}</q></p>
    </section>
    <section class="wrap prose dat" id="campos">
        <h2>{e(T['h_campos'])}</h2>
        <div class="guia-tabla dat-tabla">
            <table>
                <thead><tr><th scope="col">{e(T['col_campo'])}</th><th scope="col">{e(T['col_que'])}</th></tr></thead>
                <tbody>{dic}
                </tbody>
            </table>
        </div>
        <p>{e(T['metodo'])} <a href="{u('/metodologia/')}#datos">{e(T['metodo_link'])}</a></p>
        <p><a href="/observatorio/">{e(OBS['observatorio']['titulo'])}</a> · <a href="/observatorio/indice-mejor-imposible/">{e(IDX['titulo_corto'])}</a> · <a href="/listas/">{e(LISTAS['textos']['titulo'])}</a> · <a href="/prensa/">{e(OBS['prensa']['titulo'])}</a></p>
    </section>
</main>
"""
    vistos = []
    for g in ATR['grupos'].values():
        for d in g:
            if d['etiqueta'] not in vistos:
                vistos.append(d['etiqueta'])
    dataset = {"@type": "Dataset", "@id": SITE + '/datos/#dataset', "name": T['titulo'], "description": T['lead'].format(n=c['datos'], f=c['fichas']),
               "url": SITE + '/datos/', "inLanguage": 'es', "isAccessibleForFree": True, "license": lic['url'],
               "creator": {"@id": ORG_ID}, "publisher": {"@id": ORG_ID}, "author": {"@id": PERSON_ID},
               "dateModified": c['fecha'], "temporalCoverage": c['fecha'][:4], "spatialCoverage": {"@type": "Country", "name": "España"},
               "keywords": T['keywords'], "variableMeasured": vistos, "measurementTechnique": T['tecnica'],
               "distribution": [{"@type": "DataDownload", "encodingFormat": "text/csv", "contentUrl": SITE + '/datos/fichas-comprobadas.csv'},
                                {"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": SITE + '/datos/fichas-comprobadas.json'}]}
    lds = [webpage('WebPage', path, T['titulo'], trim(T['lead'].format(n=c['datos'], f=c['fichas'])), mainEntity={"@id": SITE + '/datos/#dataset'}), dataset, bc_ld(crumb)]
    write(path + 'index.html', page(path, f'{T["titulo"]} · Mejor Imposible', trim(T['lead'].format(n=c['datos'], f=c['fichas'])), lds, body))


def obs_hallazgos(c):
    """Frases del informe, en el orden en que se publican."""
    T = OBS['observatorio']
    top = c['tasas'][:5]
    alto = '; '.join(f'{k[2].lower()} en {T["grupo"][k[0]]} ({obs_num(round(100 * p))} % sin confirmar)' for p, n, k in top)
    bajo = '; '.join(f'{k[2].lower()} en {T["grupo"][k[0]]} ({obs_num(round(100 * p))} % sin confirmar)' for p, n, k in sorted(c['tasas'], key=lambda x: x[0])[:3])
    pr = c['precios']
    return [
        T['h1'].format(sc=c['sc'], sn=c['sn'], pct=c['pct_sc']),
        T['h2'].format(l=alto),
        T['h3'].format(l=bajo),
        T['h4'].format(n=len(pr), med=obs_num(c['mediana']), min=obs_num(pr[0]), max=obs_num(pr[-1])),
        T['h5'].format(no=c['ninos_no'], n=c['ninos']),
    ] + ([T['h6'].format(n=h['n'], med=obs_num(h['mediana']), min=obs_num(h['min']), max=obs_num(h['max']))] if (h := indice_resumen(indice_serie('precio_noche'))) else [])


def build_observatorio(filas, c):
    T = OBS['observatorio']
    path = '/observatorio/'
    ES_ONLY.add(path)
    hall = obs_hallazgos(c)
    lis = ''.join(f'\n            <li>{e(h)}</li>' for h in hall)
    rows = ''.join(f'\n                <tr><th scope="row">{e(k[2])}</th><td>{e(T["grupo"][k[0]])}</td><td>{n}</td><td><strong>{obs_num(round(100 * p))} %</strong></td></tr>'
                   for p, n, k in c['tasas'])
    crumb = [(ui('crumb.home'), u(HOME)), (T['titulo'], None)]
    lead = T['lead'].format(f=c['fichas'], n=c['datos'])
    url = SITE + path
    body = f"""
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(T['eyebrow'].format(f=fmt_fecha(c['fecha'])))}</p>
        <h1>{e(T['titulo'])}</h1>
        <p class="lead-text">{e(lead)}</p>
    </section>
    <section class="wrap prose" id="hallazgos">
        <h2>{e(T['h_hallazgos'])}</h2>
        <ol class="guia-lista">{lis}
        </ol>
    </section>
    <section class="wrap prose dat" id="tabla">
        <h2>{e(T['h_tabla'])}</h2>
        <p>{e(T['tabla_lead'])}</p>
        <div class="guia-tabla dat-tabla">
            <table>
                <thead><tr><th scope="col">{e(T['col_dato'])}</th><th scope="col">{e(T['col_grupo'])}</th><th scope="col">{e(T['col_n'])}</th><th scope="col">{e(T['col_sc'])}</th></tr></thead>
                <tbody>{rows}
                </tbody>
            </table>
        </div>
    </section>
    <section class="wrap prose" id="metodo">
        <h2>{e(T['h_metodo'])}</h2>
        <p>{e(T['metodo'])}</p>
        <p>{e(T['limites'])}</p>
        <p><a href="/observatorio/indice-mejor-imposible/">{e(IDX['titulo_corto'])}</a> · <a href="/observatorio/indice-de-precios/">{e(OBS['indice']['titulo'])}</a> · <a href="/datos/">{e(OBS['datos']['titulo'])}</a> · <a href="/listas/">{e(LISTAS['textos']['titulo'])}</a> · <a href="/prensa/">{e(OBS['prensa']['titulo'])}</a> · <a href="{u('/metodologia/')}#datos">{e(OBS['datos']['metodo_link'])}</a></p>
    </section>
</main>
"""
    article = {"@type": "Report", "@id": url + '#informe', "headline": T['titulo'], "description": trim(lead), "inLanguage": 'es',
               "mainEntityOfPage": {"@id": url + '#webpage'}, "author": {"@id": PERSON_ID}, "publisher": {"@id": ORG_ID},
               "dateModified": c['fecha'], "datePublished": T['publicado'], "isBasedOn": {"@id": SITE + '/datos/#dataset'}, "abstract": ' '.join(hall)}
    lds = [webpage('WebPage', path, T['titulo'], trim(lead)), article, bc_ld(crumb)]
    write(path + 'index.html', page(path, f'{T["titulo"]} · Mejor Imposible', trim(lead), lds, body))


def build_prensa(c):
    T = OBS['prensa']
    path = '/prensa/'
    ES_ONLY.add(path)
    cifras = ''.join(f'\n            <li>{e(h)}</li>' for h in obs_hallazgos(c)[:4])
    que = ''.join(f'\n        <p>{e(p)}</p>' for p in T['quienes'])
    crumb = [(ui('crumb.home'), u(HOME)), (T['titulo'], None)]
    lic = OBS['licencia']
    body = f"""
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(T['eyebrow'])}</p>
        <h1>{e(T['titulo'])}</h1>
        <p class="lead-text">{e(T['lead'])}</p>
    </section>
    <section class="wrap prose" id="quienes">
        <h2>{e(T['h_quienes'])}</h2>{que}
        <p><a href="{u('/metodologia/')}">{e(T['metodo_link'])}</a></p>
    </section>
    <section class="wrap prose" id="cifras">
        <h2>{e(T['h_cifras'])}</h2>
        <p>{e(T['cifras_lead'].format(f=fmt_fecha(c['fecha'])))}</p>
        <ul class="guia-lista">{cifras}
        </ul>
        <p><a href="/observatorio/">{e(OBS['observatorio']['titulo'])}</a> · <a href="/observatorio/indice-mejor-imposible/">{e(IDX['titulo_corto'])}</a></p>
    </section>
    <section class="wrap prose" id="citar">
        <h2>{e(T['h_citar'])}</h2>
        <p>{e(T['citar'])}</p>
        <p><q>{e(OBS['cita'])}</q></p>
        <p>{e(T['licencia'])} <a href="{e(lic['url'])}" rel="noopener license">{e(lic['nombre'])}</a>. <a href="/datos/">{e(OBS['datos']['titulo'])}</a></p>
    </section>
</main>
"""
    lds = [webpage('WebPage', path, T['titulo'], trim(T['lead'])), bc_ld(crumb)]
    write(path + 'index.html', page(path, f'{T["titulo"]} · Mejor Imposible', trim(T['lead']), lds, body))


def indice_serie(clave):
    """[(ítem, euros desde, atributo)] con precio comprobado para la clave dada, de menor a mayor."""
    out = [(it, it['atributos'][clave]['valor']['desde'], it['atributos'][clave]) for it in ITEMS.values()
           if isinstance((it.get('atributos') or {}).get(clave, {}).get('valor'), dict)]
    return sorted(out, key=lambda x: (x[1], x[0]['nombre']))


def indice_resumen(serie):
    v = [p for _, p, _ in serie]
    if not v:
        return None
    m = len(v) // 2
    return {"n": len(v), "mediana": v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2, "min": v[0], "max": v[-1]}


def build_indice_precios():
    T = OBS['indice']
    path = '/observatorio/indice-de-precios/'
    ES_ONLY.add(path)
    secs, res_ld, lead_bits = '', [], []
    for s in T['series']:
        serie = indice_serie(s['clave'])
        r = indice_resumen(serie)
        if not r:
            continue
        lead_bits.append(s['frase'].format(n=r['n'], med=obs_num(r['mediana']), min=obs_num(r['min']), max=obs_num(r['max'])))
        rows = ''.join(f'\n                <tr><th scope="row"><a href="{item_url(it["id"])}">{e(it["nombre"])}</a><span class="dat-det">{e(it["lugar"])}</span></th>'
                       f'<td><strong>{obs_num(p)} €</strong>{"<span class=" + chr(34) + "dat-det" + chr(34) + ">" + e(t(v["detalle"])) + "</span>" if v.get("detalle") else ""}</td>'
                       f'<td><a href="{e(v["fuente"])}" rel="noopener">{e(dominio_corto(v["fuente"]))}</a> · {e(fmt_fecha(v["fecha"]))}</td></tr>' for it, p, v in serie)
        secs += f"""
    <section class="wrap prose dat" id="{s['id']}">
        <h2>{e(s['titulo'])}</h2>
        <p><strong>{e(lead_bits[-1])}</strong> {e(s['nota'])}</p>
        <div class="guia-tabla dat-tabla">
            <table>
                <thead><tr><th scope="col">{e(T['col_nombre'])}</th><th scope="col">{e(T['col_precio'])}</th><th scope="col">{e(T['col_fuente'])}</th></tr></thead>
                <tbody>{rows}
                </tbody>
            </table>
        </div>
    </section>"""
        res_ld.append(s['titulo'])
    cortes = ''.join(f'\n                <tr><th scope="row">{e(fmt_fecha(c["fecha"]))}</th>' + ''.join(
        f'<td>{obs_num(c[s["id"]]["mediana"])} € <span class="dat-det">{e(T["n_rango"].format(n=c[s["id"]]["n"], min=obs_num(c[s["id"]]["min"]), max=obs_num(c[s["id"]]["max"])))}</span></td>'
        if c.get(s['id']) else '<td>—</td>' for s in T['series']) + '</tr>' for c in T['cortes'])
    crumb = [(ui('crumb.home'), u(HOME)), (OBS['observatorio']['titulo'], '/observatorio/'), (T['titulo'], None)]
    lead = T['lead']
    body = f"""
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(T['eyebrow'])}</p>
        <h1>{e(T['titulo'])}</h1>
        <p class="lead-text">{e(lead)}</p>
    </section>{secs}
    <section class="wrap prose dat" id="cortes">
        <h2>{e(T['h_cortes'])}</h2>
        <p>{e(T['cortes_lead'])}</p>
        <div class="guia-tabla dat-tabla">
            <table>
                <thead><tr><th scope="col">{e(T['col_fecha'])}</th>{''.join(f'<th scope="col">{e(s["corto"])}</th>' for s in T['series'])}</tr></thead>
                <tbody>{cortes}
                </tbody>
            </table>
        </div>
        <p>{e(T['metodo'])}</p>
        <p><a href="/observatorio/">{e(OBS['observatorio']['titulo'])}</a> · <a href="/datos/">{e(OBS['datos']['titulo'])}</a> · <a href="/observatorio/indice-mejor-imposible/">{e(IDX['titulo_corto'])}</a> · <a href="{u('/mi-viaje/')}">{e(T['viaje_link'])}</a></p>
    </section>
</main>
"""
    url = SITE + path
    ds = {"@type": "Dataset", "@id": url + '#indice', "name": T['titulo'], "description": ' '.join(lead_bits), "url": url, "inLanguage": 'es',
          "isAccessibleForFree": True, "license": OBS['licencia']['url'], "creator": {"@id": ORG_ID}, "publisher": {"@id": ORG_ID},
          "variableMeasured": res_ld, "temporalCoverage": T['cortes'][0]['fecha'] + '/..', "spatialCoverage": {"@type": "Country", "name": "España"},
          "isBasedOn": {"@id": SITE + '/datos/#dataset'}}
    lds = [webpage('WebPage', path, T['titulo'], trim(' '.join(lead_bits)), mainEntity={"@id": url + '#indice'}), ds, bc_ld(crumb)]
    write(path + 'index.html', page(path, f'{T["titulo"]} · Mejor Imposible', trim(' '.join(lead_bits)), lds, body))


IDX = load('indice-destinos.json')


def idx_asigna(puntos, destinos):
    """{slug: [puntos]}: cada punto (dict con coordenadas) va al destino de centro más cercano cuyo radio lo contiene."""
    out = {d['slug']: [] for d in destinos}
    for p in puntos:
        c = coords(p)
        if not c:
            continue
        dentro = [(haversine_km(tuple(d['centro']), c), d['slug']) for d in destinos
                  if haversine_km(tuple(d['centro']), c) <= IDX['radios'].get(d['slug'], d['radio'])]
        if dentro:
            out[min(dentro)[1]].append(p)
    return out


IDX_DET = {}  # detalle por destino (restaurantes, hoteles, tiendas y FBO) que calcula idx_calcula(); lo usan las páginas de destino
_IDX_FILAS = []


def idx_calcula():
    """Valores, puntuaciones y total de cada destino, ordenados de mayor a menor total."""
    est = idx_asigna(load('michelin/guia-2027.json')['restaurantes'], DESTS)
    est0 = idx_asigna(load('michelin/guia-2026.json')['restaurantes'], DESTS)
    lla = idx_asigna(load('michelin/llaves-2026.json')['hoteles'], DESTS)
    tiendas = [dict(t, marca=m['marca']) for m in load('indice/marcas.json')['marcas'] for t in m['tiendas']]
    tie = idx_asigna(tiendas, DESTS)
    apt = {a['iata']: a for a in AIRPORTS}
    fbos = [dict(f, operador=o['operador'], coordenadas=f.get('coordenadas') or apt[f['iata']]['coordenadas'])
            for o in load('indice/aviacion.json')['operadores'] for f in o['fbo'] if f['tipo'] != 'solo_servicio']
    fbo = idx_asigna(fbos, DESTS)
    filas = []
    for d in DESTS:
        s = d['slug']
        filas.append({"slug": s, "nombre": d['nombre'],
                      "v": {"cocina": sum(r['estrellas'] for r in est[s]), "hotel": sum(r['llaves'] for r in lla[s]),
                            "marcas": len({t['marca'] for t in tie[s]}), "aviacion": len(fbo[s])},
                      "estrellas_prev": sum(r['estrellas'] for r in est0[s]),
                      "restaurantes": len(est[s]), "hoteles": len(lla[s]), "tiendas": len(tie[s]),
                      "lista_marcas": sorted({t['marca'] for t in tie[s]}),
                      "lista_fbo": sorted(f'{x["operador"]} ({x["iata"]})' for x in fbo[s])})
        IDX_DET[s] = {"est": est[s], "lla": lla[s], "tie": tie[s], "fbo": fbo[s]}
    dims = [x['id'] for x in IDX['dimensiones']]
    mx = {k: max(f['v'][k] for f in filas) or 1 for k in dims}
    for f in filas:
        f['p'] = {k: round(100 * f['v'][k] / mx[k], 1) for k in dims}
        f['total'] = round(sum(f['p'].values()) / len(dims), 1)
    filas.sort(key=lambda f: (-f['total'], f['nombre']))
    for i, f in enumerate(filas):
        f['pos'] = i + 1
    return filas


def build_indice_destinos():
    T = IDX
    path = T['path']
    ES_ONLY.add(path)
    filas = idx_calcula()
    dims = T['dimensiones']
    g1 = load('michelin/guia-2027.json')['guia']
    g0 = load('michelin/guia-2026.json').get('guia', 'Guía MICHELIN España 2026')
    marcas = load('indice/marcas.json')
    fecha = marcas['fecha']
    top = filas[:3]
    lead = T['lead'].format(primero=top[0]['nombre'], total=obs_num(top[0]['total']))
    dname = {x['id']: x['nombre'].lower() for x in dims}
    unidad = {x['id']: x['unidad'] for x in dims}

    def cant(n, k):
        x = next(d for d in dims if d['id'] == k)
        return f'{n} {x["unidad1"] if n == 1 else x["unidad"]}'

    def barra(p):
        return f'<span class="idx-bar" aria-hidden="true"><span style="width:{p:.0f}%"></span></span>'

    rows = ''.join(
        f'\n                <tr><td>{f["pos"]}</td><th scope="row"><a href="{u("/destinos/" + f["slug"] + "/")}">{e(f["nombre"])}</a></th>'
        f'<td><strong>{obs_num(f["total"])}</strong>{barra(f["total"])}</td>'
        + ''.join(f'<td>{obs_num(f["p"][x["id"]])}<span class="dat-det">{e(cant(f["v"][x["id"]], x["id"]))}</span></td>' for x in dims) + '</tr>'
        for f in filas)
    porque = []
    for f in filas:
        orden = sorted(dims, key=lambda x: -f['p'][x['id']])
        fu, de = orden[0]['id'], orden[-1]['id']
        if f['p'][fu] - f['p'][de] < 15:
            porque.append(T['porque_igual'].format(d=f['nombre'], total=obs_num(f['total'])))
        else:
            porque.append(T['porque'].format(d=f['nombre'], total=obs_num(f['total']), fuerte=dname[fu], vf=cant(f['v'][fu], fu),
                                             debil=dname[de], vd=cant(f['v'][de], de)))
    lis = ''.join(f'\n            <li>{e(p)}</li>' for p in porque)
    evo = sorted(filas, key=lambda f: (-f['v']['cocina'], f['nombre']))
    evo_rows = ''.join(f'\n                <tr><th scope="row">{e(f["nombre"])}</th><td>{f["estrellas_prev"]}</td><td>{f["v"]["cocina"]}</td>'
                       f'<td>{("+" if f["v"]["cocina"] > f["estrellas_prev"] else "") + str(f["v"]["cocina"] - f["estrellas_prev"]) if f["v"]["cocina"] != f["estrellas_prev"] else "="}</td></tr>' for f in evo)
    cortes = ''
    if len(T['cortes']) >= 2:
        cortes = f"""
    <section class="wrap prose dat" id="cortes">
        <h2>{e(T['h_cortes'])}</h2>
        <p>{e(T['cortes_lead'])}</p>
        <div class="guia-tabla dat-tabla">
            <table>
                <thead><tr><th scope="col">{e(T['col_destino'])}</th>{''.join(f'<th scope="col">{e(fmt_fecha(c["fecha"]))}</th>' for c in T['cortes'])}</tr></thead>
                <tbody>{''.join(f'<tr><th scope="row">{e(f["nombre"])}</th>' + ''.join(f'<td>{obs_num(c["totales"][f["slug"]]) if f["slug"] in c["totales"] else "—"}</td>' for c in T['cortes']) + '</tr>' for f in filas)}
                </tbody>
            </table>
        </div>
    </section>"""
    nm = [m['marca'] for m in marcas['marcas']]
    nombres_marcas = ', '.join(nm[:-1]) + ' y ' + nm[-1]
    metodo = ''.join(f'\n        <p>{e(p.format(marcas=nombres_marcas))}</p>' for p in T['metodo'])
    radios = ''.join(f'\n                <tr><th scope="row">{e(d["nombre"])}</th><td>{d["centro"][0]:.2f}, {d["centro"][1]:.2f}</td><td>{IDX["radios"].get(d["slug"], d["radio"])} km</td></tr>' for d in DESTS)
    fuentes = ''.join(f'<li>{e(m["marca"])}: <a href="{e(m["localizador"])}" rel="noopener">{e(dominio_corto(m["localizador"]))}</a></li>' for m in marcas['marcas'])
    fuentes += ''.join(f'<li>{e(o["operador"])}: <a href="{e(o["red"])}" rel="noopener">{e(dominio_corto(o["red"]))}</a></li>' for o in load('indice/aviacion.json')['operadores'])
    ctx = {"f": fmt_fecha(fecha), "primero": top[0]['nombre'], "total": obs_num(top[0]['total']), "segundo": top[1]['nombre'], "t2": obs_num(top[1]['total']),
           "tercero": top[2]['nombre'], "t3": obs_num(top[2]['total']), "guia": g1}
    for k in ('cocina', 'hotel', 'aviacion'):
        b = max(filas, key=lambda f: f['v'][k])
        ctx[k + '_d'], ctx[k + '_v'] = b['nombre'], b['v'][k]
    faq = [{"p": q['p'], "r": q['r'].format(**ctx)} for q in T['faq']]
    faq_html = ''.join(f'\n        <h3>{e(q["p"])}</h3>\n        <p>{e(q["r"])}</p>' for q in faq)
    lic = OBS['licencia']
    crumb = [(ui('crumb.home'), u(HOME)), (OBS['observatorio']['titulo'], '/observatorio/'), (T['titulo_corto'], None)]
    body = f"""
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(T['eyebrow'])} · {e(fmt_fecha(fecha))}</p>
        <h1>{e(T['titulo'])}</h1>
        <p class="lead-text">{e(lead)}</p>
    </section>
    <section class="wrap prose dat" id="clasificacion">
        <h2>{e(T['h_ranking'])}</h2>
        <p>{e(T['ranking_lead'])}</p>
        <div class="guia-tabla dat-tabla idx-tabla">
            <table>
                <thead><tr><th scope="col">{e(T['col_pos'])}</th><th scope="col">{e(T['col_destino'])}</th><th scope="col">{e(T['col_total'])}</th>{''.join(f'<th scope="col">{e(x["nombre"])}</th>' for x in dims)}</tr></thead>
                <tbody>{rows}
                </tbody>
            </table>
        </div>
    </section>
    <section class="wrap prose" id="por-que">
        <h2>{e(T['h_porque'])}</h2>
        <ol class="guia-lista">{lis}
        </ol>
    </section>
    <section class="wrap prose dat" id="evolucion">
        <h2>{e(T['h_evolucion'])}</h2>
        <p>{e(T['evolucion_lead'].format(g0=g0, g1=g1))}</p>
        <div class="guia-tabla dat-tabla">
            <table>
                <thead><tr><th scope="col">{e(T['col_destino'])}</th><th scope="col">{e(g0[-4:])}</th><th scope="col">{e(g1[-4:])}</th><th scope="col">{e(T['col_cambio'])}</th></tr></thead>
                <tbody>{evo_rows}
                </tbody>
            </table>
        </div>
    </section>{cortes}
    <section class="wrap prose" id="faq">{faq_html}
    </section>
    <section class="wrap prose dat" id="metodo">
        <h2>{e(T['h_metodo'])}</h2>{metodo}
        <p>{e(T['limites'])}</p>
        <h3>{e(T['h_radios'])}</h3>
        <div class="guia-tabla dat-tabla">
            <table>
                <thead><tr><th scope="col">{e(T['col_destino'])}</th><th scope="col">{e(T['col_centro'])}</th><th scope="col">{e(T['col_radio'])}</th></tr></thead>
                <tbody>{radios}
                </tbody>
            </table>
        </div>
        <ul class="dat-src">{fuentes}</ul>
    </section>
    <section class="wrap prose" id="descarga">
        <h2>{e(T['h_descarga'])}</h2>
        <p class="ev-actions"><a class="ev-btn ev-btn-solid" href="/datos/indice-destinos.csv" download>CSV <span aria-hidden="true">↓</span></a> <a class="ev-btn" href="/datos/indice-destinos.json" download>JSON <span aria-hidden="true">↓</span></a></p>
        <p>{e(T['descarga'])} <a href="{e(lic['url'])}" rel="noopener license">{e(lic['nombre'])}</a>.</p>
        <p><a href="/observatorio/">{e(OBS['observatorio']['titulo'])}</a> · <a href="/observatorio/indice-de-precios/">{e(OBS['indice']['titulo'])}</a> · <a href="/datos/">{e(OBS['datos']['titulo'])}</a> · <a href="/prensa/">{e(OBS['prensa']['titulo'])}</a></p>
    </section>
</main>
"""
    # ficheros de descarga
    import csv, io
    campos = ['puesto', 'destino', 'slug', 'indice'] + [f'{x["id"]}_puntos' for x in dims] + [f'{x["id"]}_valor' for x in dims] + ['estrellas_guia_anterior', 'restaurantes_con_estrella', 'hoteles_con_llave', 'tiendas', 'marcas', 'fbo', 'radio_km']
    radio = {d['slug']: IDX['radios'].get(d['slug'], d['radio']) for d in DESTS}
    csv_rows = [{"puesto": f['pos'], "destino": f['nombre'], "slug": f['slug'], "indice": f['total'],
                 **{f'{k}_puntos': f['p'][k] for k in f['p']}, **{f'{k}_valor': f['v'][k] for k in f['v']},
                 "estrellas_guia_anterior": f['estrellas_prev'], "restaurantes_con_estrella": f['restaurantes'], "hoteles_con_llave": f['hoteles'],
                 "tiendas": f['tiendas'], "marcas": '; '.join(f['lista_marcas']), "fbo": '; '.join(f['lista_fbo']), "radio_km": radio[f['slug']]} for f in filas]
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=campos, lineterminator='\n')
    w.writeheader()
    w.writerows(csv_rows)
    write('/datos/indice-destinos.csv', buf.getvalue())
    write('/datos/indice-destinos.json', json.dumps({"titulo": T['titulo'], "licencia": lic['url'], "fuente": SITE + path, "actualizado": fecha,
                                                     "metodo": [p.format(marcas=nombres_marcas) for p in T['metodo']], "destinos": csv_rows,
                                                     "tiendas": marcas['marcas'], "fbo": load('indice/aviacion.json')['operadores']}, ensure_ascii=False, indent=1) + '\n')
    url = SITE + path
    ds = {"@type": "Dataset", "@id": url + '#indice', "name": T['titulo'], "description": lead, "url": url, "inLanguage": 'es',
          "isAccessibleForFree": True, "license": lic['url'], "creator": {"@id": ORG_ID}, "publisher": {"@id": ORG_ID}, "author": {"@id": PERSON_ID},
          "dateModified": fecha, "temporalCoverage": fecha[:4], "spatialCoverage": {"@type": "Country", "name": "España"},
          "variableMeasured": [{"@type": "PropertyValue", "name": x['nombre'], "description": x['medida'], "unitText": x['unidad']} for x in dims],
          "measurementTechnique": ' '.join(p.format(marcas=nombres_marcas) for p in T['metodo']),
          "isBasedOn": [g1, g0, 'Guía MICHELIN España (Llaves)'] + [m['localizador'] for m in marcas['marcas']] + [o['red'] for o in load('indice/aviacion.json')['operadores']],
          "distribution": [{"@type": "DataDownload", "encodingFormat": "text/csv", "contentUrl": SITE + '/datos/indice-destinos.csv'},
                           {"@type": "DataDownload", "encodingFormat": "application/json", "contentUrl": SITE + '/datos/indice-destinos.json'}]}
    faq_ld = {"@type": "FAQPage", "@id": url + '#faq', "mainEntity": [{"@type": "Question", "name": q['p'], "acceptedAnswer": {"@type": "Answer", "text": q['r']}} for q in faq]}
    lds = [webpage('WebPage', path, T['titulo'], trim(lead), mainEntity={"@id": url + '#indice'}), ds, faq_ld, bc_ld(crumb)]
    write(path + 'index.html', page(path, f'{T["titulo"]} · Mejor Imposible', trim(lead), lds, body))


def viaje_datos(it):
    """Precio y datos de perfil de una ficha para «Mi viaje» (solo español)."""
    a = it.get('atributos') or {}
    out = {}
    for k, tipo in (('precio_noche', 'n'), ('precio_menu', 'm')):
        v = (a.get(k) or {}).get('valor')
        if isinstance(v, dict):
            out['pr'], out['pt'] = v['desde'], tipo
    perf = {k: [a[k]['valor'], t(a[k]['detalle']) if a[k].get('detalle') else ''] for k in ('ninos', 'familias', 'solo_adultos', 'mascotas') if k in a}
    if perf:
        out['a'] = perf
    return out


AIRPORTS = load('aeropuertos.json')['aeropuertos']
FOTOS_CERCA = load('fotos-cerca.json')  # nombre -> foto de los sitios sin ficha que salen en «Lo mejor cerca»
MICHELIN = [r for r in (load('michelin/guia-2027.json')['restaurantes'] if exists('michelin/guia-2027.json') else [])
            if r.get('coordenadas') and not r.get('ref')]  # los que ya son ítems del ranking salen como ítem
LLAVES = [r for r in (load('michelin/llaves-2026.json')['hoteles'] if exists('michelin/llaves-2026.json') else [])
          if r.get('coordenadas') and not r.get('ref')]
CAT_DE_TIPO = {'restaurante': 'restaurantes', 'golf': 'golf', 'hotel': 'hoteles-de-lujo'}
MAX_KM = 75  # radio máximo para sugerir un restaurante o un campo "cerca"


def coords(x):
    c = x.get('coordenadas')
    return (c['lat'], c['lon']) if c else None


def haversine_km(a, b):
    lat1, lon1, lat2, lon2 = map(math.radians, (*a, *b))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * math.asin(math.sqrt(h))


def drive_min(km):
    """Estimación: trazado ~25 % más largo que la línea recta, a 70 km/h de media, más 5 min de salida/llegada; redondeo a 5 min."""
    return max(5, int(round((km * 1.25 / 70 * 60 + 5) / 5)) * 5)


def nearest(item, tipo):
    """Busca automáticamente lo más cercano a un ítem por coordenadas (None si no hay o está lejos)."""
    here = coords(item or {})
    if not here:
        return None
    if tipo == 'aeropuerto':
        pool = [(a['nombre'], None, a) for a in AIRPORTS if coords(a)]
    elif tipo in CAT_DE_TIPO:
        cat = CAT_DE_TIPO[tipo]
        pool = [(i['nombre'], i['id'], i) for i in ITEMS.values()
                if i['categoria'] == cat and i['id'] != item['id'] and coords(i)]
    else:
        return None
    best = min(((haversine_km(here, coords(x)), n, ref, None, x) for n, ref, x in pool), default=None)
    # la lista Michelin entra si no hay ítem del ranking a menos de 60 min, o si uno estrellado queda
    # al menos 15 min más cerca (por ejemplo, el restaurante de la propia bodega)
    extra = {'restaurante': (MICHELIN, 'estrellas', 'michelin.star'),
             'hotel': (LLAVES, 'llaves', 'michelin.key')}.get(tipo)
    if extra:
        mbest = min(((haversine_km(here, coords(r)), r['nombre'], None, r[extra[1]], r) for r in extra[0]), default=None)
        if mbest and (not best or drive_min(best[0]) > 60 or drive_min(mbest[0]) + 15 <= drive_min(best[0])):
            best = mbest if not best or mbest[0] < best[0] else best
    if not best or (tipo != 'aeropuerto' and best[0] > MAX_KM) or (tipo == 'aeropuerto' and drive_min(best[0]) > 150):
        return None
    name = tr(best[1]) if tipo == 'aeropuerto' else best[1]
    out = dict(tipo=tipo, nombre=name, clave=best[1], ref=best[2], min=drive_min(best[0]), geo=coords(best[4]))
    mismo = best[1].lower() in item['nombre'].lower() or item['nombre'].lower() in best[1].lower()
    if best[0] < 0.3 and mismo and tipo in ('restaurante', 'hotel'):
        out['nota'] = ui('near.same')
        out['min'] = 0
    elif best[3]:
        out['nota'] = f"{ui(extra[2] + ('1' if best[3] == 1 else '2'), n=best[3])} · {ui('near.min', n=out['min'])}"
    return out


def sin_foto(name):
    """Inicial del sitio para el recuadro cuando no hay foto en fotos-cerca.json."""
    return f'<span class="ini" aria-hidden="true">{e(name[:1].upper())}</span>'


def near_tiles(cat, item):
    return ''.join(f'<a href="{href or "#"}"><span class="sq">{img or sin_foto(name)}</span><span class="k">{e(name)}</span><span class="t">{e(tt)}</span></a>'
                   for name_l, name, href, img, tt in near_entries(cat, item))


def near_entries(cat, item):
    """Lo mejor cerca de un lugar: lista de (tipo traducido, nombre, enlace, <img>, detalle) sin huecos."""
    out = []
    for label in CATS[cat]['cerca']:
        tipo = LABEL_TIPO.get(label, label.lower())
        name_l = ui('near.' + tipo)
        # lo escrito a mano en el ítem manda; si no hay, se calcula por coordenadas
        manual = next((c for c in (item or {}).get('cerca', []) if c['tipo'] == tipo and (c.get('ref') or c.get('nombre'))), None)
        entry = dict(manual, nota=tr(manual['nota'])) if manual and manual.get('nota') else manual
        entry = entry or nearest(item, tipo)
        name = href = None
        img = ''
        if entry:
            if entry.get('ref'):
                ref_item = ITEMS[entry['ref']]
                img = photo_img(ref_item, alt='', small=True)  # alt vacío: el nombre ya está en el texto del enlace
                name, href = ref_item['nombre'], item_url(entry['ref'])
                if not entry.get('min') and coords(item) and coords(ref_item):
                    entry = dict(entry, min=drive_min(haversine_km(coords(item), coords(ref_item))))
            else:
                name = entry.get('nombre')
                foto = FOTOS_CERCA.get(entry.get('clave') or name)
                if foto:
                    img = photo_img({'nombre': name, 'lugar': '', 'foto_real': foto}, alt='', small=True)
        if name:
            detail = entry.get('nota') or (ui('near.min', n=entry['min']) if entry.get('min') else '')
            out.append((name_l, name, href, img, f'{name_l} · {detail}' if detail else name_l))
        # sin sugerencia cercana: no se muestra el hueco
    return out


def ranking_entries(slug):
    """Lista de dicts normalizados del ranking y su fecha de actualización."""
    rk = load(f'rankings/{slug}.json')
    out = []
    for ref in rk['items']:
        it = ITEMS[ref]
        out.append(dict(slug=ref.split('/')[1], nombre=it['nombre'], lugar=it['lugar'], zona=it['zona'],
                        foto=t(it['foto']), why=si_tr(it['por_que']), spec=spec_text(slug, it['ficha']), item=it))
    return out, t(rk['actualizado'])


def others_html(slug):
    """Apartado "Otros": lugares fuera del TOP10 con premio o presentes en los planes (ítem con ficha o solo nombre)."""
    rk = load(f'rankings/{slug}.json')
    if not rk.get('otros'):
        return ''
    guia = load('michelin/guia-2027.json')['restaurantes'] if slug == 'restaurantes' else []
    plans = {p['slug']: p for p in all_plans()}
    rows = ''
    for o in rk['otros']:
        if o.get('ref'):
            it = ITEMS[o['ref']]
            pic = thumb(it)
            name, place = it['nombre'], it['lugar']
            m = next((r for r in guia if r.get('ref') == o['ref']), None)
            href = item_url(o['ref'])
        else:
            m = next((r for r in guia if r['nombre'] == o['nombre']), None)
            name, place, href = o['nombre'], (m['ciudad'] if m else o.get('lugar', '')), None
            pic = thumb(dict(o, lugar=place))  # sin ficha: la foto va en la propia entrada de «otros»
        stars = m['estrellas'] if m else 0
        badge = ui('michelin.star1' if stars == 1 else 'michelin.star2', n=stars) if stars else ''
        notes = ' · '.join(([badge] if badge else []) + [
            ui('rank.others_plan', plan=t(plans[sl]['titulo'])) for sl in o.get('planes', [])])
        inner = (f'{pic}<span class="nm">{e(name)}</span><span class="pl">{e(place)}</span>'
                 f'<span class="note">{e(notes)}</span>')
        if href:
            rows += f'''
            <li><a href="{href}">{inner}<span class="arrow" aria-hidden="true">→</span></a></li>'''
        else:
            rows += f'''
            <li><div class="row">{inner}</div></li>'''
    return f'''
    <section class="wrap rest others-more" id="otros" aria-labelledby="otros-h">
        <h2 id="otros-h">{e(ui('rank.others_h'))}</h2>
        <p class="others-lead">{e(ui('rank.others_lead'))}</p>
        <ol class="compact-list">{rows}
        </ol>
    </section>
'''


def build_rank(slug):
    c = CATS[slug]
    entries, updated = ranking_entries(slug)
    top, rest = entries[:5], entries[5:]
    items = ''
    for i, en in enumerate(top):
        anchor = f' id="{en["slug"]}"' if en['slug'] else ''
        plan = (f'\n                    <a class="plan-link" href="{u("/planes/golf-en-sotogrande/")}">{e(ui("rank.plan_link"))}</a>'
                if en['slug'] == 'real-club-valderrama' else '')
        items += f'''
        <li class="top-item"{anchor} data-zone="{en['zona']}" data-rank="{i+1}">
            <div class="num" aria-hidden="true">{i+1:02d}</div>
            {ph_box(en['item'], 'photo' + TONES[i])}
            <div class="info">
                <p class="place">{e(en['lugar'])}</p>
                <h2><span class="visually-hidden">{i+1}. </span><a href="{item_url(en['item']['id'])}">{e(en['nombre'])}</a></h2>
                <p class="why">{e(en['why'])}</p>
                <p class="spec">{e(en['spec'])}</p>
                <div class="near">
                    <p class="label">{e(ui('rank.near'))}</p>
                    <div class="near-grid">{near_tiles(slug, en['item'])}</div>
                    <a class="plan-link" href="{item_url(en['item']['id'])}">{e(ui('item.full'))}</a>{plan}
                </div>
            </div>
        </li>'''
    restli = ''.join(f'''
            <li id="{en["slug"]}" data-zone="{en['zona']}"><a href="{item_url(en['item']['id'])}"><span class="n">{i+6:02d}</span>{thumb(en['item'])}<span class="nm">{e(en['nombre'])}</span><span class="pl">{e(en['lugar'])}</span><span class="arrow" aria-hidden="true">→</span></a></li>'''
                     for i, en in enumerate(rest))
    chips = ''.join(
        f'<button type="button" data-filter="{k}" aria-pressed="{"true" if k == "todas" else "false"}">{e(ui("zone." + k))}</button>'
        for k in ZONE_KEYS)
    short, h1 = t(c['corto']), t(c['titulo'])
    extra_link = (f'\n        <p class="hero-link"><a href="{u("/motor/marcas/")}">{e(ui("rank.motor_link"))}</a></p>'
                  if slug == 'motor' else
                  f'\n        <p class="hero-link"><a href="{u("/ranking/compras-de-lujo/tiendas/")}">{e(ui("rank.shops_link"))}</a></p>'
                  if slug == 'compras-de-lujo' else '')
    if LANG == 'es' and any(x['grupo'] == ATR['categorias'].get(slug) for x in LISTAS_PUB):
        extra_link += f'\n        <p class="hero-link"><a href="{u("/listas/")}">{e(LISTAS["textos"]["titulo"])}</a></p>'
    if LANG == 'es' and slug == 'hoteles-de-lujo':
        extra_link += (f'\n        <p class="hero-link">{e(HC["textos"]["por_ciudad"])}: '
                       + ' · '.join(f'<a href="{u(hc_path(x))}">{e(x["ciudad"])}</a>' for x in HC['ciudades']) + '</p>')
    crumb = [(ui('crumb.home'), u(HOME)), (ui('crumb.rankings'), u(HOME) + '#rankings'), (short, None)]
    schema = CAT_SCHEMA.get(slug) or SCHEMA_OF.get(slug, 'Place')
    ld_items = []
    for n, en in enumerate(entries, 1):
        li = {"@type": "ListItem", "position": n, "name": en['nombre'], "url": SITE + item_url(en['item']['id'])}
        if schema:
            li["item"] = {"@type": ent_type(en['item']), "@id": ent_id(en['item']['id']), "name": en['nombre'],
                          "address": {"@type": "PostalAddress", "addressLocality": en['lugar'], "addressCountry": "ES"}}
            if coords(en['item']):
                geo_into(li["item"], coords(en['item']))
            li["item"].update(item_extra(slug, en['item']['ficha']))
            fit_place(li["item"])
        ld_items.append(li)
    itemlist = {"@type": "ItemList", "name": h1, "itemListOrder": "https://schema.org/ItemListOrderAscending",
                "numberOfItems": len(entries), "itemListElement": ld_items}
    itemlist = webpage('CollectionPage', f'/ranking/{slug}/', h1, ui('rank.desc', h1=h1), mainEntity=itemlist)
    # apertura que responde a "¿cuál es el mejor?" y preguntas frecuentes, a partir de los datos del ranking
    t1, t2, t3 = entries[:3]
    pl = lambda en_: en_['lugar'].replace(' · ', ', ')
    lead = ui('rank.lead', h1=h1, updated=updated, n1=t1['nombre'], p1=pl(t1), n2=t2['nombre'], n3=t3['nombre'])
    qa = [(ui('rank.q1', h1=h1), ui('rank.a1', n1=t1['nombre'], p1=pl(t1), why=t1['why']).strip()),
          (ui('rank.q2', h1=h1), ui('rank.a2', n1=t1['nombre'], p1=pl(t1), n2=t2['nombre'], p2=pl(t2), n3=t3['nombre'], p3=pl(t3))),
          (ui('rank.q3', h1=h1), ui('rank.a3', how=t(c['como_ordenamos']), updated=updated))]
    faq_html = ''.join(f'\n        <h3>{e(q)}</h3>\n        <p>{e(a)}</p>' for q, a in qa)
    faq_ld = {"@type": "FAQPage", "@id": SITE + u(f'/ranking/{slug}/') + '#faq', "inLanguage": LANG,
              "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in qa]}
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(ui('rank.eyebrow', short=short, updated=updated))}</p>
        <h1>{e(h1)}</h1>
        <p class="lead-text">{e(lead)}</p>
        <div class="chips left" role="group" aria-label="{e(ui('rank.filter_aria'))}">{chips}</div>{extra_link}
    </section>

    <ol class="wrap top-list" id="top">{items}
    </ol>
    <p class="wrap empty" id="empty-top" hidden>{e(ui('rank.empty'))}</p>

    <section class="wrap rest" id="rest" aria-labelledby="rest-h">
        <h2 id="rest-h">{e(ui('rank.rest_h', last=len(entries)))}</h2>
        <ol class="compact-list">{restli}
        </ol>
    </section>{guias_block(guias_rel(cat=slug, limite=6))}
{others_html(slug)}
    <section class="wrap prose ev-faq" id="preguntas">
        <h2>{e(ui("ev.page.faq"))}</h2>{faq_html}
    </section>
    <section class="wrap method" id="metodologia">
        <div class="box">
            <div>
                <p class="eyebrow">{e(ui('rank.how'))}</p>
                <p class="txt">{e(t(c['como_ordenamos']))}</p>
            </div>
            <a href="{u('/metodologia/')}">{e(ui('rank.method_link'))}</a>
        </div>
    </section>
</main>
'''
    write(f'/ranking/{slug}/index.html', page(
        f'/ranking/{slug}/', f'{(c.get("titulo_seo") or {}).get(LANG) or h1} · Mejor Imposible', ui('rank.desc', h1=h1), [itemlist, faq_ld, bc_ld(crumb)], body))


# ---------------- Planes ----------------
ICONS = {
    'llegada': '<path d="M2 12h20"></path><path d="M13 4l7 8-7 8"></path><path d="M6 8l-3 4 3 4"></path>',
    'coche': '<path d="M3 16v-3l2-5h14l2 5v3"></path><path d="M3 16h18"></path><circle cx="7" cy="17" r="2"></circle><circle cx="17" cy="17" r="2"></circle>',
    'hotel': '<path d="M3 18V8"></path><path d="M3 14h18v4"></path><path d="M7 14v-3h10a4 4 0 0 1 4 4"></path>',
    'golf': '<path d="M8 21V3l9 4-9 4"></path><path d="M4 21h12"></path>',
    'compras': '<path d="M5 8h14l-1 12H6z"></path><path d="M9 8V6a3 3 0 0 1 6 0v2"></path>',
    'cena': '<path d="M7 3v8"></path><path d="M5 3v4a2 2 0 0 0 4 0V3"></path><path d="M7 11v10"></path><path d="M17 21V3c-2 1-3 4-3 7h3"></path>',
    'descanso': '<path d="M12 3c3 4 3 8 0 11-3-3-3-7 0-11z"></path><path d="M4 17c4 0 6 2 8 4 2-2 4-4 8-4"></path>',
    'mesa': '<path d="M7 3v8"></path><path d="M5 3v4a2 2 0 0 0 4 0V3"></path><path d="M7 11v10"></path><path d="M17 21V3c-2 1-3 4-3 7h3"></path>',
    'bodega': '<path d="M8 3h8l-1 7a3 3 0 0 1-6 0z"></path><path d="M12 13v8"></path><path d="M8 21h8"></path>',
    'barco': '<path d="M3 17l2 3h14l2-3z"></path><path d="M12 3v11"></path><path d="M12 4l6 8h-6"></path>',
    'cala': '<path d="M3 9c3 0 3 2 6 2s3-2 6-2 3 2 6 2"></path><path d="M3 15c3 0 3 2 6 2s3-2 6-2 3 2 6 2"></path>',
}
# tipo de paso de la ruta -> categoría de ranking enlazada (None: ancla "cómo llegar")
ROUTE_CAT = {'llegada': None, 'coche': 'motor', 'hotel': 'hoteles-de-lujo', 'golf': 'golf', 'cena': 'restaurantes',
             'descanso': 'spas', 'mesa': 'restaurantes', 'bodega': 'bodegas', 'barco': 'yates-y-calas', 'cala': 'yates-y-calas', 'compras': 'compras-de-lujo'}
# el paso destacado (círculo oscuro) de la ruta
HIGHLIGHT = ('golf', 'bodega', 'cala', 'mesa', 'compras')


def all_plans():
    plans = [load(f'planes/{fn}') for fn in os.listdir(os.path.join(DATA, 'planes'))]
    return sorted(plans, key=lambda p: p.get('orden', 99))


def other_plans(slug):
    return [p for p in all_plans() if p['slug'] != slug]


def plan_cover(p):
    """Ítem cuya foto ilustra el plan: foto propia del plan ('foto_real'), 'portada_ref' o el primero con foto."""
    if p.get('foto_real'):
        return {'nombre': p['foto_real'].get('nombre') or p['slug'], 'lugar': '', 'foto_real': p['foto_real']}
    if p.get('portada_ref'):
        return ITEMS[p['portada_ref']]
    for d in p['dias']:
        for s in d['pasos']:
            it = ITEMS.get(s.get('ref'))
            if it and it.get('foto_real'):
                return it
    return None


def plan_points(p):
    """Puntos del mapa: aeropuertos de 'llegar' y lugares con ficha, con coordenadas."""
    pts, seen = [], set()

    def add(name, c, kind, icon):
        if c and name not in seen:
            seen.add(name)
            pts.append({'n': name, 'lat': c[0], 'lon': c[1], 'k': kind, 'i': icon})
    for r in p['llegar']:
        rn = r['nombre']['es']
        a = next((a for a in sorted(AIRPORTS, key=lambda x: -len(x['nombre'])) if a['nombre'] in rn or rn in a['nombre']), None)
        if a:
            add(t(r['nombre']), coords(a), 'a', 'airport')
    for d in p['dias']:
        for s in d['pasos']:
            it = ITEMS.get(s.get('ref'))
            if it:
                add(it['nombre'], coords(it), 'p', s['ref'].split('/')[0])
    return pts


MAP_JS = '''
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.css">
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.js"></script>
<script>
(function () {
    var el = document.getElementById('plan-map');
    if (!el || !window.L) return;
    var G = {
        'hoteles-de-lujo': 'M2 4v16M2 8h18a2 2 0 0 1 2 2v10M2 17h20M6 8v9',
        hotel: 'M2 4v16M2 8h18a2 2 0 0 1 2 2v10M2 17h20M6 8v9',
        'alojamientos-historicos': 'M3 22h18M6 18v-7M10 18v-7M14 18v-7M18 18v-7M12 2l8 5H4z',
        restaurantes: 'M3 2v7c0 1.1.9 2 2 2h4a2 2 0 0 0 2-2V2M7 2v20M21 15V2a5 5 0 0 0-5 5v6c0 1.1.9 2 2 2h3zm0 0v7',
        restaurante: 'M3 2v7c0 1.1.9 2 2 2h4a2 2 0 0 0 2-2V2M7 2v20M21 15V2a5 5 0 0 0-5 5v6c0 1.1.9 2 2 2h3zm0 0v7',
        golf: 'M12 3v14M12 3l7 3.5-7 3.5M7 19.5c0-1.1 2.2-2 5-2s5 .9 5 2-2.2 2-5 2-5-.9-5-2z',
        'casas-de-lujo': 'M15 21v-8a1 1 0 0 0-1-1h-4a1 1 0 0 0-1 1v8M3 10a2 2 0 0 1 .7-1.5l7-6a2 2 0 0 1 2.6 0l7 6A2 2 0 0 1 21 10v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',
        bodegas: 'M8 22h8M7 10h10M12 15v7M12 15a5 5 0 0 0 5-5c0-2-.5-4-2-8H9c-1.5 4-2 6-2 8a5 5 0 0 0 5 5z',
        spas: 'M11 20A7 7 0 0 1 9.8 6.1C15.5 5 17 4.5 19 2c1 2 2 4.2 2 8 0 5.5-4.8 10-10 10zM2 21c0-3 1.9-5.4 5.1-6C9.5 14.5 12 13 13 12',
        'yates-y-calas': 'M22 18H2a4 4 0 0 0 4 4h12a4 4 0 0 0 4-4zM21 14L10 2 3 14zM10 2v16',
        motor: 'M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20zM12 9a3 3 0 1 0 0 6 3 3 0 0 0 0-6zM12 2v7M12 15v7M2 12h7M15 12h7',
        'compras-de-lujo': 'M6 2L3 6v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2V6l-3-4zM3 6h18M16 10a4 4 0 0 1-8 0',
        'vida-nocturna': 'M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9z',
        helicopteros: 'M3 5h18M12 5v4M5 12h9a5 5 0 0 1 5 5v1H8a3 3 0 0 1-3-3zM19 14h3M8 21h9',
        museos: 'M3 3h18v18H3zM8 8h8v8H8z',
        'bares-de-cocteleria': 'M8 22h8M12 11v11M19 3l-7 8-7-8z',
        airport: 'M17.8 19.2L16 11l3.5-3.5C21 6 21.5 4 21 3c-1-.5-3 0-4.5 1.5L13 8 4.8 6.2c-.5-.1-.9.1-1.1.5l-.3.5c-.2.5-.1 1 .3 1.3L9 12l-2 3H4l-1 1 3 2 2 3 1-1v-3l3-2 3.5 5.3c.3.4.8.5 1.3.3l.5-.2c.4-.3.6-.7.5-1.2z'
    };
    var pts = JSON.parse(el.dataset.points);
    var map = L.map(el, { scrollWheelZoom: false, zoomControl: false });
    L.control.zoom({ position: 'bottomright' }).addTo(map);
    L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/light_all/{z}/{x}/{y}{r}.png?key=cb1_2izw_1_55d93b51ded1dcecfa044181', {
        subdomains: 'abcd', maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/attributions">CARTO</a>'
    }).addTo(map);
    var ll = pts.map(function (p) {
        var main = p.k !== 'a';
        var svg = '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + (G[p.i] || G.hotel) + '"/></svg>';
        var icon = L.divIcon({ className: 'mi-pin' + (main ? ' mi-pin-main' : ''), html: svg, iconSize: main ? [36, 36] : [30, 30], iconAnchor: main ? [18, 18] : [15, 15] });
        L.marker([p.lat, p.lon], { icon: icon, keyboard: false, riseOnHover: true, zIndexOffset: main ? 500 : 0 })
            .bindTooltip(p.n, { direction: 'top', offset: [0, main ? -18 : -15], className: 'mi-tip' }).addTo(map);
        return [p.lat, p.lon];
    });
    if (ll.length > 1) map.fitBounds(ll, { padding: [48, 48], maxZoom: 12 }); else map.setView(ll[0], 11);
})();
</script>'''


def map_html(p):
    """Mapa interactivo (Leaflet + OpenStreetMap) con los puntos del plan."""
    pts = plan_points(p)
    if not pts:
        return ''
    return (f'<div class="map live" id="plan-map" role="region" aria-label="{e(ui("plan.map_aria"))}" '
            f'data-points="{e(json.dumps(pts, ensure_ascii=False))}"><noscript>{e(ui("plan.map_aria"))}</noscript></div>')


def build_plan(slug):
    p = load(f'planes/{slug}.json')
    zona = p['zona']
    zn = ui('zone.' + zona)
    title = t(p['titulo'])

    def step_name(s):
        return ITEMS[s['ref']]['nombre'] if s.get('ref') else t(s['nombre'])

    route_html, route_ld = '', []
    for s in p['ruta']:
        label, txt = ui('route.' + s['tipo']), ui('route.' + s['tipo'] + '.link', z=zn)
        cat = ROUTE_CAT[s['tipo']]
        name = step_name(s)
        href = '#llegar-h' if cat is None else f'{u(f"/ranking/{cat}/")}?zona={zona}'
        on = s['tipo'] in HIGHLIGHT and not any(r['tipo'] in HIGHLIGHT for r in p['ruta'][:p['ruta'].index(s)])
        stroke = '#F6F3EE' if on else '#16140F'
        route_html += f'''
            <li><a href="{href}" aria-label="{e(txt)}"><span class="dot{' on' if on else ''}"><svg aria-hidden="true" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="{stroke}" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">{ICONS[s['tipo']]}</svg></span><span class="k">{e(label)}</span><span class="v">{e(name)}</span></a></li>'''
        li = {"@type": "ListItem", "position": len(route_ld) + 1, "name": f'{label}: {name}'}
        if s.get('ref'):
            ref_it = ITEMS[s['ref']]
            li["url"] = SITE + item_url(s['ref'])
            li["item"] = {"@type": ent_type(ref_it), "@id": ent_id(s['ref']), "name": ref_it['nombre'],
                          "url": SITE + item_url(s['ref'])}
        route_ld.append(li)

    days_html = ''
    for n, d in enumerate(p['dias'], 1):
        steps = ''
        for s in d['pasos']:
            tone = ' t3' if s.get('tono') == 'oscuro' else ''
            it = ITEMS.get(s.get('ref'))
            pic = ph_box(it, tone) if it and it.get('foto_real') else ''
            if s.get('ref'):
                it = ITEMS[s['ref']]
                name = f'<a href="{item_url(s["ref"])}">{e(it["nombre"])}</a>'
                foto, why = t(it['foto']), t(s['por_que']) if s.get('por_que') else t(it['por_que'])
            else:
                name, foto, why = e(t(s['nombre'])), t(s['foto']), t(s['por_que'])
                if s.get('enlace'):
                    name = f'<a href="{u(s["enlace"])}">{name}</a>'
            if s.get('alternativas'):
                alts = ' · '.join(f'<a href="#">{e(t(a))}</a>' for a in s['alternativas'])
            else:
                alts = ''
            steps += f'''
                <article>
                    {pic}
                    <p class="kind">{e(tr(s['tipo']))}</p>
                    <h3>{name}</h3>
                    <p class="why">{e(why)}</p>
                    {f'<p class="alt">{e(ui("plan.alts"))} {alts}</p>' if alts else ''}
                </article>'''
        days_html += f'''
    <section class="wrap day" aria-labelledby="dia-{n:02d}">
        <div class="day-head"><span class="dn" aria-hidden="true">{n:02d}</span><h2 id="dia-{n:02d}">{e(ui('plan.day', n=n, t=t(d['titulo'])))}</h2></div>
        <div class="steps">{steps}
        </div>
    </section>
'''

    llegar = ''
    for r in p['llegar']:
        val = f"~{r['min']} min" if r.get('min') else t(r['texto'])
        llegar += f'\n                    <div class="r"><dt>{e(t(r["nombre"]))}</dt><dd>{e(val)}</dd></div>'
    others = ''.join(
        f'\n            <a href="{u("/planes/" + o["slug"] + "/")}"><span class="thumb">{photo_img(plan_cover(o))}</span><span class="m">{e(t(o["meta_corta"]))}</span><span class="t">{e(t(o["titulo"]))}</span></a>'
        for o in other_plans(slug)[:3])
    crumb = [(ui('crumb.home'), u(HOME)), (ui('nav.plans'), u(HOME) + '#planes'), (title, None)]
    trip = {"@type": "TouristTrip", "@id": SITE + u(f'/planes/{slug}/') + '#trip', "name": title,
            "description": t(p['lead']), "url": SITE + u(f'/planes/{slug}/'),
            "touristType": t(p.get("tipo_turista", "Golf")), "provider": {"@id": ORG_ID},
            "mainEntityOfPage": {"@id": SITE + u(f'/planes/{slug}/') + '#webpage'},
            "itinerary": {"@type": "ItemList", "numberOfItems": len(route_ld), "itemListElement": route_ld}}
    # sin "duration": schema.org no la admite en TouristTrip (el validador la marca); la duración va en el texto de la página
    cover = plan_cover(p)
    if cover and cover.get('foto_real'):
        trip["image"] = SITE + cover['foto_real']['archivo']
    plan_page = webpage('WebPage', f'/planes/{slug}/', f'{ui("plan.title", title=title)}', f'{t(p["meta"])}: {t(p["lead"])}',
                        mainEntity={"@id": trip["@id"]})
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap">
        <div class="plan-hero">
            {photo_img(plan_cover(p), eager=True, cls='cover')}
            <p class="kicker">{e(t(p['meta']))}</p>
            <h1>{e(title)}</h1>
            <p class="lead">{e(t(p['lead']))}</p>
        </div>
    </section>

    <section class="wrap route" aria-label="{e(ui('plan.summary_aria'))}">
        <ol>{route_html}
        </ol>
    </section>
{days_html}
    <section class="wrap getting" aria-labelledby="llegar-h">
        <div class="cols">
            {map_html(p)}
            <div class="times">
                <h2 id="llegar-h">{e(ui('plan.getting'))}</h2>
                <dl>{llegar}
                </dl>
            </div>
        </div>
    </section>

    <section class="wrap others" aria-labelledby="otros-h">
        <h2 id="otros-h">{e(ui('plan.others'))}</h2>
        <div class="grid">{others}
        </div>
    </section>
</main>
'''
    html_page = page(f'/planes/{slug}/', f'{ui("plan.title", title=title)} · Mejor Imposible',
                     f'{t(p["meta"])}: {t(p["lead"])}', [plan_page, trip, bc_ld(crumb)], body)
    write(f'/planes/{slug}/index.html', html_page.replace('</body>', MAP_JS + '\n</body>') if 'id="plan-map"' in body else html_page)



# ---------------- Fichas de cada lugar ----------------
SCHEMA_OF = dict(CAT_SCHEMA, **{'motor': 'SportsActivityLocation', 'casas-de-lujo': 'Place', 'yates-y-calas': 'Place'})


def ranking_positions():
    pos = {}
    for cat in CATS:
        if exists(f'rankings/{cat}.json'):
            refs = load(f'rankings/{cat}.json')['items']
            for i, r in enumerate(refs):
                pos[r] = (cat, i + 1, len(refs), refs[i - 1] if i else None, refs[i + 1] if i + 1 < len(refs) else None)
    return pos


RANK_POS = ranking_positions()
LISTAS_PUB = [x for x in LISTAS['listas'] if len(lista_datos(x)[0]) >= LISTAS['minimo']]
LISTAS_PEND = [x for x in LISTAS['listas'] if x not in LISTAS_PUB]


def trim(text, n=170):
    if len(text) <= n:
        return text
    return text[:n].rsplit(' ', 1)[0].rstrip(',;:') + '…'


def near_points(cat, item):
    """Lugares cercanos con coordenadas, para el mapa de la ficha."""
    pts = []
    for label in CATS[cat]['cerca']:
        tipo = LABEL_TIPO.get(label, label.lower())
        manual = next((c for c in item.get('cerca', []) if c['tipo'] == tipo and c.get('ref')), None)
        entry = manual or nearest(item, tipo)
        if not entry:
            continue
        if entry.get('ref'):
            ref_item = ITEMS[entry['ref']]
            c = coords(ref_item)
            name = ref_item['nombre']
        else:
            c, name = entry.get('geo'), entry.get('nombre')
        if c and name:
            pts.append({'n': name, 'lat': c[0], 'lon': c[1], 'k': 'a', 'i': 'airport' if tipo == 'aeropuerto' else (entry['ref'].split('/')[0] if entry.get('ref') else tipo)})
    return pts


def build_item(ref):
    it = ITEMS[ref]
    cat, slug = ref.split('/')
    rk = RANK_POS.get(ref)
    c = CATS[cat]
    short, h1 = t(c['corto']), t(c['titulo'])
    name, why, spec = it['nombre'], si_tr(it['por_que']), spec_text(cat, it['ficha'])
    path = f'/ranking/{cat}/{slug}/'
    pos = rk[1] if rk else None
    title = (ui('item.title', name=name, n=pos, cat=short) if pos else f'{name} · {short}') + ' · Mejor Imposible'
    desc = trim(' · '.join(x for x in (name, spec, it['lugar'], short) if x) if not why else why if len(why) >= 60 else f'{why} {it["lugar"]} · {short}.')
    crumb = [(ui('crumb.home'), u(HOME)), (ui('crumb.rankings'), u(HOME) + '#rankings'), (short, u(f'/ranking/{cat}/')), (name, None)]
    photo = ''
    if it.get('foto_real'):
        photo = f'\n    <section class="wrap item-photo">{ph_box(it, "photo")}</section>'
    tiles = near_tiles(cat, it)
    pts = [{'n': name, 'lat': coords(it)[0], 'lon': coords(it)[1], 'k': 'p', 'i': cat}] if coords(it) else []
    pts += near_points(cat, it)
    map_block = ''
    if pts:
        aria = ui('item.map_aria', name=name)
        map_block = (f'\n    <section class="wrap item-map"><div class="map live" id="plan-map" role="region" aria-label="{e(aria)}" '
                     f'data-points="{e(json.dumps(pts, ensure_ascii=False))}"><noscript>{e(aria)}</noscript></div></section>')
    plans = [p for p in all_plans() if any(s.get('ref') == ref for d in p['dias'] for s in d['pasos'])]
    plans_block = ''
    if plans:
        lis = ''.join(f'\n            <li><a href="{u("/planes/" + p["slug"] + "/")}">{e(t(p["titulo"]))}</a></li>' for p in plans)
        plans_block = (f'\n    <section class="wrap prose"><h2>{e(ui("item.plans"))}</h2>\n        <ul class="sources">{lis}\n        </ul>\n    </section>')
    src = ''
    if it.get('fuentes'):
        lis = ''.join(f'\n            <li><a href="{e(url)}" rel="noopener">{e(url.split("/")[2].replace("www.", ""))}</a></li>' for url in it['fuentes'])
        src = (f'\n    <section class="wrap prose"><h2>{e(ui("item.sources"))}</h2>\n        <ul class="sources">{lis}\n        </ul>\n    </section>')
    nav = ''
    if rk:
        prev_l = f'<a href="{item_url(rk[3])}">{e(ui("item.prev"))} {e(ITEMS[rk[3]]["nombre"])}</a>' if rk[3] else '<span></span>'
        next_l = f'<a href="{item_url(rk[4])}">{e(ITEMS[rk[4]]["nombre"])} {e(ui("item.next"))}</a>' if rk[4] else '<span></span>'
        nav = f'\n    <nav class="wrap item-nav" aria-label="{e(h1)}">{prev_l}{next_l}</nav>'
    rank_line = ''
    if rk:
        rank_line = (f'\n        <p class="rank-line">{e(ui("item.position", n=rk[1], total=rk[2]))} · '
                     f'<a href="{u(f"/ranking/{cat}/")}#{slug}">{e(h1)}</a></p>')
    ld_obj = {"@type": ent_type(it), "name": name, **({"description": why} if why else {}),
              "url": SITE + u(path), "address": {"@type": "PostalAddress", "addressLocality": it['lugar'], "addressCountry": "ES"}}
    if coords(it):
        geo_into(ld_obj, coords(it))
    ld_obj["@id"] = ent_id(ref)
    ld_obj["mainEntityOfPage"] = {"@id": SITE + u(path) + '#webpage'}
    ld_obj.update(item_extra(cat, it['ficha']))
    fit_place(ld_obj)
    dst = dest_of(it)
    if dst and ld_obj["@type"] != 'Organization':
        ld_obj["containedInPlace"] = {"@type": "TouristDestination", "@id": dest_id(dst), "name": tr(dst['nombre'])}
    if it.get('web_oficial'):
        ld_obj["sameAs"] = [it['web_oficial']]
    if it.get('foto_real'):
        fr = it['foto_real']
        img = {"@type": "ImageObject", "url": SITE + fr['archivo'], "creditText": fr.get('autor', '')}
        if fr.get('autor'):
            img["creator"] = {"@type": "Person", "name": fr['autor']}
        if fr.get('licencia_url'):
            img["license"] = fr['licencia_url']
        ld_obj["image"] = img
    page_node = webpage('ItemPage', path, title, desc, mainEntity={"@id": ld_obj["@id"]})
    if it.get('fuentes'):
        page_node["citation"] = it['fuentes']
    if it.get('foto_real'):
        page_node["primaryImageOfPage"] = {"@id": SITE + u(path) + '#image'}
        ld_obj["image"]["@id"] = SITE + u(path) + '#image'
    # preguntas frecuentes derivadas de los datos de la ficha: (pregunta, respuesta, [(texto, url)])
    qa = ([(ui('ev.q.what', n=name), why, [])] if why else []) + [(ui('item.q.where', n=name), ui('item.a.where', n=name, l=it['lugar'].replace(' · ', ', ')), [])]
    if rk:
        upd = t(load(f'rankings/{cat}.json')['actualizado'])
        qa.append((ui('item.q.pos', n=name, h1=h1), ui('item.a.pos', n=name, p=rk[1], tot=rk[2], h1=h1, u=upd, how=t(c['como_ordenamos'])), []))
    awards = item_extra(cat, it['ficha']).get('award')
    if awards:
        qa.append((ui('item.q.awards', n=name), ui('item.a.awards', a='; '.join(awards)), []))
    dat_block, dat_qa = atr_block(it, ld_obj)
    if dat_qa:
        qa.append(dat_qa)
    near = near_entries(cat, it)
    if near:
        qa.append((ui('item.q.near', n=name), ui('item.a.near', l='; '.join(f'{nl}: {nm}' + (f' ({tt.split(" · ", 1)[1]})' if ' · ' in tt else '')
                                                                             for nl, nm, _, _, tt in near)), []))
    if plans:
        qa.append((ui('item.q.plans', n=name), ui('item.a.plans', p='; '.join(t(p['titulo']) for p in plans)),
                   [(t(p['titulo']), u('/planes/' + p['slug'] + '/')) for p in plans]))
    if it.get('web_oficial'):
        dom = it['web_oficial'].split('/')[2].replace('www.', '')
        qa.append((ui('item.q.more', n=name), ui('item.a.web', d=dom), [(dom, it['web_oficial'])]))
    elif it.get('fuentes'):
        doms = [x.split('/')[2].replace('www.', '') for x in it['fuentes']]
        qa.append((ui('item.q.more', n=name), ui('item.a.src', d=', '.join(dict.fromkeys(doms))), list(zip(doms, it['fuentes']))))
    faq_html = ''.join(
        f'\n        <h3>{e(q)}</h3>\n        <p>{e(a)}' + ''.join(f' <a href="{e(h)}">{e(l_)}</a>' for l_, h in links) + '</p>'
        for q, a, links in qa)
    faq_block = f'\n    <section class="wrap prose ev-faq" id="preguntas">\n        <h2>{e(ui("ev.page.faq"))}</h2>{faq_html}\n    </section>'
    faq_ld = {"@type": "FAQPage", "@id": SITE + u(path) + '#faq', "inLanguage": LANG, "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a + ''.join(' ' + (h if h.startswith('http') else SITE + h) for _, h in links)}}
        for q, a, links in qa]}
    # opiniones de clientes: lista acumulativa de lecturas fechadas; se publica la más reciente
    op_block = ''
    op = max(it['opiniones'], key=lambda x: x['revisado']) if it.get('opiniones') else None
    if op and LANG != 'es':
        base = all([ok_tr(op['muestra']), ok_tr(op['resumen'])])  # lista, no «and»: así se anotan todas las que faltan
        op = {**op, **{k: [x for x in op.get(k) or [] if ok_tr(x)] for k in ('destacan', 'consejos', 'pegas')},
              'para_quien': op.get('para_quien') if ok_tr(op.get('para_quien')) else None}
        op = op if base else None
    if op:
        g = op.get('google')
        meta = ui('op.meta', f=fmt_fecha(op['revisado']), m=t(op['muestra']))
        if g:
            nota = f'{g["nota"]:.1f}'.replace('.', ',') if LANG in ('es', 'fr', 'de', 'pt', 'it') else f'{g["nota"]:.1f}'
            meta += ' ' + ui('op.google', r=nota, c=f'{g["resenas"]:,}'.replace(',', '.' if LANG != 'en' else ','))
        def op_list(key, xs):
            if not xs:
                return ''
            li = ''.join(f'\n            <li>{e(t(x))}</li>' for x in xs)
            return f'\n        <h3>{e(ui(key))}</h3>\n        <ul class="guia-lista">{li}\n        </ul>'
        op_src = ''
        if op.get('fuentes'):
            op_src = (f'\n        <p class="op-src">{e(ui("op.sources"))} ' + ', '.join(
                f'<a href="{e(x)}" rel="noopener">{e(dominio_corto(x))}</a>' for x in op['fuentes']) + '</p>')
        # si la ficha tiene «¿Es para ti?» (en español), el «para quién» va allí y no se repite aquí
        ed_quien = LANG == 'es' and any(x.get('para_quien') for x in it.get('editorial', []))
        para = f'\n        <h3>{e(ui("op.who"))}</h3>\n        <p>{e(t(op["para_quien"]))}</p>' if op.get('para_quien') and not ed_quien else ''
        op_block = (f'\n    <section class="wrap prose op" id="opiniones">\n        <h2>{e(ui("op.title"))}</h2>'
                    f'\n        <p class="op-meta">{e(meta)}</p>\n        <p>{e(t(op["resumen"]))}</p>'
                    f'{op_list("op.highlights", op.get("destacan"))}{op_list("op.tips", op.get("consejos"))}'
                    f'{op_list("op.cons", op.get("pegas"))}{para}{op_src}\n    </section>')
        qa.append((ui('op.q.say', n=name), t(op['resumen']), []))
        if op.get('consejos'):
            qa.append((ui('op.q.tips', n=name), ' '.join(t(x) for x in op['consejos']), []))
        if op.get('pegas'):
            qa.append((ui('op.q.cons', n=name), ' '.join(t(x) for x in op['pegas']), []))
        faq_html = ''.join(
            f'\n        <h3>{e(q)}</h3>\n        <p>{e(a)}' + ''.join(f' <a href="{e(h)}">{e(l_)}</a>' for l_, h in links) + '</p>'
            for q, a, links in qa)
        faq_block = f'\n    <section class="wrap prose ev-faq" id="preguntas">\n        <h2>{e(ui("ev.page.faq"))}</h2>{faq_html}\n    </section>'
        faq_ld["mainEntity"] = [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a + ''.join(' ' + (h if h.startswith('http') else SITE + h) for _, h in links)}}
            for q, a, links in qa]
        page_node["citation"] = list(dict.fromkeys((it.get('fuentes') or []) + op.get('fuentes', [])))
    # «¿Es para ti?»: sus preguntas van al FAQPage (el texto ya está visible en el bloque, no se repite abajo)
    ed_html, ed_qa, ed_src = ed_block(it)
    if ed_qa:
        faq_ld["mainEntity"] = [{"@type": "Question", "name": q_, "acceptedAnswer": {"@type": "Answer", "text": a_}}
                                for q_, a_ in ed_qa] + faq_ld["mainEntity"]
        if ed_src:
            page_node["citation"] = list(dict.fromkeys(page_node.get("citation", []) + ed_src))
    # «Lo cuenta quien lo conoce»: su pregunta va al FAQPage, detrás de las de «¿Es para ti?»
    vo_html, vo_qa = voces_block(it)
    if vo_qa:
        faq_ld["mainEntity"] = faq_ld["mainEntity"][:len(ed_qa)] + [
            {"@type": "Question", "name": vo_qa[0], "acceptedAnswer": {"@type": "Answer", "text": vo_qa[1]}}
        ] + faq_ld["mainEntity"][len(ed_qa):]
    # «Quién vende aquí»: su pregunta va al FAQPage, detrás de la de las voces
    ag_html, ag_qa = agencias_block(it)
    if ag_qa:
        n_ = len(ed_qa) + (1 if vo_qa else 0)
        faq_ld["mainEntity"] = faq_ld["mainEntity"][:n_] + [
            {"@type": "Question", "name": ag_qa[0], "acceptedAnswer": {"@type": "Answer", "text": ag_qa[1]}}
        ] + faq_ld["mainEntity"][n_:]
    # «Cómo se accede»: sus preguntas van al FAQPage, detrás de las de «¿Es para ti?»
    ac_html, ac_qa, ac_src = acceso_block(it)
    if ac_qa:
        faq_ld["mainEntity"] = faq_ld["mainEntity"][:len(ed_qa)] + [
            {"@type": "Question", "name": q_, "acceptedAnswer": {"@type": "Answer", "text": a_}} for q_, a_ in ac_qa
        ] + faq_ld["mainEntity"][len(ed_qa):]
        page_node["citation"] = list(dict.fromkeys(page_node.get("citation", []) + ac_src))
    ctx_block = ''
    ctx = [c for c in it.get('contexto', []) if ok_tr(c)]
    if ctx:
        paras = ''.join(f'\n            <p>{e(t(c))}</p>' for c in ctx)
        ctx_block = f'\n    <section class="wrap prose item-ctx">\n        <h2>{e(ui("item.context"))}</h2>{paras}\n    </section>'
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero item-hero">
        <p class="eyebrow">{e(short)} · {e(it['lugar'])}</p>
        <h1>{e(name)}</h1>
        <p class="lead-text">{e(why)}</p>
        <p class="item-spec">{e(spec)}</p>{rank_line}
        {save_btn(it['id'])}
    </section>{photo}{ctx_block}{ed_html}{vo_html}{ag_html}{ac_html}{dat_block}{op_block}{guias_block(guias_rel(cat=cat, ref=ref))}
    <section class="wrap near item-near">
        <p class="label">{e(ui('rank.near'))}</p>
        <div class="near-grid">{tiles}</div>
    </section>{map_block}{plans_block}{faq_block}{src}{nav}
</main>
'''
    html_page = page(path, title, desc, [page_node, ld_obj, faq_ld, bc_ld(crumb)], body)
    write(path + 'index.html', html_page.replace('</body>', MAP_JS + '\n</body>') if map_block else html_page)


# ---------------- Directorio de marcas de lujo (motor) ----------------
BRAND_ORDER = ['Ferrari', 'Lamborghini', 'Aston Martin', 'Bentley', 'Rolls-Royce', 'McLaren']
CITY_SLUG = {'Madrid': 'madrid', 'Barcelona': 'barcelona', 'Marbella': 'marbella', 'Valencia': 'valencia'}

DIR_SCRIPT = '''
<script>
(function () {
    var buttons = document.querySelectorAll('[data-ciudad]');
    var cards = document.querySelectorAll('.dealer');
    var sections = document.querySelectorAll('.dir-brand');
    function apply(c) {
        cards.forEach(function (el) { el.hidden = !(c === 'todas' || el.dataset.c === c); });
        sections.forEach(function (sec) { sec.hidden = !sec.querySelector('.dealer:not([hidden])'); });
        buttons.forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.ciudad === c)); });
    }
    buttons.forEach(function (b) { b.addEventListener('click', function () { apply(b.dataset.ciudad); }); });
    var c = new URLSearchParams(location.search).get('ciudad');
    if (c && document.querySelector('[data-ciudad="' + c + '"]')) apply(c);
})();
</script>'''


def build_directory():
    data = load('concesionarios/lujo.json')
    rows = data['concesionarios']
    cities = sorted({r['ciudad'] for r in rows}, key=lambda c: (list(CITY_SLUG).index(c) if c in CITY_SLUG else 99, c))
    chips = f'<button type="button" data-ciudad="todas" aria-pressed="true">{e(ui("zone.todas"))}</button>' + ''.join(
        f'<button type="button" data-ciudad="{CITY_SLUG.get(c, c.lower())}" aria-pressed="false">{e(c)}</button>'
        for c in cities)
    sections = ''
    for brand in BRAND_ORDER:
        dealers = [r for r in rows if r['marca'] == brand]
        if not dealers:
            continue
        bid = re.sub('[^a-z]', '', brand.lower().replace('&', 'and'))
        cards = ''
        for r in dealers:
            ok = r['estado'].startswith(('verificado', 'contrastado', 'dirección verificada'))
            badge = (f'<span class="badge ok">{e(ui("dir.verified"))}</span>' if ok
                     else f'<span class="badge">{e(ui("dir.unverified"))}</span>')
            if r.get('direccion'):
                lines = [f'<p class="addr">{e(r["direccion"])}</p>']
            else:
                lines = [f'<p class="addr muted">{e(ui("dir.noaddr"))}</p>']
            if r.get('telefono'):
                digits = re.sub(r'[^+0-9]', '', r['telefono'])
                lines.append(f'<p class="tel"><a href="tel:{digits}">{e(r["telefono"])}</a></p>')
            if r.get('horario') and ok_tr(r['horario']):
                lines.append(f'<p class="muted">{e(tr(r["horario"]))}</p>')
            if r.get('notas') and ok_tr(r['notas']):
                lines.append(f'<p class="muted">{e(tr(r["notas"]))}</p>')
            slug = CITY_SLUG.get(r['ciudad'], r['ciudad'].lower())
            cards += (f'\n            <li class="dealer" id="{r["id"]}" data-c="{slug}">'
                      f'\n                <p class="city">{e(r["ciudad"])} {badge}</p>'
                      f'\n                <h3>{e(r["nombre"])}</h3>'
                      f'\n                {"".join(lines)}\n            </li>')
        sections += (f'\n    <section class="wrap dir-brand" aria-labelledby="m-{bid}">'
                     f'\n        <h2 id="m-{bid}">{e(brand)}</h2>'
                     f'\n        <ul class="dealers">{cards}\n        </ul>\n    </section>')
    crumb = [(ui('crumb.home'), u(HOME)), (t(CATS['motor']['corto']), u('/ranking/motor/')), (ui('dir.crumb'), None)]
    ld_items = []
    for n, r in enumerate([r for r in rows if r.get('direccion')], 1):
        item = {"@type": "AutoDealer", "name": r['nombre'], "brand": {"@type": "Brand", "name": r['marca']},
                "address": {"@type": "PostalAddress", "streetAddress": r['direccion'], "addressCountry": "ES"}}
        if r.get('telefono'):
            item["telephone"] = r['telefono']
        if coords(r):
            item["geo"] = {"@type": "GeoCoordinates", "latitude": r['coordenadas']['lat'],
                           "longitude": r['coordenadas']['lon']}
        ld_items.append({"@type": "ListItem", "position": n, "item": item})
    itemlist = {"@type": "ItemList", "name": ui('dir.title'), "itemListElement": ld_items}
    itemlist = webpage('CollectionPage', '/motor/marcas/', ui('dir.title'), ui('dir.desc'), mainEntity=itemlist)
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(ui('dir.eyebrow', updated=data['actualizado']))}</p>
        <h1>{e(ui('dir.h1'))}</h1>
        <p class="lead-text">{e(ui('dir.lead'))}</p>
        <div class="chips left" role="group" aria-label="{e(ui('dir.filter_aria'))}">{chips}</div>
    </section>
{sections}
    <section class="wrap method">
        <div class="box">
            <div>
                <p class="eyebrow">{e(ui('dir.about'))}</p>
                <p class="txt">{e(ui('dir.about_txt'))}</p>
            </div>
            <a href="{u('/ranking/motor/')}">{e(ui('dir.back'))}</a>
        </div>
    </section>
</main>
'''
    html_page = page('/motor/marcas/', f'{ui("dir.title")} · Mejor Imposible', ui('dir.desc'), [itemlist, bc_ld(crumb)], body)
    write('/motor/marcas/index.html', html_page.replace('</body>', DIR_SCRIPT + '\n</body>'))



# ---------------- Directorio de tiendas insignia (compras) ----------------
SHOP_BRANDS = ['Louis Vuitton', 'Hermès', 'Chanel', 'Cartier', 'Rolex', 'Patek Philippe', 'Gucci', 'Dior', 'Loewe', 'Prada', 'Bulgari', 'Tiffany & Co.']
SHOP_CITIES = {'Madrid': 'madrid', 'Barcelona': 'barcelona', 'Marbella': 'marbella', 'Palma': 'palma', 'Sevilla': 'sevilla', 'Bilbao': 'bilbao'}


def build_tiendas():
    data = load('tiendas/lujo.json')
    rows = data['tiendas']
    cities = sorted({r['ciudad'] for r in rows}, key=lambda c: (list(SHOP_CITIES).index(c) if c in SHOP_CITIES else 99, c))
    chips = f'<button type="button" data-ciudad="todas" aria-pressed="true">{e(ui("zone.todas"))}</button>' + ''.join(
        f'<button type="button" data-ciudad="{SHOP_CITIES.get(c, c.lower())}" aria-pressed="false">{e(c)}</button>' for c in cities)
    sections = ''
    for brand in SHOP_BRANDS:
        stores = [r for r in rows if r['marca'] == brand]
        if not stores:
            continue
        bid = re.sub('[^a-z]', '', brand.lower().replace('&', 'and'))
        cards = ''
        for r in stores:
            ok = r['estado'].startswith(('verificado', 'contrastado'))
            badge = (f'<span class="badge ok">{e(ui("dir.verified"))}</span>' if ok else f'<span class="badge">{e(ui("dir.unverified"))}</span>')
            lines = [f'<p class="addr">{e(r["direccion"])}</p>']
            if r.get('telefono'):
                digits = re.sub(r'[^+0-9]', '', r['telefono'])
                lines.append(f'<p class="tel"><a href="tel:{digits}">{e(r["telefono"])}</a></p>')
            if r.get('horario') and ok_tr(r['horario']):
                lines.append(f'<p class="muted">{e(tr(r["horario"]))}</p>')
            if r.get('notas') and ok_tr(r['notas']):
                lines.append(f'<p class="muted">{e(tr(r["notas"]))}</p>')
            slug = SHOP_CITIES.get(r['ciudad'], r['ciudad'].lower())
            cards += (f'\n            <li class="dealer" id="{r["id"]}" data-c="{slug}">'
                      f'\n                <p class="city">{e(r["ciudad"])} {badge}</p>'
                      f'\n                <h3>{e(r["nombre"])}</h3>'
                      f'\n                {"".join(lines)}\n            </li>')
        sections += (f'\n    <section class="wrap dir-brand" aria-labelledby="m-{bid}">'
                     f'\n        <h2 id="m-{bid}">{e(brand)}</h2>'
                     + (f'\n        <p><a href="{u("/marcas/" + MARCA_SLUG[brand] + "/")}">{e(MARCAS["textos"]["ver_marca"].format(m=brand))}</a></p>' if LANG == 'es' and brand in MARCA_SLUG else '')
                     + f'\n        <ul class="dealers">{cards}\n        </ul>\n    </section>')
    crumb = [(ui('crumb.home'), u(HOME)), (t(CATS['compras-de-lujo']['corto']), u('/ranking/compras-de-lujo/')), (ui('shop.crumb'), None)]
    ld_items = []
    for n, r in enumerate(rows, 1):
        item = {"@type": "Store", "name": r['nombre'], "brand": {"@type": "Brand", "name": r['marca']},
                "address": {"@type": "PostalAddress", "streetAddress": r['direccion'], "addressCountry": "ES"}}
        if r.get('telefono'):
            item["telephone"] = r['telefono']
        if coords(r):
            item["geo"] = {"@type": "GeoCoordinates", "latitude": r['coordenadas']['lat'], "longitude": r['coordenadas']['lon']}
        ld_items.append({"@type": "ListItem", "position": n, "item": item})
    itemlist = {"@type": "ItemList", "name": ui('shop.title'), "itemListElement": ld_items}
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(ui('shop.eyebrow', updated=data['actualizado']))}</p>
        <h1>{e(ui('shop.h1'))}</h1>
        <p class="lead-text">{e(ui('shop.lead'))}</p>
        <div class="chips left" role="group" aria-label="{e(ui('dir.filter_aria'))}">{chips}</div>
    </section>
{sections}{guias_block(guias_rel(cat='compras-de-lujo', limite=1))}
    <section class="wrap method">
        <div class="box">
            <div>
                <p class="eyebrow">{e(ui('dir.about'))}</p>
                <p class="txt">{e(ui('shop.about_txt'))}</p>
            </div>
            <a href="{u('/ranking/compras-de-lujo/')}">{e(ui('shop.back'))}</a>
        </div>
    </section>
</main>
'''
    path = '/ranking/compras-de-lujo/tiendas/'
    html_page = page(path, f'{ui("shop.title")} · Mejor Imposible', ui('shop.desc'), [itemlist, bc_ld(crumb)], body)
    write(path + 'index.html', html_page.replace('</body>', DIR_SCRIPT + '\n</body>'))


# ---------------- Páginas de marca (solo español) ----------------
MARCAS = load('marcas.json')
MARCA_SLUG = {m['marca']: m['slug'] for m in MARCAS['marcas']}


def slug_ciudad(c):
    s = unicodedata.normalize('NFKD', c).encode('ascii', 'ignore').decode().lower()
    return re.sub(r'[^a-z0-9]+', '-', s).strip('-')


def tienda_card(r, MT, destacado):
    lines = [f'<p class="addr">{e(r["direccion"])}</p>']
    if r.get('telefono'):
        digits = re.sub(r'[^+0-9]', '', r['telefono'])
        lines.append(f'<p class="tel"><a href="tel:{digits}">{e(r["telefono"])}</a></p>')
    if r.get('vende'):
        lines.append(f'<p class="muted">{e(MT["vende"].format(v=r["vende"][:1].lower() + r["vende"][1:]))}</p>')
    if r.get('horario'):
        lines.append(f'<p class="muted">{e(r["horario"])}</p>')
    if r.get('cpo'):
        lines.append(f'<p class="muted">{e(MT["cpo"])}</p>')
    if r.get('notas'):
        lines.append(f'<p class="muted">{e(r["notas"])}</p>')
    ok = r['estado'].startswith(('verificado', 'contrastado'))
    tipo = r.get('tipo', '')
    badge = (f' <span class="badge ok">{e(tipo)}</span>' if destacado else (f' <span class="badge">{e(tipo)}</span>' if tipo else ''))
    if not ok:
        badge += f' <span class="badge">{e(MT["sin_verificar"])}</span>'
    return (f'\n            <li class="dealer" id="{r["id"]}" data-c="{slug_ciudad(r["ciudad"])}">'
            f'\n                <p class="city">{e(r["ciudad"])}{badge}</p>'
            f'\n                <h3>{e(r["nombre"])}</h3>'
            f'\n                {"".join(lines)}\n            </li>')


def tienda_ld(r):
    item = {"@type": "Store", "name": r['nombre'], "brand": {"@type": "Brand", "name": r['marca']},
            "address": {"@type": "PostalAddress", "streetAddress": r['direccion'].rsplit(',', 1)[0],
                        "addressLocality": r['ciudad'], "addressCountry": "ES"}}
    cp = re.search(r'\b(\d{5})\b', r['direccion'])
    if cp:
        item["address"]["postalCode"] = cp.group(1)
    if r.get('telefono'):
        item["telephone"] = r['telefono']
    if coords(r):
        item["geo"] = {"@type": "GeoCoordinates", "latitude": r['coordenadas']['lat'], "longitude": r['coordenadas']['lon']}
    return item


def build_marca(m):
    MT = MARCAS['textos']
    rows = [r for r in load('tiendas/lujo.json')['tiendas'] if r['marca'] == m['marca']]
    path = f'/marcas/{m["slug"]}/'
    ES_ONLY.add(path)
    destacado = lambda r: r.get('tipo', '').startswith('Boutique')
    por_ciudad = {}
    for r in rows:
        por_ciudad.setdefault(r['ciudad'], []).append(r)
    ciudades = sorted(por_ciudad, key=lambda c: (-sum(destacado(r) for r in por_ciudad[c]), -len(por_ciudad[c]), c))
    n, nc = len(rows), len(ciudades)
    chips = f'<button type="button" data-ciudad="todas" aria-pressed="true">{e(MT["todas"])}</button>' + ''.join(
        f'<button type="button" data-ciudad="{slug_ciudad(c)}" aria-pressed="false">{e(c)}</button>' for c in ciudades)
    sections = ''
    for c in ciudades:
        rs = sorted(por_ciudad[c], key=lambda r: (not destacado(r), r['nombre']))
        cards = ''.join(tienda_card(r, MT, destacado(r)) for r in rs)
        sid = 'c-' + slug_ciudad(c)
        sections += (f'\n    <section class="wrap dir-brand" aria-labelledby="{sid}">'
                     f'\n        <h2 id="{sid}">{e(MT["en_ciudad"].format(m=m["marca"], c=c))}</h2>'
                     f'\n        <ul class="dealers">{cards}\n        </ul>\n    </section>')
    # preguntas frecuentes, a partir de los datos
    bout = [r for r in rows if destacado(r)]
    qa = [(f'¿{"Cuántas" if m["termino"].startswith(("tiendas", "boutiques")) else "Cuántos"} {m["termino"]} hay en España?',
           f'{n} en {nc} ciudades: ' + '; '.join(f'{c} ({len(por_ciudad[c])})' for c in ciudades) + '.')]
    if bout and len(bout) < n:
        qa.append((f'¿Dónde hay {m["tipo_plural"]} en España?',
                   '; '.join(f'{r["nombre"]}, {r["direccion"]}' for r in bout) + '.'))
    for c in ciudades[:3]:
        qa.append((f'¿Dónde comprar {m["marca"]} en {c}?',
                   '; '.join(f'{r["nombre"]} ({r["direccion"].rsplit(",", 1)[0]})' for r in sorted(por_ciudad[c], key=lambda r: (not destacado(r), r['nombre']))) + '.'))
    if any(r.get('cpo') for r in rows):
        cpo = [r for r in rows if r.get('cpo')]
        qa.append(('¿Dónde comprar un Rolex de segunda mano certificado (Certified Pre-Owned)?',
                   'En los distribuidores oficiales adheridos al programa: ' + '; '.join(f'{r["nombre"]} ({r["ciudad"]})' for r in cpo) + '.'))
    faq_html = ''.join(f'\n        <h3>{e(q)}</h3>\n        <p>{e(a)}</p>' for q, a in qa)
    fecha = fmt_fecha(m['consultado'])
    pie = MT['fuente'].format(l=f'<a href="{e(m["fuente"]["url"])}" rel="noopener">{e(m["fuente"]["nombre"])}</a>', f=e(fecha))
    otras = ''.join(f'\n            <a href="{u("/marcas/" + x["slug"] + "/")}">{e(x["marca"])}</a>' for x in MARCAS['marcas'] if x is not m)
    crumb = [(ui('crumb.home'), u(HOME)), (MT['hub_crumb'], u('/marcas/')), (m['marca'], None)]
    resumen = f'{n} tiendas en {nc} ciudades' + (f'; {len(bout)} son {m["tipo_plural"]}' if bout and len(bout) < n else '') + '.'
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(m['eyebrow'])}</p>
        <h1>{e(m['h1'])}</h1>
        <p class="lead-text">{e(m['lead'])}</p>
        <p><strong>{e(resumen)}</strong></p>
        <div class="chips left" role="group" aria-label="{e(MT['filtro_aria'])}">{chips}</div>
    </section>
{sections}
    <section class="wrap prose">
        <p>{e(m['nota'])}</p>
        <p class="dat-src">{pie}</p>
    </section>
{guias_block(guias_rel(cat='compras-de-lujo', limite=1))}
    <section class="wrap prose ev-faq" id="preguntas">
        <h2>{e(MT['faq'])}</h2>{faq_html}
    </section>
    <section class="wrap dir-brand">
        <nav class="chips left" aria-label="{e(MT['otras'])}">
            <a href="{u('/marcas/')}">{e(MT['otras'])}</a>{otras}
            <a href="{u('/ranking/compras-de-lujo/tiendas/')}">{e(MT['todas_tiendas'])}</a>
        </nav>
    </section>
</main>
'''
    page_url = SITE + u(path)
    items_ld = {"@type": "ItemList", "@id": page_url + '#tiendas', "name": m['h1'], "numberOfItems": n, "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "item": tienda_ld(r)} for i, r in enumerate(
            r for c in ciudades for r in sorted(por_ciudad[c], key=lambda r: (not destacado(r), r['nombre'])))]}
    faq_ld = {"@type": "FAQPage", "@id": page_url + '#faq', "inLanguage": 'es', "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in qa]}
    desc = trim(m['desc'].format(n=n))
    lds = [webpage('CollectionPage', path, m['titulo'], desc, about={"@type": "Brand", "name": m['marca']},
                   mainEntity={"@id": page_url + '#tiendas'}), items_ld, faq_ld, bc_ld(crumb)]
    html_page = page(path, f'{m["titulo"]} · Mejor Imposible', desc, lds, body)
    write(path + 'index.html', html_page.replace('</body>', DIR_SCRIPT + '\n</body>'))


def build_marcas_home():
    MT = MARCAS['textos']
    path = '/marcas/'
    ES_ONLY.add(path)
    tiendas = load('tiendas/lujo.json')['tiendas']
    cards = ''
    for m in MARCAS['marcas']:
        rs = [r for r in tiendas if r['marca'] == m['marca']]
        cards += (f'\n            <li class="dealer">\n                <p class="city">{e(MT["n_tiendas"].format(n=len(rs), c=len({r["ciudad"] for r in rs})))}</p>'
                  f'\n                <h3><a href="{u("/marcas/" + m["slug"] + "/")}">{e(m["h1"])}</a></h3>'
                  f'\n                <p>{e(m["lead"])}</p>\n            </li>')
    crumb = [(ui('crumb.home'), u(HOME)), (MT['hub_crumb'], None)]
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(MT['hub_eyebrow'])}</p>
        <h1>{e(MT['hub_titulo'])}</h1>
        <p class="lead-text">{e(MT['hub_lead'])}</p>
    </section>
    <section class="wrap dir-brand">
        <ul class="dealers">{cards}
        </ul>
    </section>
    <section class="wrap dir-brand">
        <nav class="chips left" aria-label="{e(MT['todas_tiendas'])}">
            <a href="{u('/ranking/compras-de-lujo/tiendas/')}">{e(MT['todas_tiendas'])}</a>
            <a href="{u('/ranking/compras-de-lujo/')}">{e(t(CATS['compras-de-lujo']['corto']))}</a>
        </nav>
    </section>
</main>
'''
    items_ld = {"@type": "ItemList", "name": MT['hub_titulo'], "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "url": SITE + u('/marcas/' + m['slug'] + '/'), "name": m['h1']} for i, m in enumerate(MARCAS['marcas'])]}
    lds = [webpage('CollectionPage', path, MT['hub_titulo'], MT['hub_desc']), items_ld, bc_ld(crumb)]
    write(path + 'index.html', page(path, f'{MT["hub_titulo"]} · Mejor Imposible', MT['hub_desc'], lds, body))


# ---------------- Home ----------------
def build_home():
    chips = ''.join(f'\n            <a href="{u(f"/ranking/{s}/")}">{e(t(CATS[s]["corto"]))}</a>' for s in HOME_CHIPS)
    strips = ''
    for slug, key, hid in HOME_STRIPS:
        entries, _ = ranking_entries(slug)
        lis = ''.join(
            f'\n                    <li><a href="{item_url(en["item"]["id"])}">{ph_box(en["item"], STRIP_TONES[i])}<div class="row"><span class="n">{i+1:02d}</span><span><span class="name">{e(en["nombre"])}</span><span class="place">{e(en["lugar"])}</span></span></div></a></li>'
            for i, en in enumerate(entries[:5]))
        strips += f'''
        <section class="wrap strip" aria-labelledby="{hid}">
            <div class="strip-head">
                <h2 id="{hid}">{e(ui('home.strip_' + key))}</h2>
                <a href="{u(f"/ranking/{slug}/")}">{e(ui('home.strip_full'))}</a>
            </div>
            <div class="strip-scroll">
                <ol>{lis}
                </ol>
            </div>
        </section>
'''
    cards = ''.join(
        f'\n                <a href="{u("/planes/" + p["slug"] + "/")}">{ph_box(plan_cover(p), "t3")}<p class="meta">{e(t(p["meta_corta"]))}</p><p class="ptitle">{e(t(p["titulo"]))}</p></a>'
        for p in all_plans())
    golf = u('/ranking/golf/')
    # Portada de la categoría (foto aportada por el sitio, no de un campo concreto)
    ENTRY_GOLF = {'nombre': 'Green de golf visto desde el aire', 'lugar': '',
                  'foto_real': {'archivo': '/img/portal/golf/portada.jpg', 'origen': 'propia', 'autor': 'Unsplash'}}
    body = f'''
<main>
    <section class="wrap hero">
        <p class="eyebrow">{e(ui('home.eyebrow'))}</p>
        <h1>{e(ui('home.h1'))}</h1>
        <p class="lead">{e(ui('home.lead'))}</p>
        <nav class="chips" aria-label="{e(ui('home.cats_aria'))}">{chips}
        </nav>
    </section>

    <section class="wrap" aria-label="{e(ui('home.featured_aria'))}">
        <a class="featured" href="{golf}">
            {photo_img(ENTRY_GOLF, eager=True, cls='cover')}
            <span class="kicker">{e(ui('home.kicker'))}</span>
            <span class="title">{e(t(CATS['golf']['titulo']))}</span>
            <span class="cta">{e(ui('home.cta'))}</span>
        </a>
    </section>

{interests_home()}
    <div id="rankings">{strips}    </div>

    <section id="planes" class="plans" aria-labelledby="planes-h">
        <div class="wrap">
            <p class="eyebrow">{e(ui('nav.plans'))}</p>
            <h2 id="planes-h">{e(ui('home.plans_h'))}</h2>
            <p class="lead">{e(ui('home.plans_lead'))}</p>
            <div class="plan-grid">{cards}
            </div>
        </div>
    </section>
{secciones_home()}
    <section class="wrap trust">
        <h2>{ui('home.trust_h')}</h2>
        <a href="{u('/metodologia/')}">{e(ui('home.trust_link'))}</a>
    </section>
</main>
'''
    home_page = webpage('WebPage', HOME, ui('home.title'), ui('home.desc'))
    write(HOME, page(HOME, ui('home.title'), ui('home.desc'), [home_page], body))


# ---------------- Metodología y destinos ----------------
def build_method():
    m = load('metodologia.json')
    crumb = [(ui('crumb.home'), u(HOME)), (ui('nav.method'), None)]
    secs = ''
    for s in m['secciones']:
        if s.get('solo_es') and LANG != 'es':
            continue
        paras = ''.join(f'\n            <p>{e(t(p))}</p>' for p in s['parrafos'])
        if s.get('enlaces'):
            paras += '\n            <p>' + ' · '.join(f'<a href="{u(l["url"])}">{e(t(l["texto"]))}</a>' for l in s['enlaces']) + '</p>'
        secs += (f'\n    <section class="wrap prose" id="{s["id"]}" aria-labelledby="h-{s["id"]}">'
                 f'\n        <h2 id="h-{s["id"]}">{e(t(s["titulo"]))}</h2>{paras}\n    </section>')
    lis = ''
    for f in m['fuentes']:
        txt = e(t(f['texto']))
        if f.get('url'):
            txt = f'<a href="{e(f["url"])}" rel="noopener">{txt}</a>'
        lis += f'\n            <li><strong>{e(t(CATS[f["cat"]]["corto"]))}.</strong> {txt}</li>'
    dataset = {"@type": "Dataset", "name": t(m['titulo']), "description": t(m['meta']), "inLanguage": LANG,
               "url": SITE + u('/metodologia/'), "creator": {"@id": ORG_ID}, "publisher": {"@id": ORG_ID},
               "spatialCoverage": {"@type": "Country", "name": "España"}, "temporalCoverage": "2026",
               "isAccessibleForFree": True, "dateModified": datetime.date.today().isoformat(),
               "isBasedOn": [f['url'] for f in m['fuentes'] if f.get('url')],
               "hasPart": [{"@type": "Dataset", "name": t(CATS[c]['titulo']), "url": SITE + u(f'/ranking/{c}/')}   # Dataset.hasPart solo admite Dataset
                           for c in CATS]}
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(ui('method.eyebrow', updated=t(m['actualizado'])))}</p>
        <h1>{e(t(m['titulo']))}</h1>
        <p class="lead-text">{e(t(m['lead']))}</p>
    </section>
{secs}
    <section class="wrap prose" id="fuentes" aria-labelledby="h-fuentes">
        <h2 id="h-fuentes">{e(t(m['fuentes_titulo']))}</h2>
        <ul class="sources">{lis}
        </ul>
    </section>
</main>
'''
    write('/metodologia/index.html', page('/metodologia/', f'{t(m["titulo"])} · Mejor Imposible', t(m['meta']),
                                           [webpage('AboutPage', '/metodologia/', t(m['titulo']), t(m['meta'])),
                                            dataset, bc_ld(crumb)], body))


def build_destinos():
    crumb = [(ui('crumb.home'), u(HOME)), (ui('dest.h1'), None)]
    plans = all_plans()
    sections = ''
    gchips = ''.join(f'\n            <a href="{u("/destinos/" + d["slug"] + "/")}">{e(tr(d["nombre"]))} · {len(dest_items(d))}</a>' for d in DESTS)
    guides = (f'    <section class="wrap dir-brand" aria-labelledby="g-guias">\n        <h2 id="g-guias">{e(ui("dest.guides_h"))}</h2>\n        <nav class="chips" aria-label="{e(ui("dest.guides_h"))}">{gchips}\n        </nav>\n    </section>')
    for zk in ZONE_KEYS[1:]:
        counts = [(c, sum(1 for i in ITEMS.values() if i['categoria'] == c and i['zona'] == zk)) for c in HOME_CHIPS]
        counts = [(c, n) for c, n in counts if n]
        if not counts:
            continue
        name = ui('dest.resto') if zk == 'resto' else ui('zone.' + zk)
        chips = ''.join(f'\n            <a href="{u(f"/ranking/{c}/")}?zona={zk}">{e(t(CATS[c]["corto"]))} · {n}</a>' for c, n in counts)
        zplans = [p for p in plans if p['zona'] == zk]
        plan_html = ''
        if zplans:
            plan_chips = ''.join(f'\n            <a href="{u("/planes/" + p["slug"] + "/")}">{e(t(p["titulo"]))}</a>' for p in zplans)
            plan_html = f'\n        <p class="label">{e(ui("nav.plans"))}</p>\n        <nav class="chips" aria-label="{e(ui("nav.plans"))}">{plan_chips}\n        </nav>'
        sections += f'''
    <section class="wrap dir-brand" id="{zk}" aria-labelledby="z-{zk}">
        <h2 id="z-{zk}">{e(name)}</h2>
        <p class="label">{e(ui('dest.rankings'))}</p>
        <nav class="chips" aria-label="{e(ui('dest.rankings'))}">{chips}
        </nav>{plan_html}
    </section>'''
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <h1>{e(ui('dest.h1'))}</h1>
        <p class="lead-text">{e(ui('dest.lead'))}</p>
    </section>
{guides}
{sections}
</main>
'''
    write('/destinos/index.html', page('/destinos/', f'{ui("dest.title")} · Mejor Imposible', ui('dest.desc'),
                                        [webpage('CollectionPage', '/destinos/', ui('dest.title'), ui('dest.desc')), bc_ld(crumb)], body))


# ---------------- Guías por destino y buscador ----------------
DESTS = load('destinos.json')['destinos']


def dest_of(it):
    # cada lugar va al destino más cercano en proporción a su radio, si cae dentro de él
    c = coords(it)
    if not c:
        return None
    best = min(((haversine_km(c, tuple(x['centro'])) / x['radio'], x['slug']) for x in DESTS), default=None)
    if best and best[0] <= 1:
        return next(x for x in DESTS if x['slug'] == best[1])
    return None


def dest_id(d):
    return f'{SITE}/destinos/{d["slug"]}/#destino'


def dest_items(d):
    return [it for it in ITEMS.values() if (dest_of(it) or {}).get('slug') == d['slug']]


def dest_datos(d, name):
    """«El lujo en {destino}, en datos»: estrellas y Llaves Michelin, boutiques de las 10 marcas y FBO, con la misma
    asignación que el Índice Mejor Imposible. Solo en español (los textos viven en indice-destinos.json)."""
    if LANG != 'es':
        return ''
    if not _IDX_FILAS:
        _IDX_FILAS.extend(idx_calcula())
    f = next((x for x in _IDX_FILAS if x['slug'] == d['slug']), None)
    det = IDX_DET.get(d['slug'])
    if not f or not det or not any(det.values()):
        return ''
    T = IDX['destino']
    dims = {x['id']: x for x in IDX['dimensiones']}

    def enlace(x):
        return f'<a href="{item_url(x["ref"])}">{e(x["nombre"])}</a>' if x.get('ref') in ITEMS else e(x['nombre'])

    def uds(n, k):
        return f'{n} {dims[k]["unidad1"] if n == 1 else dims[k]["unidad"]}'

    def bloque(h, lis, fuente):
        if not lis:
            return ''
        return f'\n        <h3>{e(h)}</h3>\n        <ul class="guia-lista">{"".join(lis)}\n        </ul>\n        <p class="muted">{fuente}</p>'

    mich, llav = load('michelin/guia-2027.json'), load('michelin/llaves-2026.json')
    fte = lambda url, txt: f'{e(T["fuente"])}: <a href="{e(url)}" rel="noopener">{e(txt)} <span aria-hidden="true">↗</span></a>'
    est = sorted(det['est'], key=lambda x: (-x['estrellas'], x['nombre']))
    lla = sorted(det['lla'], key=lambda x: (-x['llaves'], x['nombre']))
    tie = sorted(det['tie'], key=lambda x: (x['marca'], x['nombre']))
    fbo = sorted(det['fbo'], key=lambda x: (x['iata'], x['operador']))
    html_ = bloque(T['h_cocina'].format(g=mich['guia']), [f'\n            <li>{enlace(x)}: {uds(x["estrellas"], "cocina")} <span class="muted">· {e(x["ciudad"])}</span></li>' for x in est],
                   fte(mich['fuente'], dominio_corto(mich['fuente'])))
    html_ += bloque(T['h_hotel'].format(g=llav['guia']), [f'\n            <li>{enlace(x)}: {uds(x["llaves"], "hotel")} <span class="muted">· {e(x["ciudad"])}</span></li>' for x in lla],
                    fte(llav['fuente'], dominio_corto(llav['fuente'])))
    html_ += bloque(T['h_marcas'], [f'\n            <li><strong>{e(x["marca"])}</strong>: {e(x["nombre"])}' + (f', {e(x["direccion"])}' if x.get('direccion') else '')
                                    + f' <span class="muted">· {e(x["ciudad"])} · <a href="{e(x.get("fuente") or "")}" rel="noopener">{e(T["localizador"])}</a></span></li>' for x in tie],
                    e(T['nota_marcas'].format(f=fmt_fecha(load('indice/marcas.json')['fecha']))))
    html_ += bloque(T['h_aviacion'], [f'\n            <li><strong>{e(x["operador"])}</strong>: {e(T["fbo_en"].format(a=x["aeropuerto"], i=x["iata"]))} <span class="muted">· <a href="{e(x["fuente"])}" rel="noopener">{e(dominio_corto(x["fuente"]))}</a></span></li>' for x in fbo],
                    e(T['nota_aviacion'].format(f=fmt_fecha(load('indice/aviacion.json')['fecha']))))
    total = f'{f["total"]:.1f}'.replace('.', ',')
    lead = T['lead'].format(n=name, p=f['pos'], t=len(_IDX_FILAS), x=total)
    return (f'\n    <section class="wrap prose" id="en-datos">\n        <h2>{e(T["h2"].format(n=name))}</h2>'
            f'\n        <p>{e(lead)} <a href="/observatorio/indice-mejor-imposible/">{e(T["ver_indice"])}</a>.</p>{html_}\n    </section>')


def build_dest(d):
    items = dest_items(d)
    name = tr(d['nombre'])
    by_cat = {}
    for it in items:
        by_cat.setdefault(it['categoria'], []).append(it)
    for lst in by_cat.values():
        lst.sort(key=lambda i: (RANK_POS.get(i['id'], ('', 99))[1], i['nombre']))
    here = {'coordenadas': {'lat': d['centro'][0], 'lon': d['centro'][1]}, 'nombre': '', 'id': ''}
    ap = nearest(here, 'aeropuerto')
    ncat = len(by_cat)
    lead = ui('dest.guide.lead', c=len(items), k=ncat, a=ap['nombre'], m=ap['min']) if ap else ui('dest.guide.lead0', c=len(items), k=ncat)
    sections, ld_items, pts = '', [], []
    for cat in HOME_CHIPS:
        lst = by_cat.get(cat)
        if not lst:
            continue
        cards = ''
        for it in lst:
            rk = RANK_POS.get(it['id'])
            rank = f'<span class="badge ok">{e(ui("dest.rank", n=rk[1], t=rk[2]))}</span>' if rk else ''
            spec = spec_text(cat, it['ficha'])
            cards += (f'\n            <li class="dealer">\n                {ph_box(it, "card-photo")}\n                <p class="city">{e(it["lugar"])} {rank}</p>'
                      f'\n                <h3><a href="{item_url(it["id"])}">{e(it["nombre"])}</a></h3>'
                      f'\n                <p>{e(si_tr(it["por_que"]))}</p>'
                      + (f'\n                <p class="muted">{e(spec)}</p>' if spec else '') + f'\n                {save_btn(it["id"])}\n            </li>')
            ld_items.append(list_entry(len(ld_items) + 1, it))
            c = coords(it)
            if c:
                pts.append({'n': it['nombre'], 'lat': c[0], 'lon': c[1], 'k': 'p', 'i': cat})
        hc = hc_de_destino(d['slug']) if cat == 'hoteles-de-lujo' else None
        mas = f'\n        <p><a href="{u(hc_path(hc))}">{e(hc["titulo"])} <span aria-hidden="true">→</span></a></p>' if hc else ''
        sections += f'''
    <section class="wrap dir-brand" aria-labelledby="c-{cat}">
        <h2 id="c-{cat}"><a href="{u(f"/ranking/{cat}/")}">{e(t(CATS[cat]["corto"]))}</a></h2>
        <ul class="dealers">{cards}
        </ul>{mas}
    </section>'''
    if ap and ap.get('geo'):
        pts.append({'n': ap['nombre'], 'lat': ap['geo'][0], 'lon': ap['geo'][1], 'k': 'a', 'i': 'airport'})
    ids = {i['id'] for i in items}
    zplans = [p for p in all_plans() if any((s.get('ref') in ids) for dd in p['dias'] for s in dd['pasos'])]
    extra = ''
    if zplans:
        chips = ''.join(f'\n            <a href="{u("/planes/" + p["slug"] + "/")}">{e(t(p["titulo"]))}</a>' for p in zplans)
        extra += f'\n        <p class="label">{e(ui("nav.plans"))}</p>\n        <nav class="chips" aria-label="{e(ui("nav.plans"))}">{chips}\n        </nav>'
    links = ''
    if d.get('tiendas'):
        links += f'\n            <a href="{u("/ranking/compras-de-lujo/tiendas/")}?ciudad={d["tiendas"]}">{e(ui("dest.guide.shops"))}</a>'
    if d.get('concesionarios'):
        links += f'\n            <a href="{u("/motor/marcas/")}?ciudad={d["concesionarios"]}">{e(ui("dest.guide.dealers"))}</a>'
    if links:
        extra += f'\n        <p class="label">{e(ui("dest.guide.more"))}</p>\n        <nav class="chips" aria-label="{e(ui("dest.guide.more"))}">{links}\n        </nav>'
    # próximos eventos del destino y guías prácticas que lo citan (enlazado interno hacia eventos y guías)
    hoy = datetime.date.today().isoformat()
    evs_d = sorted((x for x in load('eventos.json')['eventos'] if x.get('publicar') and x.get('destino') == d['slug'] and fin_evento(x) >= hoy),
                   key=lambda x: x.get('inicio') or x.get('mes_aprox') or '')
    ev_html = ''
    if evs_d:
        li = ''.join(f'\n            <li><a href="{u("/eventos/" + x["id"] + "/")}">{e(x["nombre"])}</a> <span class="muted">{e(fechas_evento(x))} · {e(tr(x["lugar"]))}</span></li>' for x in evs_d[:8])
        ev_html = (f'\n    <section class="wrap prose" id="eventos">\n        <h2>{e(ui("dest.guide.events", n=name))}</h2>\n        <ul class="guia-lista">{li}\n        </ul>'
                   f'\n        <p><a href="{u("/eventos/")}">{e(ui("nav.events"))} <span aria-hidden="true">→</span></a></p>\n    </section>')
    sections += dest_datos(d, name) + ev_html + guias_block(guias_rel(dest=d['slug'], limite=20))
    mp = (f'<div class="map live" id="plan-map" role="region" aria-label="{e(ui("dest.guide.map_aria", n=name))}" '
          f'data-points="{e(json.dumps(pts, ensure_ascii=False))}"></div>') if pts else ''
    about = ''
    ctx = [c for c in d.get('contexto', []) if ok_tr(c)]
    if ctx:
        paras = ''.join(f'\n            <p>{e(t(c))}</p>' for c in ctx)
        srcs = ''.join(f'<li><a href="{e(x)}" rel="noopener">{e(x.split("/")[2].replace("www.", ""))}</a></li>' for x in d.get('fuentes', []))
        about = (f'\n    <section class="wrap prose item-ctx">\n        <h2>{e(ui("dest.guide.about"))}</h2>{paras}'
                 + (f'\n        <ul class="sources">{srcs}</ul>' if srcs else '') + '\n    </section>')
    path = f'/destinos/{d["slug"]}/'
    crumb = [(ui('crumb.home'), u(HOME)), (ui('dest.h1'), u('/destinos/')), (name, None)]
    title = ui('dest.guide.title', n=name)
    if len(title) > 65:  # destinos de nombre largo («Marbella y la Costa del Sol»): versión corta
        title = ui('dest.guide.title_short', n=name)
    desc = ui('dest.guide.desc', n=name)
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(ui('dest.guide.eyebrow'))}</p>
        <h1>{e(name)}</h1>
        <p class="lead-text">{e(lead)}</p>
    </section>
{about}
    <section class="wrap">{mp}</section>{sections}
    <section class="wrap dir-brand">{extra}
        <p><a href="{u('/destinos/')}">{e(ui('dest.guide.back'))}</a></p>
    </section>
</main>
'''
    dest_ld = {"@type": "TouristDestination", "@id": dest_id(d), "name": name, "url": SITE + u(path),
               "geo": {"@type": "GeoCoordinates", "latitude": d['centro'][0], "longitude": d['centro'][1]},
               "containedInPlace": {"@type": "Country", "name": "España"},
               "containsPlace": [{"@type": ent_type(it), "@id": ent_id(it['id']), "name": it['nombre']}
                                 for it in items if ent_type(it) != 'Organization']}
    lds = [webpage('CollectionPage', path, title, desc, about={"@id": dest_id(d)}), dest_ld,
           {"@type": "ItemList", "name": title, "itemListElement": ld_items}, bc_ld(crumb)]
    html_page = page(path, f'{title} · Mejor Imposible', desc, lds, body)
    write(path + 'index.html', html_page.replace('</body>', MAP_JS + '\n</body>') if mp else html_page)


def build_search():
    idx = []
    for it in ITEMS.values():
        cat = it['categoria']
        idx.append({'id': it['id'], 'n': it['nombre'], 'p': it['lugar'], 'c': cat, 'z': it['zona'], 'u': item_url(it['id']),
                    's': spec_text(cat, it['ficha']), 'w': si_tr(it['por_que']), **({'f': mini(it)} if mini(it) else {}), **(viaje_datos(it) if LANG == 'es' else {})})
    USED.extend(it for it in ITEMS.values() if it.get('foto_real'))  # el buscador puede mostrar cualquiera: se acreditan todas
    idx.sort(key=lambda x: (HOME_CHIPS.index(x['c']) if x['c'] in HOME_CHIPS else 99, x['n']))
    write('/buscar/indice.json', json.dumps(idx, ensure_ascii=False, separators=(',', ':')))
    cat_opts = f'<option value="">{e(ui("search.all_cats"))}</option>' + ''.join(
        f'<option value="{c}">{e(t(CATS[c]["corto"]))}</option>' for c in HOME_CHIPS if c in CATS)
    zone_opts = ''.join(f'<option value="{"" if z == "todas" else z}">{e(ui("zone." + z))}</option>' for z in ZONE_KEYS)
    labels = {t(CATS[c]['corto']): c for c in HOME_CHIPS if c in CATS}
    cat_names = json.dumps({c: t(CATS[c]['corto']) for c in HOME_CHIPS if c in CATS}, ensure_ascii=False)
    zone_names = json.dumps({z: ui('zone.' + z) for z in ZONE_KEYS if z != 'todas'}, ensure_ascii=False)
    crumb = [(ui('crumb.home'), u(HOME)), (ui('search.h1'), None)]
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <h1>{e(ui('search.h1'))}</h1>
        <p class="lead-text">{e(ui('search.lead'))}</p>
        <form class="search" id="search" role="search" data-index="{u('/buscar/')}indice.json" data-cats="{e(cat_names)}" data-zones="{e(zone_names)}"
              data-save="{e(ui('save.off'))}" data-saved="{e(ui('save.on'))}" data-none="{e(ui('search.none'))}" data-count="{e(ui('search.count'))}" data-count1="{e(ui('search.count1'))}">
            <label class="sr" for="q">{e(ui('search.label'))}</label>
            <input id="q" name="q" type="search" autocomplete="off" placeholder="{e(ui('search.placeholder'))}">
            <label class="sr" for="cat">{e(ui('search.cat'))}</label>
            <select id="cat" name="cat">{cat_opts}</select>
            <label class="sr" for="zone">{e(ui('search.zone'))}</label>
            <select id="zone" name="zone">{zone_opts}</select>
        </form>
        <p class="muted count" id="count" aria-live="polite"></p>
    </section>
    <section class="wrap">
        <ul class="dealers results" id="results"></ul>
        <noscript><p>{e(ui('search.noscript'))}</p></noscript>
    </section>
</main>
<script src="/assets/buscar.js" defer></script>
'''
    write('/buscar/index.html', page('/buscar/', f'{ui("search.title")} · Mejor Imposible', ui('search.desc'),
                                     [webpage('WebPage', '/buscar/', ui('search.title'), ui('search.desc')), bc_ld(crumb)], body))



def save_btn(ref):
    return (f'<button type="button" class="save" data-ref="{ref}" data-on="{e(ui("save.on"))}" data-off="{e(ui("save.off"))}" '
            f'aria-pressed="false">{e(ui("save.off"))}</button>')


def trip_plan():
    """Presupuesto y perfil de «Mi viaje» con los precios y datos comprobados (solo en español)."""
    if LANG != 'es':
        return ''
    T = OBS['viaje']
    opts = ''.join(f'<option value="{k}">{e(v)}</option>' for k, v in T['perfiles'].items())
    return f"""    <section class="wrap prose" id="trip-plan" hidden data-t="{e(json.dumps(T['js'], ensure_ascii=False))}">
        <h2>{e(T['h'])}</h2>
        <div class="trip-form no-print">
            <label>{e(T['personas'])} <input type="number" id="tp-pers" min="1" max="20" value="2" inputmode="numeric"></label>
            <label>{e(T['noches'])} <input type="number" id="tp-noches" min="1" max="30" value="1" inputmode="numeric"></label>
            <label>{e(T['perfil'])} <select id="tp-perfil">{opts}</select></label>
        </div>
        <div id="tp-out" aria-live="polite"></div>
        <p class="muted">{e(T['nota'])} <a href="/observatorio/indice-de-precios/">{e(OBS['indice']['titulo'])}</a></p>
    </section>"""


def build_trip():
    USED.extend(it for it in ITEMS.values() if it.get('foto_real'))  # la lista del viaje puede mostrar cualquiera
    cat_names = json.dumps({c: t(CATS[c]['corto']) for c in HOME_CHIPS if c in CATS}, ensure_ascii=False)
    crumb = [(ui('crumb.home'), u(HOME)), (ui('trip.h1'), None)]
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <h1>{e(ui('trip.h1'))}</h1>
        <p class="lead-text">{e(ui('trip.lead'))}</p>
        <div id="trip" data-index="{u('/buscar/')}indice.json" data-cats="{e(cat_names)}" data-count="{e(ui('trip.count'))}" data-count1="{e(ui('trip.count1'))}"
             data-rm="{e(ui('trip.remove'))}" data-copied="{e(ui('trip.copied'))}">
            <p class="muted" id="trip-shared" hidden>{e(ui('trip.shared'))}</p>
            <div class="trip-actions" id="trip-actions" hidden>
                <button type="button" id="trip-print">{e(ui('trip.print'))}</button>
                <button type="button" id="trip-copy">{e(ui('trip.copy'))}</button>
                <button type="button" id="trip-save" hidden>{e(ui('trip.save_shared'))}</button>
                <button type="button" id="trip-clear">{e(ui('trip.clear'))}</button>
            </div>
            <p class="muted" id="trip-count" aria-live="polite" hidden></p>
        </div>
    </section>
{trip_plan()}
    <section class="wrap">
        <p id="trip-msg">{e(ui('trip.empty'))}</p>
        <ul id="trip-list"></ul>
        <noscript><p>{e(ui('trip.noscript'))}</p></noscript>
    </section>
</main>
'''
    write('/mi-viaje/index.html', page('/mi-viaje/', f'{ui("trip.title")} · Mejor Imposible', ui('trip.desc'),
                                       [webpage('WebPage', '/mi-viaje/', ui('trip.title'), ui('trip.desc'),
                                                mainEntity={"@id": SITE + u('/mi-viaje/') + '#app'}),
                                        {"@type": "WebApplication", "@id": SITE + u('/mi-viaje/') + '#app', "name": ui('trip.title'),
                                         "description": ui('trip.desc'), "url": SITE + u('/mi-viaje/'), "inLanguage": LANG,
                                         "applicationCategory": "TravelApplication", "operatingSystem": "Any", "browserRequirements": "Requires JavaScript",
                                         "isAccessibleForFree": True, "offers": {"@type": "Offer", "price": "0", "priceCurrency": "EUR"},
                                         "provider": {"@id": ORG_ID}, "creator": {"@id": PERSON_ID}},
                                        bc_ld(crumb)], body))



MESES = {
    'es': ['enero', 'febrero', 'marzo', 'abril', 'mayo', 'junio', 'julio', 'agosto', 'septiembre', 'octubre', 'noviembre', 'diciembre'],
    'en': ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'],
    'fr': ['janvier', 'février', 'mars', 'avril', 'mai', 'juin', 'juillet', 'août', 'septembre', 'octobre', 'novembre', 'décembre'],
    'de': ['Januar', 'Februar', 'März', 'April', 'Mai', 'Juni', 'Juli', 'August', 'September', 'Oktober', 'November', 'Dezember'],
    'pt': ['janeiro', 'fevereiro', 'março', 'abril', 'maio', 'junho', 'julho', 'agosto', 'setembro', 'outubro', 'novembro', 'dezembro'],
    'it': ['gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio', 'agosto', 'settembre', 'ottobre', 'novembre', 'dicembre'],
}


def fmt_fecha(iso):
    y, m, d_ = (int(x) for x in iso.split('-'))
    mes = MESES[LANG][m - 1]
    return {'es': f'{d_} de {mes} de {y}', 'pt': f'{d_} de {mes} de {y}', 'en': f'{mes} {d_}, {y}', 'fr': f'{d_} {mes} {y}' if d_ > 1 else f'1er {mes} {y}',
            'de': f'{d_}. {mes} {y}', 'it': f'{d_} {mes} {y}'}[LANG]


def cal_fecha(x):
    if x.get('texto'):
        return tr(x['texto'])
    y, m = (int(v) for v in x['ym'].split('-'))
    txt = f"{MESES[LANG][m - 1]} {y}" if LANG != 'en' else f"{MESES['en'][m - 1]} {y}"
    return txt + (' ' + ui('chg.est') if x.get('est') else '')


def build_novedades():
    cam = sorted(load('cambios.json')['cambios'], key=lambda c: c['fecha'], reverse=True)
    cal = load('calendario.json')['fuentes'] if exists('calendario.json') else []
    news = ''.join(
        f'\n        <article class="chg"><p class="eyebrow"><time datetime="{c["fecha"]}">{e(fmt_fecha(c["fecha"]))}</time></p>'
        f'<h3>{e(t(c["titulo"]))}</h3><p>{e(t(c["texto"]))}</p></article>' for c in cam if all([ok_tr(c['titulo']), ok_tr(c['texto'])]))
    rows = ''
    for f in [c for c in cal if not c.get('interno')]:
        name = e(TEXT[LANG].get(f['fuente'], f['fuente']) if LANG != 'es' else f['fuente'])  # nombres propios (DJ Mag...) pueden quedar sin traducir
        if f.get('url'):
            name = f'<a href="{e(f["url"])}" rel="noopener">{name}</a>'
        rows += (f'\n            <tr><th scope="row">{name}</th><td>{e(t(f["que_publica"]))}</td>'
                 f'<td>{e(cal_fecha(f["ultima"]))}</td><td>{e(cal_fecha(f["proxima"]))}</td></tr>')
    table = ''
    if rows:
        table = f'''
    <section class="wrap prose" aria-labelledby="h-cal">
        <h2 id="h-cal">{e(ui('chg.cal_h'))}</h2>
        <p>{e(ui('chg.cal_lead'))}</p>
        <div class="table-wrap"><table class="cal">
            <thead><tr><th scope="col">{e(ui('chg.col_source'))}</th><th scope="col">{e(ui('chg.col_what'))}</th><th scope="col">{e(ui('chg.col_last'))}</th><th scope="col">{e(ui('chg.col_next'))}</th></tr></thead>
            <tbody>{rows}
            </tbody></table></div>
        <p class="muted">{e(ui('chg.cal_note'))}</p>
    </section>'''
    crumb = [(ui('crumb.home'), u(HOME)), (ui('chg.h1'), None)]
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <h1>{e(ui('chg.h1'))}</h1>
        <p class="lead-text">{e(ui('chg.lead'))}</p>
    </section>
    <section class="wrap prose" aria-labelledby="h-news">
        <h2 id="h-news">{e(ui('chg.news'))}</h2>{news}
    </section>{table}
</main>
'''
    write('/novedades/index.html', page('/novedades/', f'{ui("chg.title")} · Mejor Imposible', ui('chg.desc'),
                                        [webpage('WebPage', '/novedades/', ui('chg.title'), ui('chg.desc')), bc_ld(crumb)], body))



INTERESES = load('intereses.json')['intereses']


def interes_datos(x):
    lugares = []
    for cat, n in x['lugares']:
        entries, _ = ranking_entries(cat)
        lugares += [(cat, en['item']) for en in entries[:n]]
    if x.get('planes'):
        planes = [p for p in all_plans() if p['slug'] in x['planes']]
        planes.sort(key=lambda p: x['planes'].index(p['slug']))
    else:
        planes = [p for p in all_plans() if len(p['dias']) <= x.get('planes_max_dias', 2)]
    return lugares, planes


def build_interes(x):
    lugares, planes = interes_datos(x)
    name = t(x['nombre'])
    cards, ld_items = '', []
    for cat, it in lugares:
        rk = RANK_POS.get(it['id'])
        rank = f'<span class="badge ok">{e(ui("dest.rank", n=rk[1], t=rk[2]))}</span>' if rk else ''
        spec = spec_text(cat, it['ficha'])
        cards += (f'\n            <li class="dealer">\n                {ph_box(it, "card-photo")}\n                <p class="city">{e(t(CATS[cat]["corto"]))} · {e(it["lugar"])} {rank}</p>'
                  f'\n                <h3><a href="{item_url(it["id"])}">{e(it["nombre"])}</a></h3>'
                  f'\n                <p>{e(si_tr(it["por_que"]))}</p>'
                  + (f'\n                <p class="muted">{e(spec)}</p>' if spec else '') + f'\n                {save_btn(it["id"])}\n            </li>')
        ld_items.append(list_entry(len(ld_items) + 1, it))
    cats_used = []
    for cat, _ in x['lugares']:
        if cat not in cats_used:
            cats_used.append(cat)
    more = ''.join(f'\n            <a href="{u(f"/ranking/{c}/")}">{e(ui("int.ranking", c=t(CATS[c]["corto"])))}</a>' for c in cats_used)
    plan_cards = ''.join(
        f'\n                <a href="{u("/planes/" + p["slug"] + "/")}">{ph_box(plan_cover(p), "t3")}<p class="meta">{e(t(p["meta_corta"]))}</p><p class="ptitle">{e(t(p["titulo"]))}</p></a>'
        for p in planes)
    plans_html = ''
    if planes:
        plans_html = f'''
    <section class="plans" aria-labelledby="int-planes">
        <div class="wrap">
            <h2 id="int-planes">{e(ui('nav.plans'))}</h2>
            <div class="plan-grid">{plan_cards}
            </div>
        </div>
    </section>'''
    path = f'/intereses/{x["slug"]}/'
    crumb = [(ui('crumb.home'), u(HOME)), (name, None)]
    title, desc = ui('int.title', n=name), ui('int.desc', n=name.lower() if LANG != 'de' else name)
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(ui('int.eyebrow'))}</p>
        <h1>{e(name)}</h1>
        <p class="lead-text">{e(t(x['lead']))}</p>
    </section>
    <section class="wrap dir-brand" aria-labelledby="int-lugares">
        <h2 id="int-lugares">{e(ui('int.places'))}</h2>
        <ul class="dealers">{cards}
        </ul>
        <nav class="chips" aria-label="{e(ui('int.places'))}">{more}
        </nav>
    </section>{plans_html}
    <section class="wrap dir-brand"><p><a href="{u(HOME)}">{e(ui('int.back'))}</a></p></section>
</main>
'''
    lds = [webpage('CollectionPage', path, title, desc), {"@type": "ItemList", "name": title, "itemListElement": ld_items}, bc_ld(crumb)]
    write(path + 'index.html', page(path, f'{title} · Mejor Imposible', desc, lds, body))


def interests_home():
    cards = ''
    for x in INTERESES:
        lugares, planes = interes_datos(x)
        cards += (f'\n            <a href="{u("/intereses/" + x["slug"] + "/")}"><span class="ititle">{e(t(x["nombre"]))}</span>'
                  f'<span class="itxt">{e(t(x["lead"]))}</span><span class="icount">{e(ui("int.count", p=len(lugares), q=len(planes)))}</span></a>')
    cards += exp_home_card()
    return f'''
    <section class="wrap interests" aria-labelledby="intereses-h">
        <h2 id="intereses-h">{e(ui('home.interests_h'))}</h2>
        <p class="lead">{e(ui('home.interests_lead'))}</p>
        <div class="interest-grid">{cards}
        </div>
    </section>
'''


EXP = load('experiencias.json')


def exp_bloques():
    """Bloques del hub de experiencias con sus guías, rankings y planes publicados en el idioma actual."""
    gs = {g['slug']: g for g in cargar_guias()}
    ps = {p['slug']: p for p in all_plans()}
    out = []
    for b in EXP['bloques']:
        out.append((b, [gs[s] for s in b['guias'] if s in gs], [c for c in b['rankings'] if c in CATS], [ps[s] for s in b['planes'] if s in ps]))
    return out


def exp_home_card():
    bl = exp_bloques()
    n_g, n_p = sum(len(x[1]) for x in bl), sum(len(x[3]) for x in bl)
    cuenta = ui('exp.count', g=n_g, q=n_p) if n_g else ui('exp.count', g=0, q=n_p).split(' · ')[1]
    return (f'\n            <a href="{u("/experiencias/")}"><span class="ititle">{e(ui("exp.short"))}</span>'
            f'<span class="itxt">{e(t(EXP["lead"]).split(":")[0].strip())}</span><span class="icount">{e(cuenta)}</span></a>')


def build_experiencias():
    """Hub de experiencias: agrupa guías, rankings y planes ya publicados en cuatro bloques. No añade datos propios."""
    path = '/experiencias/'
    titulo, lead = t(EXP['titulo']), t(EXP['lead'] if cargar_guias() else EXP['lead_sin_guias'])  # sin guías no se prometen precios
    secciones, ld_items = '', []
    for b, guias, cats, planes in exp_bloques():
        hid = 'exp-' + b['slug']
        gcards = ''.join(
            f'\n                <article class="ev">\n                    <p class="eyebrow">{e(ui("guide.eyebrow"))}</p>\n                    <h3><a href="{u("/guias/" + g["slug"] + "/")}">{e(tr(g["titulo"]))}</a></h3>'
            f'\n                    <p>{e(tr(g["resumen"]))}</p>\n                </article>' for g in guias)
        chips = ''.join(f'\n                <a href="{u(f"/ranking/{c}/")}">{e(ui("int.ranking", c=t(CATS[c]["corto"])))}</a>' for c in cats)
        pcards = ''.join(
            f'\n                <a href="{u("/planes/" + p["slug"] + "/")}">{ph_box(plan_cover(p), "t3")}<p class="meta">{e(t(p["meta_corta"]))}</p><p class="ptitle">{e(t(p["titulo"]))}</p></a>'
            for p in planes)
        pend = f'\n            <p class="muted">{e(ui("exp.pending", x=t(b["sin_guia"])))}</p>' if b.get('sin_guia') and cargar_guias() else ''
        secciones += (f'\n    <section class="wrap dir-brand exp-block" aria-labelledby="{hid}">\n        <h2 id="{hid}">{e(t(b["nombre"]))}</h2>\n        <p class="lead">{e(t(b["lead"]))}</p>'
                      + (f'\n        <div class="ev-list">{gcards}\n        </div>' if gcards else '')
                      + (f'\n        <nav class="chips" aria-label="{e(t(b["nombre"]))}">{chips}\n        </nav>' if chips else '')
                      + (f'\n        <div class="plan-grid">{pcards}\n        </div>' if pcards else '')
                      + pend + '\n    </section>')
        for g in guias:
            ld_items.append({"@type": "ListItem", "position": len(ld_items) + 1, "url": SITE + u('/guias/' + g['slug'] + '/'), "name": tr(g['titulo'])})
        for c in cats:
            ld_items.append({"@type": "ListItem", "position": len(ld_items) + 1, "url": SITE + u(f'/ranking/{c}/'), "name": t(CATS[c]['titulo'])})
        for p in planes:
            ld_items.append({"@type": "ListItem", "position": len(ld_items) + 1, "url": SITE + u('/planes/' + p['slug'] + '/'), "name": t(p['titulo'])})
    todas = (f'\n    <section class="wrap dir-brand"><p><a href="{u("/guias/")}">{e(ui("guide.all"))}</a></p></section>'
             if cargar_guias() else '')
    crumb = [(ui('crumb.home'), u(HOME)), (ui('exp.short'), None)]
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(ui('exp.eyebrow'))}</p>
        <h1>{e(titulo)}</h1>
        <p class="lead-text">{e(lead)}</p>
    </section>{secciones}{todas}
</main>
'''
    desc = recorta(lead)
    lds = [webpage('CollectionPage', path, titulo, desc), {"@type": "ItemList", "name": titulo, "numberOfItems": len(ld_items), "itemListElement": ld_items}, bc_ld(crumb)]
    write(path + 'index.html', page(path, f'{titulo} · Mejor Imposible', desc, lds, body))


def fechas_evento(x):
    if x.get('inicio'):
        a = datetime.date.fromisoformat(x['inicio'])
        b = datetime.date.fromisoformat(x['fin']) if x.get('fin') else a
        ma, mb, y = MESES[LANG][a.month - 1], MESES[LANG][b.month - 1], b.year
        if a == b:
            return fmt_fecha(x['inicio'])
        same = (a.month == b.month and a.year == b.year)
        if LANG == 'es':
            return f'{a.day} al {b.day} de {ma} de {y}' if same else f'{a.day} de {ma} al {b.day} de {mb} de {y}'
        if LANG == 'pt':
            return f'{a.day} a {b.day} de {ma} de {y}' if same else f'{a.day} de {ma} a {b.day} de {mb} de {y}'
        if LANG == 'en':
            return f'{ma} {a.day}–{b.day}, {y}' if same else f'{ma} {a.day} – {mb} {b.day}, {y}'
        if LANG == 'fr':
            return f'du {a.day} au {b.day} {ma} {y}' if same else f'du {a.day} {ma} au {b.day} {mb} {y}'
        if LANG == 'de':
            return f'{a.day}.–{b.day}. {ma} {y}' if same else f'{a.day}. {ma} – {b.day}. {mb} {y}'
        return f'dal {a.day} al {b.day} {ma} {y}' if same else f'dal {a.day} {ma} al {b.day} {mb} {y}'
    return cal_fecha({'ym': x['mes_aprox']})


def fin_evento(x):
    if x.get('fin') or x.get('inicio'):
        return x.get('fin') or x['inicio']
    y, m = (int(v) for v in x['mes_aprox'].split('-'))
    nxt = datetime.date(y + (m == 12), m % 12 + 1, 1)
    return (nxt - datetime.timedelta(days=1)).isoformat()


EV_SCRIPT = '''
<script>
(function () {
    var today = new Date().toISOString().slice(0, 10), cat = 'todas';
    var items = document.querySelectorAll('.ev'), months = document.querySelectorAll('.ev-month'), none = document.getElementById('ev-none');
    function apply() {
        var shown = 0;
        items.forEach(function (el) {
            var show = el.dataset.end >= today && (cat === 'todas' || el.dataset.cat === cat);
            el.hidden = !show; if (show) shown++;
        });
        months.forEach(function (m) { m.hidden = !m.querySelector('.ev:not([hidden])'); });
        none.hidden = shown > 0;
        document.querySelectorAll('[data-ev-cat]').forEach(function (b) { b.setAttribute('aria-pressed', String(b.dataset.evCat === cat)); });
    }
    document.querySelectorAll('[data-ev-cat]').forEach(function (b) { b.addEventListener('click', function () { cat = b.dataset.evCat; apply(); }); });
    apply();
})();
</script>'''


def build_eventos():
    evs = [x for x in load('eventos.json')['eventos'] if x.get('publicar')]
    evs.sort(key=lambda x: x.get('inicio') or (x['mes_aprox'] + '-01'))
    dest_names = {d['slug']: tr(d['nombre']) for d in DESTS}
    cats = []
    for x in evs:
        if x['categoria'] not in cats:
            cats.append(x['categoria'])
    chips = f'<button type="button" data-ev-cat="todas" aria-pressed="true">{e(ui("ev.all"))}</button>' + ''.join(
        f'<button type="button" data-ev-cat="{c}" aria-pressed="false">{e(ui("ev.cat." + c))}</button>' for c in cats)
    sections, cur, buf, ld = '', None, '', []
    for x in evs + [None]:
        ym = None if x is None else (x.get('inicio') or x['mes_aprox'] + '-01')[:7]
        if cur and ym != cur:
            y, m = (int(v) for v in cur.split('-'))
            sections += (f'\n    <section class="wrap ev-month" aria-label="{MESES[LANG][m - 1]} {y}">\n        <h2>{e(MESES[LANG][m - 1].capitalize() if LANG != "en" else MESES[LANG][m - 1])} {y}</h2>'
                         f'\n        <div class="ev-list">{buf}\n        </div>\n    </section>')
            buf = ''
        cur = ym
        if x is None:
            break
        ok = x['confianza'] == 'alta'
        badge = f'<span class="badge{" ok" if ok else ""}">{e(ui("ev.confirmed" if ok else "ev.tbc"))}</span>'
        guide = (f' · <a href="{u("/destinos/" + x["destino"] + "/")}">{e(ui("ev.guide", n=dest_names[x["destino"]]))}</a>'
                 if x.get('destino') in dest_names else '')
        buf += (f'\n            <article class="ev" data-cat="{x["categoria"]}" data-end="{fin_evento(x)}">'
                f'\n                <p class="eyebrow">{e(fechas_evento(x))} {badge}</p>'
                f'\n                <h3><a href="{u("/eventos/" + x["id"] + "/")}">{e(x["nombre"])}</a></h3>'
                f'\n                <p class="city">{e(ui("ev.cat." + x["categoria"]))} · {e(tr(x["lugar"]))}</p>'
                f'\n                <p>{e(si_tr(x["que_es"]))}</p>'
                f'\n                <p class="muted"><a href="{e(x["fuente_url"])}" rel="noopener">{e(ui("ev.source"))}</a>{guide}</p>\n            </article>')
        ld.append({"@type": "Event", "name": x['nombre'], "location": {"@type": "Place", "name": tr(x['lugar']), "address": {"@type": "PostalAddress", "addressCountry": "ES"}},
                   **({"startDate": x['inicio']} if x.get('inicio') else {}), **({"endDate": x['fin']} if x.get('fin') else {}),
                   **({"description": tr(x['que_es'])} if ok_tr(x['que_es']) else {}), "url": x['fuente_url'], "eventStatus": "https://schema.org/EventScheduled"})
    crumb = [(ui('crumb.home'), u(HOME)), (ui('ev.h1'), None)]
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <h1>{e(ui('ev.h1'))}</h1>
        <p class="lead-text">{e(ui('ev.lead'))}</p>
        <div class="chips left" role="group" aria-label="{e(ui('search.cat'))}">{chips}</div>
    </section>{sections}
    <section class="wrap prose">
        <p id="ev-none" hidden>{e(ui('ev.none'))}</p>
        <p class="muted">{e(ui('ev.note'))}</p>
    </section>
</main>
{EV_SCRIPT}
'''
    path = '/eventos/'
    lds = [webpage('CollectionPage', path, ui('ev.title'), ui('ev.desc')), {"@type": "ItemList", "name": ui('ev.title'), "numberOfItems": len(ld),
           "itemListElement": [{"@type": "ListItem", "position": i + 1, "item": ev} for i, ev in enumerate(ld)]}, bc_ld(crumb)]
    write(path + 'index.html', page(path, f'{ui("ev.title")} · Mejor Imposible', ui('ev.desc'), lds, body))


def recorta(s, n=158):
    """Texto para meta description: corta en palabra y añade puntos suspensivos si hace falta."""
    s = re.sub(r'\s+', ' ', s).strip()
    if len(s) <= n:
        return s
    return s[:n].rsplit(' ', 1)[0].rstrip(',;:.') + '…'


def build_evento(x):
    """Ficha propia de un evento, escrita para que la lean personas y la citen los asistentes de IA:
    respuesta primero, datos clave, párrafos cortos, preguntas frecuentes, novedades acumuladas y fuentes."""
    if LANG != 'es':  # solo lo traducido
        x = {**x, 'datos': {k: v for k, v in x.get('datos', {}).items() if k in ('organizador', 'web_oficial') or ok_tr(v)},
             'consiste': [p for p in x.get('consiste', []) if ok_tr(p)],
             'faq': [f for f in x.get('faq', []) if all([ok_tr(f['p']), ok_tr(f['r'])])]}
    name, lugar = x['nombre'], tr(x['lugar'])
    when = fechas_evento(x)
    ok = x['confianza'] == 'alta'
    badge_txt = ui("ev.confirmed" if ok else "ev.tbc")
    badge = f'<span class="badge{" ok" if ok else ""}">{e(badge_txt)}</span>'
    datos = x.get('datos', {})
    resumen = (si_tr(x['resumen']) if x.get('resumen') else '') or si_tr(x['que_es'])
    descr = resumen or f'{name}: {when} · {lugar}'
    dest_names = {d['slug']: tr(d['nombre']) for d in DESTS}
    path = f'/eventos/{x["id"]}/'
    page_url = SITE + u(path)

    # ---- datos clave
    rows = [('ev.f.type', e(ui('ev.cat.' + x['categoria']))), ('ev.page.when', f'<time datetime="{x["inicio"]}">{e(when)}</time>' if x.get('inicio') else e(when)), ('ev.page.where', e(lugar))]
    for k, key in (('organizador', 'ev.f.organizer'), ('edicion', 'ev.f.edition'), ('horario', 'ev.f.schedule'), ('entradas', 'ev.f.tickets'), ('acceso', 'ev.f.access')):
        if datos.get(k):
            rows.append((key, e(tr(datos[k]))))
    if datos.get('web_oficial'):
        rows.append(('ev.f.web', f'<a href="{e(datos["web_oficial"])}" rel="noopener">{e(dominio_corto(datos["web_oficial"]))}</a>'))
    rows.append(('ev.f.status', e(badge_txt)))
    facts = ''.join(f'\n            <dt>{e(ui(k))}</dt><dd>{v}</dd>' for k, v in rows)

    # ---- qué es y en qué consiste
    about = ''
    if x.get('consiste'):
        paras = ''.join(f'\n        <p>{e(tr(p))}</p>' for p in x['consiste'])
        about = f'\n    <section class="wrap prose" id="que-es">\n        <h2>{e(ui("ev.page.about"))}</h2>{paras}\n    </section>'

    # ---- preguntas frecuentes (si la ficha aún no tiene, salen de los datos; después, del enriquecimiento)
    # Cada pregunta: (pregunta, respuesta, enlaces [(texto, url)]). Las derivadas solo usan campos públicos de la ficha
    # (nunca la nota interna): qué es, fecha confirmada o no, fuente principal y guías relacionadas.
    qa = []
    if not x.get('faq'):
        guias_faq = [g_ for g_ in cargar_guias() if g_['slug'] in x.get('guias', [])]
        src_dom = dominio_corto(x['fuente_url'])
        qa += [(ui('ev.q.what', n=name), resumen, [])] if resumen else []
        qa += [(ui('ev.q.when', n=name), ui('ev.a.when', n=name, f=when), []),
               (ui('ev.q.where', n=name), ui('ev.a.where', n=name, l=lugar), []),
               (ui('ev.q.conf', n=name), ui('ev.a.conf.ok' if ok else 'ev.a.conf.tbc'), []),
               (ui('ev.q.src', n=name), ui('ev.a.src', d=src_dom), [(src_dom, x['fuente_url'])])]
        if guias_faq:
            qa.append((ui('ev.q.book', n=name), ui('ev.a.book', g='; '.join(f'«{tr(g_["titulo"])}»' for g_ in guias_faq)),
                       [(tr(g_['titulo']), u('/guias/' + g_['slug'] + '/')) for g_ in guias_faq]))
        if x.get('destino') in dest_names:
            qa.append((ui('ev.q.zone', n=name), ui('ev.a.zone', d=dest_names[x['destino']]),
                       [(ui('ev.guide', n=dest_names[x['destino']]), u('/destinos/' + x['destino'] + '/'))]))
    qa += [(tr(f['p']), tr(f['r']), []) for f in x.get('faq', [])]
    faq_html = ''.join(
        f'\n        <h3>{e(q)}</h3>\n        <p>{e(a)}' + ''.join(f' <a href="{e(h)}">{e(l_)}</a>' for l_, h in links) + '</p>'
        for q, a, links in qa)

    # ---- novedades acumuladas
    news = sorted(x.get('novedades', []), key=lambda n: n['fecha'], reverse=True)
    items = ''.join(
        f'\n            <article class="ev">\n                <p class="eyebrow"><time datetime="{n["fecha"]}">{e(fmt_fecha(n["fecha"]))}</time></p>\n                <p>{e(tr(n["texto"]))}</p>'
        + (f'\n                <p class="muted"><a href="{e(n["fuente_url"])}" rel="noopener">{e(n.get("fuente") or ui("ev.source"))}</a></p>' if n.get('fuente_url') else '')
        + '\n            </article>' for n in news if ok_tr(n['texto']))
    if not news:
        items = f'\n            <p class="muted">{e(ui("ev.page.nonews"))}</p>'

    news_html = f'''
    <section class="wrap ev-month" id="novedades">
        <h2>{e(ui("ev.page.news"))}</h2>
        <div class="ev-list">{items}
        </div>
    </section>''' if items else ''

    # ---- fuentes
    srcs, seen = [], set()
    for url, label in ([(x['fuente_url'], ui('ev.source'))] + [(f.get('url'), f.get('nombre') or ui('ev.source')) for f in x.get('fuentes', [])]
                       + [(n.get('fuente_url'), n.get('fuente') or ui('ev.source')) for n in news]):
        if url and url not in seen:
            seen.add(url)
            srcs.append(f'<li><a href="{e(url)}" rel="noopener">{e(label)} <span aria-hidden="true">↗</span></a><span class="muted">{e(dominio_corto(url))}</span></li>')
    guide = ''
    if x.get('destino') in dest_names:
        guide = f'\n        <p class="ev-actions"><a class="ev-btn" href="{u("/destinos/" + x["destino"] + "/")}">{e(ui("ev.guide", n=dest_names[x["destino"]]))} <span aria-hidden="true">→</span></a></p>'
    upd = x.get('actualizado') or x.get('creado')
    upd_html = f'<p class="muted">{e(ui("ev.page.updated", d=fmt_fecha(upd)))}</p>' if upd else ''

    # ---- guías de reserva y precios relacionadas
    guias_ev = [g_ for g_ in cargar_guias() if g_['slug'] in x.get('guias', [])]
    book = ''
    if guias_ev:
        btns = ''.join(f'<a class="ev-btn" href="{u("/guias/" + g_["slug"] + "/")}">{e(tr(g_["titulo"]))} <span aria-hidden="true">→</span></a>' for g_ in guias_ev)
        book = f'\n    <section class="wrap prose" id="reservar">\n        <h2>{e(ui("ev.page.book"))}</h2>\n        <p>{e(tr(guias_ev[0]["resumen"]))}</p>\n        <div class="guia-rel">{btns}</div>\n    </section>'

    # ---- datos estructurados
    crumb = [(ui('crumb.home'), u(HOME)), (ui('ev.h1'), u('/eventos/')), (name, None)]
    loc_name = dest_names.get(x.get('destino')) or lugar
    ev_ld = {"@type": "Event", "@id": page_url + '#event', "name": name, "description": descr,
             "location": {"@type": "Place", "name": lugar, "address": {"@type": "PostalAddress", "addressLocality": loc_name, "addressCountry": "ES"}},
             **({"startDate": x['inicio']} if x.get('inicio') else {}), **({"endDate": x['fin']} if x.get('fin') else {}),
             "eventStatus": "https://schema.org/EventScheduled", "eventAttendanceMode": "https://schema.org/OfflineEventAttendanceMode",
             "inLanguage": "es", "url": datos.get('web_oficial') or page_url, "mainEntityOfPage": {"@id": page_url + '#webpage'},
             "sameAs": [v for v in dict.fromkeys([datos.get('web_oficial'), x['fuente_url']]) if v]}
    if datos.get('organizador'):
        ev_ld["organizer"] = {"@type": "Organization", "name": datos['organizador'], **({"url": datos['web_oficial']} if datos.get('web_oficial') else {})}
    faq_ld = {"@type": "FAQPage", "@id": page_url + '#faq', "mainEntity": [
        {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a + ''.join(' ' + (h if h.startswith('http') else SITE + h) for _, h in links)}}
        for q, a, links in qa]}
    wp = webpage('WebPage', path, ui('ev.page.title', n=name), recorta(descr), mainEntity={"@id": page_url + '#event'}, about={"@id": page_url + '#event'},
                 **({"dateModified": upd} if upd else {}), **({"datePublished": x['creado']} if x.get('creado') else {}))

    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(ui("ev.cat." + x["categoria"]))} {badge}</p>
        <h1>{e(name)}</h1>
        <p class="lead-text">{e(resumen)}</p>
    </section>
    <section class="wrap prose" id="datos">
        <h2>{e(ui("ev.page.facts"))}</h2>
        <dl class="ev-facts">{facts}
        </dl>{guide}
    </section>{about}{book}{guias_block(guias_rel(evento=x['id']))}
    <section class="wrap prose ev-faq" id="preguntas">
        <h2>{e(ui("ev.page.faq"))}</h2>{faq_html}
    </section>{news_html}
    <section class="wrap prose" id="fuentes">
        <h2>{e(ui("ev.page.sources"))}</h2>
        <ul class="ev-sources">{"".join(srcs)}</ul>
        {upd_html}
        <p class="ev-actions"><a class="ev-btn ev-btn-solid" href="{u("/eventos/")}"><span aria-hidden="true">←</span> {e(ui("ev.page.back"))}</a></p>
    </section>
</main>
'''
    title_full = f'{ui("ev.page.title", n=name)} · Mejor Imposible'
    write(path + 'index.html', page(path, title_full, recorta(descr), [wp, ev_ld, faq_ld, bc_ld(crumb)], body))


def dominio_corto(url):
    h = re.sub(r'^https?://(www\.)?', '', url).split('/')[0]
    return h


def textos_guia(g):
    """Todos los textos traducibles de una guía."""
    pr = g.get('precios') or {}
    out = [g['titulo'], g['resumen'], pr.get('nota')]
    out += [f.get(k) for f in pr.get('filas', []) for k in ('unidad', 'temporada', 'fecha_dato', 'concepto')]
    out += [p[k] for p in g.get('pasos', []) for k in ('titulo', 'texto')]
    out += [r.get(k) for r in g.get('reservas', []) for k in ('concepto', 'como', 'antelacion', 'politica')]
    out += g.get('consejos', []) + g.get('errores_comunes', []) + g.get('huecos', [])
    return [x for x in out + [f[k] for f in g.get('faq', []) for k in ('p', 'r')] if x]


def textos_lugares(g):
    out = [g.get('lugares_titulo'), g.get('lugares_intro')]
    for x in g.get('lugares', []):
        out += [x.get('grupo'), x['texto']] + [v for par in x.get('datos', []) for v in par]
    return [x for x in out if x]


_OCULTAS = {}


def guias_ocultas(lang):
    """Rutas de guías que no se publican en un idioma porque les falta alguna traducción (y el índice, si no queda ninguna)."""
    if lang not in _OCULTAS:
        gs = [g for g in _leer_guias() if not g.get('solo_es')]
        falta = {}
        for g in gs:
            m = {x for x in textos_guia(g) if x not in TEXT[lang]}
            if m:
                falta[f'/guias/{g["slug"]}/'] = m
                MISSING[lang] |= m
        _OCULTAS[lang] = set(falta) | ({'/guias/'} if len(falta) == len(gs) else set())
    return _OCULTAS[lang]


def build_redirecciones():
    """Las guías que no están en este idioma llevan a la versión en español, para no romper enlaces ya publicados."""
    for path in sorted(guias_ocultas(LANG)):
        dest = SITE + path
        write(path + 'index.html', f'''<!DOCTYPE html>
<html lang="es">
<head>
    <meta charset="UTF-8">
    <title>Mejor Imposible</title>
    <link rel="canonical" href="{dest}">
    <meta http-equiv="refresh" content="0; url={dest}">
</head>
<body>
    <p><a href="{dest}">{dest}</a></p>
</body>
</html>
''')


def cargar_guias():
    return [g for g in _leer_guias() if LANG == 'es' or not (g.get('solo_es') or f'/guias/{g["slug"]}/' in guias_ocultas(LANG))]


def cargar_solo_idioma(lang):
    """Guías escritas directamente en un idioma (data/portal/solo-<idioma>/*.json), sin versión en español.
    Sus textos se registran como su propia traducción: salen tal cual y no cuentan como pendientes."""
    d = os.path.join(DATA, f'solo-{lang}')
    if lang == 'es' or not os.path.isdir(d):
        return []
    gs = [json.load(open(os.path.join(d, f), encoding='utf-8')) for f in sorted(os.listdir(d)) if f.endswith('.json')]
    gs = [g for g in gs if g.get('publicar', True)]
    for g in gs:
        SOLO_IDIOMA[g['ruta']] = lang
        for x in textos_guia(g) + textos_lugares(g):
            TEXT[lang].setdefault(x, x)
    return gs


def guia_url(g):
    return u(g.get('ruta') or f'/guias/{g["slug"]}/')


def _leer_guias():
    d = os.path.join(DATA, 'guias')
    if not os.path.isdir(d):
        return []
    gs = [json.load(open(os.path.join(d, f), encoding='utf-8')) for f in sorted(os.listdir(d)) if f.endswith('.json')]
    return [g for g in gs if g.get('publicar', True)]


_GUIAS_CACHE = {}


def guias_rel(cat=None, ref=None, dest=None, evento=None, limite=3):
    """Guías que declaran esta ficha, categoría, destino o evento en sus «relacionados» (enlazado inverso).
    Primero las que nombran la ficha, luego categoría/evento y por último destino; dentro, en el orden de las guías."""
    if LANG not in _GUIAS_CACHE:
        _GUIAS_CACHE[LANG] = cargar_guias() + cargar_solo_idioma(LANG)
    out = []
    for g in _GUIAS_CACHE[LANG]:
        if ref and g.get('ruta'):  # las de un solo idioma se enlazan desde destino, ranking y evento, no desde cada ficha
            continue
        r = g.get('relacionados', {})
        s = ((4 if ref and ref in r.get('fichas', []) else 0) + (2 if cat and cat in r.get('rankings', []) else 0)
             + (2 if evento and evento in r.get('eventos', []) else 0) + (1 if dest and dest in r.get('destinos', []) else 0))
        if s:
            out.append((-s, g))
    out.sort(key=lambda x: x[0])
    return [g for _, g in out][:limite]


def guias_block(gs, ident='guias'):
    """Sección con enlaces a guías prácticas: título de la guía como ancla y su resumen como contexto."""
    if not gs:
        return ''
    li = ''.join(f'\n            <li><a href="{guia_url(g)}">{e(tr(g["titulo"]))}</a>: {e(trim(tr(g["resumen"]), 160))}</li>' for g in gs)
    return f'\n    <section class="wrap prose" id="{ident}">\n        <h2>{e(ui("guide.rel_h"))}</h2>\n        <ul class="guia-lista">{li}\n        </ul>\n    </section>'


def build_guias():
    gs = cargar_guias()
    cards = ''.join(
        f'\n            <article class="ev">\n                <p class="eyebrow">{e(ui("guide.eyebrow"))}</p>\n                <h3><a href="{u("/guias/" + g["slug"] + "/")}">{e(tr(g["titulo"]))}</a></h3>'
        f'\n                <p>{e(tr(g["resumen"]))}</p>\n            </article>' for g in gs)
    path = '/guias/'
    crumb = [(ui('crumb.home'), u(HOME)), (ui('guide.h1'), None)]
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <h1>{e(ui('guide.h1'))}</h1>
        <p class="lead-text">{e(ui('guide.lead'))}</p>
        <p><a href="{u('/experiencias/')}">{e(t(EXP['titulo']))} <span aria-hidden="true">→</span></a></p>
    </section>
    <section class="wrap ev-month">
        <div class="ev-list">{cards}
        </div>
    </section>
</main>
'''
    lds = [webpage('CollectionPage', path, ui('guide.h1'), ui('guide.lead')), {"@type": "ItemList", "name": ui('guide.h1'), "numberOfItems": len(gs),
           "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": SITE + u('/guias/' + g['slug'] + '/'), "name": tr(g['titulo'])} for i, g in enumerate(gs)]}, bc_ld(crumb)]
    write(path + 'index.html', page(path, f'{ui("guide.title")} · Mejor Imposible', ui('guide.lead'), lds, body))


def build_guia(g):
    """Guía de reserva y precios: respuesta primero, tabla de precios con fuente y fecha, pasos, condiciones por sitio, consejos y preguntas."""
    path = g.get('ruta') or f'/guias/{g["slug"]}/'
    if g.get('solo_es'):
        ES_ONLY.add(path)
    page_url = SITE + u(path)
    titulo, resumen = tr(g['titulo']), tr(g['resumen'])
    upd = g.get('actualizado')

    # precios
    filas = g.get('precios', {}).get('filas', [])
    precios = ''
    idx_link = ''
    if LANG == 'es' and set(g.get('relacionados', {}).get('rankings', [])) & {'restaurantes', 'hoteles-de-lujo', 'alojamientos-historicos'}:
        idx_link = f'\n        <p>{e(OBS["indice"]["guia_txt"])} <a href="/observatorio/indice-de-precios/">{e(OBS["indice"]["titulo"])}</a>.</p>'
    if filas:
        rows = ''
        for f in filas:
            detalle = ' · '.join(x for x in (tr(f['unidad']) if f.get('unidad') else '', tr(f['temporada']) if f.get('temporada') else '') if x)
            fuente = f'<a href="{e(f["fuente_url"])}" rel="noopener">{e(f.get("fuente") or ui("ev.source"))} <span aria-hidden="true">↗</span></a>' if f.get('fuente_url') else ''
            if f.get('fecha_dato'):
                fuente += f'<span class="muted">{e(tr(f["fecha_dato"]))}</span>'
            rows += (f'\n                <tr><th scope="row">{e(tr(f["concepto"]))}</th><td class="guia-imp">{e(f["importe"])}</td>'
                     f'<td>{e(detalle)}</td><td class="guia-fuente">{fuente}</td></tr>')
        nota = f'\n        <p class="muted">{e(tr(g["precios"]["nota"]))}</p>' if g['precios'].get('nota') else ''
        precios = f'''
    <section class="wrap prose guia" id="precios">
        <h2>{e(ui("guide.prices"))}</h2>
        <div class="guia-tabla">
            <table>
                <thead><tr><th scope="col">{e(ui("guide.col.item"))}</th><th scope="col">{e(ui("guide.col.price"))}</th><th scope="col">{e(ui("guide.col.detail"))}</th><th scope="col">{e(ui("guide.col.source"))}</th></tr></thead>
                <tbody>{rows}
                </tbody>
            </table>
        </div>{nota}
        <p class="muted">{e(ui("guide.disclaimer"))}</p>{idx_link}
    </section>'''

    # lugares: una tarjeta por sitio, con datos y web oficial; agrupados por zona si llevan "grupo"
    lugares = g.get('lugares', [])
    lug_html = ''
    if lugares:
        zonas = list(dict.fromkeys(x.get('grupo', '') for x in lugares))
        bloques = ''
        for z in zonas:
            cards = ''
            for x in (y for y in lugares if y.get('grupo', '') == z):
                dl = ''.join(f'\n                <dt>{e(tr(k))}</dt><dd>{e(tr(v))}</dd>' for k, v in x.get('datos', []))
                web = f'\n                <p class="guia-fuente"><a href="{e(x["web"])}" rel="noopener">{e(dominio_corto(x["web"]))} <span aria-hidden="true">↗</span></a></p>' if x.get('web') else ''
                cards += (f'\n            <article class="guia-card" id="{e(x["id"])}">\n                <p class="city">{e(x["zona"])}</p>\n                <h{4 if z else 3}>{e(x["nombre"])}</h{4 if z else 3}>'
                          f'\n                <p>{e(tr(x["texto"]))}</p>\n                <dl class="guia-dl">{dl}\n                </dl>{web}\n            </article>')
            bloques += (f'\n        <h3 class="guia-zona">{e(tr(z))}</h3>' if z else '') + f'\n        <div class="guia-grid">{cards}\n        </div>'
        intro = f'\n        <p>{e(tr(g["lugares_intro"]))}</p>' if g.get('lugares_intro') else ''
        lug_html = f'\n    <section class="wrap prose guia" id="lugares">\n        <h2>{e(tr(g.get("lugares_titulo", titulo)))}</h2>{intro}{bloques}\n    </section>'

    # pasos
    pasos = g.get('pasos', [])
    pasos_html = ''
    if pasos:
        li = ''.join(f'\n            <li><h3>{e(tr(p["titulo"]))}</h3><p>{e(tr(p["texto"]))}</p></li>' for p in pasos)
        pasos_html = f'\n    <section class="wrap prose guia" id="pasos">\n        <h2>{e(tr(g["pasos_titulo"]) if g.get("pasos_titulo") else ui("guide.steps"))}</h2>\n        <ol class="guia-pasos">{li}\n        </ol>\n    </section>'

    # condiciones por sitio
    res = g.get('reservas', [])
    res_html = ''
    if res:
        cards = ''
        for r in res:
            filas_r = ''.join(f'\n                <dt>{e(ui(k))}</dt><dd>{e(tr(r[c]))}</dd>' for k, c in (('guide.how', 'como'), ('guide.lead_time', 'antelacion'), ('guide.policy', 'politica')) if r.get(c))
            cards += f'\n            <article class="guia-card">\n                <h3>{e(tr(r["concepto"]))}</h3>\n                <dl class="guia-dl">{filas_r}\n                </dl>\n            </article>'
        res_html = f'\n    <section class="wrap prose guia" id="condiciones">\n        <h2>{e(ui("guide.booking"))}</h2>\n        <div class="guia-grid">{cards}\n        </div>\n    </section>'

    def lista(titulo_key, items, ident):
        if not items:
            return ''
        li = ''.join(f'\n            <li>{e(tr(i))}</li>' for i in items)
        return f'\n    <section class="wrap prose guia" id="{ident}">\n        <h2>{e(ui(titulo_key))}</h2>\n        <ul class="guia-lista">{li}\n        </ul>\n    </section>'

    consejos = lista('guide.tips', g.get('consejos'), 'consejos') + lista('guide.mistakes', g.get('errores_comunes'), 'errores')

    faq = g.get('faq', [])
    faq_html = ''
    if faq:
        qa = ''.join(f'\n        <h3>{e(tr(f["p"]))}</h3>\n        <p>{e(tr(f["r"]))}</p>' for f in faq)
        faq_html = f'\n    <section class="wrap prose ev-faq" id="preguntas">\n        <h2>{e(ui("ev.page.faq"))}</h2>{qa}\n    </section>'

    huecos = lista('guide.gaps', g.get('huecos'), 'pendiente')

    # enlaces internos
    rel = g.get('relacionados', {})
    links = []
    for c in rel.get('rankings', []):
        if c in CATS:
            links.append((u(f'/ranking/{c}/'), t(CATS[c]['corto'])))
    evs = {x['id']: x for x in load('eventos.json')['eventos']}
    for i in rel.get('eventos', []):
        if i in evs and evs[i].get('publicar'):
            links.append((u(f'/eventos/{i}/'), evs[i]['nombre']))
    for d_ in rel.get('destinos', []):
        links.append((u(f'/destinos/{d_}/'), ui('ev.guide', n=tr(next((x['nombre'] for x in DESTS if x['slug'] == d_), d_)))))
    for sl in rel.get('listas', []):
        x = next((y for y in LISTAS_PUB if y['slug'] == sl), None)
        if x:
            links.append((u(f'/listas/{sl}/'), x['titulo']))
    for ref in rel.get('fichas', []):
        if ref in ITEMS:
            links.append((item_url(ref), ITEMS[ref]['nombre']))
    for sl in rel.get('guias', []):
        x = load(f'guias/{sl}.json')
        if x.get('publicar'):
            links.append((u(f'/guias/{sl}/'), tr(x['titulo'])))
    rel_html = ''
    if links:
        btns = ''.join(f'<a class="ev-btn" href="{h}">{e(n)} <span aria-hidden="true">→</span></a>' for h, n in links)
        rel_html = f'\n    <section class="wrap prose" id="relacionado">\n        <h2>{e(ui("guide.related"))}</h2>\n        <div class="guia-rel">{btns}</div>\n    </section>'

    # fuentes
    srcs = ''.join(f'<li><a href="{e(f["url"])}" rel="noopener">{e(f.get("nombre") or ui("ev.source"))} <span aria-hidden="true">↗</span></a><span class="muted">{e(dominio_corto(f["url"]))}</span></li>' for f in g.get('fuentes', []))
    fuentes_html = ''
    if srcs:
        upd_html = f'<p class="muted">{e(ui("guide.updated", d=fmt_fecha(upd)))}</p>' if upd else ''
        # una guía de un solo idioma no cuelga del índice de guías, que en ese idioma puede no existir
        volver = '' if g.get('ruta') else (f'\n        <p class="ev-actions"><a class="ev-btn ev-btn-solid" href="{u("/guias/")}"><span aria-hidden="true">←</span> {e(ui("guide.all"))}</a></p>')
        fuentes_html = f'\n    <section class="wrap prose" id="fuentes">\n        <h2>{e(ui("ev.page.sources"))}</h2>\n        <ul class="ev-sources">{srcs}</ul>\n        {upd_html}{volver}\n    </section>'

    crumb = [(ui('crumb.home'), u(HOME))] + ([] if g.get('ruta') else [(ui('guide.h1'), u('/guias/'))]) + [(titulo, None)]
    body = f'''
{crumbs(crumb)}

<main>
    <section class="wrap rank-hero">
        <p class="eyebrow">{e(ui("guide.eyebrow"))}</p>
        <h1>{e(titulo)}</h1>
        <p class="lead-text">{e(resumen)}</p>
    </section>{precios}{lug_html}{pasos_html}{res_html}{consejos}{faq_html}{huecos}{rel_html}{fuentes_html}
</main>
'''
    article = {"@type": "Article", "@id": page_url + '#article', "headline": titulo, "description": recorta(resumen), "inLanguage": LANG,
               "mainEntityOfPage": {"@id": page_url + '#webpage'}, "author": {"@id": PERSON_ID}, "publisher": {"@id": ORG_ID},
               **({"dateModified": upd, "datePublished": g.get('publicado') or upd} if upd else {})}
    # fuentes de la guía (las del apartado "Fuentes" y las de cada fila de precios), sin repetir
    cites = list(dict.fromkeys([f['url'] for f in g.get('fuentes', []) if f.get('url')]
                               + [r['fuente_url'] for r in (g.get('precios') or {}).get('filas', []) if r.get('fuente_url')]))
    if cites:
        article["citation"] = cites
    howto = {"@type": "HowTo", "@id": page_url + '#howto', "name": titulo, "description": recorta(resumen),
             "step": [{"@type": "HowToStep", "position": i + 1, "name": tr(p['titulo']), "text": tr(p['texto'])} for i, p in enumerate(pasos)]} if pasos else None
    faq_ld = {"@type": "FAQPage", "@id": page_url + '#faq', "mainEntity": [{"@type": "Question", "name": tr(f['p']), "acceptedAnswer": {"@type": "Answer", "text": tr(f['r'])}} for f in faq]} if faq else None
    lista_ld = {"@type": "ItemList", "@id": page_url + '#lugares', "name": tr(g.get('lugares_titulo', titulo)), "numberOfItems": len(lugares), "itemListOrder": "https://schema.org/ItemListUnordered",
                "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": page_url + '#' + x['id'],
                                     "item": {"@type": x.get('tipo', 'LocalBusiness'), "name": x['nombre'], **({"url": x['web']} if x.get('web') else {}),
                                              "address": {"@type": "PostalAddress", "addressLocality": x['municipio'], "addressCountry": "ES"}}}
                                    for i, x in enumerate(lugares)]} if lugares else None
    lds = [webpage('WebPage', path, titulo, recorta(resumen), **({"dateModified": upd} if upd else {})), article] + [x for x in (lista_ld, howto, faq_ld) if x] + [bc_ld(crumb)]
    write(path + 'index.html', page(path, f'{titulo} · Mejor Imposible', recorta(resumen), lds, body))


PAGE_PATHS = ([HOME] + [f'/ranking/{c}/' for c in CATS] + [f'/planes/{p["slug"]}/' for p in all_plans()]
              + ['/motor/marcas/', '/metodologia/', '/destinos/', '/buscar/', '/mi-viaje/', '/novedades/', '/eventos/', '/experiencias/'] + [f'/intereses/{x["slug"]}/' for x in INTERESES] + [f'/destinos/{d["slug"]}/' for d in DESTS]
              + ['/ranking/' + r + '/' for r in ITEMS] + ['/ranking/compras-de-lujo/tiendas/'])


# ---------------- Sitemap ----------------
def build_sitemap():
    today = datetime.date.today().isoformat()
    urls = ''
    # Dic-2026: solo las URL en español. Las traducciones no van al sitemap (siguen enlazadas por hreflang en <head>).
    for path in PAGES:
        urls += f'\n  <url>\n    <loc>{SITE}{path}</loc>\n    <lastmod>{today}</lastmod>\n  </url>'
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<!-- Sitemap del portal (solo español). Referenciado desde robots.txt. -->\n'
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
           f'{urls}\n</urlset>\n')
    with open(os.path.join(ROOT, 'sitemap-portal.xml'), 'w', encoding='utf-8', newline='\n') as f:
        f.write(xml)


if __name__ == '__main__':
    for lang in PUBLISHED:
        LANG = lang
        build_home()
        for slug in CATS:
            build_rank(slug)
        for ref in ITEMS:
            build_item(ref)
        for fn in os.listdir(os.path.join(DATA, 'planes')):
            build_plan(fn[:-5])
        build_directory()
        build_tiendas()
        build_method()
        build_destinos()
        for _d in DESTS:
            build_dest(_d)
        build_search()
        build_trip()
        build_novedades()
        build_eventos()
        if LANG != 'es':
            build_redirecciones()
        if cargar_guias():
            build_guias()
        for _g in cargar_guias() + cargar_solo_idioma(LANG):
            build_guia(_g)
        for _ev in load('eventos.json')['eventos']:
            if _ev.get('publicar'):
                build_evento(_ev)
        for _x in INTERESES:
            build_interes(_x)
        build_experiencias()
        if LANG == 'es':  # listas transversales: solo en español mientras los datos comprobados no estén traducidos
            for _h in HC['ciudades']:
                build_hoteles_ciudad(_h)
            build_listas_home()
            build_marcas_home()
            for _m in MARCAS['marcas']:
                build_marca(_m)
            for _x in LISTAS_PUB:
                build_lista(_x)
            _filas = filas_dataset()
            build_datos_abiertos(_filas, obs_cifras(_filas))
            # el informe habla solo de hoteles y restaurantes: el resto de categorías va a los datos abiertos
            _filas = [f_ for f_ in _filas if ATR['categorias'][f_['categoria']] in OBS['observatorio']['grupo']]
            _c = obs_cifras(_filas)
            build_observatorio(_filas, _c)
            build_prensa(_c)
            build_indice_precios()
            build_indice_destinos()
    build_sitemap()
    bad = False
    for lang in PUBLISHED:
        if MISSING[lang]:
            bad = True
            pend = os.path.join(DATA, 'i18n', f'_pendiente-{lang}.json')
            with open(pend, 'w', encoding='utf-8', newline='\n') as f:
                json.dump({k: '' for k in sorted(MISSING[lang])}, f, ensure_ascii=False, indent=1)
            print(f'AVISO {lang}: faltan {len(MISSING[lang])} traducciones -> {os.path.relpath(pend, ROOT)}')
    print('portal generado' + (' (con traducciones pendientes)' if bad else ''))
