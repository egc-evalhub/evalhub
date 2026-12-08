# Entrega y despliegue continuos (GHCR y Render)

Guía de configuración del workflow `.github/workflows/CD_deploy.yml` («Delivery and Deployment»). La decisión que lo respalda es PROP-004 en `docs/decisiones/registro-decisiones.md`.

## Visión general

Solo las etiquetas de versión `vX.Y.Z` construyen y despliegan. Un push sin etiqueta, también a `trunk` o `main`, solo ejecuta los workflows de CI.

```mermaid
flowchart LR
    tag[Push de etiqueta vX.Y.Z] --> classify{Clasificar etiqueta}
    classify -->|formato no válido o commit fuera de su rama| stop[Pipeline detenido]
    classify -->|Y o Z mayor que 0, commit en trunk| gate
    classify -->|vX.0.0, commit en main| gate
    subgraph gate[Puerta de CI]
        lint[Lint]
        pytest[Pytest + cobertura a Codacy]
        sel[Selenium, solo producción]
        loc[Locust, solo producción]
        flow[Flujo de ramas, solo producción]
    end
    gate -->|todo correcto| build[Construir imagen]
    gate -->|algún fallo| stop
    build --> scan[Trivy: análisis de la imagen]
    scan -->|CRÍTICA con corrección| stop
    scan -->|sin bloqueos| hub[Publicar en GHCR]
    hub -->|vX.Y.Z con Y o Z mayor que 0| pre[Render preproducción]
    hub -->|vX.0.0| pro[Render producción]
```

Si cualquier comprobación falla, no se publica imagen ni se despliega. Así se bloquea un cambio defectuoso sin necesidad de Pull Requests (DEC-003).

## Reglas por etiqueta

| Etiqueta | El commit debe estar en | Puerta | Etiquetas en GHCR | Despliegue |
|---|---|---|---|---|
| `vX.Y.Z` con Y o Z mayor que 0 (p. ej. `v2.1.0`, `v2.0.1`) | `trunk` | Lint y Pytest | `X.Y.Z`, `preproduction`, `sha-<commit>` | Preproducción |
| `vX.0.0` (p. ej. `v3.0.0`) | `main` | Lint, Pytest, Selenium, Locust y flujo de ramas | `X.Y.Z`, `production`, `latest`, `sha-<commit>` | Producción |
| Otra etiqueta (`v2.1`, `v2.1.0-rc.1`…) | — | El pipeline falla con un error | Ninguna | Ninguno |
| Push a cualquier rama | — | Solo los workflows de CI | Ninguna | Ninguno |
| Ejecución manual (`workflow_dispatch`) | Según la etiqueta elegida | Según la etiqueta elegida | Según la etiqueta elegida | Según la etiqueta elegida; sobre una rama, falla |

- X identifica una entrega en `main`; Y y Z, integraciones en `trunk`. La decisión y su justificación están en PROP-004.
- Si el commit etiquetado no pertenece a la rama esperada, el pipeline falla indicando qué rama corresponde.
- Render despliega siempre la etiqueta inmutable `X.Y.Z`, para ejecutar exactamente la imagen analizada. `preproduction` y `production` se mueven a la última imagen desplegada en cada entorno; `sha-<commit>` son los 7 primeros caracteres del commit.
- `latest` solo se mueve con las versiones desplegadas en producción.
- Dos ejecuciones sobre la misma etiqueta se ponen en cola; un despliegue nunca se cancela a medias.

## Cómo desplegar

**Preproducción:** integrar el trabajo en `trunk` y etiquetar un commit de `trunk`.

```bash
git switch trunk && git pull
git tag v2.1.0
git push origin v2.1.0
```

**Producción:** fusionar `trunk` en `main` y etiquetar un commit de `main`.

```bash
git switch main && git pull
git merge --no-ff trunk
git push origin main
git tag v3.0.0
git push origin v3.0.0
```

El progreso se sigue en la pestaña **Actions**, en el workflow «Delivery and Deployment».

## Herramientas

### Trivy

Trivy es un analizador de seguridad. Compara lo que encuentra con bases de datos públicas de vulnerabilidades conocidas y además busca secretos publicados por error (claves, contraseñas, tokens) y configuraciones inseguras (Dockerfile, ficheros compose).

- **Análisis del repositorio** (`CI_trivy.yml`): se ejecuta en cada push y solo informa. Muestra las vulnerabilidades CRÍTICAS y ALTAS con corrección disponible, pero nunca hace fallar la ejecución.
- **Análisis de la imagen** (`CD_deploy.yml`): se ejecuta antes de publicar la imagen y bloquea si encuentra una vulnerabilidad CRÍTICA con corrección disponible.
- Los resultados se consultan en el registro de la ejecución y en **Security → Code scanning** de GitHub (categorías `trivy-fs` y `trivy-image`).

### Codacy

Codacy realiza análisis estático del código y muestra el porcentaje de cobertura global y por fichero a partir del `coverage.xml` que genera Pytest.

Codacy **no** muestra qué tests pasan o fallan. Ese resultado sigue en GitHub Actions: en el registro del job Pytest y en el artefacto `pytest-reports`, que contiene `coverage.xml` y el informe JUnit `pytest-report.xml`.

Si el secreto `CODACY_PROJECT_TOKEN` no está configurado, el envío de cobertura se omite sin hacer fallar los tests.

## Configuración paso a paso

### 1. GitHub Container Registry (GHCR)

Las imágenes se publican en GitHub Container Registry como `ghcr.io/egc-evalhub/evalhub`, dentro de la organización del repositorio. No hace falta ninguna cuenta ni token adicional: el workflow publica con el `GITHUB_TOKEN` que GitHub proporciona en cada ejecución.

Render descarga la imagen sin credenciales, así que el paquete debe ser **público**. Esto se configura una sola vez, después de la primera ejecución correcta, que se produce con la primera etiqueta de preproducción (p. ej. `v2.1.0` sobre `trunk`):

1. Un propietario de la organización abre `egc-evalhub` → **Packages** → `evalhub` → **Package settings**.
2. En **Danger Zone → Change visibility**, selecciona **Public**.
3. Comprueba en la misma página que el paquete está vinculado al repositorio `egc-evalhub/evalhub`.

Si la organización no permite paquetes públicos, se habilitan en **Settings → Packages** de la organización. Como alternativa, se pueden añadir credenciales del registro en Render: un token personal de GitHub con el permiso `read:packages`.

### 2. Codacy

1. En [app.codacy.com](https://app.codacy.com), añadir el repositorio `egc-evalhub/evalhub`.
2. En **Settings → Integrations → Project API** del repositorio, generar el token del proyecto.

### 3. Secretos y variables del repositorio en GitHub

En **Settings → Secrets and variables → Actions**:

| Tipo | Nombre | Valor |
|---|---|---|
| Secreto | `CODACY_PROJECT_TOKEN` | Token del paso 2 |

El registro no necesita secretos: el nombre de la imagen se deriva del repositorio y la publicación usa `GITHUB_TOKEN`.

### 4. Servicios en Render

Render no ofrece MariaDB gestionada, así que cada entorno necesita **su propia base de datos MariaDB externa**. Preproducción y producción no deben compartir base de datos.

Crear los servicios **después** de que el paso 1 haya publicado la primera imagen y el paquete sea público. Si el servicio de preproducción existe antes que la imagen, el primer deploy hook fallará; basta con volver a ejecutar el workflow sobre la misma etiqueta una vez publicada.

Crear dos Web Services con **New → Web Service → Deploy an existing image**:

| Servicio | Imagen |
|---|---|
| Preproducción | `ghcr.io/egc-evalhub/evalhub:preproduction` |
| Producción | `ghcr.io/egc-evalhub/evalhub:production` |

Son etiquetas móviles que solo sirven para crear el servicio: en cada despliegue, el workflow indica a Render la versión exacta `X.Y.Z` mediante el parámetro `imgURL` del deploy hook. La etiqueta `production` no existe hasta la primera etiqueta `vX.0.0`; hasta entonces, el servicio de producción puede crearse con `ghcr.io/egc-evalhub/evalhub:preproduction` y el primer despliegue a producción fijará la versión correcta.

En ambos, el puerto es `80` y las variables de entorno son las siguientes (valores de cada entorno):

| Variable | Valor |
|---|---|
| `FLASK_APP_NAME` | `EvalHub` |
| `FLASK_ENV` | `production` |
| `SECRET_KEY` | Valor aleatorio largo y distinto en cada entorno, p. ej. `python -c "import secrets; print(secrets.token_hex(32))"` |
| `DOMAIN` | Dominio público del servicio |
| `MARIADB_HOSTNAME` | Host de la base de datos externa |
| `MARIADB_PORT` | Puerto de la base de datos (habitualmente `3306`) |
| `MARIADB_DATABASE` | Nombre de la base de datos |
| `MARIADB_USER` | Usuario de la base de datos |
| `MARIADB_PASSWORD` | Contraseña de la base de datos |
| `WORKING_DIR` | `/workspace/` |

Al arrancar, el entrypoint espera a la base de datos y aplica las migraciones pendientes.

El disco de Render es efímero: todo lo escrito fuera de la base de datos desaparece en cada despliegue. Por eso Fakenodo guarda sus deposiciones y su contador de identificadores en la tabla `fakenodo_state` de la misma MariaDB (`FAKENODO_STORAGE_BACKEND=database`, valor por defecto cuando hay base de datos configurada). Si el contador se reiniciase, Fakenodo volvería a emitir DOI y concept DOI que ya tienen datasets antiguos. La primera vez que se usa la tabla, el contador empieza por encima de cualquier `deposition_id` o DOI `10.5281/zenodo.N` que ya exista en la base de datos.

#### Reparar DOI duplicados

Las versiones anteriores a la migración `005` guardaban Fakenodo en `instance/fakenodo/depositions.json`, de modo que tras cada redespliegue se repetían DOI. EvalHub ya no resuelve un DOI que pertenezca a varios datasets (responde `409` en lugar de abrir uno cualquiera) y rechaza publicar un DOI que tenga otro dataset. Para corregir los datos existentes, ejecutar contra la base de datos del entorno, con las variables `MARIADB_*` de ese entorno (desde la *Shell* de Render o desde un equipo con acceso a la base de datos):

```bash
flask dataset-dois check            # lista los DOI compartidos por varios datasets
flask dataset-dois repair           # muestra qué cambiaría, sin guardar
flask dataset-dois repair --apply   # guarda los cambios
```

`repair` deja cada DOI en el dataset más antiguo que lo tenía y quita los DOI y los `deposition_id` de los posteriores, que conservan sus archivos y versiones y aparecen como no sincronizados. EvalHub no tiene una acción para volver a sincronizarlos: sus propietarios deben subirlos de nuevo para recibir DOI nuevos y únicos (y borrar la copia antigua si lo desean). Las deposiciones que solo existían en el antiguo fichero JSON se perdieron, así que tampoco se pueden crear versiones nuevas de los datasets publicados antes de la migración: para versionarlos también hay que subirlos de nuevo.

La opción de despliegue automático no influye: los servicios basados en imagen no se vuelven a desplegar solos al publicarse una etiqueta nueva. El despliegue lo lanza el workflow.

En **Settings → Deploy Hook** de cada servicio, copiar la URL del hook para el paso siguiente. Esa URL permite desplegar sin autenticación adicional: debe tratarse como un secreto.

### 5. Environments de GitHub

En **Settings → Environments**, crear `preproduction` y `production`. Cada uno tiene los mismos nombres con sus propios valores:

| Tipo | Nombre | Valor |
|---|---|---|
| Secreto | `RENDER_DEPLOY_HOOK_URL` | Deploy hook del servicio de ese entorno |
| Variable | `RENDER_APP_URL` | URL pública del servicio (opcional) |

- Si `RENDER_APP_URL` está definida, el workflow comprueba durante un máximo de 10 minutos que la aplicación responde con HTTP 200. Si no lo está, la comprobación se omite con un aviso.
- Opcionalmente, añadir *Required reviewers* en `production` para que un miembro del equipo apruebe cada despliegue a producción.

## Resolución de problemas

| Síntoma | Causa y solución |
|---|---|
| El deploy hook responde HTTP 400 | La imagen configurada en el servicio de Render no coincide con `ghcr.io/egc-evalhub/evalhub`. Todo salvo la etiqueta debe ser idéntico (registro, organización y repositorio). |
| Render no puede descargar la imagen | El paquete de GHCR sigue siendo privado. Hacerlo público según el paso 1. |
| El job de despliegue falla porque falta `RENDER_DEPLOY_HOOK_URL` | El secreto se creó en el repositorio en lugar de en el environment correspondiente. |
| El análisis de la imagen bloquea el pipeline | Una dependencia o la imagen base tiene una vulnerabilidad CRÍTICA corregida en una versión posterior. Actualizarla, integrarla y crear una etiqueta nueva. |
| El job «Classify the version tag» falla | La etiqueta no sigue el formato `vX.Y.Z`, o el commit etiquetado no está en la rama esperada (`trunk` para preproducción, `main` para producción). Borrar la etiqueta remota (`git push origin :refs/tags/vX.Y.Z`) y crearla sobre el commit correcto. |
| Un DOI o el enlace `All versions` abre otro dataset, o responde `409` | Fakenodo emitió el mismo DOI a varios datasets (almacenamiento anterior a la migración `005`). Ejecutar `flask dataset-dois repair --apply` según [Reparar DOI duplicados](#reparar-doi-duplicados) y volver a publicar los datasets afectados. |
| No aparece la cobertura en Codacy | Falta `CODACY_PROJECT_TOKEN` o el job Pytest falló antes de generar `coverage.xml`. |
