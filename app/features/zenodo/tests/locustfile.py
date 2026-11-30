from locust import HttpUser, TaskSet, between, task
from splent_framework.environment.host import get_host_for_locust_testing


class ZenodoBehavior(TaskSet):
    """Traffic over the zenodo feature page.

    GET /zenodo/test is deliberately excluded: every call creates and deletes a
    test deposition on the real Zenodo API, so load testing it would load an
    external service instead of this application.
    """

    @task
    def index(self):
        response = self.client.get("/zenodo", name="/zenodo")
        if response.status_code != 200:
            print(f"Zenodo index failed: {response.status_code}")


class ZenodoUser(HttpUser):
    tasks = [ZenodoBehavior]
    wait_time = between(1, 3)
    host = get_host_for_locust_testing()
