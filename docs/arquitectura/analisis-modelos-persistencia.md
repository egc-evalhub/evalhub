# Análisis de modelos y persistencia

Issue: [#36](https://github.com/egc-evalhub/evalhub/issues/36) (padre: [#6](https://github.com/egc-evalhub/evalhub/issues/6)).
Relacionadas: [#7](https://github.com/egc-evalhub/evalhub/issues/7), [#8](https://github.com/egc-evalhub/evalhub/issues/8), [#9](https://github.com/egc-evalhub/evalhub/issues/9), [#10](https://github.com/egc-evalhub/evalhub/issues/10).

## 1. Objetivo

La idea de este análisis es entender cómo guarda UVLHub los datasets antes de empezar a tocar modelos en #7. Necesitamos añadir datasets de evaluación en JSONL, pero sin quitar el soporte de UVL, que sigue siendo obligatorio por el WI #178.

Para hacerlo hemos revisado sobre todo:

- `app/features/dataset/models.py`
- `app/features/featuremodel/models.py`
- `app/features/hubfile/models.py`
- los `services.py` y `repositories.py` de esos módulos
- `zenodo/services.py`, `explore/repositories.py` y `flamapy/services.py`, porque usan estos modelos
- `migrations/versions/001.py`, que es la única migración que hay ahora mismo

La base de datos es MariaDB y las migraciones se hacen con Alembic (Flask-Migrate).

## 2. Cómo están relacionadas las entidades ahora

```mermaid
classDiagram
    direction TB

    class User {
        email
        password
        created_at
    }
    class UserProfile {
        name
        surname
        affiliation
        orcid
    }
    class DataSet {
        created_at
    }
    class DSMetaData {
        title
        description
        publication_type
        dataset_doi
        deposition_id
        tags
    }
    class DSMetrics {
        number_of_models
        number_of_features
    }
    class Author {
        name
        affiliation
        orcid
    }
    class FeatureModel
    class FMMetaData {
        uvl_filename
        title
        uvl_version
        tags
    }
    class FMMetrics {
        solver
        not_solver
    }
    class Hubfile {
        name
        checksum
        size
    }
    class DSViewRecord
    class DSDownloadRecord
    class HubfileViewRecord
    class HubfileDownloadRecord

    User "1" --> "0..*" DataSet
    DataSet "0..1" --> "1" DSMetaData
    DSMetaData "0..1" --> "0..1" DSMetrics
    DSMetaData "0..1" --> "0..*" Author
    DataSet "1" --> "0..*" FeatureModel
    FeatureModel "0..1" --> "0..1" FMMetaData
    FMMetaData "0..1" --> "0..1" FMMetrics
    FMMetaData "0..1" --> "0..*" Author
    FeatureModel "1" --> "0..*" Hubfile
    DataSet "0..1" --> "0..*" DSViewRecord
    DataSet "0..1" --> "0..*" DSDownloadRecord
    Hubfile "1" --> "0..*" HubfileViewRecord
    Hubfile "0..1" --> "0..*" HubfileDownloadRecord
    User "1" --> "0..1" UserProfile
```

Las flechas indican hacia dónde se navega la relación (de la entidad que "contiene" a la contenida) y los números son las multiplicidades: `1` exactamente uno, `0..1` como mucho uno, `0..*` cero o más. Donde la FK es nullable hemos puesto `0..1` en el lado de origen, por ejemplo un `Author` puede no colgar de un `DSMetaData` porque cuelga de un `FMMetaData`. Por simplificar no se dibujan las relaciones opcionales de los registros de visitas y descargas con `User` (`user_id` es nullable porque pueden ser anónimos).

Resumiendo lo que hace cada una:

**DataSet** es el dataset en sí. Solo guarda el usuario, la fecha y un enlace a `DSMetaData`. No tiene relación directa con los ficheros: para sacarlos recorre `feature_models` (lo hacen `files()`, `get_files_count()`, `get_file_total_size()` y `to_dict()`).

**DSMetaData** tiene los datos "de publicación": título, descripción, tipo de publicación, DOIs, tags y el `deposition_id` de Zenodo. El campo `dataset_doi` también se usa para saber si un dataset está sincronizado o no. Aunque en el esquema la relación con `DataSet` es N:1, en la práctica funciona como 1:1.

**DSMetrics** solo tiene `number_of_models` y `number_of_features`, guardados como texto.

**Author** puede colgar de un dataset (`ds_meta_data_id`) o de un modelo (`fm_meta_data_id`). Las dos FK son opcionales.

**FeatureModel** hace de intermediario entre el dataset y los ficheros. Cada fichero que se sube acaba generando un `FeatureModel`, su `FMMetaData` y un `Hubfile`.

**FMMetaData** guarda `uvl_filename`, título, descripción, tipo de publicación, tags y `uvl_version`. Ojo con `uvl_filename`: varios servicios lo usan para localizar el fichero en disco en vez de usar `Hubfile.name`.

**FMMetrics** guarda los resultados del solver de flamapy (`solver`, `not_solver`).

**Hubfile** (tabla `file`) guarda nombre, checksum MD5, tamaño y `feature_model_id`, que es obligatorio. El dataset y el usuario dueño del fichero se sacan con un JOIN a través de `FeatureModel`. El fichero se guarda en `uploads/user_<id>/dataset_<id>/<nombre>`.

Los registros de visitas y descargas (`DSViewRecord`, `DSDownloadRecord`, `HubfileViewRecord`, `HubfileDownloadRecord`) solo dependen del id del dataset o del fichero, así que no les afecta el tipo de fichero.

### Flujo de subida

1. `save_temp_uvl()` guarda el fichero en la carpeta temporal del usuario. Solo acepta ficheros acabados en `.uvl`.
2. `create_from_form()` crea en una transacción el `DSMetaData`, los autores y el `DataSet`, y por cada fichero un `FMMetaData`, un `FeatureModel` y un `Hubfile`.
3. `move_feature_models()` mueve los ficheros a `uploads/` usando `fm_meta_data.uvl_filename`.
4. Se crea el depósito en Zenodo y se sube cada fichero con `upload_file(dataset, deposition_id, feature_model)`.
5. Se borra la carpeta temporal.

## 3. Qué es común y qué es de UVL

Se pueden reutilizar tal cual para los datasets de evaluación: `User`, `UserProfile`, `DSMetaData`, `Author` (los de dataset), `PublicationType`, `DOIMapping` y todos los registros de visitas y descargas.

Son específicas de UVL: `FeatureModel`, `FMMetaData`, `FMMetrics` y también `DSMetrics`, porque contar modelos y features no tiene sentido para un JSONL.

Hay dos casos intermedios:

- `DataSet` es genérico como idea, pero sus métodos para obtener ficheros dependen de `feature_models`.
- `Hubfile` también sería genérico (nombre, checksum, tamaño), pero la FK obligatoria a `feature_model` lo ata a UVL.

## 4. Acoplamiento entre Hubfile y FeatureModel

Es lo que más nos va a condicionar. Ahora mismo no puede existir un fichero sin un `FeatureModel` (`file.feature_model_id` es `NOT NULL`), y el camino siempre es `data_set → feature_model → file`.

Esto afecta a más sitios de los que parece. Si metiéramos un JSONL sin cambiar nada, pasaría esto:

- `DataSet.files()`, el contador de ficheros, el tamaño total y `to_dict()` no lo verían.
- `HubfileRepository.get_dataset_by_hubfile()` y `get_owner_user_by_hubfile()` devolverían `None` porque hacen JOIN por `FeatureModel`. Con eso falla `get_path()`, y por tanto la descarga y la vista del fichero.
- `create_from_form()` siempre crea un `FeatureModel`, así que no hay forma de guardar un JSONL "limpio".
- `move_feature_models()` y `ZenodoService.upload_file()` usan `uvl_filename`, así que el fichero no se movería ni se subiría a Zenodo.
- `save_temp_uvl()` directamente rechaza cualquier cosa que no sea `.uvl`.
- `ExploreRepository` hace JOIN con `FeatureModel` y `FMMetaData`, así que los datasets JSONL no saldrían en las búsquedas.
- Las rutas de flamapy (`/flamapy/check_uvl/<file_id>` y las transformaciones) asumen que el fichero es UVL y darían error con un JSONL.
- Las estadísticas de la portada se cuentan como "feature models".
- El formulario (`DataSetForm.feature_models`), los seeders y los tests crean siempre un `FeatureModel`.

## 5. Datos que necesitamos para los datasets de evaluación

Esto es una primera propuesta y habría que cerrarla entre todos antes de empezar #7.

En `DataSet` haría falta un campo `dataset_type` (`uvl` o `eval`), con `uvl` por defecto para que los datos que ya existen sigan igual.

A nivel de dataset (tabla nueva `eval_meta_data`, 1:1 con `DataSet`):

- `task_type`: clasificación, QA, generación, resumen, traducción, test, otro.
- `languages`: códigos de idioma separados por comas.
- `license`
- `domain` (opcional)
- `source` (opcional): de dónde viene o a qué benchmark se parece.
- `input_field` y `target_field`: qué claves del JSON son la entrada y la respuesta esperada.
- `evaluation_metrics` (opcional): accuracy, F1, BLEU...

A nivel de fichero (tabla nueva `eval_file_meta_data`, 1:1 con `Hubfile`):

- `split`: train, validation, test u otro.
- `record_count`: número de líneas válidas, que lo puede calcular la validación de #8.
- `detected_fields`: claves encontradas en el fichero.
- `validated_at`

El total de registros, de ficheros o de splits se puede calcular a partir de esto, así que no hace falta otra tabla de métricas como `DSMetrics`.

## 6. Cambios de modelo y migración

### 6.1 Opciones que hemos valorado

Para poder guardar ficheros JSONL hay que romper de alguna forma la dependencia entre `Hubfile` y `FeatureModel`. Hemos visto tres maneras de hacerlo:

1. **Reutilizar `FeatureModel` tal cual.** Por cada JSONL se crearía un `FeatureModel` "vacío" solo para poder colgar el fichero. No habría que cambiar la base de datos, pero tendríamos campos como `uvl_filename` o `uvl_version` sin sentido para estos datasets y las estadísticas de modelos UVL saldrían mezcladas. Lo descartamos.
2. **Usar herencia en SQLAlchemy**, con una clase `UVLDataSet` y otra `EvalDataSet`. Sobre el papel es lo más limpio, pero habría que reescribir buena parte de los repositorios, formularios y tests que vienen de UVLHub. Para lo que necesitamos es demasiado cambio.
3. **Unir los ficheros directamente al dataset.** `Hubfile` pasaría a tener una referencia directa a su `DataSet`, y la referencia a `FeatureModel` quedaría como opcional: los ficheros UVL la siguen teniendo y los JSONL no. Es la opción que proponemos, porque el cambio es pequeño, todo lo de UVL sigue funcionando igual y además nos sirve para el versionado (#19).

El resto del apartado describe qué habría que cambiar si seguimos la opción 3.

### 6.2 Cambios en los modelos

**`DataSet`**
- Nuevo campo `dataset_type` para distinguir si el dataset es UVL o de evaluación. Los datasets que ya existen se quedan como UVL.
- Nueva relación directa con sus ficheros (`files`), sin pasar por `FeatureModel`.
- Nueva relación con los metadatos de evaluación (`EvalMetaData`).
- Los métodos `files()`, `get_files_count()`, `get_file_total_size()` y `to_dict()` pasan a usar esa relación directa, así funcionan igual para los dos tipos. En `to_dict()` solo se añaden campos nuevos, no se quita ninguno, para no romper la API ni las plantillas.

**`Hubfile`**
- Nuevo campo `data_set_id`, obligatorio, que indica a qué dataset pertenece el fichero.
- `feature_model_id` deja de ser obligatorio.
- Nuevo campo `file_type` (`uvl` o `jsonl`).
- `size` pasa de `Integer` a `BigInteger`, porque con `Integer` el máximo es unos 2 GB y un JSONL puede ser más grande.

**Modelos nuevos**
- `EvalMetaData`, con los metadatos del dataset descritos en el apartado 5.
- `EvalFileMetaData`, con los metadatos de cada fichero JSONL.

No hace falta tocar `FeatureModel`, `FMMetaData`, `FMMetrics`, `DSMetaData`, `DSMetrics`, `Author` ni los registros de visitas y descargas.

### 6.3 Cambios en el código que usa estos modelos

Esto ya entra en #8, #9 y #10, pero lo dejamos apuntado para que no se pase nada por alto:

- `HubfileRepository` debe obtener el dataset y el usuario a partir de la nueva relación directa, en lugar de hacer el JOIN a través de `FeatureModel`.
- `create_from_form()` debe crear cosas distintas según el tipo de dataset: para UVL lo mismo que ahora, y para evaluación los metadatos de evaluación y los ficheros JSONL.
- `save_temp_uvl()` tiene que aceptar también ficheros `.jsonl`.
- `move_feature_models()` y `ZenodoService.upload_file()` deben trabajar con los ficheros del dataset (`Hubfile`) en vez de con los `FeatureModel`.
- Las consultas de Explore no pueden exigir que el dataset tenga `FeatureModel`, o los datasets de evaluación no aparecerán.
- Las rutas de flamapy solo deben funcionar con ficheros UVL.

### 6.4 Migración de la base de datos

Cambiar los modelos en Python no basta: también hay que cambiar las tablas de la base de datos. Eso se hace con una migración de Alembic. Ahora mismo solo existe `migrations/versions/001.py`, que crea el esquema inicial de UVLHub, así que estos cambios irían en una migración nueva, la `002`.

Lo delicado es que ya hay ficheros guardados, y todos tendrán que tener un valor en el nuevo campo `data_set_id`. Por eso la migración tiene que seguir este orden:

1. Añadir `dataset_type` a los datasets, con UVL como valor por defecto.
2. Añadir `data_set_id` y `file_type` a los ficheros. De momento `data_set_id` se deja opcional, porque los ficheros existentes todavía no tienen valor.
3. Rellenar `data_set_id` en los ficheros existentes. El dato ya está en la base de datos: cada fichero apunta a un `FeatureModel` y ese `FeatureModel` sabe a qué dataset pertenece, así que basta con copiar ese valor.
4. Cuando todos los ficheros tengan su dataset, hacer `data_set_id` obligatorio y crear la clave foránea.
5. Hacer opcional `feature_model_id`.
6. Cambiar el tipo de `size` a `BigInteger`.
7. Crear las tablas nuevas `eval_meta_data` y `eval_file_meta_data`.

La migración también tiene que poder deshacerse (`downgrade`). El problema es que, si ya se han subido ficheros JSONL, estos no tienen `FeatureModel`, así que `feature_model_id` no puede volver a ser obligatorio. En ese caso habría que borrar esos ficheros antes o impedir que se deshaga la migración. Hay que decidir cuál de las dos y dejarlo documentado.

Alembic puede generar la migración automáticamente con `flask db migrate`, pero no sabe hacer el paso 3 y en MariaDB suele generar mal los cambios de tipo y de campos obligatorios. Por eso hay que revisarla a mano. Antes de integrarla conviene probar a aplicarla, deshacerla y volver a aplicarla con los datos de prueba (seeders) cargados.

## 7. Riesgos

- **Ficheros sin dataset al migrar.** Si al rellenar `data_set_id` (paso 3 del apartado 6.4) algún fichero se quedara sin valor, no se podría hacer obligatorio. La migración debería comprobarlo antes y parar con un error claro.
- **Se queda algún sitio usando `feature_models` para sacar ficheros.** Los JSONL no se verían en vistas, ZIP o API. La lista del apartado 4 sirve para revisarlos, y conviene añadir tests.
- **Romper `to_dict()`.** Lo usan la API y las plantillas, así que solo añadimos campos.
- **Enums de MariaDB.** Añadir valores después obliga a hacer un `ALTER TABLE`. Para `task_type` igual compensa usar un `String` y validar en la aplicación.
- **Downgrade con datos JSONL.** Se pierden datos. Hay que dejarlo documentado y hacer copia antes.
- **Zenodo/Fakenodo.** `upload_file()` recibe un `FeatureModel`. Hay que cambiarlo junto con Manuel (#17).
- **Ficheros grandes.** Además de `size`, `calculate_checksum_and_size()` lee el fichero entero en memoria y `read_text()` también. Conviene calcular el MD5 por bloques y mostrar solo las primeras líneas en la vista.
- **Longitudes.** `title` y `tags` tienen 120 caracteres, que puede quedarse corto. Ampliarlo es un cambio compatible.
- **Versionado (#19 a #22).** Si el modelo de versiones se diseña apuntando a `FeatureModel`, chocará con esto. Hay que hablarlo antes con Francisco Javier.
- **Seeders y tests.** Crean ficheros sin `data_set_id`, así que la CI fallará si no se actualizan en la misma rama que la migración (#11).
- **Explore.** Con JOIN interno, los datasets JSONL no aparecen en las búsquedas.

## 8. Conclusión

A nivel de dataset el modelo ya es bastante genérico, pero a nivel de fichero está muy atado a UVL por la dependencia de `Hubfile` con `FeatureModel` y por el uso de `uvl_filename` en varios servicios. La propuesta es separar `Hubfile` de `FeatureModel` y añadir dos tablas para los metadatos de evaluación, sin tocar lo de UVL.

Pendiente: cerrar en equipo los campos del apartado 5 y la opción elegida (y apuntarlo en el registro de decisiones). Después, empezar con #7.