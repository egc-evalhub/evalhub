# Fakenodo development feature

Fakenodo implements the small subset of the Zenodo deposition API that EvalHub
uses in development. Its API base is:

```text
/api/deposit/depositions
```

The feature is registered only in `features_dev`. It stores its state in the
JSON file configured by `FAKENODO_STORAGE_PATH`, defaulting to
`instance/fakenodo/depositions.json`, and never reads a Zenodo access token.

## Architecture decision

The original work item accepts either a development feature or a separate
Docker service. The feature form was chosen because it follows UVLHub's modular
architecture, participates in the existing lint and pytest workflows, and does
not add another development container. The API, service, domain model and JSON
repository are kept separate so the package can later move behind its own HTTP
process without changing its public contract.

Issue #13 covers deposition creation, listing, retrieval and deletion. Issue
#14 adds multipart uploads at `POST /<id>/files`. Uploaded files are normalized,
stored below `FAKENODO_FILES_PATH/<deposition-id>/`, and recorded in the JSON
deposition metadata. Repeated names receive a numeric suffix rather than
overwriting an existing file.

Issue #15 adds `POST /<id>/actions/publish`. A draft must contain metadata and
at least one file before it can be published. Its first publication generates
the DOI `10.5281/zenodo.<id>` and uses the first deposition ID as the stable
`conceptrecid` for later versions.

Issue #16 adds `POST /<id>/actions/newversion` and draft metadata updates with
`PUT /<id>`. New versions copy the previous metadata and files, retain their
`conceptrecid`, and link back through `previous_version_id`. Publishing a
metadata-only version preserves its DOI; adding or changing files generates a
DOI from the new deposition ID. Every version exposes the stable concept DOI
as `conceptdoi`.

Issue #17 connects EvalHub to either implementation through configuration. No
account or access token is required for Fakenodo. A local Docker development
environment can select it with:

```dotenv
ZENODO_API_URL=http://localhost:5000/api/deposit/depositions
ZENODO_RECORDS_URL=http://localhost/api/deposit/depositions
ZENODO_CONNECT_TIMEOUT=3.05
ZENODO_READ_TIMEOUT=30
```

`ZENODO_API_URL` is used only for API requests and `ZENODO_RECORDS_URL` builds
the public link shown by EvalHub. `ZENODO_ACCESS_TOKEN` remains optional: when
it is empty or absent, EvalHub does not send an `access_token` parameter.
