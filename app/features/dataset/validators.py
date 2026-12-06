import json
from typing import MutableMapping

REQUIRED_JSONL_FIELDS = frozenset({"id", "input", "expected_output"})


def _identifier_key(identifier) -> str:
    """Return a stable key for any JSON-compatible identifier value."""
    return json.dumps(identifier, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _field_type_error(record: dict, field: str) -> str | None:
    value = record[field]
    if field == "id":
        if isinstance(value, bool) or not isinstance(value, (str, int)):
            return "field 'id' must be a string or integer"
        return None

    if field == "expected_output":
        if isinstance(value, str):
            return None
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            return None
        return "field 'expected_output' must be a string or list of strings"

    if not isinstance(value, str):
        return f"field '{field}' must be a string"
    return None


def validate_jsonl(
    content: bytes,
    filename: str,
    seen_ids: MutableMapping[str, tuple[str, int]] | None = None,
) -> list[str]:
    """Validate one JSONL file and return errors annotated with file and line.

    ``seen_ids`` can be shared across calls to detect duplicate identifiers in
    a multi-file upload. Additional fields are deliberately accepted.
    """
    errors: list[str] = []
    identifiers = seen_ids if seen_ids is not None else {}

    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        return [f"{filename}: invalid UTF-8 encoding at byte {exc.start}"]

    if not text:
        return [f"{filename}: file is empty"]

    for line_number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            errors.append(f"{filename}: line {line_number}: empty lines are not allowed")
            continue

        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            errors.append(f"{filename}: line {line_number}: invalid JSON ({exc.msg})")
            continue

        if not isinstance(record, dict):
            errors.append(f"{filename}: line {line_number}: each line must contain a JSON object")
            continue

        missing_fields = sorted(REQUIRED_JSONL_FIELDS.difference(record))
        if missing_fields:
            errors.append(f"{filename}: line {line_number}: missing required fields: {', '.join(missing_fields)}")
            continue

        type_errors = [
            error for field in sorted(REQUIRED_JSONL_FIELDS) if (error := _field_type_error(record, field)) is not None
        ]
        if type_errors:
            errors.extend(f"{filename}: line {line_number}: {error}" for error in type_errors)
            continue

        identifier = _identifier_key(record["id"])
        if identifier in identifiers:
            first_filename, first_line = identifiers[identifier]
            errors.append(
                f"{filename}: line {line_number}: duplicate id {record['id']!r} "
                f"(first seen in {first_filename} at line {first_line})"
            )
            continue

        identifiers[identifier] = (filename, line_number)

    return errors
