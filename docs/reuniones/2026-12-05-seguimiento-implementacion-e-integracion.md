# Acta retrospectiva de reunión — Seguimiento de implementación e integración de EvalHub

**Fecha de la reunión:** 05/12/2026

**Fecha de redacción:** posterior a la reunión

**Hora de inicio:** 19:00

**Modalidad y lugar:** telemática, mediante Microsoft Teams

**Redacta:** Manuel Rivera Gálvez

**Estado:** validada retrospectivamente

## 1. Asistencia

**Asistentes:** Manuel Rivera Gálvez, Iván Jesús Sevillano Plaza y Francisco Javier Herrera de Isla.

**Ausentes:** ninguno.

## 2. Orden del día

1. Revisar el avance de los Work Items y de sus Tasks.
2. Compartir el trabajo realizado por cada integrante.
3. Coordinar las dependencias entre Fakenodo, el versionado mayor y el historial de versiones.
4. Revisar las integraciones en `trunk`, las pruebas y el despliegue en preproducción.
5. Acordar las siguientes acciones hasta la entrega final.

## 3. Temas tratados y acuerdos

### 3.1. Trabajo realizado por Manuel Rivera Gálvez

Manuel informó de la integración de la validación y subida de datasets JSONL de la tarea #8. También presentó los avances de Fakenodo realizados en las tareas #13–#16: gestión de deposiciones, subida de archivos, publicación, generación de DOI y reglas para nuevas versiones.

Se acordó integrar las ramas de #15 y #16, conectar EvalHub con Fakenodo mediante la configuración de `ZENODO_API_URL` en #17 y completar en #18 una prueba integral que no dependiese del Zenodo real.

Una vez finalizado el versionado mayor de la Feature #3, Manuel asumiría las tareas #25–#30 de historial y navegación de versiones.

### 3.2. Trabajo realizado por Francisco Javier Herrera de Isla

Francisco Javier presentó el modelo de datos y las migraciones de EvalHub desarrollados en #7, junto con la actualización del análisis de persistencia #36. Para la Feature #3, expuso el modelo de versiones y la migración de datasets existentes a la versión 1 (#19), la creación de borradores de nuevas versiones mayores (#20) y la gestión de sus archivos (#21).

Se acordó continuar con la publicación de versiones mayores (#22), la resolución diferenciada de DOI de versión y concept DOI (#23), y las pruebas completas del flujo de versionado (#24). Estas tareas debían preservar los archivos de las versiones anteriores y bloquear el acceso público a los borradores.

### 3.3. Trabajo realizado por Iván Jesús Sevillano Plaza

Iván presentó los avances de los formularios y vistas de EvalHub (#9), el análisis de formularios, búsqueda y exploración (#37), y la búsqueda avanzada de la Feature #5. Esta última incluía filtros de autor, fecha y etiquetas con parámetros conservados en la URL.

También informó sobre los workflows de CI/CD, el análisis de seguridad con Trivy, la publicación de imágenes y el despliegue mediante tags. Se acordó completar los filtros específicos de los metadatos de evaluación (#33), las pruebas del flujo de búsqueda (#35), las estadísticas y descargas de EvalHub (#10), y los seeders y pruebas de regresión de #11.

### 3.4. Integración y política de ramas

Se ratificó el uso de una rama independiente por cada Task. Cada rama debía vincularse con su Issue, superar las pruebas correspondientes y ser revisada antes de integrarse en `trunk`.

Las integraciones debían respetar las dependencias siguientes:

- Fakenodo (#2) proporciona el servicio utilizado por la publicación y el versionado.
- El versionado mayor (#3) debe completarse antes del historial y la navegación (#4).
- Los modelos de EvalHub (#7) sustentan los formularios, estadísticas, filtros y seeders.
- Los tags de versión activan el pipeline de entrega y despliegue.

### 3.5. Preproducción y validación conjunta

Se acordó verificar el flujo completo en preproducción: subida de un JSONL, publicación mediante Fakenodo, generación de DOI, creación de nuevas versiones, conservación de archivos anteriores y navegación entre versiones.

También se acordó revisar expresamente los siguientes casos de borde antes de cerrar las Features:

- `expected_output` en formato texto o lista.
- Carga protegida de Fakenodo en el entorno de producción de Flask.
- Autenticación de los endpoints de Fakenodo en un servidor público.
- Peticiones internas de EvalHub a Fakenodo en Render.
- Resolución del concept DOI hacia la última versión publicada.
- Acceso a los DOI y archivos específicos de versiones anteriores.

## 4. Tareas acordadas

La columna de estado recoge la situación existente el sábado 5 de diciembre. La última columna documenta el resultado alcanzado durante los días posteriores; no representa trabajo que continúe abierto actualmente.

| Tarea / Issue | Responsable | Estado el 05/12 | Resultado posterior |
|---|---|---|---|
| Integrar publicación y reglas de DOI de Fakenodo (#15–#16) | Manuel | En integración | Completada |
| Conectar y probar EvalHub con Fakenodo (#17–#18) | Manuel | A continuación | Completada |
| Completar publicación, DOI y pruebas del versionado (#22–#24) | Francisco Javier | En curso | Completada |
| Completar formularios, estadísticas y seeders (#9–#11) | Iván y equipo | En curso | Completada |
| Completar filtros EvalHub y pruebas de búsqueda (#33–#35) | Iván | En curso | Completada |
| Implementar el historial y la navegación (#25–#30) | Manuel | Bloqueada por #3 | Completada tras integrar #3 |
| Verificar CI/CD y preproducción con un tag conjunto | Todo el equipo | A continuación | Completada con `v2.16.0` |
| Mantener actualizado el Project, las actas y las decisiones | Todo el equipo | En curso | Completada para la entrega |

## 5. Seguimiento posterior de los acuerdos

Tras la reunión se llevaron a cabo las acciones acordadas:

- Manuel completó la conexión y las pruebas de Fakenodo, corrigió la validación de listas en `expected_output` y resolvió los bloqueos de Fakenodo en preproducción.
- Francisco Javier completó la publicación de versiones mayores, la resolución de DOI, la conservación de archivos y las pruebas integrales del versionado.
- Iván completó los filtros por metadatos de EvalHub, los formularios y vistas, las estadísticas, los seeders y las pruebas de búsqueda.
- Una vez integrada la Feature #3, Manuel desarrolló las tareas #25–#30 del historial y navegación de versiones.
- Las Tasks se integraron en `trunk` mediante ramas separadas y se desplegaron conjuntamente en preproducción con el tag `v2.16.0`.

Este apartado documenta el resultado posterior de las acciones acordadas y no implica que estuvieran finalizadas en el momento de la reunión.

## 6. Incidencias, riesgos y dependencias

- La Feature #4 continuaba bloqueada hasta finalizar e integrar la Feature #3.
- Fakenodo debía activarse en preproducción sin dejar sus endpoints públicos sin autenticación.
- El flujo de publicación podía fallar si Render no permitía las peticiones internas entre EvalHub y Fakenodo.
- La validación JSONL debía ajustarse a todos los formatos permitidos por el acta, incluida la lista de respuestas esperadas.
- Las Features debían cerrarse solo después de completar sus subissues y verificar los workflows.

## 7. Próxima reunión

**Fecha y hora:** lunes 07/12/2026, a las 16:00.

**Modalidad:** telemática, mediante Microsoft Teams.

**Objetivo:** organizar la preparación del vídeo final del proyecto.

Los puntos previstos para la reunión son:

1. Acordar la estructura y la duración aproximada del vídeo.
2. Repartir entre Manuel, Iván y Francisco Javier la demostración de los Work Items.
3. Determinar qué funcionalidades debe mostrar cada grabación.
4. Establecer un formato común para los clips, el audio y la resolución.
5. Acordar la entrega de las grabaciones, el montaje final y la revisión del vídeo.
6. Comprobar que todos los integrantes participan y que el resultado no supera los diez minutos.

## 8. Validación

**Revisada por:** Iván Jesús Sevillano Plaza y Francisco Javier Herrera de Isla.

**Fecha de validación:** 07/12/2026.

---

**Nota de trazabilidad:** el acta se redactó retrospectivamente a partir de los temas tratados, los acuerdos validados por el equipo y las evidencias posteriores disponibles en Issues, ramas, commits, pruebas y despliegues. Los estados de la sección 4 corresponden al momento de la reunión; sus resultados posteriores están registrados por separado para evitar que se interpreten como trabajo todavía abierto.
