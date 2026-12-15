# Informe ejecutivo: Asistente Banco Faro

Fecha de cierre: 3 de diciembre de 2026.

## Resumen

Se entrega un prototipo didactico de asistente bancario con recuperacion de documentos (RAG), herramientas locales y un notebook ejecutado. Las 13 celdas de codigo de `src/agente.ipynb` tienen salidas guardadas y no contienen excepciones sin manejar.

La ejecucion completa del notebook no equivale a una validacion completa del servicio externo: la API sigue devolviendo HTTP 429. El turno manual termino mediante una simulacion explicitamente identificada en las salidas. Las dos ultimas preguntas de la evaluacion RAG tambien quedaron afectadas por el limite de solicitudes.

## Recorrido paso a paso

1. **Base del proyecto.** Se trabajo sobre el repositorio existente, sus documentos bancarios y los datos de prueba de clientes, cuentas y prestamos, conservando los cambios previos.
2. **Carga documental.** Se preparo la lectura de los documentos Markdown de `data/raw/docs/` para alimentar el asistente.
3. **Fragmentacion.** Se dividieron los documentos por encabezados y por longitud, con fragmentos de 500 caracteres y un solapamiento de 80. La ejecucion genero 131 fragmentos.
4. **Indexacion.** Se generaron embeddings de 1024 dimensiones y se almacenaron en la coleccion local `banco_faro` de Qdrant con distancia Cosine.
5. **Recuperacion y respuesta.** Se conecto la busqueda semantica con la generacion de respuestas a partir del contexto documental recuperado.
6. **Evaluacion.** Se adapto `preguntas_prueba.json` al formato que esperaba el notebook: numero, pregunta y documento esperado. Se recorrieron las 12 preguntas y se guardaron las respuestas, fuentes y puntuaciones disponibles. Los documentos esperados son referencias de evaluacion, no una prueba automatica de correccion.
7. **Herramientas del agente.** Se incorporaron la busqueda documental, la consulta de prestamos y el pago de cuotas, con esquemas de herramientas y un registro de funciones Python.
8. **Idempotencia de pagos.** Se ejecuto dos veces el pago de la cuota 16 de P-2041. El primer pago desconto 281,82 euros; el segundo devolvio `ya_pagada=True` sin un nuevo cargo.
9. **Transferencia opcional.** Se agrego `transferir(iban_destino, importe, clave)`. Dos llamadas de 200 euros con la misma clave conservaron el saldo restante de 1040,35 euros; la segunda devolvio `ya_realizada=True`. Otra llamada a tercero por 500 euros se ejecuto en el estado local de prueba.
10. **Notebook de entrega.** Se creo un generador y un notebook limpio que ordena el pipeline, las herramientas, las pruebas y el turno manual. Se guardaron las salidas mediante nbconvert con ejecucion en el propio archivo.
11. **Compatibilidad de Qdrant.** Se corrigio el acceso a `info.config.params.vectors.distance` y se cerro el cliente de indexacion antes de abrir el de busqueda, evitando el bloqueo exclusivo del directorio local. Estas correcciones quedaron tambien en el generador.
12. **Cierre ante HTTP 429.** Se agrego un fallback didactico en el turno manual: intenta llamar a la API y, ante un fallo de solicitudes, avisa y construye mensajes simulados. La consulta del prestamo sigue ejecutando la herramienta Python real sobre los datos de prueba. No se presentan los mensajes simulados como respuestas reales del modelo.
13. **Proteccion del repositorio.** Se verifico que `.env` y `models/qdrant/` estan ignorados por Git y que no hay archivos de esas rutas rastreados.

## Entregables

- [Notebook ejecutado](src/agente.ipynb): 31 celdas, incluidas 13 de codigo con salidas.
- [Generador del notebook](scripts/build_agente_notebook.py): reproduce la estructura y las correcciones; regenerarlo reemplaza las salidas guardadas.
- [Pipeline RAG](src/rag.py): carga, fragmentacion, indexacion, busqueda y respuesta.
- [Herramientas locales](src/tools_faro.py): consulta, pagos, transferencias y esquemas del agente.
- [Preguntas de evaluacion](preguntas_prueba.json): 12 casos estructurados.
- [Reglas de Git](.gitignore): excluyen secretos e indice local regenerable.

## Resultados y limites

- nbconvert termino correctamente y guardo el notebook; se comprobaron los contadores de ejecucion y la ausencia de salidas de tipo `error`.
- La prueba de pagos y la de transferencias repetidas mostraron que no hubo un segundo cargo en la misma sesion.
- La API externa no quedo reparada ni validada de extremo a extremo. La pregunta 11 obtuvo un error de chat; la pregunta 12 quedo sin contexto tras un error de embeddings. No se consideran respuestas satisfactorias.
- La prueba de transferencia de 10000 euros devolvio `saldo_insuficiente`: no demuestra el limite diario, aunque el encabezado de la demostracion lo menciona.
- Las operaciones son simulaciones con datos locales en memoria, no movimientos bancarios reales. La idempotencia de transferencias no es persistente entre procesos. El acumulado denominado diario no distingue fechas, y las transferencias locales descuentan el origen sin contabilizar un abono en destino.
- El fallback del turno manual cubre los ejemplos de esta demostracion; no es un sustituto general del modelo ni una solucion de produccion.

## Estado de cierre

Entrega didactica ejecutada y documentada, con modo simulado visible para el turno manual. Queda pendiente la validacion integra con la API disponible y el endurecimiento de las operaciones financieras antes de cualquier uso real.