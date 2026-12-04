# Informes mensuales — Supermercados Los Ibáñez

## Objetivo
9 informes mensuales en HTML publicados en GitHub Pages: 1 **general** (resumen de toda la
empresa, poco detallado) y 8 **por PDV** (completos). Todo se genera y publica con doble clic en
`generar_y_publicar.bat` (sin publicaciones automáticas). Quien los usa está en otro computador y
solo abre el link. Los informes los ve solo el gerente general. (No habrá asistente de IA: se
descartó.)

- PDV: 001 Ortiz, 002 Carepa, 003 Obrero, 004 Nueva Colonia, 005 Chigorodó, 006 Terminal,
  007 López, 008 Turbo.
- Cambio de sistema SIESA el 5-mar-2026. Los informes arrancan en **abril 2026**. Soportan varios
  meses: selector de mes, comparación contra el mes anterior y tendencia desde abril (las gráficas
  de tendencia muestran un aviso mientras haya un solo mes).
  - "vs mes anterior" es **solo** contra el mes calendario inmediatamente anterior (nov vs oct). Si no
    está cargado no se compara contra otro: se muestra "Sin mes anterior cargado (octubre 2026)".
  - Las tendencias usan un eje continuo de meses: los meses no cargados quedan como hueco (la línea
    se corta; no une abril con noviembre como si fueran seguidos).
  - Comparación contra el mismo mes del año anterior solo desde abril 2027.
- Los informes acumulan meses: cada mes nuevo se agrega sin borrar los anteriores
  (`historico/AAAA-MM.json` conserva cada mes aunque cambie `Datos/`). Todo mes que tenga ventas en
  `Datos/` se recalcula completo en cada generación (agregar un archivo faltante, p. ej. temporales,
  actualiza ese mes); solo los meses que ya no están en `Datos/` quedan congelados en `historico/`.

## Datos (`Datos/`, organizada como `Datos/<Tipo>/<AAAA>/<MM_Mes>/`)
El mes de cada archivo se toma de la carpeta; se ignoran las carpetas de mes vacías.
**Filas fechadas fuera del mes se descartan** (`lectura.solo_mes`): el export de ventas y compras de
noviembre 2026 trajo días de diciembre; si se dejaran, se contarían dos veces. Se avisa en consola.
**Bodegas**: desde noviembre 2026 vienen como 101–108 (antes 001–008 más las auxiliares 103, 104,
107); toda bodega 1xx → PDV 0xx (`lectura.pdv_de_bodega`).
Los `.txt` son exports de SIESA: tabulación, **Latin-1**, números colombianos
(`$5.800,00` → 5800.00), columna vacía al final. Quitar espacios sobrantes en todos los campos.

1. **Lista Items/Lista Items.txt** — maestro. Llave `Referencia` (única). CATEGORIA (línea),
   SUBCATEGORIA (sublínea), PROVEEDOR, U.M., código de barras.
   - La Referencia une ventas, compras e inventario. **Nunca cruzar por `Item`.**
   - Codificación real: **Latin-1** (no UTF-8; leído como UTF-8 se dañan las descripciones con Ñ).
     En SUBCATEGORIA y PROVEEDOR la Ñ viene en página 850 (byte A5 → `¥`) y la Ü como 0x81:
     se reemplazan por Ñ/Ü (`src/lectura.py`).
2. **Ventas/** — `Ventas_MM.txt` (~70 MB, ~430.000 filas), 8 PDV.
   - PDV = `C.O.` (= `Bodega`). Valor sin IVA = `Valor subtotal local`.
     Costo línea = `Costo promedio uni. inst` × `Cantidad inv.`.
   - Devoluciones en negativo (ventas netas). Prefijo de `Nro documento` = caja.
   - Los documentos son **consolidados diarios por caja**: NO sirven para contar transacciones
     ni ticket promedio.
   - **NO usar la columna `Rentabilidad`**. Margen = (valor sin IVA − costo) / valor sin IVA.
   - Toda referencia de ventas que no esté en el maestro es **"Otros ingresos"** (bolsa
     impoconsumo, Sistecrédito, domicilios, arrendamiento topes/rejillas, corresponsales, plan
     comercial, negociaciones por compra), fuera de ventas de mercancía y márgenes.
3. **Compras/** — PDV = `C.O. docto.`. Referencia = inicio de `Item resumen` (antes del primer
   espacio). Valor = `Valor subtotal local`. Tipos de documento:
   CEA = compras; CDC = devoluciones a proveedor (negativas);
   **CAV = "AJUSTE COMPRAS MAYOR/MENOR VALOR"**: va dentro de las compras netas y se muestra como
   línea aparte. Compras netas = CEA + CDC + CAV.
4. **Inventario/** — al cierre del mes. PDV según `C.O. bodega` (bodegas 1xx → PDV 0xx). Valor =
   `Costo prom. tot. (ins)`. Ignorar Ubicación, Lote y `colgap`. Si un mes no tiene inventario,
   el informe funciona igual (la sección muestra un aviso).
5. **Nomina/** — `Nomina_<PDV>_<MM>.xlsx`, PDV del nombre. Empleado = `Tercero` + `Descripción`.
   Concepto en `Descripción Concepto`; valores en `Devengo` y `Deducción`. Cada empleado toma el
   cargo (`Cargo movimiento`) que aparezca en sus filas; si no aparece en ninguna: "SIN CARGO".
   **No estimar aportes del empleador ni provisiones.** El 001 incluye el personal administrativo
   de toda la empresa: se deja en 001. (Con openpyxl en modo `read_only` estos archivos se leen
   vacíos; usar pandas o el modo normal.)
6. **Traslado_Inventario/** — `Traslado_Inventario_MM.txt`: export de TODOS los movimientos de
   inventario del mes (~475.000 filas, ~100 MB). En la caché (`cache/movimientos/`) solo se guardan
   los tipos que se usan. Columnas: `Tipo docto.`, `Bodega`, `C.O. movto.`, `Fecha`, `Referencia`,
   `Entradas (inv.)`, `Salidas (inv.)`, `Costo entradas (prom.)`, `Costo salidas (prom.)`.
   PDV = `Bodega` (1xx → 0xx).
   - **Traslados**: CTS (tránsito salida: la bodega es la que envía; el documento NO dice el
     destino), CTE (tránsito entrada: la bodega es la que recibe y `C.O. movto.` el PDV que envió),
     CTD (transferencia directa: una fila de salida y otra de entrada; el otro lado se empareja por
     fecha + referencia + cantidad; si con esa llave hay varios PDV del otro lado, p. ej. envíos en los
     dos sentidos el mismo día, se prefiere un PDV distinto al propio). Recibidos = costo de entradas;
     enviados = costo de salidas.
   - **Traslados entre bodegas del mismo PDV** (CTD cuyo otro lado es el mismo PDV, p. ej. 006 -> 106 al
     pasar a las bodegas 1xx; CTE con `C.O. movto.` = el propio PDV) son `interno` y **no cuentan** como
     recibidos ni enviados (en junio 2026 el 006 tuvo uno grande; las compras ajustadas no cambian).
     No hay número de documento que una CTS con su CTE: el destino de lo enviado se toma de las
     entradas registradas por los demás PDV y la diferencia se muestra "en tránsito / otro mes".
   - El 001 Ortiz compra para otros PDV y traslada. **Compras ajustadas = compras netas + traslados
     recibidos − traslados enviados.** El margen no cambia (el costo queda en el PDV que vende).
   - **Compras ajustadas / costo de ventas**: solo como dato, **nunca como alerta**. Para que sea
     comparable con el costo de ventas (que excluye 0045/0046), en las compras y traslados de esa
     relación se excluyen **0043 GANADO EN PIE** (insumo de la carnicería), 0045 y 0046
     (`EXCL_RELACION` en `calculos.py`). Las compras netas y ajustadas se muestran completas.
     Cada PDV muestra aparte sus compras de ganado en pie del mes.
   - **Ajustes de inventario**: CAI (por costo), ACF (físico), CEI (entradas directas); neto =
     entradas − salidas, por PDV y top productos. Una CEI y una CAI del mismo producto y valor
     suelen ser una corrección (ej.: bulto → producto "SEMI").
   - Se ignoran: CEA, CDC, CAV (ya vienen en compras), R11–R84 (ventas), D11–D84 (devoluciones de
     clientes), CEN (ensambles), CRN, CRM.
   - Si un mes no tiene el archivo, las compras se muestran sin ajustar con un aviso.
7. **Temporales/** — `Temporales_MM.xls`: auxiliar contable de la cuenta 51351001 TEMPORALES
   (Excel .xls antiguo → se lee con `xlrd`; formato de informe con títulos y subtotales).
   Solo se leen las **filas de pago**: las que tienen en `Documento` un valor tipo
   `001-FDS-00013791`. De cada pago: fecha, documento, C.O. (PDV), cédula (primer número de la
   columna de tercero/detalle), detalle, débito y crédito. **Valor del mes = débitos − créditos de
   las filas de pago. NUNCA usar el saldo inicial ni el final** (son acumulados del año).
   Personas = cédulas distintas (en la empresa, una persona que trabajó en varios PDV cuenta una vez).
   **Si falta el archivo del mes**: no es $0 sino "Temporales: pendiente" (`tem_pendiente`); el costo
   de personal total, su % de la venta y la venta por persona se marcan "parcial (sin temporales)"
   (`cp_parcial`) y no se comparan contra el mes anterior.

## Reglas de negocio
- Categorías **0046 CARNES ATENDIDAS EXPENDIO** y **0045 PANADERIA Y RESPOSTERIA**: sus ventas
  cuentan, pero se **excluyen del margen** y de los días de inventario/cobertura.
- Sin reglas especiales para el arroz. **Alerta "posible costo mal cargado"**: productos con venta
  > $300.000 en el mes y margen < 0 %, > 40 %, o 15+ puntos sobre el margen de su subcategoría.
- **Correcciones de digitación**: línea negativa con una venta positiva del mismo producto, mismo
  día, misma caja (cantidad vendida ≥ 90 % de la anulada) y que además es anómala (anulación
  ≥ $1 M o ≥ 20 veces la cantidad mediana del producto y ≥ 10 unidades). Se **excluyen de las
  devoluciones** y se listan en una tabla aparte para revisarlas. El resto de negativos son
  devoluciones, separadas en "anulaciones en caja (mismo día)" y "otras".
- **Ventas incompletas** (`calculos.ventas_incompletas`): si un PDV no tiene venta en los últimos días del mes
  (no festivos) o tiene 2+ días seguidos sin venta (no festivos), se avisa en consola y en el informe general y
  el del PDV ("Ventas incompletas: sin registros desde el DD/MM"). Sus indicadores que dependen de la venta
  (venta, utilidad, otros ingresos, días de inventario, compras ajustadas / costo de ventas, costo de personal /
  venta, venta por persona) se marcan "parcial (ventas incompletas)" y no se comparan con el mes anterior; los
  totales de la empresa también. El promedio por día de la semana solo usa días con venta.
- Venta diaria con marcas de **festivos de Colombia** (Ley Emiliani, calculados en
  `calculos.festivos_colombia`), sábados y domingos.
- **Venta por caja**: el prefijo del documento es letra + PDV + terminal (M13, F13, N13 = PDV 1,
  terminal 3). Se agrupa por terminal (TPV 01, 02…) con columnas tiquetes POS (M), facturas (F),
  notas crédito (N) y total. CFE va aparte como "Facturación electrónica (oficina)".
- **Personal**: nómina devengada + temporales = "Costo de personal total" (con número de personas de
  cada uno). Nómina/venta y venta por empleado se muestran también con el costo total
  (costo de personal / venta, venta por persona). Sin nombres ni cédulas. **No agrupar cargos
  pequeños** (el informe solo lo ve el gerente general).
- Inventario: días de inventario = inventario / costo de ventas del mes × días del mes;
  ABC = Pareto sobre el valor (A 80 %, B 15 %, C 5 %) de los productos con valor > 0 y existencia ≥ 0 (un
  producto con existencia negativa va en "negativas" aunque SIESA le dé valor positivo; no va en los dos);
  sobrestock = cobertura > 90 días;
  riesgo de quiebre = productos del 80 % de la venta con cobertura < 5 días. Tabla de productos con su
  clase ABC (filtro A/B/C y buscador); por tamaño, solo se incluye en los últimos 3 meses
  (`MESES_DETALLE_ABC` en `generar.py`) y la tabla dibuja máximo 400 filas a la vez.

## Revisión de archivos (paso [0]) y resumen final
Los dos .bat corren primero `src/revisar_datos.py` (antes de calcular). Si hay algún **ERROR** no se
genera ni se publica nada.
- **ERROR**: nombre de archivo o carpeta fuera de la convención (`Ventas_MM.txt`, `Compras_MM.txt`,
  `Inventario_MM.txt`, `Traslado_Inventario_MM.txt`, `Nomina_PPP_MM.xlsx` con PPP de un PDV real,
  `Temporales_MM.xls(x)`, carpetas `AAAA/MM_Mes` con el nombre del mes correcto, MM del archivo = MM de la
  carpeta; se sugiere el nombre correcto cuando se puede, ej. `Nomina_01_08` -> `Nomina_001_08`; se
  ignoran `~$*`, `desktop.ini`); archivo con la **mayoría** de filas de otro mes (ventas, compras,
  movimientos, temporales: "parece ser de junio, no de julio"); archivo **idéntico** (md5) a otro de otro
  mes (se culpa al que tiene fechas de otro mes; sin fechas, al de mes posterior); nómina de un PDV con más
  del doble (`VECES_NOMINA`) de empleados o devengado que su promedio de los otros meses (la prima de junio,
  ~1,5 veces, no alcanza); archivo que no se puede leer.
- **AVISO** (se publica igual): archivos faltantes por mes (agrupados por tipo), PDV con ventas incompletas
  (`calculos.ventas_incompletas`), unas pocas filas de otro mes (se descartan, ver `lectura.solo_mes`), un
  mismo Tercero en la nómina de dos PDV el mismo mes (puede ser un traslado real), y productos del inventario
  con existencia y valor de signos opuestos en un PDV (≥ `SIGNO_INVENTARIO_MIN`; SIESA tiene mal costeado ese
  saldo: se dice la bodega y que se corrija con un ajuste y se descargue de nuevo el inventario).
- Las fechas se leen de la caché con `columnas=` (`lectura.con_cache`): si el archivo es nuevo, la
  revisión lo convierte y el cálculo ya lo encuentra listo. Las funciones `revisar_*` son puras (se
  prueban con datos sintéticos en la sección 9 de `tests/probar.py`).
- Cada paso deja su estado en `cache/estado/` (`revision.json`, `generar.json` con la etapa y la excepción,
  `pruebas.json` con las fallas y su sección). Al final, `src/resumen.py` muestra un recuadro con colores
  ANSI (activa el modo VT de la consola de Windows): **ROJO** "NO SE PUBLICÓ" con lista numerada (archivo,
  problema, qué hacer; las pruebas fallidas se explican por sección en palabras simples), **AMARILLO** los
  avisos, **VERDE** "PUBLICADO CORRECTAMENTE" con los meses y el link. El mismo texto (sin colores) queda
  en `ultimo_resultado.txt` (ignorado por git). Los mensajes no llevan nombres ni cédulas.

## Privacidad y publicación
- `Datos/`, `cache/`, `historico/`, `revision/`, `tests/esperados_local.json` y `ultimo_resultado.txt` **nunca** se
  suben (están en `.gitignore`). El repositorio de GitHub es público: no escribir cifras de la
  empresa en el código, en CLAUDE.md ni en mensajes de commit.
- Informes publicados **cifrados con clave** (esquema tipo StatiCrypt implementado en
  `src/cifrar.py`, porque no hay Node: PBKDF2-SHA256 600.000 iteraciones + AES-256-GCM, descifrado
  con WebCrypto en el navegador). La clave la escribe el usuario al correr el .bat (getpass) y
  **no se guarda en ningún archivo**. El navegador recuerda la llave derivada en sessionStorage
  (o localStorage si se marca "Recordar") para no pedirla en cada informe.
- Los informes no muestran nombres ni cédulas: nómina solo agregada (PDV, cargo, concepto);
  temporales solo valor, pagos y número de personas (el detalle de los pagos no se publica).
  Al revisar datos en la conversación, no imprimir nombres, Tercero, Nit ni cédulas (enmascarar
  los dígitos).

## Reglas técnicas
- Leer los archivos SIEMPRE con scripts de Python; nunca cargar un archivo completo en la
  conversación (solo encabezados, conteos, totales y pocas filas).
- Caché: `cache/<tipo>/<AAAA>-<MM>.csv` + `.json` con la firma del original; se reconvierte solo si
  el original cambia (subir `VERSION_CACHE` en `lectura.py` si cambia la conversión).
- HTML **sin f-strings de Python**: concatenación, datos en `<script type="application/json">`,
  `data-` atributos y `addEventListener` (nunca `onclick`). Gráficas en SVG propio, sin librerías.
  Las tablas anchas tienen barra de desplazamiento siempre visible (Windows 11 la oculta); en las
  barras horizontales con negativos se reserva espacio para la etiqueta (no tapa el nombre).
- Página cifrada: el HTML descifrado se escribe con `document.write` solo cuando la página de clave terminó de
  cargar; si no, queda dentro de su `<body>` flex centrado y el informe sale corrido a la derecha. El CSS del
  informe fija `body { display: block }` por lo mismo. La venta diaria se dibuja al ancho real de su recuadro
  (ResizeObserver) y en celular se desplaza horizontalmente.
- `.bat` con rutas relativas (`%~dp0`), en ASCII y con fin de línea CRLF.
- Python 3.14 + pandas + openpyxl + xlrd (para el .xls de temporales) + cryptography. En consola usar `PYTHONIOENCODING=utf-8`.

## Flujo y estructura
```
generar_y_publicar.bat  [0] src/revisar_datos.py -> pide la clave -> src/generar.py --cifrar ->
                        tests/probar.py -> git add docs, commit y push (si no hay remoto, no publica)
                        -> src/resumen.py (recuadro final + ultimo_resultado.txt)
revisar_local.bat       [0] revisión -> genera revision/ sin cifrar y lo abre (solo este equipo) -> resumen
src/revisar_datos.py    revisión de los archivos de Datos/ antes de calcular (errores y avisos)
src/resumen.py          resumen final en colores y ultimo_resultado.txt
src/lectura.py          lectura + limpieza + caché de los orígenes
src/calculos.py         indicadores de un mes -> historico/AAAA-MM.json (empresa + 8 PDV)
src/generar.py          arma los 9 HTML (revision/) y los cifrados (docs/)
src/cifrar.py           cifrado y página de clave
src/plantilla/          informe.css + informe.js (un solo JS para el general y los PDV)
tests/probar.py         totales recalculados en forma independiente (ventas, compras, inventario,
                        nómina, traslados, ajustes, temporales), cuadres, privacidad, cifrado,
                        reglas técnicas, festivos, render en Chrome/Edge headless y
                        revisión de archivos / resumen con casos sintéticos
scripts/revision_mes.py revisión de calidad de un mes: python scripts/revision_mes.py 2026 04
docs/                   lo que publica GitHub Pages (index.html, general.html, pdv-00X.html)
```
Para agregar un mes: copiar los archivos en `Datos/<Tipo>/<AAAA>/<MM_Mes>/`, correr
`python scripts/revision_mes.py AAAA MM`, agregar sus totales verificados a
`tests/esperados_local.json` (incluye traslados CTS/CTE y temporales por PDV) y hacer doble clic en
`generar_y_publicar.bat`.
