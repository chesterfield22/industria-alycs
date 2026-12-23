"""Frena la publicacion si los datos nuevos son peores que los publicados. Uso: python controlar.py salida anterior"""
import csv, os, sys

lee = lambda c, n: list(csv.DictReader(open(os.path.join(c, n), encoding='utf-8'))) if os.path.exists(os.path.join(c, n)) else []
sal, ant = sys.argv[1], sys.argv[2]
N, A = lee(sal, 'datos_industria.csv'), {r['CUIT']: r for r in lee(ant, 'datos_industria.csv')}
mal = []
con = lambda R: sum(r['Patrimonio neto'] != '' for r in R)
if len(N) < 280 or len({r['CUIT'] for r in N}) != len(N) or len({r['ALyC'] for r in N}) != len(N):
    mal.append(f'filas: {len(N)}, o CUIT o nombre repetido')
if con(N) < 240 or (A and con(N) < con(A.values()) - 3):
    mal.append(f'agentes con datos: {con(N)}; antes {con(A.values())}')
for r in N:
    a = A.get(r['CUIT'])
    if a and a['Cierre con datos'] and r['Cierre con datos'] < a['Cierre con datos']:
        print('aviso: el cierre retrocede', r['ALyC'], a['Cierre con datos'], r['Cierre con datos'])
cam = [f"{r['ALyC']}: {A[r['CUIT']]['Cierre con datos'] or 'sin datos'} -> {r['Cierre con datos']}" for r in N if r['CUIT'] in A and A[r['CUIT']]['Cierre con datos'] != r['Cierre con datos']]
print('cambios de cierre', len(cam), cam)
if mal:
    sys.exit('No se publica. ' + '; '.join(mal))
