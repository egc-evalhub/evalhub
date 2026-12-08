import logging
import mimetypes
import os
from pathlib import Path

import requests
from dotenv import load_dotenv
from flask import Response, jsonify
from splent_framework.services.BaseService import BaseService

from app.features.dataset.models import DataSet, DSMetaData
from app.features.zenodo.repositories import ZenodoRepository

logger = logging.getLogger(__name__)

load_dotenv()

DEFAULT_CONNECT_TIMEOUT = 3.05
DEFAULT_READ_TIMEOUT = 30.0


def get_zenodo_api_url() -> str:
    environment = os.getenv("FLASK_ENV", "development")
    default_url = (
        "https://zenodo.org/api/deposit/depositions"
        if environment == "production"
        else "https://sandbox.zenodo.org/api/deposit/depositions"
    )
    return os.getenv("ZENODO_API_URL", default_url).rstrip("/")


def get_zenodo_records_url() -> str:
    """Return the configurable public-record base, independently of the API URL."""
    environment = os.getenv("FLASK_ENV", "development")
    default_url = "https://zenodo.org/records" if environment == "production" else "https://sandbox.zenodo.org/records"
    return os.getenv("ZENODO_RECORDS_URL", default_url).rstrip("/")


class ZenodoService(BaseService):
    """Client for the subset shared by Zenodo and the local Fakenodo API."""

    def __init__(self):
        super().__init__(ZenodoRepository())
        self.ZENODO_ACCESS_TOKEN = self.get_zenodo_access_token()
        self.ZENODO_API_URL = self.get_zenodo_url()
        self.ZENODO_RECORDS_URL = self.get_zenodo_records_url()
        self.headers = {"Content-Type": "application/json"}
        self.params = {"access_token": self.ZENODO_ACCESS_TOKEN} if self.ZENODO_ACCESS_TOKEN else {}
        self.timeout = (
            float(os.getenv("ZENODO_CONNECT_TIMEOUT", DEFAULT_CONNECT_TIMEOUT)),
            float(os.getenv("ZENODO_READ_TIMEOUT", DEFAULT_READ_TIMEOUT)),
        )

    def get_zenodo_url(self) -> str:
        return get_zenodo_api_url()

    def get_zenodo_records_url(self) -> str:
        return get_zenodo_records_url()

    def get_zenodo_access_token(self) -> str | None:
        token = os.getenv("ZENODO_ACCESS_TOKEN")
        return token.strip() if token and token.strip() else None

    def get_record_url(self, deposition_id: int) -> str:
        return f"{self.ZENODO_RECORDS_URL}/{deposition_id}"

    @staticmethod
    def _error_details(response) -> object:
        try:
            return response.json()
        except (TypeError, ValueError):
            return getattr(response, "text", "")

    def test_connection(self) -> bool:
        response = requests.get(
            self.ZENODO_API_URL,
            params=self.params,
            headers=self.headers,
            timeout=self.timeout,
        )
        return response.status_code == 200

    def test_full_connection(self) -> Response:
        """Create, upload to and delete a temporary deposition."""
        success = True
        messages = []
        working_dir = Path(os.getenv("WORKING_DIR", ""))
        file_path = working_dir / "test_file.txt"
        file_path.write_text("This is a test file with some content.")

        try:
            data = {
                "metadata": {
                    "title": "Test Deposition",
                    "upload_type": "dataset",
                    "description": "This is a test deposition created via Zenodo API",
                    "creators": [{"name": "John Doe"}],
                }
            }
            response = requests.post(
                self.ZENODO_API_URL,
                json=data,
                params=self.params,
                headers=self.headers,
                timeout=self.timeout,
            )
            if response.status_code != 201:
                return jsonify(
                    {
                        "success": False,
                        "messages": [
                            f"Failed to create test deposition on Zenodo. Response code: {response.status_code}"
                        ],
                    }
                )

            deposition_id = response.json()["id"]
            try:
                self.upload_file(deposition_id, file_path)
            except Exception as exc:
                messages.append(f"Failed to upload test file to Zenodo: {exc}")
                success = False

            response = requests.delete(
                f"{self.ZENODO_API_URL}/{deposition_id}",
                params=self.params,
                timeout=self.timeout,
            )
            if response.status_code != 204:
                messages.append(f"Failed to delete test deposition from Zenodo. Response code: {response.status_code}")
                success = False
        finally:
            file_path.unlink(missing_ok=True)

        return jsonify({"success": success, "messages": messages})

    def get_all_depositions(self) -> list[dict]:
        response = requests.get(
            self.ZENODO_API_URL,
            params=self.params,
            headers=self.headers,
            timeout=self.timeout,
        )
        if response.status_code != 200:
            raise Exception("Failed to get depositions")
        return response.json()

    def create_new_deposition(self, dataset: DataSet) -> dict:
        logger.info("Dataset sending to the configured deposition service...")
        metadata = self.deposition_metadata(dataset.ds_meta_data)
        response = requests.post(
            self.ZENODO_API_URL,
            params=self.params,
            json={"metadata": metadata},
            headers=self.headers,
            timeout=self.timeout,
        )
        if response.status_code != 201:
            raise Exception(
                f"Failed to create deposition (HTTP {response.status_code}). "
                f"Error details: {self._error_details(response)}"
            )
        return response.json()

    @staticmethod
    def deposition_metadata(ds_meta_data: DSMetaData) -> dict:
        publication_type = ds_meta_data.publication_type.value
        return {
            "title": ds_meta_data.title,
            "upload_type": "dataset" if publication_type == "none" else "publication",
            **({"publication_type": publication_type} if publication_type != "none" else {}),
            "description": ds_meta_data.description,
            "creators": [
                {
                    "name": author.name,
                    **({"affiliation": author.affiliation} if author.affiliation else {}),
                    **({"orcid": author.orcid} if author.orcid else {}),
                }
                for author in ds_meta_data.authors
            ],
            "keywords": (["evalhub"] if not ds_meta_data.tags else ds_meta_data.tags.split(", ") + ["evalhub"]),
            "access_right": "open",
            "license": "CC-BY-4.0",
        }

    def upload_file(
        self,
        deposition_id: int,
        file_path: str | os.PathLike,
        filename: str | None = None,
        content_type: str | None = None,
    ) -> dict:
        """Upload any dataset file without depending on ``FeatureModel``."""
        path = Path(file_path)
        upload_name = filename or path.name
        media_type = content_type or mimetypes.guess_type(upload_name)[0]
        publish_url = f"{self.ZENODO_API_URL}/{deposition_id}/files"

        with path.open("rb") as file:
            file_part = (upload_name, file, media_type) if media_type else (upload_name, file)
            response = requests.post(
                publish_url,
                params=self.params,
                data={"name": upload_name},
                files={"file": file_part},
                timeout=self.timeout,
            )
        if response.status_code != 201:
            raise Exception(
                f"Failed to upload file (HTTP {response.status_code}). "
                f"Error details: {self._error_details(response)}"
            )
        return response.json()

    def publish_deposition(self, deposition_id: int) -> dict:
        publish_url = f"{self.ZENODO_API_URL}/{deposition_id}/actions/publish"
        response = requests.post(
            publish_url,
            params=self.params,
            headers=self.headers,
            timeout=self.timeout,
        )
        if response.status_code != 202:
            raise Exception(
                f"Failed to publish deposition (HTTP {response.status_code}). "
                f"Error details: {self._error_details(response)}"
            )
        return response.json()

    def get_deposition(self, deposition_id: int) -> dict:
        deposition_url = f"{self.ZENODO_API_URL}/{deposition_id}"
        response = requests.get(
            deposition_url,
            params=self.params,
            headers=self.headers,
            timeout=self.timeout,
        )
        if response.status_code != 200:
            raise Exception("Failed to get deposition")
        return response.json()

    def get_doi(self, deposition_id: int) -> str | None:
        return self.get_deposition(deposition_id).get("doi")

    def new_version(self, deposition_id: int) -> int:
        response = requests.post(
            f"{self.ZENODO_API_URL}/{deposition_id}/actions/newversion",
            params=self.params,
            headers=self.headers,
            timeout=self.timeout,
        )
        if response.status_code != 201:
            raise Exception(
                f"Failed to create a new version of deposition {deposition_id} (HTTP {response.status_code}). "
                f"Error details: {self._error_details(response)}"
            )
        body = response.json()
        latest_draft = body.get("links", {}).get("latest_draft")
        if latest_draft:
            return int(latest_draft.rstrip("/").rsplit("/", 1)[-1])
        if body.get("id") is not None and body["id"] != deposition_id:
            return int(body["id"])
        raise Exception(f"The new version of deposition {deposition_id} has no draft id")

    def update_metadata(self, deposition_id: int, metadata: dict) -> dict:
        response = requests.put(
            f"{self.ZENODO_API_URL}/{deposition_id}",
            params=self.params,
            json={"metadata": metadata},
            headers=self.headers,
            timeout=self.timeout,
        )
        if response.status_code != 200:
            raise Exception(
                f"Failed to update the metadata of deposition {deposition_id} (HTTP {response.status_code}). "
                f"Error details: {self._error_details(response)}"
            )
        return response.json()

    def delete_file(self, deposition_id: int, file_id: str) -> None:
        response = requests.delete(
            f"{self.ZENODO_API_URL}/{deposition_id}/files/{file_id}",
            params=self.params,
            timeout=self.timeout,
        )
        if response.status_code != 204:
            raise Exception(
                f"Failed to delete file {file_id} of deposition {deposition_id} (HTTP {response.status_code}). "
                f"Error details: {self._error_details(response)}"
            )
