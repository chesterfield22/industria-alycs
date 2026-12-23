"""Baja de CNV las presentaciones de balances de las ALyCs del padron y, de BCRA e INDEC, deuda, cheques e indices.

Incremental: relee la ficha de cada agente y solo descarga los balances que no tiene. Si una fuente falla para un agente,
conserva su dato anterior. Si CNV no responde para casi todos, termina con error y no se publica nada.
Uso: python bajar.py carpeta_estado [--sin-bcra]"""
import html, json, os, re, sys, threading, time, urllib.error, urllib.request
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from calcular import elegir, manual

UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36',
      'Accept-Language': 'es-AR,es;q=0.9'}
FICHA = 'https://www.cnv.gov.ar/SitioWeb/RegistrosPublicos/DetallesRegistrosPublicos/{}?tipoEntidadId=2&tipoAgente={}'
AIF = 'https://aif2.cnv.gov.ar/Presentations/publicview/{}'
DEUDA = 'https://api.bcra.gob.ar/centraldedeudores/v1.0/Deudas/{}'
CHEQ = 'https://api.bcra.gob.ar/centraldedeudores/v1.0/Deudas/ChequesRechazados/{}'
SERIE = 'https://api.bcra.gob.ar/estadisticas/v4.0/Monetarias/{}?desde={}&limit=3000'
IPC = 'https://apis.datos.gob.ar/series/api/series/?ids=148.3_INIVELNAL_DICI_M_26&limit=5000&format=json'
MES = dict(ene=1, feb=2, mar=3, abr=4, may=5, jun=6, jul=7, ago=8, sep=9, set=9, oct=10, nov=11, dic=12)
err, cont, lock, T0 = [], [0], threading.Lock(), time.time()


def get(url, intentos=3):
    """(texto, codigo). Codigo 404 no es un error: BCRA lo usa para 'sin datos'."""
    for i in range(intentos):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                t = r.read().decode('utf-8', 'ignore')
            with lock:
                cont[0] += 1
                if cont[0] % 100 == 0:
                    print(cont[0], 'pedidos', round(time.time() - T0), 's', flush=True)
            time.sleep(0.3)
            return t, 200
        except Exception as e:
            cod = getattr(e, 'code', None)
            if cod == 404:
                return None, 404
            if i == intentos - 1:
                with lock:
                    err.append([url, f'{type(e).__name__} {cod or str(e)[:80]}'])
                    if len(err) <= 10:
                        print('error', err[-1], flush=True)
                    if len(err) >= 25 and cont[0] < 25:
                        print('La fuente no responde: se corta la corrida.', flush=True)
                        os._exit(1)
                return None, cod or 0
            time.sleep(4 * (i + 1))


def ficha(p):
    h, _ = get(FICHA.format(p['id'], p['tipo']))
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
    return p['cuit'], dict(ok=bool(h), mat=p['matricula'], nombre=p['razon_social'], filas=filas)


def balance(a):
    cuit, g = a
    h, _ = get(AIF.format(g))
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


def bcra(a):
    """Deuda y peor situacion del ultimo mes; cheques rechazados que informa la Central. Lo que falla conserva el dato anterior."""
    p, ant = a
    r = dict(ant or {})
    t, cod = get(DEUDA.format(p['cuit']), 2)
    try:
        if cod == 404:
            r.update(periodo=None, monto=None, sit=None)
        elif t:
            x = json.loads(t)['results']['periodos'][0]
            r.update(periodo=x['periodo'], monto=sum(e['monto'] for e in x['entidades']), sit=max(e['situacion'] for e in x['entidades']))
        t, cod = get(CHEQ.format(p['cuit']), 2)
        if cod == 404:
            r.update(cheques=0, ultimo=None, monto_cheques=None, sin_pago=None)
        elif t:
            d = [q for z in json.loads(t)['results']['causales'] for e in z['entidades'] for q in e['detalle']]
            r.update(cheques=len(d), ultimo=max((q['fechaRechazo'] for q in d), default=None),
                     monto_cheques=sum(q['monto'] for q in d), sin_pago=sum(not q.get('fechaPago') for q in d))
    except Exception as e:
        err.append([p['cuit'], f'BCRA {type(e).__name__}'])
    return p['cuit'], r


def indices():
    """Ultimos 14 meses de IPC, UVA y A3500 (ultimo dato de cada mes)."""
    r = defaultdict(dict)
    try:
        for f, v in json.loads(get(IPC)[0])['data']:
            r[f[:4] + f[5:7]]['ipc'] = v
    except Exception as e:
        err.append(['IPC', type(e).__name__])
    desde = f'{datetime.now().year - 1}-{datetime.now().month:02d}-01'
    for n, k in ((31, 'uva'), (5, 'a3500')):
        try:
            for x in sorted(json.loads(get(SERIE.format(n, desde))[0])['results'][0]['detalle'], key=lambda x: x['fecha']):
                if x['fecha'] <= datetime.now().strftime('%Y-%m-%d'):
                    r[x['fecha'][:4] + x['fecha'][5:7]][k] = x['valor']
        except Exception as e:
            err.append([k, type(e).__name__])
    m = sorted(r)[-14:]
    return {k: r[k] for k in m}


if __name__ == '__main__':
    est = sys.argv[1]
    os.makedirs(est, exist_ok=True)
    ruta = lambda n: os.path.join(est, n + '.json')
    lee = lambda n: json.load(open(ruta(n), encoding='utf-8')) if os.path.exists(ruta(n)) else {}
    F0, B, D, IX, R0 = lee('presentaciones'), lee('balances'), lee('deuda'), lee('indices'), lee('resumen')
    P = manual('padron.csv')
    exc = {e['guid'].lower() for e in manual('excluir.csv')}
    ahora = datetime.now(timezone.utc).isoformat(timespec='seconds')
    with ThreadPoolExecutor(4) as ex:
        F, mal = {}, []
        for c, f in ex.map(ficha, P):
            ant = F0.get(c)
            # una ficha que no responde, o que de golpe viene sin balances, no pisa lo que ya habia
            if not f['ok'] or (ant and len(f['filas']) < .8 * len(ant['filas'])):
                mal.append(c)
                f = ant or f
            F[c] = f
        print('fichas', len(F), 'con problemas', len(mal), round(time.time() - T0), 's', flush=True)
        if len(mal) > .1 * len(P):
            sys.exit('Mas del 10% de las fichas no respondio: no se publica.')
        pedir = [(c, g) for c, f in F.items() for g in elegir({g: x for g, x in f['filas'].items() if g not in exc}) if g not in B]
        nuevos = 0
        for g, b in ex.map(balance, pedir):
            if b:
                B[g] = b
                nuevos += 1
        print('balances pedidos', len(pedir), 'leidos', nuevos, round(time.time() - T0), 's', flush=True)
        con_bcra = '--sin-bcra' not in sys.argv
        if con_bcra:
            D = dict(ex.map(bcra, [(p, D.get(p['cuit'])) for p in P]))
            print('BCRA', sum(bool(v.get('periodo')) for v in D.values()), 'con deuda;', sum(bool(v.get('cheques')) for v in D.values()), 'con cheques', round(time.time() - T0), 's', flush=True)
    IX.update({k: {**IX.get(k, {}), **v} for k, v in indices().items()})
    print('indices', max(IX, default=''), IX.get(max(IX, default='')), flush=True)
    for n, o in (('presentaciones', F), ('balances', B), ('deuda', D), ('indices', IX),
                 ('resumen', dict(generado=ahora, bcra=ahora if con_bcra else R0.get('bcra'), fichas_ok=len(F) - len(mal), nuevos=nuevos, pedidos=len(pedir),
                                  segundos=round(time.time() - T0), fichas_mal=mal, errores=err[:50]))):
        json.dump(o, open(ruta(n), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('errores', len(err), err[:10])
