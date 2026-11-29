# Cloud Logging

Las entradas de registro de un proyecto de Google Cloud, leídas como filas:
todos los registros a la vez, cada registro por separado y el registro de
auditoría de quién hizo qué. Los registros de un clúster de GKE, de Cloud SQL,
de AlloyDB y de cualquier otro servicio del proyecto están aquí sin nada que
configurar. No se escribe nada. Cómo funcionan las conexiones en general está
en la página [Conexiones](connections.md).

## Qué puedes ver

- Entradas de todos los registros del proyecto, las más nuevas primero
- Cada registro del proyecto por separado
- El registro de auditoría: quién hizo qué, con qué servicio y desde dónde
- Entradas filtradas por tiempo, gravedad, registro, recurso y texto
- El contenido completo de una entrada, como texto o JSON

## Conectar

La página **Conexión** de la ventana pide:

- **Cuenta de Google Cloud**: una de sus [cuentas en la nube](cloud-accounts.md).
  Necesita Logs Viewer y, para el registro de auditoría de acceso a datos,
  Private Logs Viewer;
- **Proyecto**: de quién se leen los registros; vacío es el proyecto del
  archivo de clave de la cuenta.

## El catálogo

- **Entradas** son todas las entradas de todos los registros.
- **Registro de auditoría** son los tres registros de auditoría del proyecto:
  actividad de administración, acceso a datos y eventos del sistema. Sus
  columnas son el principal, el servicio, el método, el recurso, la dirección
  de quien llama y el código de estado.
- **Registros del proyecto** lista cada registro por su nombre, como `stderr`
  o `cloudaudit.googleapis.com/activity`.

## Leer entradas

- Primero van las entradas más nuevas; ordene por tiempo para leer desde las
  más antiguas. Ninguna otra columna ordena.
- Filtros: un intervalo de tiempo en **timestamp**; **severity** igual a un
  nivel o desde un nivel (`WARNING` y peores); **log**, **resource type**,
  **insert id** y **trace** por igualdad; **message** y **resource** por el
  texto que contienen. El registro de auditoría filtra por principal,
  servicio, método, recurso, dirección de quien llama y código de estado.
- Las páginas llegan a 10 000 entradas de profundidad. Acote el tiempo para
  llegar a las más antiguas.
- Google permite 60 lecturas por minuto de forma predeterminada; una página
  profunda cuesta varias.
