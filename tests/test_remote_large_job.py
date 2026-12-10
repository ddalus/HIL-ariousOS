
from collections import Counter
from contextlib import closing
from io import BytesIO
from pathlib import Path
from runpy import run_path
from threading import Event
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request

import pytest
import yaml
from fastapi.testclient import TestClient

from src.hilarious import (
    directory,
    executor,
    remote_resource_manager,
    resource_manager,
)
from src.hilarious.models import JobStatus

from .try_yaml_job import site_client


ROOT = Path(__file__).resolve().parents[1]
JOB_PATH = ROOT / "examples" / "test_remote_large_job.yaml"
NYU_INVENTORY = ROOT / "examples" / "resources_nyu.json"


def resource_quantities(
    client: TestClient,
    *,
    free: bool = False,
) -> Counter[str]:

    response = client.get("/resources")
    assert response.status_code == 200, response.text

    quantities: Counter[str] = Counter()

    for resource in response.json():
        scheduled = resource["scheduled_quantity"]

        if free and not resource["available"]:
            continue

        if free:
            quantity = resource["total_quantity"] - scheduled
        else:
            quantity = scheduled

        if quantity:
            quantities[resource["resource_type"]] += quantity

    return quantities


def test_remote_large_job_completes_and_releases_resources(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:

    with monkeypatch.context() as peer:
        peer.setenv("SITE_ID", "NYU")
        peer.setenv("RESOURCE_FILE", str(NYU_INVENTORY))
        peer.delenv("RESOURCES_DIR", raising=False)

        peer.setattr(
            resource_manager,
            "_manager",
            resource_manager._manager,
        )

        peer_app = run_path(
            str(ROOT / "src" / "hilarious" / "server.py"),
            run_name="src.hilarious._nyu_large_test_server",
        )["app"]

    execution_started = Event()
    finish_execution = Event()

    def pause_execution(_seconds: int) -> None:
        execution_started.set()

        if not finish_execution.wait(timeout=10):
            raise TimeoutError(
                "Smoke test did not release the running job"
            )

    monkeypatch.setattr(executor, "sleep", pause_execution)
    monkeypatch.setattr(directory, "sites", {})
    monkeypatch.setenv("DIRECTORY_URL", "http://directory.test")

    job_yaml = JOB_PATH.read_bytes()

    requested = {
        "UML": Counter(),
        "NYU": Counter(),
    }

    for resource in yaml.safe_load(job_yaml)["required_resources"]:
        requested[
            resource["site_id"]
        ][
            resource["resource_type"]
        ] += resource["quantity"]

    # Set up directory and register NYU.
    with (
        TestClient(directory.app) as registry,
        closing(TestClient(peer_app)) as remote,
    ):
        registration = registry.post(
            "/register",
            json={
                "site_id": "NYU",
                "base_url": "http://nyu.test",
            },
        )

        assert registration.status_code == 200, registration.text

        clients = {
            "directory.test": registry,
            "nyu.test": remote,
        }

        def open_test_url(
            request: Request,
            *,
            timeout: float,
        ) -> BytesIO:
            url = urlsplit(request.full_url)

            response = clients[url.netloc].request(
                request.get_method(),
                url.path,
                content=request.data,
                headers=dict(request.header_items()),
            )

            body = BytesIO(response.content)

            if response.is_error:
                raise HTTPError(
                    request.full_url,
                    response.status_code,
                    response.reason_phrase,
                    response.headers,
                    body,
                )

            return body

        monkeypatch.setattr(
            remote_resource_manager,
            "urlopen",
            open_test_url,
        )

        local_inventory = (
            ("cpu_cores", 4),
            ("solar_panels", 2),
        )

        with site_client(
            monkeypatch,
            tmp_path,
            "UML",
            local_inventory,
        ) as origin:

            # Verify enough resources exist before submission.
            for site_id, client in (
                ("UML", origin),
                ("NYU", remote),
            ):
                free = resource_quantities(client, free=True)

                assert requested[site_id] <= free, (
                    site_id,
                    requested[site_id],
                    free,
                )

            submission = origin.post(
                "/jobs",
                content=job_yaml,
                headers={
                    "Content-Type": "application/x-yaml"
                },
            )

            assert submission.status_code == 201, submission.text

            job_id = submission.json()["job_id"]
            job_url = f"/jobs/{job_id}"

            def get_job() -> dict:
                response = origin.get(job_url)

                assert response.status_code == 200, response.text

                return response.json()

            # Submission automatically queues the experiment.
            # Wait for the running state instead of SUBMITTED.
            try:
                assert execution_started.wait(timeout=10), get_job()

                assert (
                    get_job()["status"]
                    == JobStatus.RUNNING.value
                )

                # Check all requested resources were reserved.
                assert (
                    resource_quantities(origin)
                    == requested["UML"]
                )

                assert (
                    resource_quantities(remote)
                    == requested["NYU"]
                )

            finally:
                finish_execution.set()

            # Verify job finishes and all sites release resources.
            deadline = monotonic() + 5
            completed = get_job()

            while (
                completed["status"] != JobStatus.COMPLETED.value
                and monotonic() < deadline
            ):
                sleep(0.01)
                completed = get_job()

            assert (
                completed["status"]
                == JobStatus.COMPLETED.value
            ), completed

            assert not resource_quantities(origin)
            assert not resource_quantities(remote)
