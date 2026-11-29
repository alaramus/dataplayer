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
- Rutinas y modelos de un conjunto de datos, cada uno como DDL
- Trabajos, conjuntos de datos y ubicaciones como informes, sin consulta
- Búsqueda por nombre y descarga de todas las filas

## Qué puedes cambiar

- Datos y estructura, con GoogleSQL en la consola, el coste dicho antes
- Conjuntos de datos: creados en la ubicación elegida y eliminados
- Tablas y vistas: renombrar, copiar, eliminar; sus propiedades
- Columnas: añadir, eliminar, renombrar, valor predeterminado; ampliar tipo
- Tablas nuevas en el diseñador, particionadas y agrupadas
- Filas de otra conexión y archivos CSV, cargados sin coste
- Filas de una tabla con clave primaria, en la cuadrícula, si se permite pagar

## Por qué BigQuery funciona de otra manera aquí

BigQuery cobra cada consulta por los bytes que lee, al menos 10 MB por tabla.
Lo que en otras conexiones no cuesta nada —cambiar una celda, leer las tablas
propias de un servidor— aquí costaría dinero cada vez. Por eso algunas cosas
funcionan distinto que en otras conexiones, a propósito:

- **Las filas no se editan en la cuadrícula.** En PostgreSQL o MySQL una
  celda se cambia en su sitio; aquí cada cambio sería una consulta de pago, y
  las filas de BigQuery no tienen una clave con la que encontrarlas. Los datos
  se cambian con `INSERT`, `UPDATE`, `DELETE` o `MERGE` en la consola, donde
  el coste se dice antes.
- **Una página sin filtro ni orden es gratis** y se lee sin consulta. Un
  filtro o un orden la convierten en una consulta, con precio antes de
  ejecutarse.
- **Cada consulta tiene un tope y una pregunta.** Por encima del tope de
  coste de la conexión se rechaza, y Google también la rechaza; por encima
  del umbral de pregunta se pregunta primero, con los bytes y el precio.
- **Descargar todas las filas por encima del umbral de pregunta se
  rechaza**, porque una descarga no puede pararse a preguntar.
- **Explain muestra la estimación de BigQuery, no las etapas del plan**:
  Google solo las da para una consulta ya ejecutada, es decir, pagada.
- **Los informes salen de las listas gratuitas de BigQuery**, no de
  `INFORMATION_SCHEMA`, cada consulta a la cual cuesta al menos 10 MB. Por
  eso no hay informes de almacenamiento por tabla, particiones ni uso de
  slots.
- **La búsqueda por columna solo mira las tablas que abrió** desde que se
  conectó; preguntar a cada tabla sería una consulta de pago en cada
  búsqueda.
- **Las filas entran con trabajos de carga, gratuitos**, nunca con
  instrucciones `INSERT`, de pago; una tabla se copia con un trabajo de copia
  gratuito.
- **Un cambio de estructura se comprueba primero con una prueba en seco
  gratuita**, así que lo que BigQuery rechazaría se dice antes de hacer nada.
- **Salvo que la conexión permita consultas de pago por comodidad.**
  Marcado en la ventana de la conexión, añade lo que cuesta al menos 10 MB por
  consulta: el DDL tal como lo guarda BigQuery, los informes **Trabajos, 30
  días** y **Almacenamiento de tablas** (que un proyecto activa antes; el
  informe dice cómo), una búsqueda por columna en cada tabla de la ubicación
  del proyecto de facturación y una pregunta en lugar de un rechazo antes de
  una descarga costosa. El tope y la pregunta se aplican siempre.
- **Con las consultas de pago permitidas, una tabla que declara clave
  primaria se edita en la cuadrícula.** Las filas de BigQuery no tienen
  identidad propia, así que la clave identifica la fila; una tabla sin clave
  sigue siendo de solo lectura. Cada cambio es una consulta de pago con
  precio previo: varias celdas o filas van como un solo cambio, todo o nada,
  y un cambio por encima del umbral de pregunta se envía a la consola. Si
  alguien cambió o eliminó una fila desde que la leyó, no se cambia nada y la
  cuadrícula lo dice.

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
- **Permitir consultas de pago por comodidad**: desactivado mientras no se
  marque. Marcado, esta conexión puede ejecutar sus propias consultas de pago
  — lo que aporta se dice más abajo.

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
- Un conjunto de datos con rutinas o modelos muestra primero las carpetas
  Rutinas y Modelos; cada uno se abre como su DDL. Aquí se leen, no se cambian.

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

## Cambiar la estructura

- Cada cambio desde el catálogo se envía primero a BigQuery como prueba en
  seco gratuita; lo que BigQuery rechaza se dice antes de hacer nada.
- **Nuevo conjunto de datos** en un proyecto pide su nombre, su ubicación —
  que no se puede cambiar después—, cuántos días guardar las tablas nuevas y
  una descripción.
- **Eliminar conjunto de datos** cuenta lo que contiene y solo lo elimina si
  **Eliminar también todo su contenido** está marcado.
- **Renombrar** funciona con una tabla; una vista se vuelve a crear en la
  consola. **Eliminar** acepta varias a la vez y elimina cada una por
  separado.
- **Copiar tabla** copia una tabla en un conjunto de datos del mismo proyecto
  y ubicación, sin coste.
- **Descripción, caducidad y etiquetas** se abre con lo que la tabla ya tiene;
  un campo vacío lo borra. Las etiquetas: una `clave=valor` por línea.
- Columnas: una columna nueva puede estar vacía, una existente puede dejar de
  exigir valor pero no empezar a exigirlo, y un tipo solo se amplía: `INT64` a
  `NUMERIC`, `BIGNUMERIC` o `FLOAT64`, `NUMERIC` a `BIGNUMERIC` o `FLOAT64`. Se
  conserva una columna por la que la tabla está particionada o agrupada.
- **Crear tabla** abre el diseñador. **Motor** elige sin
  particiones, particiones por día, hora, mes o año de una columna de fecha u
  hora, o por el día de carga, y hasta cuatro columnas para agrupar. BigQuery
  no tiene claves, índices ni comprobaciones.
- BigQuery permite unos cinco cambios de una tabla en diez segundos; por
  encima, un cambio espera unos segundos y vuelve a intentarlo.

## Informes, búsqueda y descargas

- **Sistema**, sobre los proyectos, tiene tres informes y ninguno se factura:
  **Trabajos** (el último día del proyecto de facturación: quién ejecutó qué,
  cuánto duró, cuánto se facturó), **Conjuntos de datos** (ubicación, tablas, caducidad
  predeterminada) y **Ubicaciones**.
- La búsqueda por nombre recorre cada conjunto de datos de los proyectos
  mostrados, lo que tarda en un proyecto grande como `bigquery-public-data`.
  La búsqueda por columna mira solo las tablas abiertas desde que se conectó.
- Descargar todas las filas de una tabla sin filtro ni orden es gratis. Con
  alguno es una consulta con precio previo; por encima del umbral de pregunta
  la descarga se rechaza con su coste, porque no puede pararse a preguntar.
- El panel **Trabajos de BigQuery** muestra los trabajos, los bytes facturados, el
  tiempo de slot y quién los ejecutó en la última hora.

## Cargar filas

- Las filas copiadas de otra conexión se pegan en un conjunto de datos como
  tabla nueva, o en una tabla marcada, con un trabajo de carga que BigQuery no
  factura.
- **Cargar desde CSV** en un conjunto de datos crea con un archivo una tabla
  de columnas de texto.
- Cada valor se comprueba primero con su columna; uno que no encaja se nombra
  con su fila, y no se carga nada.
- Una carga fallida no deja nada: la tabla nueva llega con sus filas o no
  llega.
