
import json
from contextlib import closing
from io import BytesIO
from pathlib import Path
from runpy import run_path
from time import monotonic, sleep
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import Request

import pytest
from fastapi.testclient import TestClient

from src.hilarious import directory, remote_resource_manager, resource_manager
from src.hilarious.models import JobStatus
from .try_yaml_job import site_client

ROOT = Path(__file__).resolve().parents[1]


def test_distributed_execution_runs_at_remote_site_and_releases(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path
):
    """The coordinator collects one local result and one remote HTTP result."""

    nyu_inventory = tmp_path / "nyu.json"

    nyu_inventory.write_text(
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
        encoding="utf-8"
    )

    with monkeypatch.context() as peer:
        peer.setenv("SITE_ID", "NYU")
        peer.setenv("RESOURCE_FILE", str(nyu_inventory))
        peer.delenv("RESOURCES_DIR", raising=False)

        peer_app = run_path(
            str(ROOT / "src" / "hilarious" / "server.py"),
            run_name="src.hilarious._nyu_distributed_test_server"
        )["app"]

    monkeypatch.setenv("HIL_PEER_TOKEN", "unit-test-peer-secret")
    monkeypatch.setenv("DIRECTORY_URL", "http://directory.test")
    monkeypatch.setattr(directory, "sites", {})

    with (
        TestClient(directory.app) as directory_client,
        closing(TestClient(peer_app)) as remote_client
    ):
        response = directory_client.post(
            "/register",
            json={
                "site_id": "NYU",
                "base_url": "http://nyu.test",
            }
        )

        assert response.status_code == 200, response.text

        clients = {
            "directory.test": directory_client,
            "nyu.test": remote_client
        }

        def local_urlopen(
            request: Request,
            *,
            timeout: float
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
                    body
                )

            return body

        monkeypatch.setattr(
            remote_resource_manager,
            "urlopen",
            local_urlopen
        )

        with site_client(
            monkeypatch,
            tmp_path,
            "UML",
            (("cpu_cores", 1),)
        ) as uml_client:

            submitted = uml_client.post(
                "/jobs",
                content=(
                    ROOT / "examples" / "test_distributed_job.yaml"
                ).read_bytes().replace(
                    b"simulated_time: 1",
                    b"simulated_time: 0"
                ),
                headers={"Content-Type": "application/x-yaml"},
            )

            assert submitted.status_code == 201, submitted.text

            job_id = submitted.json()["job_id"]

            unreserved = remote_client.post(
                f"/jobs/{job_id}/execute_part",
                json={"simulated_time": 0},
                headers={
                    "X-HIL-Peer-Token": "unit-test-peer-secret"
                },
            )

            assert unreserved.status_code == 409, unreserved.text

            assert uml_client.post(
                f"/jobs/{job_id}/start"
            ).status_code == 200

            deadline = monotonic() + 5

            while monotonic() < deadline:
                state = uml_client.get(
                    f"/jobs/{job_id}"
                ).json()

                if state["status"] in (
                    JobStatus.COMPLETED.value,
                    JobStatus.FAILED.value
                ):
                    break

                sleep(0.01)

            assert state["status"] == JobStatus.COMPLETED.value, state
            assert state["execution_mode"] == "distributed"

            results = state["results"]["data"]

            assert {
                part["site_id"] for part in results
            } == {"UML", "NYU"}

            assert all(part["success"] for part in results)

            remote_result = next(
                part for part in results
                if part["site_id"] == "NYU"
            )

            assert remote_result["data"][
                "reserved_resource_ids"
            ] == ["NYU-recloser"]

            nyu_resources = remote_client.get(
                "/resources"
            ).json()

            assert nyu_resources[0]["scheduled_quantity"] == 0

            uml_resources = uml_client.get(
                "/resources"
            ).json()

            assert uml_resources[0]["scheduled_quantity"] == 0


def test_remote_endpoint_rejects_wrong_peer_token(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path
):
    monkeypatch.setenv("HIL_PEER_TOKEN", "test-peer-token")

    with site_client(
        monkeypatch,
        tmp_path,
        "UML",
        (("cpu_cores", 1),)
    ) as client:

        response = client.post(
            "/jobs/unknown/execute_part",
            json={"simulated_time": 0},
            headers={
                "X-HIL-Peer-Token": "wrong-token"
            },
        )

        assert response.status_code == 401
