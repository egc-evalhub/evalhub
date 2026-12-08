<div style="text-align: center;">
  <img src="https://www.uvlhub.io/static/img/logos/logo-light.svg" alt="Logo">
</div>

# uvlhub.io

Repository of feature models in UVL format integrated with Zenodo and flamapy following Open Science principles - Developed by DiversoLab

## Official documentation

You can consult the official documentation of the project at [docs.uvlhub.io](https://docs.uvlhub.io/)

## Deployments

EvalHub is deployed automatically on [Render](https://render.com) from Docker images published to the
[GitHub Container Registry](https://github.com/egc-evalhub/evalhub/pkgs/container/evalhub). Deployments only
happen from version tags `vX.Y.Z`, and only after the CI gates and the Trivy image scan pass.

| Environment | URL | Deployed from | Image | Database |
|---|---|---|---|---|
| Preproduction | <https://evalhub-pre.onrender.com> | tags `vX.Y.Z` with Y or Z > 0 on `trunk` (e.g. `v2.1.0`) | `ghcr.io/egc-evalhub/evalhub:preproduction` | MariaDB on filess.io (`evalhub_pre`) |
| Production | <https://evalhub-pro.onrender.com> | tags `vX.0.0` on `main` (e.g. `v3.0.0`) | `ghcr.io/egc-evalhub/evalhub:production` | MariaDB on filess.io (`evalhub_pro`) |

Pushes without a tag only run the CI. Render free instances sleep when idle, so the first request after a
while can take up to a minute.

To deploy:

```bash
# Preproduction: tag a commit on trunk
git tag -a v2.2.0 -m "v2.2.0" && git push origin v2.2.0

# Production: merge trunk into main, then tag the delivery
git tag -a v3.0.0 -m "v3.0.0" && git push origin v3.0.0
```

The full pipeline, the tag rules and the setup of Render, GHCR and Codacy are described in
[docs/despliegue/cd-render.md](docs/despliegue/cd-render.md) and in PROP-004 of
[docs/decisiones/registro-decisiones.md](docs/decisiones/registro-decisiones.md).
