# Fakenodo feature

Fakenodo implements the small subset of the Zenodo deposition API that EvalHub
uses in development and preproduction. Its API base is:

```text
/api/deposit/depositions
```

The feature is registered in `features_dev` and `features_prod`. Its state
(depositions and the id counter that builds every DOI) is stored according to
`FAKENODO_STORAGE_BACKEND`:

- `database` (default whenever the application has a database): one row of the
  `fakenodo_state` table in EvalHub's own database (migration `005`). Every
  operation locks that row, so ids are never handed out twice. The first time
  the row is created, the counter starts above every `deposition_id` and every
  `10.5281/zenodo.N` DOI already stored in EvalHub's tables, and the legacy JSON
  file at `FAKENODO_STORAGE_PATH` is imported if it exists.
- `json`: the file configured by `FAKENODO_STORAGE_PATH`, defaulting to
  `instance/fakenodo/depositions.json`. Unit tests and a standalone Fakenodo
  use it.

The JSON file must not be used where the disk does not outlive the database.
Render wipes the container's disk on every deploy while MariaDB keeps the
datasets: Fakenodo then restarted at id 1 and issued DOIs and concept DOIs that
older datasets already held, so `All versions` could open another dataset.
Uploaded bytes are still written below `FAKENODO_FILES_PATH`; Fakenodo never
serves them, so a new version of a deposition whose files folder was wiped
copies only the file metadata.

Development remains available without credentials. Production requires the
shared `ZENODO_ACCESS_TOKEN` (or `FAKENODO_ACCESS_TOKEN`) on every request and
returns `401` for a missing or invalid token. If production authentication is
enabled without configuring a server token, the API fails closed with `503`.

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
the public link shown by EvalHub. `ZENODO_ACCESS_TOKEN` remains optional in
development; it is mandatory when Fakenodo is exposed in production.
