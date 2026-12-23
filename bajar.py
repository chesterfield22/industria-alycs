"""Baja de CNV los ultimos balances de las ALyCs del padron y, de BCRA, su situacion en la Central de Deudores.
Salidas: datos/presentaciones.json, datos/balances.json, datos/deuda.json, datos/resumen.json
Uso: python bajar.py [cierres por ALyC, 5 por defecto]"""
import html, json, os, re, sys, time, threading, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36',
      'Accept-Language': 'es-AR,es;q=0.9'}
FICHA = 'https://www.cnv.gov.ar/SitioWeb/RegistrosPublicos/DetallesRegistrosPublicos/{}?tipoEntidadId=2&tipoAgente={}'
AIF = 'https://aif2.cnv.gov.ar/Presentations/publicview/{}'
BCRA = 'https://api.bcra.gob.ar/centraldedeudores/v1.0/Deudas/{}'
MES = dict(ene=1, feb=2, mar=3, abr=4, may=5, jun=6, jul=7, ago=8, sep=9, oct=10, nov=11, dic=12)
N = int(sys.argv[1]) if len(sys.argv) > 1 else 5
err, cont, lock, T0 = [], [0], threading.Lock(), time.time()


def get(url, intentos=3):
    for i in range(intentos):
        try:
            a = time.time()
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                t = r.read().decode('utf-8', 'ignore')
            with lock:
                cont[0] += 1
                if cont[0] <= 5 or cont[0] % 50 == 0:
                    print(cont[0], 'pedidos', url[8:60], len(t), 'bytes', round(time.time() - a, 1), 's; total', round(time.time() - T0), 's', flush=True)
            time.sleep(0.3)
            return t
        except Exception as e:
            cod = getattr(e, 'code', None)
            if cod == 404 or i == intentos - 1:
                with lock:
                    err.append([url, f'{type(e).__name__} {cod or str(e)[:80]}'])
                    if len(err) <= 10:
                        print('error', err[-1], flush=True)
                    if len(err) >= 25 and cont[0] < 25:
                        print('La fuente no responde desde aca: se corta la corrida.', flush=True)
                        os._exit(1)
                return None
            time.sleep(4 * (i + 1))


def ficha(p):
    ident, mat, cuit, cat, tipo, nombre = p.split('|')
    h = get(FICHA.format(ident, tipo))
    filas = {}
    for tr in re.findall(r'<tr[\s\S]*?</tr>', h or ''):
        t = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', tr))).strip()
        if 'NORMA CONTABLE' not in t.upper():
            continue
        g = re.search(r'[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}', tr)
        f = re.search(r'(\d{1,2}) (\w{3})\w*\.? (\d{4})', t)
        c = re.search(r'FECHA CIERRE: (\d{4}-\d\d-\d\d)', t)
        if not (g and f and c) or f.group(2).lower() not in MES:
            continue
        d = lambda k: (re.search(k + r': ([^-]+?)(?: -|$)', t) or [None, ''])[1].strip()
        filas[g.group(0).lower()] = dict(pres=f'{f.group(3)}-{MES[f.group(2).lower()]:02d}-{int(f.group(1)):02d}', cierre=c.group(1),
                                         norma=d('NORMA CONTABLE'), tipo=d('TIPO BALANCE'), per=d('PERIODICIDAD').split(' FECHA')[0])
    return cuit, dict(ok=bool(h), mat=mat, nombre=nombre, filas=filas)


def elegir(filas):
    """Por cada cierre: ultima presentacion, individual antes que consolidado."""
    x = {}
    for g, f in filas.items():
        k = (f['tipo'].upper().startswith('INDIV'), f['pres'])
        if f['cierre'] not in x or k > x[f['cierre']][0]:
            x[f['cierre']] = (k, g)
    return [x[c][1] for c in sorted(x, reverse=True)[:N]]


def balance(a):
    cuit, g = a
    h = get(AIF.format(g))
    m = re.search(r'<modeloDatos>[\s\S]*?</modeloDatos>', h or '')
    if not m:
        return g, None
    x = html.unescape(m.group(0)).replace("\\'", "'")
    pr = {k: v.strip() for k, v in re.findall(r'<propiedad id="(\w+)"[^>]*>([^<]*)</propiedad>', x) if len(v) < 120}
    cu = {}
    for f in re.findall(r'<fila[\s\S]*?</fila>', x):
        q = dict(re.findall(r'<propiedad id="(\w+)"[^>]*>([^<]*)</propiedad>', f))
        if 'Nro' in q and 'Monto' in q:
            n, v = re.sub(r'\D.*$', '', q['Nro'].strip('" ')), q['Monto'].strip('" ')
            try:
                cu[n] = float(v) if v not in ('', '-') else 0.0
            except ValueError:
                cu[n] = v
    return g, dict(cuit=cuit, titulo=(re.search(r'<title>(.*?)</title>', h) or ['', ''])[1], cu=cu,
                   prop={k: pr.get(k) for k in ('PeriodoBalance', 'FechaCierre', 'TipoBalance', 'Moneda', 'UnidadMedida', 'UniMed',
                                               'NormasContablesAplicadas', 'ODCCantidadEmpleados', 'ODBNombreAuditor', 'ODBRazonSocialEstudioAuditor')})


def deuda(p):
    c = p.split('|')[2]
    t = get(BCRA.format(c), 2)
    try:
        r = json.loads(t)['results']['periodos'][0]
        return c, dict(periodo=r['periodo'], monto=sum(e['monto'] for e in r['entidades']), sit=max(e['situacion'] for e in r['entidades']))
    except Exception:
        return c, None


if __name__ == '__main__':
    t0 = time.time()
    P = json.load(open('padron.json'))
    with ThreadPoolExecutor(4) as ex:
        F = dict(ex.map(ficha, P))
        print('fichas', len(F), 'con respuesta', sum(v['ok'] for v in F.values()), 'con balances', sum(bool(v['filas']) for v in F.values()), round(time.time() - t0), 's', flush=True)
        pedir = [(c, g) for c, v in F.items() for g in elegir(v['filas'])]
        B = {}
        for g, b in ex.map(balance, pedir):
            if b:
                B[g] = b
        print('balances pedidos', len(pedir), 'leidos', len(B), round(time.time() - t0), 's', flush=True)
        D = dict(ex.map(deuda, P))
        print('BCRA', sum(v is not None for v in D.values()), 'con deuda de', len(D), flush=True)
    os.makedirs('datos', exist_ok=True)
    w = lambda n, o: json.dump(o, open(f'datos/{n}.json', 'w'), ensure_ascii=False, separators=(',', ':'))
    w('presentaciones', F); w('balances', B); w('deuda', D)
    w('resumen', dict(generado=datetime.now(timezone.utc).isoformat(timespec='seconds'), fichas=len(F), fichas_ok=sum(v['ok'] for v in F.values()),
                      con_balance=sum(bool(v['filas']) for v in F.values()), balances=len(B), pedidos=len(pedir), segundos=round(time.time() - t0), errores=err))
    print('errores', len(err), err[:10])
