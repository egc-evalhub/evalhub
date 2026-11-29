# Análisis de formularios, vistas, búsqueda y exploración

Este documento recoge la aportación de Iván Sevillano a la Issue #6. Complementa el análisis de validación, subida y publicación de Manuel (`analisis-validacion-subida-publicacion.md`) y describe qué partes de la interfaz y de la búsqueda están acopladas a UVL, qué errores existen hoy y qué hay que cambiar para admitir datasets JSONL sin romper UVL.

Las rutas corresponden al estado de `trunk` más la rama de la Issue #5.

## 1. Archivos analizados

- `app/features/dataset/forms.py`: `DataSetForm`, `FeatureModelForm`, `AuthorForm`.
- `app/features/dataset/templates/dataset/upload_dataset.html` y `app/features/dataset/assets/js/scripts.js`: formulario de subida y su JavaScript.
- `app/features/dataset/templates/dataset/view_dataset.html`: vista de un dataset y de sus archivos.
- `app/features/dataset/templates/dataset/list_datasets.html`: listado de datasets del usuario.
- `app/features/dataset/models.py`: `DataSet.to_dict()` y métodos de conteo.
- `app/features/explore/` (`repositories.py`, `routes.py`, `services.py`, `templates/explore/index.html`, `assets/js/scripts.js`): búsqueda.
- `app/features/public/` y `app/features/featuremodel/services.py`: página de inicio y estadísticas.
- `app/features/hubfile/routes.py`: descarga y visualización de archivos.
- `app/features/dataset/seeders.py`, `app/features/featuremodel/seeders.py`: datos de ejemplo.

## 2. Formularios

### 2.1. Estructura actual

`DataSetForm` tiene los metadatos del dataset (título, descripción, tipo de publicación, DOI, etiquetas, autores) y una lista `feature_models` de `FeatureModelForm`. Cada archivo subido añade un `FeatureModelForm` con sus propios título, descripción, tipo de publicación, DOI, etiquetas, versión UVL y autores.

El HTML de cada subformulario no está en la plantilla: lo genera JavaScript en `upload_dataset.html` (líneas ~347–430) con nombres como `feature_models-<n>-title`.

### 2.2. Acoplamientos a UVL

- El nombre del campo `feature_models` y de `uvl_filename` está fijado en `forms.py` y en el JS que genera el subformulario.
- Dropzone solo acepta `.uvl` (`acceptedFiles: '.uvl'`) y el JS vuelve a comprobar la extensión.
- Los textos mencionan UVL y feature models: "UVL models", "UVL version", "my feature models automatically uploaded to Zenodo" y un aviso que nombra a UVLHub.
- Los metadatos de evaluación (tarea, idioma, métrica, categorías) no existen en ningún formulario.
- `DataSetForm.get_feature_models()` llama a `fm.get_feature_model()`, que no existe en `FeatureModelForm`. Nadie lo invocaba, pero fallaría al usarse. Eliminado en la Issue #9.

### 2.3. Errores detectados

1. **La versión UVL escrita en el formulario se pierde.** `FeatureModelForm` define el campo `version`, pero el HTML generado por JavaScript envía `feature_models-<n>-uvl_version` (`upload_dataset.html`, línea 415). WTForms ignora el campo desconocido y `get_fmmetadata()` guarda siempre `self.version.data` vacío. Es un error independiente de JSONL. Corregido en la Issue #9 (el HTML envía ahora `version`) con un test.
2. **`id="upload_error"` duplicado.** Hay dos elementos con ese identificador (el aviso de Zenodo y el `span` de errores de validación). `getElementById` devolvía siempre el primero, así que los errores se escribían dentro del aviso de Zenodo y le borraban el texto. Corregido en la Issue #9 renombrando el aviso a `zenodo_warning`.
3. **Borrado de archivos duplicados.** Al borrar, el cliente enviaba `file.name` en lugar del nombre que el servidor había asignado. Corregido en la Issue #9 con `file.serverFilename`.
4. **Los errores de validación son texto libre.** `/dataset/upload` devuelve `{"message": form.errors}` y el JS lo muestra con `write_upload_error`. No hay un formato por archivo y línea, que necesitará JSONL.

## 3. Vistas

### 3.1. Vista de dataset (`view_dataset.html`)

- Recorre `dataset.feature_models` y `feature_model.files`. Los archivos JSONL no se mostrarán hasta que el modelo de datos (#7) los asocie a un dataset sin pasar por `FeatureModel`.
- Cada archivo ofrece acciones propias de UVL: "Syntax check" (`/flamapy/check_uvl`), "SAT validity check" (`/flamapy/valid`) y exportar a Glencoe, DIMACS y SPLOT. No tienen sentido para JSONL.
- Hay un visor que carga Flamapy en el navegador con Pyodide (`micropip.install(...)`) para mostrar el modelo.
- El texto de cita nombra a UVLHub.
- La URL de Zenodo está escrita a mano tres veces, con el fallo de enlace ya descrito en el análisis de Manuel (sección 7.5).

Para JSONL se necesita una vista de archivo distinta: previsualización de los primeros casos (`id`, `input`, `expected_output`) y, en el dataset, estadísticas por categoría y dificultad.

### 3.2. Listado y página de inicio

- `list_datasets.html` y `public/index.html` solo usan datos del dataset y `get_uvlhub_doi()`: son reutilizables tal cual.
- La página de inicio muestra "feature models", "feature models viewed" y "feature models downloaded" (`public/index.html`, líneas 136, 144 y 152). Esos contadores salen de `FeatureModelService` (`public/routes.py`) y no cuentan archivos JSONL.
- Hay textos fijos sobre UVL ("upload your fantastic feature models in UVL format", "What is uvlhub.io?").

### 3.3. Serialización

`DataSet.to_dict()` alimenta la búsqueda y la API. Recorre `feature_models` para `files`, `files_count` y tamaños. Para JSONL devolvería cero archivos. También devuelve la lista `tags` partiendo por coma sin quitar espacios, así que `"a, b"` produce `" b"`.

## 4. Búsqueda y exploración

### 4.1. Cómo funciona

`POST /explore` recibe un JSON y llama a `ExploreRepository.filter()`, que construye una consulta con joins a autores y a `FeatureModel`/`FMMetaData`. El JS (`explore/assets/js/scripts.js`) lanza una petición por cada cambio de filtro, cancelando la anterior, y pinta los resultados en cliente.

### 4.2. Acoplamientos a UVL

- **Un dataset sin `FeatureModel` nunca aparece en la búsqueda.** La consulta hace `join(DataSet.feature_models).join(FeatureModel.fm_meta_data)` interno. Un dataset JSONL, que no tendrá feature models, quedaría excluido aunque esté publicado. Es el cambio más importante para la exploración y hay un test existente que ya lo documenta ("Modelless Home").
- El texto libre busca en `FMMetaData.uvl_filename`, título, descripción, DOI y etiquetas del feature model. Para JSONL habrá que buscar en los metadatos propios del dataset.
- La plantilla dice "Search for datasets by title, description, authors, tags, UVL files..." y el selector "publication type" lista los 19 tipos de Zenodo, que no corresponden a datasets de evaluación.
- Las etiquetas se filtran con `ilike '%tag%'`, así que la etiqueta `iot` también encontraría `iotx`.
- `DSMetaData.tags` y `FMMetaData.tags` son `String(120)`: con muchas etiquetas se truncan.

### 4.3. Estado de la Issue #5

Ya está hecho (rama local pendiente de subir): filtro por autor (nombre, afiliación u ORCID), rango de fechas, selector múltiple de etiquetas, filtros en la URL y tests. Falta lo que depende de la #7: filtros por las propiedades propias de EvalHub (tarea, idioma, métrica, categorías) y adaptar el texto libre y el selector de tipo.

## 5. Estadísticas y descargas

- Descarga de dataset (`/dataset/download/<id>`): comprime la carpeta `uploads/user_<id>/dataset_<id>` entera. Funciona con cualquier formato.
- Descarga y vista de archivo (`/file/download/<id>`, `/file/view/<id>`): trabajan sobre `Hubfile` y valen para JSONL, pero `read_text` debería leer en UTF-8 y limitar el tamaño devuelto, porque un JSONL puede ser grande.
- Los contadores de vistas y descargas existen por dataset y por archivo, por lo que se pueden reutilizar. Las estadísticas de contenido (casos, categorías, dificultad) no existen.

## 6. Seeders

`DataSetSeeder` y `FeatureModelSeeder` crean cuatro datasets de ejemplo con archivos UVL (`file1.uvl`…). Hay que añadir datasets JSONL de ejemplo cuando exista el modelo, para que la exploración, las vistas y las pruebas de interfaz tengan datos de ambos tipos. Las pruebas de Selenium de exploración dependen de estos datos.

## 7. Propuesta para #9, #10 y #5

Todo depende de la decisión de modelo de la #7. Se propone:

1. **Tipo de dataset en el formulario** (UVL / JSONL) con selector y JS que muestre los campos correspondientes. Dropzone cambiará `acceptedFiles` según el tipo.
2. **Subformulario por archivo según el tipo.** JSONL no necesita título, versión ni autores por archivo, solo el dataset.
3. **Campos de evaluación** (tarea, idioma, métrica, categorías) en `DataSetForm`, guardados donde defina la #7.
4. **Errores de validación por archivo y línea**, recibidos del validador de la #8 y mostrados en una lista.
5. **Vista de dataset:** acciones de Flamapy solo para UVL; para JSONL, previsualización de casos y estadísticas por categoría y dificultad.
6. **`DataSet.to_dict()`, `files()` y conteos** sin pasar por `FeatureModel` (coordinado con la #7).
7. **Exploración:** cambiar los joins internos a `outer` o a metadatos propios del dataset, adaptar el texto libre y el selector de tipo, y añadir los filtros de evaluación.
8. **Inicio y textos:** pasar los contadores a archivos y datasets en vez de feature models, y sustituir los textos fijos de UVL.
9. **Seeders** con datasets JSONL.

Compatibilidad: todo cambio debe mantener la subida, la vista y la búsqueda de UVL. Los tests de regresión de la Issue #11 (`test_service.py` del dataset y `test_repository.py` de explore) ya cubren el flujo de subida y los filtros actuales.

## 8. Orden y dependencias

1. Ya corregido, sin depender de nadie: el campo `uvl_version`/`version` (2.3.1) y el `get_feature_models()` roto (2.2).
2. Esperar a la #7 para: `to_dict()`, vista de archivos JSONL, joins de la búsqueda, filtros de evaluación y seeders.
3. Coordinar con la #8: formato de errores de validación (por archivo y línea).
4. Coordinar con la #2: URL pública de los registros.
