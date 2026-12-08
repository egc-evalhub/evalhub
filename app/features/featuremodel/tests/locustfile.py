import random

from locust import HttpUser, TaskSet, between, task
from splent_framework.environment.host import get_host_for_locust_testing

# Used only if the seeded catalog cannot be discovered through the public API.
FALLBACK_DOIS = ["10.1234/dataset1"]


class FeaturemodelBehavior(TaskSet):
    """Browsing traffic over the feature models.

    The feature's own route, /featuremodel, renders an empty template, so it is
    loaded only occasionally. Feature models are actually browsed on the dataset
    page, which loads every feature model of the dataset with its UVL file and
    renders one row per model, so that is the heavy path here.

    Everything is read-only: no feature model is created or modified.
    """

    def on_start(self):
        self.dois = list(FALLBACK_DOIS)
        self.discover_dois()

    def discover_dois(self):
        """Read the seeded DOIs instead of hardcoding them."""
        response = self.client.get("/api/v1/datasets/", name="/api/v1/datasets/")
        if response.status_code != 200:
            print(f"Dataset API listing failed: {response.status_code}")
            return

        try:
            items = response.json().get("items", [])
        except ValueError:
            print("Dataset API listing did not return JSON")
            return

        dois = [item["doi"].split("/doi/", 1)[1] for item in items if "/doi/" in (item.get("doi") or "")]
        if dois:
            self.dois = dois

    @task(1)
    def index(self):
        response = self.client.get("/featuremodel", name="/featuremodel")
        if response.status_code != 200:
            print(f"Featuremodel index failed: {response.status_code}")

    @task(4)
    def list_feature_models_of_a_dataset(self):
        doi = random.choice(self.dois)
        response = self.client.get(f"/doi/{doi}/", name="/doi/[doi]/ feature models")
        if response.status_code != 200:
            print(f"Feature model list failed: {response.status_code}")


class FeaturemodelUser(HttpUser):
    tasks = [FeaturemodelBehavior]
    wait_time = between(1, 3)
    host = get_host_for_locust_testing()
