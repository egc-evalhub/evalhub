from locust import HttpUser, TaskSet, between, task
from splent_framework.environment.host import get_host_for_locust_testing

# Never a real token: these tasks must only ever reach the rejection branches.
FORGED_AUTHORIZATION = "Bearer locust-forged-token"

# 403 when WEBHOOK_TOKEN is configured and the header does not match it, 503
# when the endpoint has no token configured at all. Both refuse the deploy.
REJECTED_STATUSES = {403, 503}


class WebhookBehavior(TaskSet):
    """Unauthorized traffic against the deploy webhook.

    The webhook has no UI and a successful call restarts the deployment, so the
    only safe load is the one that must be refused: requests with no token or
    with a forged one. This measures the cost of the authorization check under
    load and fails if any of them is ever accepted.
    """

    def expect_rejection(self, response):
        if response.status_code in REJECTED_STATUSES:
            response.success()
        else:
            response.failure(f"Unauthorized deploy request was not rejected: {response.status_code}")

    @task(3)
    def deploy_with_forged_token(self):
        with self.client.post(
            "/webhook/deploy",
            headers={"Authorization": FORGED_AUTHORIZATION},
            name="/webhook/deploy [POST] forged token",
            catch_response=True,
        ) as response:
            self.expect_rejection(response)

    @task(1)
    def deploy_without_token(self):
        with self.client.post(
            "/webhook/deploy",
            name="/webhook/deploy [POST] no token",
            catch_response=True,
        ) as response:
            self.expect_rejection(response)


class WebhookUser(HttpUser):
    tasks = [WebhookBehavior]
    wait_time = between(1, 3)
    host = get_host_for_locust_testing()
