# Diario de equipo — EvalHub

Este documento reúne cronológicamente las reuniones celebradas por el equipo de EvalHub y resume su evolución desde la organización inicial hasta el cierre del proyecto. Las actas completas enlazadas en cada apartado constituyen la fuente detallada de los acuerdos.

**Equipo:** Manuel Rivera Gálvez, Iván Jesús Sevillano Plaza y Francisco Javier Herrera de Isla.

**Periodo documentado:** 29/11/2026–10/12/2026.

**Estado final:** proyecto completado, verificado y cerrado.

## 1. 29/11/2026 — Reparto y organización de tareas

**Acta:** [Reparto y organización de tareas de EvalHub](2026-11-29-reparto-y-organizacion-de-tareas.md)

El equipo revisó el tamaño de las incidencias generales y acordó mantener los Work Items como Features, dividiéndolos en subissues de tipo Task con un alcance más concreto. Se ratificaron los estados `ToDo`, `In progress`, `In review` y `Done` y se separaron las vistas del Project entre un Backlog de Tasks y un Roadmap de Features.

También se confirmó el reparto principal:

- Manuel: validación y subida JSONL, Fakenodo e historial de versiones.
- Francisco Javier: modelos, migraciones y versionado mayor.
- Iván: formularios, vistas, exploración y búsqueda avanzada.
- Todo el equipo: pruebas de regresión, revisión e integración.

La reunión dejó establecido el sistema de trabajo basado en Tasks pequeñas, una rama por tarea y seguimiento mediante GitHub Projects.

## 2. 05/12/2026 — Seguimiento de implementación e integración

**Acta:** [Seguimiento de implementación e integración](2026-12-05-seguimiento-implementacion-e-integracion.md)

Se revisó el avance técnico de los tres integrantes y se coordinaron las dependencias entre Fakenodo, el versionado mayor, la búsqueda y el historial de versiones. Manuel presentó la validación JSONL y Fakenodo; Francisco Javier, los modelos, las migraciones y el versionado; e Iván, los formularios, la búsqueda y los workflows de CI/CD.

El equipo ratificó la política de una rama independiente por Task, revisión previa a la integración y despliegue mediante tags. También se identificaron y verificaron los principales casos de borde: listas en `expected_output`, autenticación de Fakenodo, peticiones internas en Render, resolución del concept DOI y acceso a versiones anteriores.

Los acuerdos de esta reunión guiaron el trabajo realizado durante los días posteriores, que concluyó con la integración de las funcionalidades y su comprobación en preproducción.

## 3. 07/12/2026 — Retrospectiva y preparación del vídeo

**Acta:** [Retrospectiva, vídeo y cierre de EvalHub](2026-12-07-retrospectiva-y-video.md)

El equipo realizó una retrospectiva de la implementación completada y verificó las pruebas, la construcción de la imagen y el despliegue en preproducción. Se confirmó la finalización de Fakenodo, el versionado mayor, el historial, la navegación, los formularios, las estadísticas y la búsqueda avanzada.

Se acordó que el vídeo tendría una duración objetivo de seis a siete minutos y que cada integrante grabaría los Work Items correspondientes:

- Francisco Javier: WI #1, parte de modelos y validación, y WI #3.
- Iván: WI #1, parte de interfaz y visualización, y WI #5.
- Manuel: WI #2 y WI #4.

También se definieron el formato horizontal, la resolución, la duración de cada clip y las precauciones para no mostrar información sensible.

## 4. 10/12/2026 — Cierre del vídeo y del proyecto

**Acta:** [Cierre del vídeo y del proyecto EvalHub](2026-12-10-cierre-video-y-proyecto.md)

El equipo revisó las grabaciones de los Work Items y completó el montaje del vídeo final. Se añadieron la introducción de EvalHub, la explicación de la organización mediante Issues, Tasks, ramas y tablero, las revisiones cruzadas, los workflows, el despliegue y la conclusión.

Finalmente se comprobó el estado del repositorio, la documentación, el Project, las pruebas automáticas, los tags y la aplicación desplegada. Los tres integrantes validaron el vídeo y el resultado técnico del proyecto.

La reunión terminó con todos los Work Items completados y verificados, sin tareas ni decisiones pendientes y sin necesidad de programar una nueva reunión.

## 5. Evolución y resultado del trabajo

| Etapa | Resultado |
|---|---|
| Organización | Features divididas en Tasks, responsables asignados y tablero estructurado |
| Implementación | Validación JSONL, Fakenodo, versionado, historial, vistas, estadísticas y búsqueda completados |
| Calidad | Revisión cruzada, pruebas automáticas, lint y análisis de seguridad superados |
| Integración | Ramas de tarea integradas en `trunk` y versiones identificadas mediante tags |
| Despliegue | Aplicación verificada en preproducción |
| Comunicación | Vídeo final montado, revisado y validado por el equipo |
| Cierre | Documentación actualizada y proyecto cerrado sin trabajo pendiente |

## 6. Balance final del equipo

La organización mediante Work Items, Tasks y ramas independientes permitió repartir el trabajo y mantener su trazabilidad. Las revisiones entre compañeros y los workflows automáticos ayudaron a detectar errores antes de desplegar. La validación en preproducción permitió comprobar conjuntamente los flujos completos de publicación, DOI, versiones, navegación y búsqueda.

El equipo concluye el proyecto con los objetivos comprometidos completados, las funcionalidades verificadas y la documentación y el material de presentación finalizados.

---

**Cierre del diario:** 10/12/2026. No quedan reuniones, acciones ni decisiones pendientes.
