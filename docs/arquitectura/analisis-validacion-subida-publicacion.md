# Análisis y plan de ejecución del flujo de validación, subida y publicación

Este documento recoge la aportación de Manuel Rivera a la Issue #6. Describe el funcionamiento actual de la validación, subida, almacenamiento y publicación de datasets, identifica las incidencias existentes y establece el plan de ejecución para incorporar datasets JSONL y Fakenodo sin eliminar la compatibilidad con UVLHub.

## 1. Archivos analizados

El análisis se ha realizado sobre los siguientes componentes:

- `app/features/dataset/routes.py`: rutas de subida, eliminación, creación y descarga de datasets.
- `app/features/dataset/services.py`: almacenamiento temporal, persistencia local y publicación.
- `app/features/dataset/forms.py`: formularios y metadatos específicos de UVL.
- `app/features/dataset/models.py`: modelo `DataSet`, relaciones, estadísticas y enlaces.
- `app/features/dataset/templates/dataset/upload_dataset.html`: interfaz de subida mediante Dropzone.
- `app/features/dataset/templates/dataset/view_dataset.html`: visualización y enlaces de Zenodo.
- `app/features/flamapy/routes.py`: endpoints de validación y exportación UVL.
- `app/features/flamapy/services.py`: validación sintáctica mediante Flamapy.
- `app/features/featuremodel/`: modelos y repositorios de FeatureModel.
- `app/features/hubfile/models.py`: representación de los archivos almacenados.
- `app/features/hubfile/services.py`: acceso a los archivos y resolución de sus rutas.
- `app/features/zenodo/services.py`: creación de depósitos, subida, publicación y recuperación del DOI.
- Pruebas automatizadas de `dataset`, `flamapy`, `hubfile` y `zenodo`.

Los números de línea corresponden al estado analizado de la rama `trunk` y pueden cambiar con futuros commits.

## 2. Flujo actual de subida

La interfaz utiliza dos endpoints principales:

- `POST /dataset/file/upload`: recibe cada archivo y llama a `DataSetService.save_temp_uvl()`.
- `POST /dataset/upload`: valida el formulario y llama a `DataSetService.upload_dataset()`.

`save_temp_uvl()` ejecuta actualmente estas operaciones:

1. Comprueba que el nombre termine en `.uvl`.
2. Crea la carpeta temporal del usuario.
3. Evita colisiones añadiendo sufijos como ` (1)` o ` (2)`.
4. Guarda el archivo temporalmente.
5. Devuelve al cliente el nombre definitivo utilizado.

La respuesta indica que el archivo ha sido validado, pero el método únicamente comprueba su extensión. No analiza su sintaxis ni su contenido.

La interfaz aplica también estas restricciones:

- Dropzone solo acepta archivos `.uvl`.
- Dropzone establece un tamaño máximo de 10 MB.
- JavaScript vuelve a comprobar la extensión.

Estas comprobaciones se ejecutan en el navegador y pueden evitarse enviando directamente una petición HTTP.

## 3. Persistencia local

`DataSetService.create_from_form()` está acoplado al modelo UVL:

1. Recorre `form.feature_models`.
2. Obtiene `uvl_filename`.
3. Crea un objeto `FMMetaData`.
4. Crea un objeto `FeatureModel`.
5. Calcula el checksum y el tamaño.
6. Crea un `HubFile`.
7. Asocia el archivo al `FeatureModel`.
8. Confirma la transacción de base de datos.

Después, `move_feature_models()` mueve los archivos desde la carpeta temporal hasta:

`uploads/user_<id>/dataset_<id>/`

La estructura física de carpetas puede almacenar distintos formatos. Sin embargo, el modelo de datos actual obliga a que cada `HubFile` esté asociado a un `FeatureModel` mediante `feature_model_id`.

Los siguientes métodos también dependen directamente de `dataset.feature_models`:

- `DataSet.files()`
- `DataSet.get_files_count()`
- `DataSet.get_file_total_size()`
- `DataSet.to_dict()`

Los archivos JSONL no aparecerán en estos métodos hasta que se adapte el modelo de datos.

## 4. Validación UVL

La validación sintáctica real se encuentra en `FlamapyService.validate_uvl()`.

Su flujo es:

1. Recibir el identificador de un `HubFile`.
2. Recuperar el archivo ya persistido.
3. Resolver su ruta física.
4. Leer el archivo desde disco.
5. Ejecutar el lexer y parser UVL.
6. Devolver los errores con línea y columna.

La validación se expone mediante:

- `GET /flamapy/check_uvl/<file_id>`
- `GET /flamapy/valid/<file_id>`

Esta validación se ejecuta después de que el archivo haya sido almacenado y registrado. El flujo de subida no invoca `validate_uvl()` antes de crear o publicar el dataset.

Además, `/flamapy/check_uvl/<file_id>` no comprueba previamente que el archivo exista. Un identificador inexistente puede producir una respuesta 500 en lugar de 404.

## 5. Integración actual con Zenodo

`DataSetService.upload_dataset()` ejecuta el siguiente proceso:

1. Crea las entidades del dataset.
2. Confirma la transacción local.
3. Mueve los archivos a su ubicación definitiva.
4. Crea un depósito en Zenodo.
5. Sube cada `FeatureModel`.
6. Publica el depósito.
7. Recupera el DOI.
8. Actualiza los metadatos locales.
9. Elimina la carpeta temporal.

`ZenodoService` obtiene la dirección de la API mediante `ZENODO_API_URL`.

Los endpoints utilizados actualmente son:

- `GET /`
- `POST /`
- `POST /<id>/files`
- `POST /<id>/actions/publish`
- `GET /<id>`
- `DELETE /<id>`

El código espera los siguientes códigos y campos:

| Operación | Código esperado | Datos utilizados |
|---|---:|---|
| Crear depósito | `201` | `id`, `conceptrecid` |
| Subir archivo | `201` | Respuesta de la subida |
| Publicar | `202` | Estado de publicación |
| Consultar depósito | `200` | `doi` |
| Eliminar depósito | `204` | Sin contenido |

Fakenodo tendrá que mantener este contrato para integrarse mediante `ZENODO_API_URL`.

## 6. Acoplamientos detectados

El flujo actual contiene estos acoplamientos específicos de UVL:

- `DataSetService` depende de `FeatureModelRepository`.
- El formulario contiene `feature_models`.
- Los archivos utilizan `uvl_filename`.
- `move_feature_models()` recorre únicamente modelos UVL.
- `Hubfile.feature_model_id` es obligatorio.
- `HubfileService` obtiene el dataset a través de un `FeatureModel`.
- Los métodos de `DataSet` recorren únicamente `feature_models`.
- `ZenodoService.upload_file()` exige un objeto `FeatureModel`.
- Los metadatos de Zenodo incluyen siempre la palabra clave `uvlhub`.
- La interfaz utiliza mensajes y campos específicos de UVL.
- La lectura de archivos no establece explícitamente UTF-8.

La incorporación de JSONL requiere modificar estas dependencias junto con la Issue #7.

## 7. Incidencias confirmadas

### 7.1. La subida no valida el contenido UVL

`save_temp_uvl()` comprueba únicamente la extensión. El mensaje de éxito indica que el archivo ha sido validado aunque no se haya ejecutado Flamapy.

### 7.2. Borrado incorrecto de archivos duplicados

Si el servidor recibe dos archivos llamados `model.uvl`, el segundo se guarda como `model (1).uvl`.

La interfaz utiliza `response.filename` para crear el campo oculto, pero al borrar envía `file.name`, que contiene el nombre original.

Este comportamiento puede provocar:

- Borrado del primer archivo en lugar del duplicado.
- Permanencia del archivo renombrado.
- Desincronización entre la interfaz y la carpeta temporal.

### 7.3. Confirmación de base de datos antes de mover archivos

`create_from_form()` confirma la transacción antes de ejecutar `move_feature_models()`.

Si el movimiento falla, pueden quedar en la base de datos:

- Un `DataSet`.
- Sus metadatos.
- Uno o varios `FeatureModel`.
- Uno o varios `HubFile`.

Los archivos correspondientes pueden no existir en su ubicación definitiva.

### 7.4. Respuesta de éxito cuando falla Zenodo

Si `create_new_deposition()` produce una excepción, `upload_dataset()` registra el error pero puede terminar devolviendo:

`200 — Everything works!`

También puede ocurrir si la respuesta de Zenodo o Fakenodo no contiene `conceptrecid`.

El dataset queda almacenado localmente, pero la respuesta no indica que la sincronización esté pendiente.

### 7.5. Inconsistencia en los enlaces públicos

Se construyen enlaces de diferentes formas:

- `app/features/dataset/models.py` utiliza `/record/<id>`.
- `app/features/dataset/templates/dataset/view_dataset.html` utiliza `/records/<id>`.
- En el bloque alternativo de la plantilla, el enlace dirige a `zenodo.org`, pero el texto muestra `sandbox.zenodo.org`.
- `DataSetService.get_uvlhub_doi()` utiliza siempre `http://`.

La URL de la API y la URL pública del registro tampoco están separadas en la configuración.

### 7.6. Identificador HTML duplicado

La plantilla de subida contiene más de un elemento con `id="upload_error"`.

Las operaciones de JavaScript que busquen ese identificador pueden actuar sobre un elemento distinto del esperado.

## 8. Riesgos pendientes de comprobar mediante pruebas

### 8.1. Manipulación de rutas

Los nombres recibidos del cliente se utilizan sin aplicar `secure_filename()` ni comprobar que la ruta final permanezca dentro de la carpeta temporal.

Este riesgo afecta a:

- `save_temp_uvl()`
- `delete_temp_file()`
- `create_from_form()`
- `move_feature_models()`

Deben añadirse pruebas con nombres que contengan:

- `../`
- Rutas absolutas.
- Separadores de directorios.
- Nombres vacíos después de normalizarlos.

### 8.2. Ausencia de límite de tamaño en servidor

El límite de 10 MB está configurado en Dropzone. El servicio no muestra una comprobación equivalente.

Debe verificarse mediante una petición HTTP directa con un archivo que supere el límite.

### 8.3. Consumo de memoria durante el checksum

`calculate_checksum_and_size()` lee el archivo completo en memoria y utiliza MD5.

Debe comprobarse su comportamiento con archivos JSONL grandes. El cálculo deberá realizarse por bloques para evitar cargar el archivo completo.

### 8.4. Peticiones externas sin timeout

Las llamadas de `requests` a Zenodo no establecen tiempo máximo.

Debe comprobarse el comportamiento cuando Zenodo o Fakenodo aceptan la conexión pero no responden.

## 9. Plan de ejecución

### Fase 1. Dividir responsabilidades

Crear estas subissues dentro de la Issue #6:

1. Análisis de modelos y persistencia — Francisco.
2. Análisis de formularios, búsqueda y exploración — Iván.
3. Análisis de validación, subida y publicación — Manuel.

Cerrar la Issue #6 cuando los tres análisis estén revisados e integrados en `trunk`.

### Fase 2. Adaptar el modelo de datos

Responsable principal: Francisco.  
Issue relacionada: #7.

Acciones:

1. Añadir una forma explícita de identificar el tipo de dataset.
2. Definir los metadatos de evaluación:
   - Tarea.
   - Idioma.
   - Métrica.
   - Categorías.
3. Separar los archivos del concepto exclusivo de `FeatureModel`.
4. Permitir que un archivo pertenezca a un dataset JSONL.
5. Adaptar las relaciones de `DataSet`, `HubFile` y `FeatureModel`.
6. Crear la migración.
7. Mantener los registros UVL existentes.
8. Adaptar `files()`, conteos, tamaños y serialización.
9. Añadir pruebas de migración y compatibilidad.

Criterio de finalización:

- Los datasets UVL siguen funcionando.
- La base de datos puede representar datasets JSONL.
- Los archivos de ambos tipos aparecen en la API y en los cálculos del dataset.

### Fase 3. Crear la infraestructura de validación

Responsable principal: Manuel.  
Issue relacionada: #8.

Acciones:

1. Crear una interfaz común de validación.
2. Encapsular la validación UVL mediante Flamapy.
3. Crear el validador JSONL.
4. Seleccionar el validador según el tipo de dataset.
5. Ejecutar la validación antes de crear las entidades definitivas.
6. Devolver errores estructurados.
7. Evitar la publicación cuando exista cualquier error.
8. Añadir pruebas unitarias y de integración.

El validador JSONL comprobará:

- UTF-8.
- Un objeto JSON por línea.
- Campos `id`, `input` y `expected_output`.
- Tipos de los campos.
- Identificadores duplicados.
- Duplicados entre varios archivos.
- Archivo y línea de cada error.

Criterio de finalización:

- Los archivos inválidos no llegan a persistencia ni publicación.
- Los errores se muestran por archivo y línea.
- UVL continúa validándose mediante Flamapy.

### Fase 4. Asegurar la gestión de archivos

Responsable principal: Manuel.  
Issues relacionadas: #8 y #11.

Acciones:

1. Normalizar todos los nombres con `secure_filename()`.
2. Comprobar que la ruta resuelta pertenece a la carpeta del usuario.
3. Rechazar rutas absolutas y componentes `../`.
4. Aplicar el límite de tamaño en el servidor.
5. Utilizar siempre el nombre definitivo devuelto por el servidor.
6. Corregir el borrado de archivos duplicados.
7. Calcular el checksum por bloques.
8. Ejecutar movimientos de forma compensable.
9. Limpiar los temporales en éxito y error.
10. Añadir pruebas para cada operación.

Criterio de finalización:

- Ninguna operación puede salir de la carpeta asignada.
- Los archivos duplicados se eliminan correctamente.
- No quedan registros sin archivo ni archivos temporales abandonados.

### Fase 5. Generalizar la publicación

Responsable principal: Manuel.  
Issue relacionada: #2.

Acciones:

1. Cambiar `ZenodoService.upload_file()` para que reciba:
   - Dataset.
   - Nombre.
   - Ruta.
   - Tipo de contenido.
2. Eliminar la dependencia directa de `FeatureModel`.
3. Mantener `ZENODO_API_URL` para la API.
4. Añadir una configuración separada para los enlaces públicos.
5. Añadir timeout a todas las peticiones.
6. Diferenciar estos resultados:
   - Éxito completo.
   - Dataset local pendiente de sincronización.
   - Error de validación.
   - Error de persistencia.
   - Error de publicación.
7. Sustituir “Everything works!” por un mensaje correspondiente al estado real.
8. Añadir pruebas de todos los resultados.

Criterio de finalización:

- Zenodo y Fakenodo pueden recibir archivos UVL y JSONL.
- El resultado HTTP refleja el estado real.
- Los enlaces apuntan al servicio configurado.

### Fase 6. Implementar Fakenodo

Responsable principal: Manuel.  
Issue relacionada: #2.

Crear las siguientes subtareas:

1. Estructura y configuración del servicio.
2. Creación, listado, consulta y eliminación de depósitos.
3. Subida de archivos.
4. Publicación de depósitos.
5. Generación de DOI.
6. Creación de nuevas versiones.
7. Conservación del concept DOI.
8. Integración con EvalHub.
9. Pruebas automatizadas.

Fakenodo implementará:

- `GET /`
- `POST /`
- `GET /<id>`
- `DELETE /<id>`
- `POST /<id>/files`
- `POST /<id>/actions/publish`
- `POST /<id>/actions/newversion`

Criterio de finalización:

- EvalHub funciona localmente sin token de Zenodo.
- Los metadatos conservan el DOI existente.
- Una nueva versión con archivos genera otro DOI.
- Todas las versiones comparten el concept DOI.

### Fase 7. Adaptar formularios y vistas

Responsable principal: Iván.  
Issues relacionadas: #9 y #10.

Acciones:

1. Añadir selección del tipo de dataset.
2. Mostrar campos específicos de JSONL.
3. Sustituir los textos exclusivos de UVL.
4. Mostrar la previsualización de casos.
5. Mostrar estadísticas de categorías y dificultad.
6. Adaptar las descargas.
7. Corregir los identificadores HTML duplicados.
8. Centralizar los enlaces públicos.
9. Mostrar errores estructurados de validación.
10. Mantener las vistas UVL.

Criterio de finalización:

- Los formularios permiten subir ambos formatos.
- Las vistas muestran los metadatos adecuados.
- Los enlaces y mensajes corresponden al entorno configurado.

### Fase 8. Implementar versionado

Responsables:

- Francisco — Issue #3.
- Manuel — Issue #4.

Acciones:

1. Implementar `actions/newversion`.
2. Almacenar cada versión.
3. Mantener el concept DOI.
4. Generar un DOI por versión.
5. Conservar archivos anteriores.
6. Resolver el concept DOI hacia la última versión.
7. Resolver cada DOI específico hacia su versión.
8. Mostrar el historial.
9. Marcar la versión más reciente.
10. Avisar al usuario cuando visualice una versión antigua.
11. Permitir descargar archivos de versiones anteriores.

Criterio de finalización:

- Cada versión mantiene sus archivos.
- Los DOI se resuelven correctamente.
- El historial es navegable.

### Fase 9. Completar las pruebas de regresión

Responsables: todo el equipo.  
Issue relacionada: #11.

Añadir pruebas para:

#### Validación JSONL

- Archivo válido.
- JSON incorrecto.
- Codificación incorrecta.
- Campos ausentes.
- Tipos incorrectos.
- Identificadores duplicados.
- Varios archivos.
- Errores por línea.

#### Seguridad y almacenamiento

- Rutas maliciosas.
- Nombres normalizados.
- Límite de tamaño.
- Archivos duplicados.
- Fallo durante el movimiento.
- Limpieza de temporales.
- Coherencia entre base de datos y disco.

#### Zenodo y Fakenodo

- URL configurable.
- Funcionamiento sin token.
- Códigos HTTP.
- Respuestas sin `conceptrecid`.
- Fallos de creación, subida y publicación.
- Timeout.
- Estado pendiente de sincronización.
- DOI de versión.
- Concept DOI.
- Nuevas versiones.

#### Regresión UVL

- Subida.
- Validación Flamapy.
- Descargas.
- Exportaciones.
- Estadísticas.
- API.
- Redirecciones DOI.

Criterio de finalización:

- Todos los tests pasan en local y CI.
- Los flujos UVL y JSONL están cubiertos.
- Los fallos externos no dejan estados incoherentes.

## 10. Orden de integración

El trabajo se integrará en este orden:

1. Issue #6 — análisis de arquitectura.
2. Issue #7 — modelos y migraciones.
3. Issues #8, #9 y #10 — validación, formularios y exploración.
4. Issue #2 — Fakenodo e integración de publicación.
5. Issue #3 — versionado principal.
6. Issue #4 — historial y navegación de versiones.
7. Issue #11 — cierre de pruebas de regresión.

Dependencias:

- #7 bloquea parte de #8, #9 y #10.
- #2 bloquea las pruebas completas de #3.
- #3 bloquea #4.
- #11 se desarrolla durante todas las fases y se cierra al final.

## 11. Criterios de cierre del plan

El plan estará completado cuando:

- UVL y JSONL puedan coexistir.
- Los archivos se validen antes de persistirse.
- Las rutas y nombres estén protegidos.
- La base de datos y el disco no queden desincronizados.
- Zenodo y Fakenodo sean intercambiables mediante configuración.
- Los enlaces correspondan al entorno activo.
- Los DOI y versiones se resuelvan correctamente.
- Los errores devuelvan estados claros.
- Los tests pasen en local y CI.