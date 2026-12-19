"""Panel de completitud del Atlas del Lujo.

Mide, ficha a ficha, si responde a las cinco preguntas del Atlas
(dónde, cuánto cuesta, alternativas, qué lo hace exclusivo, cómo se accede)
y genera un panel HTML interno, fuera del sitio publicado.

Uso:  python scripts/portal/atlas.py [salida.html]
      (por defecto ../panel-atlas.html, junto a la carpeta del repo)
"""
import glob
import html
import json
import os
import sys
from collections import defaultdict
from datetime import date

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ITEMS = os.path.join(RAIZ, "data", "portal", "items")
SALIDA = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(RAIZ), "panel-atlas.html")
HOY = date.today()
CADUCA_DIAS = 180  # un precio más viejo que esto cuenta como "a revisar"

ACCESO_CLAVES = {"antelacion", "traslado_privado", "acceso_barco", "acceso_helicoptero"}

PREGUNTAS = [
    ("donde", "Dónde", "Coordenadas y web oficial enlazada."),
    ("precio", "Cuánto cuesta", "Atributo de precio con importe comprobado (no «sin confirmar»)."),
    ("alternativas", "Alternativas", "Bloque editorial con al menos una alternativa."),
    ("exclusivo", "Qué lo hace exclusivo", "Texto «diferencia» en el bloque editorial o 3+ atributos confirmados."),
    ("acceso", "Cómo se accede", "Campo «acceso» o atributo confirmado de antelación, traslado, llegada en barco o helicóptero."),
]


def confirmado(a):
    return isinstance(a, dict) and a.get("valor") not in (None, "sin_confirmar", "")


def fecha(s):
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        return None


def evalua(d):
    atr = d.get("atributos") or {}
    ed = (d.get("editorial") or [{}])[-1]
    precios = [a for a in atr.values() if confirmado(a) and isinstance(a["valor"], dict) and "desde" in a["valor"]]
    f_precio = min((fecha(a.get("fecha")) for a in precios if fecha(a.get("fecha"))), default=None)
    r = {
        "donde": bool(d.get("coordenadas")) and bool(d.get("web_oficial")),
        "precio": bool(precios),
        "alternativas": bool(ed.get("alternativas")),
        "exclusivo": bool(ed.get("diferencia")) or sum(confirmado(a) for a in atr.values()) >= 3,
        "acceso": bool(d.get("acceso")) or any(confirmado(atr.get(k)) for k in ACCESO_CLAVES),
    }
    precio_viejo = bool(f_precio and (HOY - f_precio).days > CADUCA_DIAS)
    return r, {
        "opiniones": bool(d.get("opiniones")),
        "foto": bool(d.get("foto_real")),
        "atributos": sum(confirmado(a) for a in atr.values()),
        "precio_fecha": f_precio.isoformat() if f_precio else "",
        "precio_viejo": precio_viejo,
    }


def carga():
    fichas = []
    for f in sorted(glob.glob(os.path.join(ITEMS, "*", "*.json"))):
        with open(f, encoding="utf-8") as fh:
            d = json.load(fh)
        r, extra = evalua(d)
        fichas.append({
            "id": d["id"], "nombre": d["nombre"], "categoria": d["categoria"],
            "lugar": d.get("lugar", ""), "r": r, "puntos": sum(r.values()), **extra,
        })
    return fichas


# Rampa secuencial azul (claro -> oscuro) para porcentajes.
RAMPA = ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"]


def celda(p):
    i = min(int(p / 100 * len(RAMPA)), len(RAMPA) - 1)
    tinta = "#ffffff" if i >= 3 else "#191919"
    return RAMPA[i], tinta


def e(s):
    return html.escape(str(s))


def genera(fichas):
    n = len(fichas)
    completas = sum(f["puntos"] == 5 for f in fichas)
    por_preg = {k: sum(f["r"][k] for f in fichas) for k, _, _ in PREGUNTAS}
    cats = defaultdict(list)
    for f in fichas:
        cats[f["categoria"]].append(f)

    kpis = [f'<div class="kpi"><div class="kv">{completas}<small> / {n}</small></div><div class="kl">Fichas completas (5 de 5)</div></div>']
    for k, nombre, _ in PREGUNTAS:
        p = round(por_preg[k] / n * 100)
        kpis.append(f'<div class="kpi"><div class="kv">{p}<small>%</small></div><div class="kl">{e(nombre)}<br><span class="muted">{por_preg[k]} de {n}</span></div></div>')

    filas = []
    for c in sorted(cats, key=lambda c: -sum(f["puntos"] for f in cats[c]) / len(cats[c])):
        fs = cats[c]
        tds = []
        for k, nombre, _ in PREGUNTAS:
            ok = sum(f["r"][k] for f in fs)
            p = round(ok / len(fs) * 100)
            bg, ink = celda(p)
            tds.append(f'<td class="hm" style="background:{bg};color:{ink}" title="{e(c)} · {e(nombre)}: {ok} de {len(fs)} fichas">{p}%</td>')
        media = sum(f["puntos"] for f in fs) / len(fs)
        filas.append(f'<tr><th scope="row">{e(c)}</th><td class="num">{len(fs)}</td>{"".join(tds)}<td class="num">{media:.1f}</td></tr>')

    cerca = sorted([f for f in fichas if f["puntos"] == 4], key=lambda f: f["categoria"])
    cerca_html = "".join(
        f'<li><b>{e(f["nombre"])}</b> <span class="muted">({e(f["categoria"])})</span>: falta '
        f'{e(", ".join(nom for k, nom, _ in PREGUNTAS if not f["r"][k]).lower())}</li>'
        for f in cerca
    ) or '<li class="muted">Ninguna ficha tiene 4 de 5.</li>'

    lista = []
    for f in sorted(fichas, key=lambda f: (-f["puntos"], f["categoria"], f["nombre"])):
        marcas = "".join(
            f'<td class="ck {"si" if f["r"][k] else "no"}" title="{e(nom)}">{"✓" if f["r"][k] else "—"}</td>'
            for k, nom, _ in PREGUNTAS
        )
        aviso = ' <span class="warn" title="Precio comprobado hace más de %d días">⚠ revisar</span>' % CADUCA_DIAS if f["precio_viejo"] else ""
        falta = " ".join(k for k, _, _ in PREGUNTAS if not f["r"][k])
        lista.append(
            f'<tr data-cat="{e(f["categoria"])}" data-falta="{falta}" data-puntos="{f["puntos"]}">'
            f'<td><b>{e(f["nombre"])}</b><br><span class="muted">{e(f["lugar"])}</span></td>'
            f'<td>{e(f["categoria"])}</td><td class="num">{f["puntos"]}/5</td>{marcas}'
            f'<td class="num">{f["atributos"]}</td><td class="ck {"si" if f["opiniones"] else "no"}">{"✓" if f["opiniones"] else "—"}</td>'
            f'<td class="num">{e(f["precio_fecha"])}{aviso}</td></tr>'
        )

    opts_cat = "".join(f'<option value="{e(c)}">{e(c)} ({len(cats[c])})</option>' for c in sorted(cats))
    opts_falta = "".join(f'<option value="{k}">Falta: {e(nom)}</option>' for k, nom, _ in PREGUNTAS)
    criterios = "".join(f"<li><b>{e(nom)}</b>: {e(desc)}</li>" for _, nom, desc in PREGUNTAS)
    cab_preg = "".join(f'<th scope="col">{e(nom)}</th>' for _, nom, _ in PREGUNTAS)
    leyenda = "".join(f'<span style="background:{c}"></span>' for c in RAMPA)

    return f"""<!DOCTYPE html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex"><title>Atlas del Lujo · completitud de fichas</title>
<style>
:root{{--s:#ffffff;--s2:#f6f6f4;--t:#191919;--t2:#666;--b:#e4e4e0;--ok:#1f7a4d;--warn:#a8590b}}
@media (prefers-color-scheme:dark){{:root{{--s:#191919;--s2:#232323;--t:#efefef;--t2:#9c9c9c;--b:#333;--ok:#5cc28c;--warn:#f0a44b}}}}
*{{box-sizing:border-box}}body{{margin:0;font:15px/1.5 system-ui,-apple-system,"Segoe UI",sans-serif;background:var(--s);color:var(--t)}}
main{{max-width:1180px;margin:0 auto;padding:32px 20px 60px}}h1{{font-size:26px;margin:0 0 4px}}h2{{font-size:18px;margin:40px 0 10px}}
.muted{{color:var(--t2)}}.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:24px 0}}
.kpi{{background:var(--s2);border:1px solid var(--b);border-radius:10px;padding:14px 16px}}.kv{{font-size:30px;font-weight:650;font-variant-numeric:tabular-nums}}
.kv small{{font-size:15px;font-weight:500;color:var(--t2)}}.kl{{font-size:13px;color:var(--t2)}}
table{{border-collapse:separate;border-spacing:2px;width:100%}}th,td{{padding:7px 9px;text-align:left;vertical-align:top}}
thead th{{font-size:12px;font-weight:600;color:var(--t2);border-bottom:1px solid var(--b)}}
td.hm{{text-align:center;font-variant-numeric:tabular-nums;font-weight:600;border-radius:4px;min-width:90px}}
.num{{text-align:right;font-variant-numeric:tabular-nums;white-space:nowrap}}.ck{{text-align:center}}
.ck.si{{color:var(--ok);font-weight:700}}.ck.no{{color:var(--t2)}}.warn{{color:var(--warn);font-size:12px}}
#lista tbody tr:nth-child(odd){{background:var(--s2)}}.leg{{display:flex;align-items:center;gap:6px;font-size:12px;color:var(--t2);margin-top:8px}}
.leg span{{display:inline-block;width:22px;height:12px;border-radius:2px}}.filtros{{display:flex;gap:10px;flex-wrap:wrap;margin:8px 0 12px}}
select{{font:inherit;padding:6px 8px;border-radius:6px;border:1px solid var(--b);background:var(--s);color:var(--t)}}
.scroll{{overflow-x:auto}}ul{{padding-left:20px}}
</style></head><body><main>
<h1>Atlas del Lujo · completitud de fichas</h1>
<p class="muted">Generado el {HOY.isoformat()} a partir de <code>data/portal/items/</code> ({n} fichas). Vuelve a generarlo con <code>python scripts/portal/atlas.py</code>.</p>
<div class="kpis">{"".join(kpis)}</div>

<h2>Cobertura por categoría</h2>
<p class="muted">Porcentaje de fichas de cada categoría que responden a cada pregunta. Ordenado por media de preguntas respondidas.</p>
<div class="scroll"><table><thead><tr><th scope="col">Categoría</th><th scope="col" class="num">Fichas</th>{cab_preg}<th scope="col" class="num">Media /5</th></tr></thead>
<tbody>{"".join(filas)}</tbody></table></div>
<div class="leg">0%{leyenda}100%</div>

<h2>A una pregunta de estar completas ({len(cerca)})</h2>
<ul>{cerca_html}</ul>

<h2>Todas las fichas</h2>
<div class="filtros"><select id="fcat"><option value="">Todas las categorías</option>{opts_cat}</select>
<select id="ffalta"><option value="">Cualquier estado</option>{opts_falta}</select><span id="cuenta" class="muted"></span></div>
<div class="scroll"><table id="lista"><thead><tr><th scope="col">Ficha</th><th scope="col">Categoría</th><th scope="col" class="num">Total</th>{cab_preg}
<th scope="col" class="num">Atributos confirmados</th><th scope="col">Opiniones</th><th scope="col" class="num">Fecha del precio</th></tr></thead>
<tbody>{"".join(lista)}</tbody></table></div>

<h2>Criterios</h2>
<ul>{criterios}</ul>
<p class="muted">El campo <code>acceso</code> todavía no existe en ninguna ficha: hoy la pregunta solo se cubre con atributos sueltos de hoteles y restaurantes. Un precio cuenta como «a revisar» si se comprobó hace más de {CADUCA_DIAS} días.</p>
</main>
<script>
const fc=document.getElementById('fcat'),ff=document.getElementById('ffalta'),cu=document.getElementById('cuenta');
function filtra(){{let n=0;document.querySelectorAll('#lista tbody tr').forEach(tr=>{{
const ok=(!fc.value||tr.dataset.cat===fc.value)&&(!ff.value||tr.dataset.falta.split(' ').includes(ff.value));
tr.hidden=!ok;if(ok)n++;}});cu.textContent=n+' fichas';}}
fc.onchange=ff.onchange=filtra;filtra();
</script></body></html>"""


if __name__ == "__main__":
    fichas = carga()
    with open(SALIDA, "w", encoding="utf-8") as fh:
        fh.write(genera(fichas))
    n = len(fichas)
    print(f"{n} fichas · completas {sum(f['puntos'] == 5 for f in fichas)}")
    for k, nombre, _ in PREGUNTAS:
        print(f"  {nombre}: {sum(f['r'][k] for f in fichas)}/{n}")
    print("Panel:", SALIDA)
