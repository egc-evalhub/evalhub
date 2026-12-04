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

Version creation remains outside these tasks.
