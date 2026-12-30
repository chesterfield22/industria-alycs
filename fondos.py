"""AUM y honorarios de las gerentes de FCI, y de los fondos con marca de un agente que administra otra gerente.

Fuente: rama data de chesterfield22/industria-fondos (planilla diaria de CNV). Solo lee. Si no responde o los datos no pasan los
controles, conserva los de la corrida anterior. Los honorarios se suman clase por clase: AUM del corte por honorario anual.
Uso: python fondos.py salida anterior"""
import csv, io, os, re, shutil, sys, time, urllib.request
from collections import defaultdict
from calcular import escribir, manual

URL = 'https://raw.githubusercontent.com/chesterfield22/industria-fondos/data/{}'
ENC = ['Gerente', 'Tipo', 'AUM total (M$)', 'Share', 'AUM en pesos (M$)', 'AUM en dólares (MUSD)', 'Corte', 'Estado', 'Honorario promedio de la gerente',
       'Honorarios de la gerente (M$ al año)', 'Honorarios de la depositaria (M$ al año)', 'AUM con honorario de gerente en cero']
ENCM = ['Agente', 'Gerente que administra', 'AUM (M$)', 'Fondos', 'Cuáles', 'Honorarios de la gerente (M$ al año)', 'Corte', 'Estado']
num = lambda s: float(s) if s not in ('', None) else 0.0


def leer(n):
    for i in range(4):
        try:
            with urllib.request.urlopen(URL.format(n), timeout=60) as r:
                return list(csv.DictReader(io.StringIO(r.read().decode('utf-8'))))
        except Exception:
            if i == 3:
                raise
            time.sleep(5 * (i + 1))


def armar(G, C, corte, estado):
    """Filas de gerentes y de marcas a partir de las gerentes y las clases de Industria Fondos."""
    h = defaultdict(lambda: [0.0, 0.0, 0.0, 0.0])                      # AUM, honorario gerente, honorario depositaria, AUM con honorario en cero
    for c in C:
        a, x = num(c['aum_ars_m']), h[c['gerente']]
        x[0] += a
        x[1] += a * num(c['hon_gerente']) / 100
        x[2] += a * num(c['hon_depositaria']) / 100
        x[3] += a if num(c['hon_gerente']) == 0 else 0
    g = []
    for r in sorted(G, key=lambda r: -num(r['aum_total_m'])):
        a, x = num(r['aum_total_m']), h[r['gerente']]
        if a < 1:                                                      # restos de carga en CNV: nombres cortados o fondos vacios
            continue
        g.append([r['gerente'], r['tipo_gerente'], round(a, 3), round(num(r['share']), 8), round(num(r['aum_ars_m']), 3), round(num(r['aum_usd_m']), 6), corte, estado,
                  *([round(x[1] / x[0], 8), round(x[1], 3), round(x[2], 3), round(x[3] / x[0], 6)] if x[0] else ['', '', '', ''])])
    m = []
    for r in manual('marcas.csv'):
        s = [c for c in C if re.search(r['patron'], c['fondo'], re.I) and num(c['aum_ars_m']) > 0]
        if not s:
            print('aviso: sin fondos para', r['agente'])
            continue
        p = defaultdict(float)
        for c in s:
            p[c['gerente']] += num(c['aum_ars_m'])
        f = sorted({c['fondo'] for c in s})
        m.append([r['agente'], ' y '.join(sorted(p, key=p.get, reverse=True)), round(sum(p.values()), 3), len(f), ', '.join(f),
                  round(sum(num(c['aum_ars_m']) * num(c['hon_gerente']) / 100 for c in s), 3), corte, estado])
    return g, sorted(m, key=lambda x: -x[2])


def controles(g, m, C, ant):
    mal, tot = [], sum(r[2] for r in g)
    if len(g) < 50 or len({r[0] for r in g}) != len(g):
        mal.append(f'gerentes: {len(g)}, o alguna repetida')
    if abs(sum(num(c['aum_ars_m']) for c in C) / tot - 1) > .01:
        mal.append('la suma de las clases no da el AUM de las gerentes')
    if abs(sum(r[3] for r in g) - 1) > .001:
        mal.append('los share no suman 100%')
    if ant and not .7 < tot / sum(num(r['AUM total (M$)']) for r in ant) < 1.4:
        mal.append('el AUM total salta mas de 30% contra la corrida anterior')
    if not any(r[0] == 'IOL' for r in m):
        mal.append('no aparecen los fondos IOL')
    return mal


if __name__ == '__main__':
    sal, ant = sys.argv[1], sys.argv[2]
    pa = os.path.join(ant, 'gerentes.csv')
    A = list(csv.DictReader(open(pa, encoding='utf-8'))) if os.path.exists(pa) else []
    try:
        M = {r['clave']: r['valor'] for r in leer('meta.csv')}
        G, C = leer('gerentes.csv'), leer('clases.csv')
        g, m = armar(G, C, M['fecha_corte'], M['estado_corte'].capitalize())
        mal = controles(g, m, C, A)
        cob = M.get('cobertura_aum', '')
    except Exception as e:
        mal = [f'{type(e).__name__} {str(e)[:100]}']
    if mal:
        print('AUM: se conserva el anterior.', '; '.join(mal))
        for n in ('gerentes.csv', 'marcas.csv', 'fondos_meta.csv'):
            if os.path.exists(os.path.join(ant, n)):
                shutil.copy(os.path.join(ant, n), sal)
    else:
        escribir(f'{sal}/gerentes.csv', ENC, g)
        escribir(f'{sal}/marcas.csv', ENCM, m)
        escribir(f'{sal}/fondos_meta.csv', ['Clave', 'Valor'], [['Corte AUM', M['fecha_corte']], ['Estado AUM', M['estado_corte']], ['Cobertura AUM', cob]])
        print('AUM al', M['fecha_corte'], M['estado_corte'], 'gerentes', len(g), 'total', round(sum(r[2] for r in g)), 'marcas', [(r[0], round(r[2])) for r in m])
