
import json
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
JOB_PATH = ROOT / "examples" / "test_job.yaml"


def test_remote_job_completes_and_releases_resources(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    inventory_path = tmp_path / "nyu_inventory.json"

    inventory_path.write_text(
        json.dumps([{
            "resource_id": "NYU-recloser",
            "resource_type": "recloser",
            "site_id": "NYU",
            "simulator_id": "test-simulator",
            "total_quantity": 1,
            "scheduled_quantity": 0,
            "category": "other",
            "available": True,
        }]),
        encoding="utf-8",
    )

    with monkeypatch.context() as peer:
        peer.setenv("SITE_ID", "NYU")
        peer.setenv("RESOURCE_FILE", str(inventory_path))
        peer.delenv("RESOURCES_DIR", raising=False)

        peer.setattr(
            resource_manager,
            "_manager",
            resource_manager._manager,
        )

        peer_app = run_path(
            str(ROOT / "src" / "hilarious" / "server.py"),
            run_name="src.hilarious._nyu_test_server",
        )["app"]

    execution_started = Event()
    finish_execution = Event()

    def pause_execution(_seconds: int) -> None:
        execution_started.set()

        if not finish_execution.wait(timeout=5):
            raise TimeoutError(
                "Smoke test did not release the running job"
            )

    monkeypatch.setattr(executor, "sleep", pause_execution)
    monkeypatch.setattr(directory, "sites", {})
    monkeypatch.setenv("DIRECTORY_URL", "http://directory.test")
    monkeypatch.delenv("REMOTE_SITE_URLS", raising=False)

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
            timeout: int,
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

        def remote_reserved_quantity() -> int:
            response = remote.get("/resources")

            assert response.status_code == 200, response.text

            resource, = response.json()

            assert resource["resource_id"] == "NYU-recloser"

            return resource["scheduled_quantity"]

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

            submission = origin.post(
                "/jobs",
                content=JOB_PATH.read_bytes(),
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

            # JobManager automatically queues submitted jobs.
            # Wait for execution rather than expecting SUBMITTED.
            try:
                assert execution_started.wait(timeout=5), get_job()

                assert (
                    get_job()["status"]
                    == JobStatus.RUNNING.value
                )

                # Remote site has reserved resources,
                # but does not own the originating job.
                assert remote.get(job_url).status_code == 404
                assert remote_reserved_quantity() == 1

            finally:
                finish_execution.set()

            # Wait for completion and resource cleanup.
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

            assert remote_reserved_quantity() == 0
