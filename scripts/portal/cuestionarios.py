"""Genera borradores de cuestionario de datos, uno por ficha, con lo que falta por confirmar.

Para cada ficha con catálogo de atributos (atributos.json) pregunta por lo que está «sin confirmar» o no existe,
y pide revisar lo que solo tiene fuente pública. Lo ya confirmado por el establecimiento o en visita no se pregunta.
No envía nada: escribe un Markdown con un borrador por ficha.

Uso: python -X utf8 scripts/portal/cuestionarios.py [salida.md] [--cat restaurantes] [--top 10]
Las respuestas se pasan a mano a `atributos` con verificacion "establecimiento" y la fecha de la respuesta.

Con --agencias escribe en cambio un borrador por agencia de las fichas de casas de lujo (campo `agencias`):
confirma sus datos y le hace las preguntas sobre la zona. Las respuestas van a `voces` de la ficha con
relacion "externa" y organizacion = la agencia; las correcciones, a la entrada de `agencias` (nueva fecha de alta).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
import build  # noqa: E402  (solo lectura de datos)

PREGUNTAS = {
    # alojamiento
    'precio_noche': '¿Cuál es el precio orientativo por noche de la habitación más sencilla en temporada baja y en temporada alta?',
    'habitaciones': '¿Cuántas habitaciones y suites tiene el hotel en total?',
    'suite_destacada': '¿Cuál es su suite más exclusiva y qué superficie tiene?',
    'mayordomo': '¿Ofrecen servicio de mayordomo? ¿En todas las habitaciones o solo en algunas suites?',
    'villas': '¿Tienen villas o casas independientes?',
    'piscina_privada': '¿Hay habitaciones o villas con piscina privada? ¿Cuántas?',
    'privatizable': '¿Se puede reservar el hotel entero para un grupo o un evento?',
    'llegada_privada': '¿Ofrecen registro en la habitación o llegada privada?',
    'helipuerto': '¿Tienen helipuerto o zona de aterrizaje para helicópteros (propia o cercana y autorizada)?',
    'traslado_privado': '¿Organizan traslado privado desde el aeropuerto? ¿Desde cuál?',
    'spa': '¿Tienen spa? ¿Pueden usarlo personas no alojadas?',
    'familias': '¿Tienen club infantil o servicio de canguro? ¿Desde qué edad?',
    'solo_adultos': '¿Es un hotel solo para adultos? Si lo es, ¿desde qué edad se admite?',
    'mascotas': '¿Admiten mascotas? ¿Con qué condiciones (peso, suplemento, zonas)?',
    # restaurante
    'precio_menu': '¿Cuál es el precio actual del menú degustación, sin bebidas? ¿Y del maridaje?',
    'reservado': '¿Tienen reservado o sala privada?',
    'capacidad_reservado': '¿Para cuántos comensales es el reservado?',
    'mesa_del_chef': '¿Tienen mesa del chef o mesa en cocina? ¿Cómo se reserva?',
    'dietas': '¿Adaptan el menú a dietas o alergias? ¿Con cuánta antelación hay que avisar?',
    'ninos': '¿Admiten niños? ¿Desde qué edad, y hay menú adaptado?',
    'codigo_vestimenta': '¿Tienen código de vestimenta?',
    'antelacion': '¿Con cuánta antelación recomiendan reservar, entre semana y en fin de semana?',
    'acceso_barco': '¿Se puede llegar en barco? ¿Hay amarre o fondeo cerca?',
    'acceso_helicoptero': '¿Se puede llegar en helicóptero?',
}

ABRE = '''> Hola:
>
> Soy [nombre], de Mejor Imposible (mejorimposible.es), una guía independiente del lujo en España. {nombre} aparece en
> nuestra selección de {cat} y queremos que su ficha tenga solo datos exactos y con fecha:
> {url}
>
> Nadie paga por aparecer ni por subir en nuestros rankings, y responder no cambia la inclusión ni el puesto.
> Le llevará unos cinco minutos. ¿Podría confirmarnos lo siguiente?'''

CIERRA = '''> Si algún dato cambia según la temporada, indíquenos las fechas. Publicaremos sus respuestas como
> «confirmado por el establecimiento» con la fecha de su respuesta; lo que no nos confirme seguirá como está.
>
> Y una pregunta opcional, por si quiere que la publiquemos con su nombre y cargo: ¿qué es lo que más suelen
> agradecer los clientes que repiten, y qué recomendaría a alguien que viene por primera vez?
>
> Nos viene bien su respuesta antes del [fecha]. Gracias y un saludo,
> [nombre] · Mejor Imposible'''


def valor(v, tipo):
    x = v['valor']
    if tipo == 'si_no':
        return {'si': 'sí', 'no': 'no'}.get(x, x)
    if tipo == 'precio':
        eur = lambda n: f'{n:,}'.replace(',', '.') + ' €'
        return f'desde {eur(x["desde"])}' + (f' hasta {eur(x["hasta"])}' if x.get('hasta') else '')
    if tipo == 'texto':
        return x.get('es', '')
    return str(x)


def borrador(it):
    grupo = build.ATR['categorias'][it['categoria']]
    a = it.get('atributos') or {}
    pend, revisar = [], []
    for d in build.ATR['grupos'][grupo]:
        k, v = d['clave'], a.get(d['clave'])
        if not v or v['valor'] == 'sin_confirmar':
            pend.append(PREGUNTAS.get(k, f'{d["etiqueta"]}?'))
        elif v.get('verificacion') == 'publica':
            det = f' ({build.t(v["detalle"])})' if v.get('detalle') else ''
            revisar.append(f'{d["etiqueta"]}: {valor(v, d["tipo"])}{det}')
    if not pend and not revisar:
        return None
    cat = build.load('categorias.json').get(it['categoria'], {})
    cat_n = build.t(cat['corto']) if cat.get('corto') else it['categoria'].replace('-', ' ')
    url = build.SITE + build.item_url(it['id'])
    out = [f'## {it["nombre"]} ({it["lugar"]})', f'Ficha: `{it["id"]}`', '',
           f'Asunto: Datos de {it["nombre"]} en Mejor Imposible', '',
           ABRE.format(nombre=it['nombre'], cat=cat_n.lower(), url=url), '>']
    n = 0
    for p in pend:
        n += 1
        out.append(f'> {n}. {p}')
    if revisar:
        out += ['>', '> Y estos datos los hemos tomado de fuentes públicas. ¿Siguen siendo correctos?']
        for r in revisar:
            n += 1
            out.append(f'> {n}. {r}')
    out += ['>', CIERRA, '']
    return '\n'.join(out)


PREGUNTAS_AGENCIA = [
    '¿Qué no sale en los anuncios de {zona} y conviene saber antes de comprar (cuotas de comunidad, accesos, servicios, normas)?',
    '¿Qué tipo de comprador busca hoy en {zona} y qué presupuesto mínimo es realista para una vivienda en buen estado?',
    '¿Cuál es el error más habitual del comprador que llega de fuera?',
    '¿Cuánto se tarda de media desde la primera visita hasta la firma, y qué lo suele alargar?',
    '¿Qué parte de las operaciones en {zona} se hace fuera de mercado (off-market), sin anuncio público?',
]

ABRE_AG = '''> Hola:
>
> Soy [nombre], de Mejor Imposible (mejorimposible.es), una guía independiente del lujo en España. En nuestra ficha
> de {zona} incluimos a {agencia} entre las agencias con actividad comprobada en la zona:
> {url}
>
> Nadie paga por aparecer y responder no cambia nada de lo publicado. Nos gustaría, primero, que confirme que estos
> datos son correctos:'''

CIERRA_AG = '''>
> Y, si le parece, unas preguntas sobre la zona. Publicaríamos sus respuestas con su nombre y cargo en el apartado
> «Lo cuenta quien lo conoce» de la ficha; usted corrige los datos, pero el texto final es nuestro. Responda solo a las
> que quiera:
{preguntas}
>
> Nos viene bien su respuesta antes del [fecha]. Gracias y un saludo,
> [nombre] · Mejor Imposible'''


def borradores_agencias():
    partes = []
    for it in sorted(build.ITEMS.values(), key=lambda x: x['nombre']):
        if it['categoria'] != 'casas-de-lujo':
            continue
        url = build.SITE + build.item_url(it['id'])
        for a in sorted((a for a in it.get('agencias', []) if not a.get('baja')), key=lambda a: a['nombre']):
            datos = [f'Oficina: {build.t(a["oficina"])}', f'Web: {a["web"]}', f'Descripción: {build.t(a["nota"])}']
            if a.get('desde'):
                datos.append(f'Año de fundación: {a["desde"]}')
            preg = '\n'.join(f'> {i}. {p.format(zona=it["nombre"])}' for i, p in enumerate(PREGUNTAS_AGENCIA, len(datos) + 1))
            partes += [f'## {a["nombre"]} · {it["nombre"]}', f'Ficha: `{it["id"]}`', '',
                       f'Asunto: {it["nombre"]} en Mejor Imposible', '',
                       ABRE_AG.format(zona=it['nombre'], agencia=a['nombre'], url=url), '>']
            partes += [f'> {i}. {d}' for i, d in enumerate(datos, 1)]
            partes += [CIERRA_AG.format(preguntas=preg), '']
    return partes


def main_agencias(salida):
    partes = borradores_agencias()
    n = sum(1 for p in partes if p.startswith('## '))
    cab = ['# Cuestionarios para agencias inmobiliarias (borradores, sin enviar)', '',
           'Generado con scripts/portal/cuestionarios.py --agencias. Antes de enviar: correo de contacto de cada agencia, '
           'tu nombre y la fecha límite.', '']
    with open(salida, 'w', encoding='utf-8') as f:
        f.write('\n'.join(cab + partes))
    print(f'{n} borradores en {salida}')


def main():
    args = sys.argv[1:]
    if '--agencias' in args:
        return main_agencias(next((x for x in args if x.endswith('.md')), os.path.join('..', 'cuestionarios-agencias.md')))
    salida = next((x for x in args if x.endswith('.md')), os.path.join('..', 'cuestionarios-pendientes.md'))
    cat = args[args.index('--cat') + 1] if '--cat' in args else None
    top = int(args[args.index('--top') + 1]) if '--top' in args else None
    fichas = []
    for it in build.ITEMS.values():
        if it['categoria'] not in build.ATR['categorias'] or (cat and it['categoria'] != cat):
            continue
        pos = build.RANK_POS.get(it['id'], (None, 99))[1]
        if top and pos > top:
            continue
        fichas.append((list(build.ATR['categorias']).index(it['categoria']), pos, it['nombre'], it))
    partes = ['# Cuestionarios de datos (borradores, sin enviar)', '',
              'Generado con scripts/portal/cuestionarios.py. Antes de enviar: correo de contacto de cada sitio, '
              'tu nombre y la fecha límite.', '']
    hechos = 0
    for *_, it in sorted(fichas, key=lambda x: x[:3]):
        b = borrador(it)
        if b:
            partes.append(b)
            hechos += 1
    with open(salida, 'w', encoding='utf-8') as f:
        f.write('\n'.join(partes))
    print(f'{hechos} borradores en {salida}')


if __name__ == '__main__':
    main()
