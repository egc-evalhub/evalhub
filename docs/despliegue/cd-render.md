# Entrega y despliegue continuos (GHCR y Render)

Guía de configuración del workflow `.github/workflows/CD_deploy.yml` («Delivery and Deployment»). La decisión que lo respalda es PROP-004 en `docs/decisiones/registro-decisiones.md`.

## Visión general

```mermaid
flowchart LR
    push[Push a trunk, main o etiqueta vX.Y.Z] --> gate
    subgraph gate[Puerta de CI]
        lint[Lint]
        pytest[Pytest + cobertura a Codacy]
        sel[Selenium, solo main]
        flow[Flujo de ramas, solo main]
    end
    gate -->|todo correcto| build[Construir imagen]
    gate -->|algún fallo| stop[Pipeline detenido]
    build --> scan[Trivy: análisis de la imagen]
    scan -->|CRÍTICA con corrección| stop
    scan -->|sin bloqueos| hub[Publicar en GHCR]
    hub -->|trunk| pre[Render preproducción]
    hub -->|main| pro[Render producción]
    hub -->|vX.Y.Z| fin[Sin despliegue]
```

Si cualquier comprobación falla, no se publica imagen ni se despliega. Así se bloquea un cambio defectuoso sin necesidad de Pull Requests (DEC-003).

## Reglas por rama

| Evento | Puerta | Etiquetas en GHCR | Despliegue |
|---|---|---|---|
| Push a `trunk` | Lint y Pytest | `trunk`, `sha-<commit>` | Preproducción |
| Push a `main` | Lint, Pytest, Selenium y flujo de ramas | `latest`, `sha-<commit>` | Producción |
| Etiqueta `vX.Y.Z` | Lint y Pytest | `X.Y.Z`, `X.Y`, `sha-<commit>` | Ninguno |
| Ejecución manual (`workflow_dispatch`) | Según la rama elegida | Según la rama elegida | Según la rama elegida |

- `sha-<commit>` son los 7 primeros caracteres del commit. Render despliega siempre esta etiqueta, que no cambia, para ejecutar exactamente la imagen analizada.
- Una etiqueta de versión no mueve `latest`: esa etiqueta corresponde a lo que `main` desplegó en producción.
- Dos ejecuciones sobre la misma rama se ponen en cola; un despliegue nunca se cancela a medias.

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

Render descarga la imagen sin credenciales, así que el paquete debe ser **público**. Esto se configura una sola vez, después de la primera ejecución correcta sobre `trunk`:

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

Crear los servicios **después** de que el paso 1 haya publicado la primera imagen y el paquete sea público. Si el servicio de preproducción existe antes que la imagen, el primer deploy hook fallará; basta con volver a ejecutar el workflow una vez publicada.

Crear dos Web Services con **New → Web Service → Deploy an existing image**:

| Servicio | Imagen |
|---|---|
| Preproducción | `ghcr.io/egc-evalhub/evalhub:trunk` |
| Producción | `ghcr.io/egc-evalhub/evalhub:latest` |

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
| El análisis de la imagen bloquea el pipeline | Una dependencia o la imagen base tiene una vulnerabilidad CRÍTICA corregida en una versión posterior. Actualizarla y volver a hacer push. |
| No aparece la cobertura en Codacy | Falta `CODACY_PROJECT_TOKEN` o el job Pytest falló antes de generar `coverage.xml`. |
