# BigQuery

Google BigQuery, mediante su API REST, con una de tus cuentas de Google Cloud.
Exploras proyectos, conjuntos de datos y tablas, lees las filas de una tabla
página a página y ves cómo está construida una tabla. Una página que necesita
una consulta indica su coste antes de ejecutarse. Cómo funcionan las conexiones
en general está en la página [Conexiones](connections.md).

## Qué puedes ver

- Proyectos, sus conjuntos de datos y las tablas y vistas de cada uno
- Las filas de una tabla página a página, gratis sin filtro ni orden
- Páginas filtradas y ordenadas, leídas por una consulta de coste previo
- Columnas, partición, clustering, tamaño y número de filas de una tabla
- El DDL de una tabla, generado a partir de lo que BigQuery dice de ella
- GoogleSQL en una consola, cada ejecución con su coste; Explain como estimación

## Qué puedes cambiar

- Datos y estructura, con GoogleSQL en la consola, el coste dicho antes

## Conexión

La ventana pide:

- **Cuenta de Google Cloud**: una de tus cuentas, añadida en
  [Cuentas en la nube](cloud-accounts.md). Sus roles de IAM deciden qué puede
  hacer: BigQuery Data Viewer para leer tablas, Job User para consultar;
- **Proyecto de facturación**: dónde se ejecuta y factura cada consulta. Vacío,
  es el proyecto de la clave de la cuenta;
- **Más proyectos**: proyectos cuyos datos puede leer la cuenta, uno por
  línea, mostrados junto al proyecto de facturación. `bigquery-public-data`
  contiene los conjuntos de datos públicos de Google;
- **Límite de coste**: Google rechaza cualquier consulta que facturaría más.
  10 GB salvo que lo cambies;
- **Preguntar por encima de**: antes de una consulta estimada por encima de
  esto se pregunta. 1 GB salvo que lo cambies;
- **Precio por TiB**: solo para indicar el coste de una consulta. Pon 0 si tu
  proyecto paga por capacidad y no por bytes; entonces solo se indican bytes;
- **Ubicación predeterminada**: dónde se ejecuta una consulta que no nombra
  ninguna tabla. US si está vacío.

**El emulador de BigQuery** es una segunda entrada, para pruebas en tu propia
máquina: una dirección y un proyecto, sin cuenta. Acepta cualquier solicitud.

## El catálogo

- El primer nivel es el proyecto de facturación y luego cada uno de los demás.
- Dentro de un proyecto están sus conjuntos de datos, elegidos sobre la lista
  como un esquema en otras fuentes.
- Dentro de un conjunto de datos están sus tablas, vistas, vistas
  materializadas, instantáneas y tablas externas. La lista no cuenta filas;
  los detalles de una tabla sí.
- Un proyecto que la cuenta no puede listar lo dice al abrirlo.

## Filas

- Una tabla o una instantánea sin filtro ni orden se lee página a página sin
  consulta, gratis.
- Un filtro, un orden, una vista, una vista materializada o una tabla externa
  convierten la página en una consulta. BigQuery la estima antes gratis:
  - por encima del límite de la conexión, la página se rechaza indicando los
    bytes;
  - por encima del umbral de pregunta, la página pregunta antes, con los bytes
    y el precio, y **Leer** la lee;
  - si no, se lee, y la línea sobre la cuadrícula dice lo facturado o que
    BigQuery respondió desde su caché.
- Cada página, filtro u orden es su propia consulta y se vuelve a preguntar.
- Google factura al menos 10 MB por cada tabla que lee una consulta.
- Una tabla que exige filtro de partición solo se lee por consulta con un
  filtro en su columna de partición; el rechazo la nombra.
- Los números llegan exactamente como se guardan. Las marcas de tiempo se
  muestran en UTC con `Z`. Estructuras y arrays se muestran como JSON; los
  bytes, en base64.
- Estructuras, arrays, JSON y geografía no se pueden ordenar ni filtrar.

## La consola

- **Lectura** solo ejecuta lecturas; **Confirmación automática** ejecuta
  también cambios. No hay transacción manual.
- BigQuery estima antes cada ejecución, gratis. Por encima del límite se
  rechaza; por encima del umbral de pregunta, Ejecutar pregunta una vez, con
  los bytes y el precio, junto con lo demás que pregunte.
- Varias sentencias que cambian filas se ejecutan como un script en una
  transacción: si una falla, todo se deshace y las sentencias anteriores lo
  indican. Un cambio de estructura se ejecuta solo.
- Un parámetro se escribe `@name` y llega como texto: conviértalo donde la
  sentencia necesite otro tipo, `CAST(@id AS INT64)`.
- La línea de cada sentencia nombra su trabajo, lo facturado y su tiempo de
  slot, o que BigQuery respondió desde su caché. **Detener** cancela el
  trabajo.
- Aquí no se ejecutan: Legacy SQL, `EXPORT DATA`, `LOAD DATA`, tablas
  externas, conexiones, `GRANT` y `REVOKE`, capacidad y reservas, variables
  de script, procedimientos, ni `BEGIN`, `COMMIT` o `ROLLBACK` escritos a mano.
- **Explain** muestra la estimación de BigQuery antes de ejecutar: tipo,
  bytes, precio, columnas y tablas que lee.

## Qué no tiene BigQuery aquí todavía

- Crear, renombrar y eliminar conjuntos de datos, tablas y columnas
- Rutinas y modelos de un conjunto de datos
- Trabajos, conjuntos de datos y ubicaciones como informes; búsqueda; descarga
- Copiar tablas hacia y desde BigQuery, y cargar archivos
