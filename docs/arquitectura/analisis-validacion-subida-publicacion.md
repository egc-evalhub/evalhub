# Análisis del flujo de validación, subida y publicación

Este documento recoge la aportación de Manuel Rivera a la Issue #6. Describe el flujo actual de archivos UVL y propone los puntos de extensión necesarios para incorporar datasets de evaluación en formato JSONL manteniendo la compatibilidad con UVLHub.

## 1. Flujo actual de subida

La interfaz utiliza dos endpoints principales:

- `POST /dataset/file/upload`: recibe cada archivo y llama a `DataSetService.save_temp_uvl()`.
- `POST /dataset/upload`: valida el formulario y llama a `DataSetService.upload_dataset()` para crear y publicar el dataset.

`save_temp_uvl()` realiza actualmente las siguientes operaciones:

1. Comprueba que el nombre termine en `.uvl`.
2. Crea la carpeta temporal del usuario.
3. Evita colisiones añadiendo sufijos como ` (1)`.
4. Guarda el archivo temporalmente.

Aunque la respuesta indica que el archivo ha sido validado, este método no comprueba realmente la sintaxis ni el contenido UVL.

## 2. Persistencia local

`DataSetService.create_from_form()` está acoplado a los modelos UVL:

- Recorre `form.feature_models`.
- Obtiene `uvl_filename`.
- Crea objetos `FeatureModel` y sus metadatos.
- Crea un `HubFile` con el nombre, tamaño y checksum.
- Asocia cada archivo a un `FeatureModel`.

Después, `move_feature_models()` mueve los archivos desde la carpeta temporal hasta:

`uploads/user_<id>/dataset_<id>/`

Este almacenamiento puede reutilizarse para JSONL, pero la creación de entidades y el movimiento de archivos deben admitir distintos tipos de dataset.

## 3. Validación UVL

La validación sintáctica se encuentra en `FlamapyService.validate_uvl()`.

Esta validación:

- Obtiene un `HubFile` ya persistido mediante su identificador.
- Lee el archivo desde disco.
- Utiliza el lexer y parser de UVL.
- Devuelve una lista de errores con línea y columna.

Se expone mediante:

- `GET /flamapy/check_uvl/<file_id>`
- `GET /flamapy/valid/<file_id>`

Por tanto, la validación sintáctica UVL no forma parte del flujo inicial de subida. Un archivo puede guardarse y publicarse antes de que se invoque esta validación.

## 4. Integración con Zenodo

`DataSetService.upload_dataset()` realiza el siguiente proceso:

1. Crea el dataset local.
2. Mueve los archivos a su ubicación definitiva.
3. Crea un depósito mediante `ZenodoService.create_new_deposition()`.
4. Sube cada `FeatureModel`.
5. Publica el depósito.
6. Recupera y almacena el DOI.
7. Elimina la carpeta temporal.

`ZenodoService` obtiene la API desde `ZENODO_API_URL`, por lo que Fakenodo puede sustituir al servicio real mediante configuración.

Los endpoints utilizados son:

- `POST /` para crear un depósito.
- `POST /<id>/files` para subir archivos.
- `POST /<id>/actions/publish` para publicar.
- `GET /<id>` para recuperar el depósito y el DOI.
- `DELETE /<id>` en las comprobaciones de conexión.

## 5. Acoplamientos detectados

Se han identificado los siguientes puntos específicos de UVL:

- `DataSetService` depende directamente de `FeatureModelRepository`.
- El formulario contiene `feature_models`.
- Los archivos utilizan el campo `uvl_filename`.
- `move_feature_models()` solo recorre modelos UVL.
- `ZenodoService.upload_file()` exige un objeto `FeatureModel`.
- Los metadatos enviados a Zenodo añaden siempre la palabra clave `uvlhub`.
- Existen URLs de registros de Zenodo escritas directamente en `dataset/models.py` y `view_dataset.html`.

Estas dependencias impiden reutilizar directamente el flujo para datasets JSONL y Fakenodo.

## 6. Propuesta de extensión para JSONL

Se propone mantener la infraestructura común de datasets y separar el comportamiento específico de cada formato.

El flujo propuesto es:

1. Recibir el archivo en la ruta de subida.
2. Determinar explícitamente el tipo de dataset.
3. Seleccionar el validador correspondiente.
4. Validar el archivo antes de crear y publicar el dataset.
5. Guardar los metadatos y archivos mediante una infraestructura común.
6. Publicar mediante Zenodo o Fakenodo según la configuración.

La selección de validadores podría seguir esta estructura conceptual:

- Validador UVL: reutiliza Flamapy.
- Validador JSONL: comprueba codificación UTF-8, estructura JSON, campos obligatorios y duplicados.
- Servicio de subida: coordina el flujo sin conocer los detalles internos de cada formato.

El validador JSONL deberá comprobar:

- Codificación UTF-8.
- Un objeto JSON válido por línea.
- Presencia de `id`, `input` y `expected_output`.
- Ausencia de identificadores duplicados.
- Tipos válidos en los campos opcionales.
- Errores identificados por archivo y número de línea.
- Compatibilidad con la subida de varios archivos.

## 7. Cambios recomendados en la publicación

`ZenodoService.upload_file()` debería recibir una abstracción de archivo o, al menos, un nombre y una ruta, en lugar de depender de `FeatureModel`.

También debe existir una configuración para construir los enlaces públicos de los registros. No deben generarse directamente con `zenodo.org`, porque cuando se utilice Fakenodo deben apuntar al servicio configurado.

La decisión sobre el modelo que representará los archivos JSONL debe coordinarse con la Issue #7, encargada de los modelos y migraciones.

## 8. Compatibilidad y pruebas

La ampliación debe preservar:

- Las subidas UVL existentes.
- La validación mediante Flamapy.
- Las descargas y visualización actuales.
- La configuración de Zenodo en producción y sandbox.

Deben añadirse pruebas para:

- Archivos JSONL válidos e inválidos.
- Errores por línea.
- Identificadores duplicados.
- Múltiples archivos.
- Selección del validador según el tipo.
- Publicación mediante una URL de Fakenodo.
- Conservación del comportamiento UVL.
