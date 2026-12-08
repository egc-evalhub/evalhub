# Acta de reunión — Retrospectiva, vídeo y cierre de EvalHub

**Fecha:** 07/12/2026

**Hora de inicio:** 16:00

**Modalidad:** telemática, mediante Microsoft Teams

**Redacta:** Manuel Rivera Gálvez

**Estado:** validada

## 1. Asistencia

**Asistentes:** Manuel Rivera Gálvez, Iván Jesús Sevillano Plaza y Francisco Javier Herrera de Isla.

**Ausentes:** ninguno.

## 2. Orden del día

1. Realizar una retrospectiva del trabajo completado el domingo 6 y el lunes 7 de diciembre.
2. Verificar el cierre de los Work Items, las pruebas y el despliegue en preproducción.
3. Acordar la estructura y la duración del vídeo final.
4. Repartir las demostraciones de los Work Items entre los integrantes.
5. Establecer el formato de las grabaciones y el proceso de montaje.
6. Acordar los próximos pasos hasta la entrega y la defensa.

## 3. Retrospectiva del trabajo realizado

### 3.1. Manuel Rivera Gálvez

- Completó las pruebas integrales de Fakenodo y su conexión con EvalHub (#17–#18).
- Corrigió la validación para admitir listas en `expected_output` (#8).
- Activó Fakenodo de forma protegida en preproducción y resolvió las peticiones internas en Render (#17).
- Implementó e integró el historial y la navegación de versiones (#25–#30): servicio, interfaz, detalle, navegación, archivos históricos y pruebas completas.
- Coordinó la integración de las ramas en `trunk` y el despliegue conjunto mediante el tag `v2.16.0`.

### 3.2. Francisco Javier Herrera de Isla

- Completó la resolución de DOI de versión y concept DOI (#23).
- Conservó el acceso a los metadatos y archivos de versiones anteriores.
- Completó las pruebas integrales del versionado mayor (#24).
- Añadió pruebas de navegación por versiones y de descarga de archivos históricos.
- Verificó la compatibilidad del versionado con datasets UVL y EvalHub.

### 3.3. Iván Jesús Sevillano Plaza

- Completó los formularios y las vistas de EvalHub (#9).
- Integró los filtros por metadatos de evaluación y las pruebas de búsqueda avanzada (#33–#35).
- Completó las estadísticas, exploración y descargas de datasets EvalHub (#10).
- Añadió seeders realistas y pruebas de regresión (#11).
- Mantuvo y verificó los workflows de pruebas, lint, seguridad, construcción y despliegue.

### 3.4. Resultado conjunto

- Las Tasks de los Work Items implementados quedaron integradas en `trunk`.
- Las pruebas de Pytest, lint y Trivy finalizaron correctamente.
- La imagen Docker se construyó y publicó correctamente.
- El tag `v2.16.0` desplegó la aplicación en preproducción.
- El smoke check de Render finalizó correctamente.
- Las subissues de Fakenodo, versionado mayor e historial de versiones quedaron completadas.

## 4. Retrospectiva del proceso

### Aspectos que funcionaron bien

- División de las Features en Tasks de alcance reducido.
- Uso de una rama independiente por cada tarea.
- Integración ordenada de tareas con dependencias.
- Pruebas específicas antes de ejecutar regresiones completas.
- Uso de Fakenodo para evitar dependencias con el Zenodo real.
- Pipeline automático basado en tags para entregar y desplegar versiones.

### Aspectos que se deben mejorar

- Revisar antes los criterios completos de cada Work Item para evitar correcciones tardías.
- Probar en preproducción las diferencias entre los entornos de desarrollo y producción.
- Mantener las actas y el Project actualizados al mismo tiempo que se completa el trabajo.
- Reservar tiempo específico para preparar las demostraciones y la defensa.

## 5. Preparación del vídeo final

### 5.1. Duración y estructura

- Duración máxima oficial: diez minutos.
- Duración objetivo: entre seis y siete minutos.
- Estructura acordada:
  1. Presentación breve de EvalHub.
  2. Demostración de los cinco Work Items.
  3. Organización del equipo, pruebas y CI/CD.
  4. Conclusión y resultado final.

### 5.2. Reparto de las grabaciones

| Integrante | Work Items y contenido |
|---|---|
| Francisco Javier | WI #1, parte de modelos, validación y subida JSONL; WI #3, versionado mayor |
| Iván | WI #1, parte de vistas, previsualización y estadísticas; WI #5, búsqueda avanzada |
| Manuel | WI #2, Fakenodo; WI #4, historial y navegación de versiones |

Cada integrante grabará un clip separado por Work Item:

- `Fran_WI1.mp4`
- `Fran_WI3.mp4`
- `Ivan_WI1.mp4`
- `Ivan_WI5.mp4`
- `Manuel_WI2.mp4`
- `Manuel_WI4.mp4`

### 5.3. Formato acordado para los clips

- Grabación horizontal a 1080p, siempre que sea posible.
- Navegador ampliado para que se lean campos, DOI y botones.
- Voz del responsable durante la demostración.
- Entre 45 y 75 segundos por clip.
- Dos segundos de margen al principio y al final.
- Sin música ni edición individual antes de entregar los clips.
- No mostrar contraseñas, tokens, archivos `.env` ni variables secretas.

## 6. Tareas y próximos pasos

| Tarea | Responsable | Fecha objetivo | Estado |
|---|---|---|---|
| Grabar WI #1 y WI #3 | Francisco Javier | Antes del montaje final | Asignada |
| Grabar WI #1 y WI #5 | Iván | Antes del montaje final | Asignada |
| Grabar WI #2 y WI #4 | Manuel | Antes del montaje final | Asignada |
| Grabar introducción, organización y conclusión | Manuel | Antes del montaje final | Asignada |
| Montar y editar el vídeo | Manuel | Antes del 11/12/2026 | Asignada |
| Revisar conjuntamente el montaje final | Todo el equipo | Antes del 11/12/2026 | Acordada |
| Subir el vídeo y comprobar el acceso al enlace | Manuel, con verificación del equipo | Antes del 11/12/2026 a las 15:00 | Acordada |
| Preparar la demostración local y la defensa | Todo el equipo | Antes del 14/12/2026 | En planificación |

## 7. Acuerdos adoptados

- Cada integrante grabará dos clips, uno por cada parte de Work Item asignada.
- Los clips se enviarán a Manuel sin edición individual y con los nombres acordados.
- Manuel realizará el montaje, añadirá la introducción, la explicación de la organización y la conclusión.
- Los tres integrantes revisarán el montaje antes de generar la versión definitiva.
- Manuel subirá el vídeo y todo el equipo comprobará que el enlace sea accesible para el profesorado.
- El vídeo tendrá una duración objetivo de seis a siete minutos y nunca superará los diez minutos.
- El equipo verificará el estado definitivo del repositorio antes de la fecha límite.
- La preparación específica de la defensa se coordinará después de cerrar el vídeo.

## 8. Próxima reunión

**Fecha y hora:** no se fijó una nueva reunión formal.

**Seguimiento previsto:** el montaje se revisará mediante los canales habituales del equipo. Después se coordinará un ensayo de la defensa y la comprobación de la instalación local de cada integrante.

## 9. Validación

**Revisada por:** Manuel Rivera Gálvez, Iván Jesús Sevillano Plaza y Francisco Javier Herrera de Isla.

**Fecha de validación:** 07/12/2026.

---

**Nota de trazabilidad:** la retrospectiva se apoya en las Issues, ramas, commits, resultados de los workflows y despliegues realizados durante el domingo 6 y el lunes 7 de diciembre. Los acuerdos de preparación del vídeo fueron validados por los tres integrantes durante la reunión.
