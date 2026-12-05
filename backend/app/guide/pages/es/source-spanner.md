# Spanner

Google Cloud Spanner a través de su API REST con una de tus cuentas de Google
Cloud, o el emulador de Spanner en tu propia máquina. Aquí se leen bases de
datos tanto en GoogleSQL como en PostgreSQL, cada una en su dialecto. Cómo
funcionan las conexiones en general está en la página
[Conexiones](connections.md).

## Qué puedes ver

- Las instancias del proyecto, sus bases de datos, esquemas, tablas y vistas
- Las filas de una tabla página a página, en el orden de su clave primaria
- Filas filtradas y ordenadas, cada valor enviado con el tipo de su columna
- Columnas, clave primaria, índices, claves foráneas y comprobaciones
- En qué tabla está entrelazada una tabla entrelazada
- El DDL de una tabla tal como lo guarda Spanner, con sus índices
- Todas las filas de una lectura, descargadas como archivo
- Informes: instancias, bases, operaciones, consultas, tamaños
- Copias de seguridad: base, momento, caducidad, tamaño, estado, cifrado
- Programaciones: base, momento en UTC, días guardadas
- Instancias, bases de datos, esquemas y tablas por nombre o por columna
- Una base de datos, un esquema o tablas escritos como modelo en código
- CPU, almacenamiento, sesiones y consultas en un panel, de Cloud Monitoring
- GoogleSQL o PostgreSQL en una consola, con parámetros `@name`
- El plan de consulta de Spanner para una sentencia, como árbol

## Qué puedes cambiar

- Filas en la cuadrícula: editar celdas, pegar bloques, añadir y borrar filas
- Filas y estructura, mediante DML y DDL en la consola
- Varias sentencias DML como una transacción, todo o nada
- Una transacción abierta entre ejecuciones hasta Commit o Roll back
- Columnas: añadir, borrar, valor predeterminado, obligatoria, texto o bytes
- Índices y claves únicas, claves foráneas: crear y eliminar
- Una tabla nueva en el diseñador de tablas, con sus sentencias antes
- Bases de datos de cualquier dialecto y esquemas: crear y eliminar
- Tablas renombradas y eliminadas, un archivo CSV cargado como tabla nueva
- Tablas copiadas a otra base de datos de Spanner, de cualquier dialecto
- Copias de seguridad: crear, copiar, restaurar, caducidad, eliminar
- Programaciones: crear, cambiar, eliminar

## Conectar

La ventana pide:

- **Cuenta de Google Cloud**: una de tus cuentas, añadida en
  [Cuentas en la nube](cloud-accounts.md). Sus roles de IAM deciden qué puede
  hacer: Cloud Spanner Database Reader para leer, Database User para cambiar
  filas, Database Admin para cambiar la estructura;
- **Proyecto**: cuyas instancias se muestran. Vacío: el proyecto de la clave
  de la cuenta;
- **Instancia**: mostrar solo esta. Vacío: todas las instancias del proyecto;
- **Base de datos de la consola**: la base de datos donde corre la consola.
  Vacío: la única base del proyecto; si hay varias, la consola pide que
  nombres una.

**El emulador de Spanner** es una segunda vía, para pruebas en tu máquina: una
dirección (`http://localhost:9020` es el puerto REST del emulador) y un
proyecto, sin cuenta. Acepta cualquier petición y lo guarda todo en memoria.
**Emulador de Spanner** entre los servicios inicia uno aquí con un
laboratorio: una instancia `lab` con una base de datos GoogleSQL y otra
PostgreSQL para probarlo todo.

## El catálogo

- El primer nivel son las instancias del proyecto.
- Dentro de una instancia están sus bases de datos, cada una como carpeta,
  y encima **Copias de seguridad**, si la instancia las guarda.
- Dentro de una base de datos están sus esquemas, elegidos con un filtro sobre
  la lista: primero el propio —el esquema predeterminado en GoogleSQL,
  `public` en PostgreSQL— y luego cada uno con nombre. Las tablas de los
  esquemas elegidos aparecen juntas, y una tabla nueva va a uno de ellos.
- Una tabla entrelazada dice en sus detalles en qué tabla está.

## Filas

- Una página se lee con una lectura fuerte, en el orden de la clave primaria
  tras el orden que elijas.
- Los números llegan tal como se guardan: un entero de 64 bits y un `NUMERIC`
  no se redondean. Un número de coma flotante que no es un número se muestra
  como `NaN`.
- Las marcas de tiempo se muestran en UTC con `Z` y hasta nueve decimales.
- Los bytes se muestran en hexadecimal (`0x0102`), las matrices y JSON como JSON.
- Las matrices y JSON no se ordenan ni filtran, solo se comprueba si están vacíos.
- Una fila se nombra por su clave primaria. Una columna de la clave no se
  edita en su sitio, y una columna generada la rellena Spanner.
- Un cambio se hace solo si la fila aún tiene lo que viste; si alguien la
  cambió entretanto, no se cambia nada y la cuadrícula lo dice. Varias celdas
  o filas van como un cambio, todo o nada.
- Una matriz se edita como JSON (`["a","b"]`), los bytes en hexadecimal
  (`0x0102`). `spanner.commit_timestamp()` escribe la hora de confirmación en
  una columna que lo permite.
- Los valores vacíos de una fila nueva toman sus predeterminados, y la fila
  vuelve con ellos, clave incluida.
- Borrar una fila de una tabla padre borra sus filas entrelazadas cuando la
  tabla hija dice `ON DELETE CASCADE`; si no, Spanner lo rechaza.
- Una clave foránea lleva a la fila que nombra, y una tabla entrelazada a la
  fila de su padre; una tabla muestra lo que apunta a ella: sus tablas
  entrelazadas y las claves foráneas de otras.

## La consola

- La consola corre en la base de datos de la consola de la conexión, en el
  dialecto de esa base.
- **Leer** ejecuta solo lecturas. **Auto-commit** ejecuta también cambios:
  varias sentencias DML son una transacción que se conserva solo si todas
  salen bien. **Manual** mantiene una transacción abierta entre ejecuciones
  hasta que la confirmes o la deshagas.
- Un parámetro se escribe `@name` en ambos dialectos. Spanner deduce su tipo
  del lugar donde está, así que `WHERE id = @id` toma `1` como número.
- Un cambio de estructura (`CREATE`, `ALTER`, `DROP`) solo corre con otros
  cambios de estructura y nunca en una transacción mantenida: Spanner no los
  mantiene en una. Varios se envían como un lote, aplicados en orden; la
  ejecución dice cuáles se aplicaron antes de que uno fuera rechazado.
- `INSERT`, `UPDATE` y `DELETE` con `THEN RETURN` (GoogleSQL) o `RETURNING`
  (PostgreSQL) muestran las filas que cambiaron.
- **Detener** cancela la sentencia en curso.
- Aquí no se ejecutan: `BEGIN`, `COMMIT` y `ROLLBACK` escritos a mano, `SET` ni
  `EXPLAIN` escrito; **Explain** es el botón propio de la consola y muestra el
  plan de Spanner como árbol. El emulador no planifica consultas.

## Estructura

- Cada cambio se envía a Spanner como DDL y se espera; Spanner lo conserva al
  instante y no se puede deshacer.
- Antes de hacer obligatoria una columna, único un índice o añadir una clave
  foránea, se cuentan las filas que lo impedirían y el cambio no se envía.
- Una columna nueva acepta valores vacíos; hazla obligatoria cuando todas las
  filas tengan uno.
- El tipo de una columna cambia solo entre texto y bytes o a otra longitud, y
  solo mientras ningún índice la cubra. Una columna de la clave no cambia.
- Una columna no se puede renombrar: Spanner no tiene forma de hacerlo.
- En GoogleSQL un índice puede dejar fuera las filas con una columna vacía
  (`NULL_FILTERED`).
- El diseñador de tablas escribe `CREATE TABLE` con su clave primaria e índices
  en el dialecto de la base. Una comprobación, una columna calculada, un
  predeterminado escrito como expresión y una tabla entrelazada se escriben en
  la consola.

## Informes

- **Instancias** y **Bases de datos** dicen qué tiene el proyecto: la edición y
  capacidad de una instancia, el dialecto, la retención y la protección contra
  borrado de una base.
- **Operaciones** lista cada sentencia DDL enviada a una base, cuándo la
  conservó Spanner y el error de la primera que rechazó; y cada copia de
  seguridad creada o copiada y cada base restaurada, cuánto lleva y cuándo
  terminó.
- **Consultas por hora**, **Consultas en curso** y **Tamaños de las tablas**
  son estadísticas propias de Spanner, leídas de cada base. El emulador no las
  guarda, así que allí están vacías.

## Las acciones del catálogo

- **Nueva base de datos** en una instancia, en GoogleSQL o PostgreSQL; el
  dialecto no se puede cambiar después. **Eliminar base de datos** dice antes
  qué contiene, y se rechaza mientras su protección contra borrado esté activa.
- **Nuevo esquema** en una base. **Eliminar esquema** solo funciona con uno vacío.
- **Renombrar** una tabla. En PostgreSQL una tabla de un esquema con nombre no
  se renombra aquí: Spanner la sacaría de su esquema.
- **Eliminar** tablas y vistas con sus índices. Varias se eliminan juntas, la
  hija antes que el padre; una tabla que otra aún necesita se rechaza.
- **Cargar desde CSV** crea una tabla cuya clave es la primera columna del
  archivo: cada línea necesita un valor ahí, cada valor una vez. Todas las
  columnas son texto.

## Copias de seguridad

- Una instancia de una edición de pago muestra **Copias de seguridad** encima
  de sus bases. Una instancia gratuita y el emulador no guardan ninguna, así
  que no tienen esa carpeta, y **Hacer copia de seguridad** en sus bases dice
  por qué.
- Una copia se abre en su resumen: su base, el momento de sus datos, cuándo
  caduca, su tamaño, estado y cifrado. **Como JSON** muestra lo que dice
  Spanner de ella.
- **Hacer copia de seguridad** en una base crea una: un nombre, cuántos días
  guardarla y, si quieres, un momento dentro de la retención de versiones.
- **Restaurar en una base nueva** la restaura en una base que aún no existe,
  en su instancia u otra de la misma configuración. Después Spanner optimiza la
  base nueva un rato; mientras tanto se puede usar.
- **Copiar a una instancia** guarda una copia en esta instancia u otra, tantos
  días como indiques. **Cambiar la caducidad** mueve cuándo la elimina Spanner.
- Crear, restaurar y copiar le llevan a Spanner minutos incluso con una base
  pequeña, así que cada una se ejecuta como tarea en **Actividad**; **Detener**
  la cancela también en Spanner. El informe **Operaciones** muestra cuánto
  lleva cada una.
- **Programaciones**, primero en **Copias de seguridad**, lista las de
  todas las bases; una instancia de pago da a cada base nueva una diaria
  propia. **Nueva programación de copias** en una base o en la carpeta pide
  un nombre, la frecuencia (cada día, dos veces al día, semanal, mensual),
  una hora en el reloj y los días que se guarda cada copia. La hora es UTC,
  y el campo la dice también en tu hora. Al menos doce horas de separación;
  un crontab sigue disponible en **Según un crontab**. **Cambiar
  programación** y **Eliminar programación** actúan al momento; las copias
  ya hechas se quedan hasta que caducan.
- **Eliminar copia de seguridad** dice primero qué quitará, y se rechaza mientras una
  restauración o una copia aún lee la copia de seguridad. A una cuenta que hace copias
  puede faltarle `spanner.backups.restoreDatabase` para restaurar; el rechazo lo nombra.

## Copiar tablas

- Las tablas se copian a una base de datos o un esquema de otra conexión de
  Spanner, o de esta, en cualquier dialecto: una tabla GoogleSQL se convierte
  en una PostgreSQL y al revés.
- Una tabla llega con sus columnas, clave primaria, filas, índices y las claves
  foráneas que conserves. Los predeterminados, columnas calculadas,
  comprobaciones, la opción de marca de tiempo de confirmación y el entrelazado
  se quedan; el plan dice cuáles.
- Si algo falla, todas las tablas que hizo la copia se eliminan de nuevo.

## Métricas

- Activa el envío de métricas de la conexión y elige el diseño **Instancias de
  Spanner**: CPU por instancia y base de datos, consultas por minuto, sesiones
  abiertas, almacenamiento usado y unidades de procesamiento, tal como los
  guarda Cloud Monitoring.
- La cuenta necesita el rol Monitoring Viewer. El emulador no informa nada.
