# industria-alycs

Datos públicos de las ALyCs argentinas para la planilla "Industria ALyCs": último balance (CNV), situación crediticia y cheques rechazados (BCRA) e índices (INDEC y BCRA).

## Cómo funciona
`actualizar.yml` tiene varios horarios por día hábil, porque GitHub suele demorarlos horas. La primera corrida del día es completa; las demás solo actualizan el AUM de las gerentes, si cambió. También se corre a mano desde Actions, siempre completa.

1. `bajar.py` relee la ficha de cada agente en CNV y descarga solo los balances nuevos. Lo que una fuente no responde conserva el dato anterior.
2. `calcular.py` corrige unidades y signos mal cargados, arma los 12 meses y escribe los CSV.
3. `controlar.py` frena la publicación si los datos empeoran.
4. `fondos.py` lee el AUM y los honorarios de la rama `data` de [industria-fondos](https://github.com/chesterfield22/industria-fondos). Si falla, conserva los anteriores.
5. Se publica en la rama `data`. Google Sheets la lee con IMPORTDATA y se refresca sola, más o menos cada hora.

## Archivos de la rama data
- `datos_industria.csv`: una fila por agente, en miles de pesos de la fecha de cada balance.
- `novedades.csv`: últimas 60 presentaciones de balances.
- `bcra.csv`, `indices.csv`, `meta.csv` (fecha de actualización y pendientes).
- `gerentes.csv`, `marcas.csv` y `fondos_meta.csv`: AUM y honorarios de las gerentes, y de los fondos con marca de un agente que administra otra gerente.
- `estado/`: lo que ya se descargó.

## Datos a mano, en `manual/`
- `padron.csv`: agentes a seguir. Un agente nuevo se agrega acá, con el número de su ficha en CNV.
- `pdf.csv`: balances leídos del PDF porque el agente cargó vacía la tabla de CNV. Millones de pesos del cierre. En "ejercicio anterior", `t` indica que sale de la tabla de CNV.
- `correcciones.csv` y `excluir.csv`: errores de carga en CNV.
- `marcas.csv`: agentes con fondos de su marca y gerente ajena, con el patrón que identifica el nombre del fondo.
- `indices.csv`: serie histórica de IPC, UVA y A3500.

No hay datos de BYMA: se cargan a mano en la planilla.
