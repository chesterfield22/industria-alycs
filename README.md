# industria-alycs

Datos públicos de las ALyCs argentinas para la planilla "Industria ALyCs": último balance (CNV), situación crediticia y cheques rechazados (BCRA) e índices (INDEC y BCRA).

## Cómo funciona
`actualizar.yml` corre de lunes a viernes a las 07:20 (Buenos Aires) y también a mano desde Actions.

1. `bajar.py` relee la ficha de cada agente en CNV y descarga solo los balances nuevos. Lo que una fuente no responde conserva el dato anterior.
2. `calcular.py` corrige unidades y signos mal cargados, arma los 12 meses y escribe los CSV.
3. `controlar.py` frena la publicación si los datos empeoran.
4. Se publica en la rama `data`. Google Sheets la lee con IMPORTDATA y se refresca sola, más o menos cada hora.

## Archivos de la rama data
- `datos_industria.csv`: una fila por agente, en miles de pesos de la fecha de cada balance.
- `novedades.csv`: últimas 60 presentaciones de balances.
- `bcra.csv`, `indices.csv`, `meta.csv` (fecha de actualización y pendientes).
- `estado/`: lo que ya se descargó.

## Datos a mano, en `manual/`
- `padron.csv`: agentes a seguir. Un agente nuevo se agrega acá, con el número de su ficha en CNV.
- `pdf.csv`: balances leídos del PDF porque el agente cargó vacía la tabla de CNV. Millones de pesos del cierre. En "ejercicio anterior", `t` indica que sale de la tabla de CNV.
- `correcciones.csv` y `excluir.csv`: errores de carga en CNV.
- `indices.csv`: serie histórica de IPC, UVA y A3500.

No hay datos de BYMA: se cargan a mano en la planilla.
