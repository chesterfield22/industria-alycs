"""Arma los CSV que lee la planilla "Industria ALyCs" a partir de lo que baja bajar.py.

Entrada: estado/ (presentaciones, balances, deuda, indices) y manual/ (padron, balances leidos del PDF, correcciones).
Salida:  datos_industria.csv, novedades.csv, bcra.csv, indices.csv, meta.csv
Importes de datos_industria.csv: miles de pesos de la fecha de cada balance.
Uso: python calcular.py carpeta_estado carpeta_salida"""
import calendar, csv, html, json, os, re, sys
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone

CTA = dict(disp='1122500', inv='1122300', ac='1139999', a='1999999', dfin='2322200', dcom='2321999', dfis='2322100', pc='2339999',
           pnc='2319999', p='2399999', pn='2299999', ing='3000100', rn='3099999')
UNI = {'$': 1e-6, 'MILES DE $': 1e-3, 'MILLONES DE $': 1.0}
PER = {'ANUAL': 'A', '1': 'A', 'SEMESTRAL': 'S', '2': 'S', 'TRIMESTRAL': 'T', '3': 'T', 'IRREGULAR': 'I'}
NPER = {'A': 'Anual', 'S': 'Semestral', 'T': 'Trimestral', 'I': 'Irregular'}
CIERRES = 5
ART = timezone(timedelta(hours=-3))
AQUI = os.path.dirname(os.path.abspath(__file__))
ENC = ['CUIT', 'ALyC', 'Último cierre presentado', 'Cierre con datos', 'Periodicidad', 'Tipo de balance', 'Activo', 'Pasivo', 'Patrimonio neto',
       'Activo corriente', 'Pasivo corriente', 'Disponibilidades', 'Inversiones financieras', 'Deuda financiera', 'Empleados',
       'Días que tardó en presentar', '12 meses al', 'Ingresos, 12 meses', 'Resultado neto, 12 meses', 'PN a esa fecha', 'PN 12 meses antes',
       'Auditor', 'Identificador CNV', 'Estado del dato']

ym = lambda s: int(s[:4]) * 100 + int(s[5:7])
num = lambda s: float(s) if s not in ('', None) else None
manual = lambda n: list(csv.DictReader(open(os.path.join(AQUI, 'manual', n), encoding='utf-8')))


def restar(f, meses):
    m = f.year * 12 + f.month - 1 - meses
    return f'{m // 12}-{m % 12 + 1:02d}'


def elegir(filas):
    """Por cada cierre, la ultima presentacion; el individual va antes que el consolidado. CNV lista de la mas nueva a la
    mas vieja: a igual fecha queda la primera de la lista."""
    x = {}
    for g, f in filas.items():
        k = (f['tipo'].upper().startswith('INDIV'), f['pres'])
        if f['cierre'] not in x or k > x[f['cierre']][0]:
            x[f['cierre']] = (k, g)
    return [x[c][1] for c in sorted(x, reverse=True)[:CIERRES]]


def fin_de_mes(c):
    y, m, d = map(int, c.split('-'))
    return calendar.monthrange(y, m)[1] - d <= 2


class Calculo:
    def __init__(s, F, B, I, hoy):
        s.F, s.B, s.I, s.hoy = F, B, I, hoy
        s.base = max(I)                                   # ultimo mes con IPC: moneda interna de calculo
        s.viejo, s.lim12 = restar(hoy, 12), restar(hoy, 15)
        s.U = {p['cuit']: p for p in manual('padron.csv')}
        s.pdf = {(p['cuit'], p['cierre']): p for p in manual('pdf.csv')}
        s.exc = {e['guid'].lower() for e in manual('excluir.csv')}
        s.cor = manual('correcciones.csv')
        s.per = {(x['cuit'], x['cierre']): x['valor'] for x in s.cor if x['campo'] == 'per'}
        s.raw = {c: r for c, r in ((c, s.crudo(c)) for c in s.U) if r}
        s.out = {c: s.agente(c) for c in s.raw}

    k = lambda s, a, b=None: s.I[b or s.base] / s.I[a]     # de moneda de a, a moneda de b

    def crudo(s, cu):
        fl = {g: f for g, f in (s.F.get(cu) or {}).get('filas', {}).items() if g not in s.exc}
        r = []
        for i, g in enumerate(elegir({g: f for g, f in fl.items() if ym(f['cierre']) <= s.base})):
            f, b = fl[g], s.B.get(g) or {}
            pr, cta = b.get('prop') or {}, b.get('cu') or {}
            u = UNI.get(((pr.get('UnidadMedida') or pr.get('UniMed') or '$')).upper(), 1e-6)
            v = {q: (cta[n] * u if isinstance(cta.get(n), (int, float)) else None) for q, n in CTA.items()}
            aud = pr.get('ODBRazonSocialEstudioAuditor')
            if aud in (None, '', '-'):
                aud = pr.get('ODBNombreAuditor')
            r.append(dict(i=i, c=f['cierre'], pres=f['pres'], pres1=min(x['pres'] for x in fl.values() if x['cierre'] == f['cierre']),
                          t='I' if f['tipo'].upper().startswith('INDIV') else 'C', per=s.per.get((cu, f['cierre'])) or PER.get(f['per'].upper(), 'I'),
                          emp=pr.get('ODCCantidadEmpleados') or '', aud=re.sub(r'\s+', ' ', html.unescape(aud or '')).strip(), guid=g, v=v, av=[], cierra=True, dup=None))
        return r

    # ---------- limpieza de las tablas
    def limpia(s, b):
        v = b['v']
        b['av'] = []
        if not v.get('a') or v.get('pn') is None or not fin_de_mes(b['c']) or b['pres'] <= b['c']:
            return False
        neg = abs(abs(v['a']) - abs(v['p'] or 0) - abs(v['pn'])) <= abs(v['a']) * .005 and (v['p'] or 0) < 0 and v['pn'] < 0 < v['a']
        if neg or (v.get('p') is None and v['pn'] < 0 and (v.get('dcom') or 0) < 0):
            v['pn'] = -v['pn']
            v['p'] = -v['p'] if neg else v['a'] - v['pn']
            b['av'].append('Signo corregido')
            for q in ('dcom', 'dfin', 'dfis', 'pc', 'pnc'):
                if v.get(q):
                    v[q] = -v[q]
        dif, tol = v['a'] - (v['p'] or 0) - v['pn'], max(abs(v['a']) * 1e-5, .01)
        if v.get('p') is not None and abs(dif) > tol:
            if v.get('rn') and abs(dif - v['rn']) <= tol:
                v['pn'] += dif
                b['av'].append('PN completado con el resultado del período')
            elif v['pn'] > v['a'] > v['p'] > 0:
                v['pn'] = v['a'] - v['p']
                b['av'].append('PN calculado como activo menos pasivo')
        b['cierra'] = abs(v['a'] - (v['p'] or 0) - v['pn']) <= max(abs(v['a']) * .005, 1e-9)
        return True

    def utiles(s, cu):
        """Balances con tabla util, con la unidad corregida por tamano esperable y contra los otros cierres del agente."""
        ok = [b for b in s.raw[cu] if (cu, b['c']) not in s.pdf and s.limpia(b)]
        lo, hi = (60, 3e6) if s.U[cu]['clase'] == 'alyc' else (3e3, 5e8)
        for b in ok:
            x, r, f = max(abs(b['v']['a']), 1e-12), 1 / s.k(ym(b['c']), 202610) if 202610 in s.I else 1, 1
            while x * f < lo * r and f < 1e7:
                f *= 1000
            while x * f > hi * r and f > 1e-7:
                f /= 1000
            b['f'] = f
        k = lambda b: b['v']['a'] * b['f'] * s.k(ym(b['c']))
        if len(ok) > 1:
            med = sorted(k(b) for b in ok)[len(ok) // 2]
            for b in ok:
                r = k(b) / med
                for f in (1000, 1e6, 1e-3, 1e-6):
                    if .2 < r * f < 5 and not .02 < r < 50:
                        b['f'] *= f
                        break
        for b in ok:
            if b['f'] != 1:
                b['v'] = {q: None if x is None else x * b['f'] for q, x in b['v'].items()}
                b['av'].append('Unidad corregida')
        vis = {}
        for x in sorted(ok, key=lambda x: x['c']):          # tablas copiadas de otro cierre
            q = (round(x['v']['a'], 3), round(x['v']['pn'], 3))
            x['dup'] = vis.get(q)
            vis.setdefault(q, x['c'])
        return ok

    # ---------- 12 meses
    def doce(s, ok, q):
        """Acumulado + ejercicio anterior - mismo periodo del ano previo, en moneda interna."""
        b, g = ok[0], lambda b: None if b['v'].get(q) is None else b['v'][q] * s.k(ym(b['c']))
        if b['per'] == 'A':
            return g(b)
        hace1 = ym(b['c']) - 100
        prev = [x for x in ok[1:] if ym(x['c']) == hace1]
        an = [x for x in ok[1:] if x['per'] == 'A' and x['c'] < b['c'] and ym(x['c']) > hace1]
        if not prev or not an:
            return None
        p, a = prev[0], an[0]
        if len({b['t'], p['t'], a['t']}) > 1 or p['v']['pn'] == a['v']['pn'] or a['v']['pn'] == b['v']['pn'] or None in (g(b), g(p), g(a)):
            return None
        return g(b) + g(a) - g(p)

    def tabla(s, cu):
        ok = s.utiles(cu)
        val = [x['c'] for x in s.raw[cu] if x['pres'] > x['c'] and fin_de_mes(x['c'])] or [x['c'] for x in s.raw[cu]]
        o = dict(ok=ok[0] if ok else None, ult=max(val), f12=None, rn12=None, ing12=None, pn0=None, pn1=None, roe=None)
        for j, x in enumerate(ok):
            if x['dup'] or (j and x['per'] != 'A') or x['c'] < s.lim12:
                continue
            rn = s.doce(ok[j:], 'rn')
            if rn is None:
                continue
            ing, q = s.doce(ok[j:], 'ing'), s.k(ym(x['c']))
            p = [z for z in ok[j + 1:] if ym(z['c']) == ym(x['c']) - 100 and z['t'] == x['t'] and not z['dup']]
            o.update(f12=x['c'], rn12=rn / q, ing12=ing / q if ing and ing > 0 else None, pn1=x['v']['pn'],
                     pn0=p[0]['v']['pn'] * s.k(ym(p[0]['c'])) / q if p else None)
            break
        return o

    # ---------- balances leidos del PDF
    def agente(s, cu):
        o = s.tabla(cu)
        cs = [c for u, c in s.pdf if u == cu and (not o['ok'] or c > o['ok']['c'])]
        return s.de_pdf(cu, max(cs), o) if cs else o

    def de_pdf(s, cu, c, o):
        p, per = s.pdf[(cu, c)], s.pdf[(cu, c)]['per']
        v = dict(zip(('a', 'p', 'pn', 'ac', 'pc', 'disp', 'inv', 'ing', 'rn'),
                     (num(p[x]) for x in ('activo', 'pasivo', 'pn', 'activo_corriente', 'pasivo_corriente', 'disponibilidades', 'inversiones', 'ingresos', 'resultado'))))
        fila = next((b for b in s.raw[cu] if b['c'] == c), s.raw[cu][0])
        b = dict(fila, c=c, per=per, v=v, av=[], cierra=abs(v['a'] - v['p'] - v['pn']) <= max(.01, v['a'] * 2e-6), dup=None)
        ut = [x for x in s.raw[cu] if (cu, x['c']) not in s.pdf and x['v'].get('a') and x['v'].get('pn') is not None and x['c'] < c]
        an = next((x for x in ut if x['per'] == 'A' and x['c'] > restar(date(int(c[:4]), int(c[5:7]), 1), 12)), None)
        mes, ej = ym(c), an and ym(an['c'])
        if not ej:
            ej = (int(c[:4]) - 1) * 100 + 12
        ca = s.k(ej, mes) if ej in s.I and ej < mes else None

        def d(q, col):
            act, prev, anual = v[q], num(p[f'{col}_periodo_anterior']), p[f'{col}_ejercicio_anterior']
            if per == 'A':
                return act
            if act is None or prev is None or anual == '':
                return None
            if anual == 't':                                # el ejercicio anterior sale de la tabla de CNV
                a = an['v'].get(q) * ca if an and an['v'].get(q) is not None else None
            else:
                a = float(anual) * (1 if p['ejercicio_en_moneda_de_cierre'] == '1' else ca)
            return None if a is None else act + a - prev
        rn = d('rn', 'resultado')
        ing = d('ing', 'ingresos') if rn is not None else None
        r = dict(ok=b, ult=max(o['ult'], c), pdf=p, f12=None, rn12=None, ing12=None, pn0=None, pn1=None, roe=None)
        if rn is not None and c >= s.lim12:
            p0 = num(p['pn_doce_meses_antes'])
            if p0 is None and per != 'A':
                z = [x for x in s.raw[cu] if ym(x['c']) == mes - 100 and x['v'].get('pn')]
                p0 = z[0]['v']['pn'] * s.k(ym(z[0]['c']), mes) if z else None
            r.update(f12=c, rn12=rn, ing12=ing if ing and ing > 0 else None, pn0=p0, pn1=v['pn'])
        elif o['f12']:
            r.update({q: o[q] for q in ('f12', 'rn12', 'ing12', 'pn0', 'pn1')})
        return r

    # ---------- salida
    def empleados(s, cu):
        es = [int(re.sub(r'\D', '', b['emp']) or 0) for b in s.raw[cu]]
        prev = [x for x in es[1:] if x]
        e = prev[0] if prev and es[0] < .05 * max(prev) else es[0]
        return '' if not e or (s.U[cu]['clase'] == 'banco' and e < 20) else e

    def fila(s, cu):
        n, o = s.U[cu]['nombre_corto'], s.out.get(cu)
        if not o:
            return [cu, n] + [''] * 21 + ['Sin balances en CNV']
        mil = lambda x: '' if x is None else round(x * 1000)
        pr1 = min([x['pres1'] for x in s.raw[cu] if x['c'] == o['ult']] or [s.raw[cu][0]['pres1']])
        dias = (date.fromisoformat(pr1) - date.fromisoformat(o['ult'])).days
        b = o['ok']
        if not b:
            return [cu, n, o['ult']] + [''] * 12 + [dias] + [''] * 7 + ['Sin datos: la tabla de CNV vino vacía']
        v, obs = dict(b['v']), []
        for x in s.cor:
            if x['cuit'] == cu and x['cierre'] == b['c'] and x['campo'] != 'per':
                v[x['campo']] = float(x['valor'])
        if o.get('pdf'):
            obs.append('leído del PDF')
        if b['c'] != o['ult']:
            obs.append('Último balance sin tabla: muestra el anterior')
        if b['c'] < s.viejo:
            obs.append('Cierre viejo')
        if not b['cierra']:
            obs.append('Activo distinto de pasivo + PN')
        obs += b['av']
        if v['pn'] < 0:
            obs.append('PN negativo')
        doce = o['f12'] is not None and v['pn'] and 1 / 6 < abs(o['pn1'] * s.k(ym(o['f12'])) / (v['pn'] * s.k(ym(b['c'])))) < 6
        if doce and o['pn0'] and o['pn0'] > 0 and o['pn1'] > 0 and abs(o['pn1'] - o['pn0'] - o['rn12']) > abs(o['pn0'] + o['pn1']) / 2:
            obs.append('El PN no se movió como el resultado')
        if o.get('pdf') and o['pdf']['nota']:
            obs.append(o['pdf']['nota'])
        est = 'Completo, leído del PDF' if obs == ['leído del PDF'] else ' · '.join(obs) or 'Completo'
        r = [cu, n, o['ult'], b['c'], NPER[b['per']], 'Consolidado' if b['t'] == 'C' else 'Individual', mil(v['a']), mil(v['p']), mil(v['pn'])]
        r += [mil(v.get(q)) for q in ('ac', 'pc', 'disp', 'inv', 'dfin')] + [s.empleados(cu), dias]
        r += [o['f12'], mil(o['ing12']), mil(o['rn12']), mil(o['pn1']), mil(o['pn0'])] if doce else [''] * 5
        return r + ['' if b['aud'] in ('-', 'xx') else b['aud'], b['guid'], est[0].upper() + est[1:]]

    def novedades(s, n=60):
        """Ultimas presentaciones de balances, una por agente y cierre."""
        x = {}
        for cu, u in s.U.items():
            for g, f in (s.F.get(cu) or {}).get('filas', {}).items():
                if f['pres'] >= (s.hoy - timedelta(days=200)).isoformat() and g not in s.exc:
                    q = (cu, f['cierre'])
                    if q not in x or f['pres'] > x[q]['pres']:
                        x[q] = dict(f, g=g, n=u['nombre_corto'], pri=min(z['pres'] for z in s.F[cu]['filas'].values() if z['cierre'] == f['cierre']))
        r = []
        for (cu, c), f in sorted(x.items(), key=lambda z: (z[1]['pres'], z[1]['cierre'], z[1]['n']), reverse=True)[:n]:
            o = s.out.get(cu)
            usa = o and o['ok'] and o['ok']['c'] == c
            est = 'En Resumen' if usa else 'Sin tabla: leer el PDF' if o and c == o['ult'] else 'Espera el IPC del mes' if ym(c) > s.base else 'Cierre anterior'
            r.append([f['pres'], f['n'], c, NPER[PER.get(f['per'].upper(), 'I')], f['tipo'].capitalize(),
                      'Rectificación' if f['pres'] > f['pri'] else 'Primera', (date.fromisoformat(f['pri']) - date.fromisoformat(c)).days, est, f['g']])
        return r


def indices(est):
    r = {int(x['mes']): [x['fin_de_mes'], num(x['ipc']), num(x['uva']), num(x['a3500'])] for x in manual('indices.csv')}
    p = os.path.join(est, 'indices.json')
    for m, x in (json.load(open(p)) if os.path.exists(p) else {}).items():
        a = r.setdefault(int(m), [f'{m[:4]}-{m[4:]}-{calendar.monthrange(int(m[:4]), int(m[4:]))[1]}', None, None, None])
        for j, q in enumerate(('ipc', 'uva', 'a3500'), 1):
            a[j] = x.get(q) or a[j]
    return r


def escribir(ruta, enc, filas):
    with open(ruta, 'w', newline='', encoding='utf-8') as f:
        w = csv.writer(f, lineterminator='\n')
        w.writerow(enc)
        w.writerows(filas)


if __name__ == '__main__':
    est, sal = sys.argv[1], sys.argv[2]
    lee = lambda n: json.load(open(os.path.join(est, n + '.json'), encoding='utf-8'))
    meta, IX = lee('resumen'), indices(est)
    ahora = datetime.fromisoformat(meta['generado']).astimezone(ART)
    c = Calculo(lee('presentaciones'), lee('balances'), {m: x[1] for m, x in IX.items() if x[1]}, ahora.date())
    filas = sorted((c.fila(cu) for cu in c.U), key=lambda r: r[1].lower())
    os.makedirs(sal, exist_ok=True)
    escribir(f'{sal}/datos_industria.csv', ENC, filas)
    escribir(f'{sal}/novedades.csv', ['Presentado', 'ALyC', 'Cierre', 'Periodicidad', 'Tipo', 'Presentación', 'Días desde el cierre', 'Estado', 'Identificador CNV'], c.novedades())
    escribir(f'{sal}/indices.csv', ['Mes', 'Fin de mes', 'IPC', 'UVA', 'A3500'], [[m] + ['' if x is None else x for x in IX[m]] for m in sorted(IX)])
    D = lee('deuda')
    per = max((x['periodo'] for x in D.values() if x and x.get('periodo')), default='')
    escribir(f'{sal}/bcra.csv', ['CUIT', 'Período', 'Peor situación', 'Deuda (M$)', 'Cheques rechazados', 'Último rechazo', 'Monto rechazado (M$)', 'Sin fecha de pago'],
             [[cu, *(['', '', ''] if not (x := D.get(cu) or {}).get('periodo') else [x['periodo'], x['sit'], round(x['monto'] / 1000, 3)]), x.get('cheques') or '', x.get('ultimo') or '',
               *([round(x['monto_cheques'] / 1e6, 6), x['sin_pago']] if x.get('cheques') and x.get('monto_cheques') is not None else ['', ''])] for cu in c.U])
    datos = sum(r[8] != '' for r in filas)
    pend = [f'{r[1]} ({r[2]})' for r in filas if 'sin tabla' in r[23] or 'vino vacía' in r[23]]
    escribir(f'{sal}/meta.csv', ['Clave', 'Valor'], [
        ['Actualizado', ahora.strftime('%Y-%m-%d %H:%M:%S')], ['Consulta BCRA', (meta.get('bcra') or meta['generado'])[:10]], ['Período deuda BCRA', f'{per[:4]}-{per[4:]}-01' if per else ''],
        ['Último IPC', f'{str(c.base)[:4]}-{str(c.base)[4:]}-01'], ['Agentes', len(filas)], ['Con datos', datos], ['Fichas leídas', meta['fichas_ok']],
        ['Balances nuevos en la última corrida', meta.get('nuevos', 0)], ['Balances para leer del PDF', len(pend)], ['Cuáles', '; '.join(pend)]])
    print('agentes', len(filas), 'con datos', datos, 'con 12 meses', sum(r[18] != '' for r in filas), 'pendientes de PDF', pend)
    for e, n in Counter(r[23] for r in filas).most_common():
        print(' ', n, e)
