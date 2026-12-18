"""Prerenderiza en el HTML estático las tablas y gráficos de la guía Porsche.

Problema que resuelve: las páginas de /porsche/ guardan sus datos en JavaScript
y pintan las filas de las tablas (y los gráficos de Chart.js) en el navegador.
Un rastreador que no ejecuta JS solo ve las cabeceras. Este script abre cada
página en Edge headless, deja que el JS pinte, y copia el resultado al HTML
fuente:

  1. Filas de cada <tbody id="..."> (el JS las vuelve a pintar al cargar, igual).
  2. Bajo cada gráfico, un <details> con su tabla de datos
     (marcadores <!-- datos-grafico:ID --> ... <!-- /datos-grafico:ID -->).
  3. Exporta cada tabla a datos/porsche/<pagina>-<tbody>.csv y .json y añade
     los enlaces de descarga bajo la tabla
     (marcadores <!-- descarga:ID --> ... <!-- /descarga:ID -->).

Uso (desde mejor-imposible/):
    python -X utf8 scripts/prerender_porsche.py            # todas las páginas
    python -X utf8 scripts/prerender_porsche.py fallos precios

Volver a ejecutarlo cada vez que cambien los datos de una página. Es idempotente.
En Windows hay que lanzarlo desde PowerShell o cmd: desde Git Bash, Edge headless
no escribe el DOM en la salida y el script avisa "Edge no devolvió el DOM".
El workflow mensual de precios de anuncios lo ejecuta en GitHub Actions (Chrome).
Un gráfico se omite si su <canvas> lleva el atributo data-sin-tabla (p. ej. si
repite la tabla principal). data-eje="Mes" pone nombre a la primera columna.
"""
import csv
import functools
import html
import http.server
import json
import os
import re
import socketserver
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PORSCHE = ROOT / "porsche"
DATOS = ROOT / "datos" / "porsche"
EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
]

# Se inyecta solo en el servidor temporal, nunca en los archivos.
COLLECTOR = r"""
<script>
window.addEventListener('load', function () { setTimeout(function () {
  var out = [];
  var insts = (window.Chart && Chart.instances) ? Object.values(Chart.instances) : [];
  insts.forEach(function (c) {
    var cv = c.canvas; if (!cv || !cv.id || cv.hasAttribute('data-sin-tabla')) return;
    var sec = cv.closest('section, .card, article') || document.body;
    var h = sec.querySelector('h2, h3');
    var sc = (c.options && c.options.scales) || {};
    function axisTitle(k) { return sc[k] && sc[k].title && sc[k].title.display !== false ? (sc[k].title.text || '') : ''; }
    var ix = c.options && c.options.indexAxis === 'y';
    out.push({
      id: cv.id, type: c.config.type,
      title: cv.getAttribute('aria-label') || (h ? h.textContent.trim() : cv.id),
      labels: (c.data.labels || []).map(String),
      catAxis: cv.getAttribute('data-eje') || axisTitle(ix ? 'y' : 'x'), valAxis: axisTitle(ix ? 'x' : 'y'),
      datasets: c.data.datasets.map(function (d) { return { label: d.label || '', data: d.data }; })
    });
  });
  var s = document.createElement('script'); s.type = 'application/json'; s.id = '__prerender_charts';
  s.textContent = JSON.stringify(out); document.body.appendChild(s);
}, 2500); });
</script>
"""


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_head(self):
        path = self.translate_path(self.path)
        if not os.path.isdir(path) and not path.endswith(".html") and os.path.exists(path + ".html"):
            path += ".html"
        if path.endswith(".html") and os.path.exists(path):
            body = Path(path).read_text(encoding="utf-8").replace("</body>", COLLECTOR + "</body>", 1).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            import io
            return io.BytesIO(body)
        return super().send_head()


def find_edge():
    for c in EDGE_CANDIDATES:
        if os.path.exists(c):
            return c
    import shutil
    for c in ("google-chrome", "chromium", "chromium-browser", "microsoft-edge"):
        if shutil.which(c):
            return shutil.which(c)
    sys.exit("No encuentro Edge ni Chrome para el render headless.")


def dump_dom(edge, url, profile):
    r = subprocess.run(
        [edge, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={profile}",
         "--virtual-time-budget=15000", "--dump-dom", url] + ([] if os.name == "nt" else ["--no-sandbox"]),
        capture_output=True, timeout=120,
    )
    return r.stdout.decode("utf-8", errors="replace")


def strip_tags(s):
    return html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", s))).strip()


def fmt_num(v):
    if isinstance(v, bool) or v is None:
        return "" if v is None else str(v)
    if isinstance(v, (int, float)):
        if float(v).is_integer():
            return f"{int(v):,}".replace(",", ".")
        return f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".").rstrip("0").rstrip(",")
    return html.escape(str(v))


def pretty_rows(inner, indent):
    inner = re.sub(r">\s+<", "><", inner.strip())
    inner = re.sub(r"\s{2,}", " ", inner)
    rows = re.findall(r"<tr\b.*?</tr>", inner, flags=re.S)
    if not rows:
        return ""
    pad = " " * indent
    return "\n" + "\n".join(pad + "    " + r for r in rows) + "\n" + pad


def chart_table(ch):
    ds = ch["datasets"]
    if ch["type"] in ("bubble",):
        return None
    head_cat = html.escape(ch["catAxis"] or "")
    if ch["labels"] and all(not isinstance(v, dict) for d in ds for v in d["data"]):
        rows = []
        for i, lab in enumerate(ch["labels"]):
            vals = [fmt_num(d["data"][i] if i < len(d["data"]) else None) for d in ds]
            rows.append([html.escape(lab)] + vals)
        rows = rows
    else:  # puntos {x, y}: una fila por x; con una sola serie se listan todos los puntos
        xs, grid = [], {}
        for j, d in enumerate(ds):
            for p in d["data"]:
                if not isinstance(p, dict):
                    continue
                x = p.get("x")
                key = (x, len(xs)) if len(ds) == 1 else x
                if key not in grid:
                    xs.append(key)
                    grid[key] = {}
                grid[key].setdefault(j, p.get("y"))
        if not xs:
            return None
        rows = [[html.escape(str(k[0] if len(ds) == 1 else k))]
                + [fmt_num(grid[k].get(j)) for j in range(len(ds))] for k in xs]
    if not rows:
        return None
    heads = [head_cat] + [html.escape(d["label"] or ch["valAxis"] or "Valor") for d in ds]
    if len(ds) > 6 and len(ds) > len(rows):  # muchas series: series en filas, x en columnas
        heads, rows = [""] + [r[0] for r in rows], [[heads[j + 1]] + [r[j + 1] for r in rows] for j in range(len(ds))]
    th = "".join(f"<th>{h}</th>" for h in heads)
    trs = "\n".join("                <tr>" + "".join(
        (f"<th scope=\"row\">{c}</th>" if k == 0 else f"<td>{c}</td>") for k, c in enumerate(r)) + "</tr>" for r in rows)
    return (f'<details class="chart-data">\n'
            f'            <summary>Ver los datos del gráfico en tabla</summary>\n'
            f'            <div class="chart-data-scroll"><table>\n'
            f'                <caption>{html.escape(ch["title"])}</caption>\n'
            f'                <thead><tr>{th}</tr></thead>\n'
            f'                <tbody>\n{trs}\n                </tbody>\n'
            f'            </table></div>\n'
            f'        </details>')


def replace_block(src, key, content, anchor_re):
    """Sustituye el bloque entre marcadores o lo inserta tras anchor_re."""
    start, end = f"<!-- {key} -->", f"<!-- /{key} -->"
    block = f"{start}\n        {content}\n        {end}"
    pat = re.compile(re.escape(start) + r".*?" + re.escape(end), re.S)
    if pat.search(src):
        return pat.sub(lambda m: block, src, count=1), True
    m = re.search(anchor_re, src, flags=re.S)
    if not m:
        return src, False
    return src[: m.end()] + "\n        " + block + src[m.end():], True


def export_table(page, tbody_id, thead_html, rows_html):
    heads = [strip_tags(h) for h in re.findall(r"<th\b[^>]*>(.*?)</th>", thead_html, flags=re.S)]
    rows = []
    for tr in re.findall(r"<tr\b.*?</tr>", rows_html, flags=re.S):
        cells = [strip_tags(c) for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", tr, flags=re.S)]
        if len(cells) == len(heads):
            rows.append(cells)
    if not rows or not heads:
        return None
    DATOS.mkdir(parents=True, exist_ok=True)
    base = f"{page}-{tbody_id.replace('-body', '').replace('-table', '')}"
    with open(DATOS / f"{base}.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(heads)
        w.writerows(rows)
    with open(DATOS / f"{base}.json", "w", encoding="utf-8") as f:
        json.dump({"fuente": f"https://mejorimposible.es/porsche/{page}",
                   "licencia": "CC BY 4.0 (citar mejorimposible.es)",
                   "filas": [dict(zip(heads, r)) for r in rows]}, f, ensure_ascii=False, indent=1)
    return base, len(rows)


def process(page, port, edge, profile):
    path = PORSCHE / f"{page}.html"
    src = path.read_text(encoding="utf-8")
    dom = dump_dom(edge, f"http://127.0.0.1:{port}/porsche/{page}.html", profile)
    if "</html>" not in dom:
        print(f"  ! {page}: Edge no devolvió el DOM")
        return
    report = []

    # 1. Filas de tablas
    for m in re.finditer(r'(<table\b[^>]*>(.*?)</table>)', src, flags=re.S):
        tb = re.search(r'<tbody id="([^"]+)"[^>]*>', m.group(2))
        if not tb:
            continue
        tid = tb.group(1)
        dm = re.search(rf'<tbody id="{re.escape(tid)}"[^>]*>(.*?)</tbody>', dom, flags=re.S)
        if not dm:
            continue
        line_start = src.rfind("\n", 0, src.find(f'<tbody id="{tid}"')) + 1
        indent = len(src[line_start:]) - len(src[line_start:].lstrip(" "))
        rows = pretty_rows(dm.group(1), indent)
        if not rows:
            report.append(f"{tid}: 0 filas (¿depende de datos externos?)")
            continue
        src = re.sub(rf'(<tbody id="{re.escape(tid)}"[^>]*>).*?(</tbody>)',
                     lambda mm: mm.group(1) + rows + mm.group(2), src, count=1, flags=re.S)
        thead = re.search(r"<thead>(.*?)</thead>", m.group(2), flags=re.S)
        exp = export_table(page, tid, thead.group(1) if thead else "", rows)
        if exp:
            base, n = exp
            link = (f'<p class="dataset-links">Descarga estos datos: '
                    f'<a href="/datos/porsche/{base}.csv" download>CSV</a> · '
                    f'<a href="/datos/porsche/{base}.json">JSON</a> '
                    f'<span>({n} filas, licencia CC BY 4.0)</span></p>')
            anchor = rf'<tbody id="{re.escape(tid)}".*?</table>(\s*</div>)?'
            src, ok = replace_block(src, f"descarga:{tid}", link, anchor)
            report.append(f"{tid}: {n} filas{'' if ok else ' (sin enlace de descarga)'}")

    # 2. Tablas de datos bajo los gráficos
    cm = re.search(r'<script type="application/json" id="__prerender_charts">(.*?)</script>', dom, flags=re.S)
    charts = json.loads(html.unescape(cm.group(1))) if cm else []
    for ch in charts:
        table = chart_table(ch)
        if not table:
            report.append(f"gráfico {ch['id']}: omitido ({ch['type']})")
            continue
        cid = re.escape(ch["id"])
        anchor = rf'<div[^>]*>\s*<canvas id="{cid}"[^>]*>\s*</canvas>\s*</div>'
        if not re.search(anchor, src):
            anchor = rf'<canvas id="{cid}"[^>]*>\s*</canvas>'
        src, ok = replace_block(src, f"datos-grafico:{ch['id']}", table, anchor)
        report.append(f"gráfico {ch['id']}: {'tabla' if ok else 'NO ENCONTRADO en el fuente'}")

    # Quita bloques de gráficos que ya no existen o llevan data-sin-tabla
    hechos = {c["id"] for c in charts if chart_table(c)}
    if cm:  # sin datos del colector no se borra nada
      src = re.sub(r"\s*<!-- datos-grafico:([^ ]+) -->.*?<!-- /datos-grafico:\1 -->",
                   lambda m: m.group(0) if m.group(1) in hechos else "", src, flags=re.S)

    src = re.sub(r"\s*<!-- estilos-prerender -->.*?<!-- /estilos-prerender -->", "", src, flags=re.S)
    if 'class="chart-data"' in src or 'class="dataset-links"' in src or 'class="chart-note"' in src:
        src = src.replace("</head>", "    <!-- estilos-prerender -->\n" + CSS + "    <!-- /estilos-prerender -->\n</head>", 1)
    path.write_text(src, encoding="utf-8")
    print(f"  {page}: " + "; ".join(report) if report else f"  {page}: nada que prerenderizar")


CSS = """    <style>
        .chart-data { margin-top: 12px; font-size: 14px; }
        .chart-data summary { cursor: pointer; color: var(--muted, #5E574C); }
        .chart-data-scroll { overflow-x: auto; }
        .chart-data table { width: 100%; border-collapse: collapse; margin-top: 8px; }
        .chart-data caption { text-align: left; font-weight: 500; padding-bottom: 6px; }
        .chart-data th, .chart-data td { padding: 4px 8px; border-bottom: 1px solid rgba(22,20,15,.1); text-align: left; }
        .chart-note { font-size: 13px; margin-top: 8px; color: var(--muted, #5E574C); }
        .dataset-links { font-size: 13px; margin-top: 8px; color: var(--muted, #5E574C); }
    </style>
"""


def main():
    wanted = set(sys.argv[1:])
    pages = []
    for p in sorted(PORSCHE.glob("*.html")):
        t = p.read_text(encoding="utf-8")
        if re.search(r'<tbody id="', t) or "<canvas" in t:
            if not wanted or p.stem in wanted:
                pages.append(p.stem)
    edge = find_edge()
    handler = functools.partial(Handler, directory=str(ROOT))
    with socketserver.TCPServer(("127.0.0.1", 0), handler) as httpd:
        port = httpd.server_address[1]
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        with tempfile.TemporaryDirectory() as profile:
            for page in pages:
                process(page, port, edge, profile)
        httpd.shutdown()


if __name__ == "__main__":
    main()
