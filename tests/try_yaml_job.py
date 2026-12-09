
import json
from collections import deque
from pathlib import Path
from threading import Event
from time import monotonic, sleep

import pytest
import yaml
from fastapi.testclient import TestClient


JOB_PATH = Path(__file__).resolve().parents[1] / "examples" / "test_job.yaml"


def test_yaml_job_completes(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    from src.hilarious import executor, resource_manager, scheduler
    from src.hilarious.models import JobStatus

    site_id = "UML"
    job_input = yaml.safe_load(JOB_PATH.read_text(encoding="utf-8"))
    job_input["required_resources"] = [
        request for request in job_input["required_resources"]
        if request.get("site_id") in (None, site_id)
    ]
    inventory_path = tmp_path / "resources.json"
    inventory_path.write_text(
        json.dumps([
            {
                "resource_id": f"{site_id}-{resource_type}",
                "resource_type": resource_type,
                "site_id": site_id,
                "simulator_id": "test-simulator",
                "total_quantity": quantity,
                "scheduled_quantity": 0,
                "category": "other",
                "available": True,
            }
            for resource_type, quantity in (("cpu_cores", 4), ("solar_panels", 2))
        ]),
        encoding="utf-8",
    )
    monkeypatch.setenv("SITE_ID", site_id)
    monkeypatch.setenv("RESOURCE_FILE", str(inventory_path))
    monkeypatch.delenv("RESOURCES_DIR", raising=False)

    from src.hilarious import server

    execution_started = Event()
    finish_execution = Event()

    def pause_execution(_seconds: int) -> None:
        execution_started.set()
        if not finish_execution.wait(timeout=5):
            raise TimeoutError("Smoke test did not release the running job")

    monkeypatch.setattr(executor, "sleep", pause_execution)
    monkeypatch.setattr(resource_manager, "_manager", resource_manager.ResourceManager(site_id))
    monkeypatch.setattr(server, "job_manager", server.JobManager())
    monkeypatch.setattr(scheduler, "_job_queue", deque())

    with TestClient(server.app) as client:
        submission = client.post(
            "/jobs",
            content=yaml.safe_dump(job_input),
            headers={"Content-Type": "application/x-yaml"},
        )
        submission.raise_for_status()
        assert submission.status_code == 201, submission.text
        job_id = submission.json()["job_id"]
        job_url = f"/jobs/{job_id}"

        def get_job() -> dict:
            response = client.get(job_url)
            response.raise_for_status()
            return response.json()

        assert get_job()["status"] == JobStatus.SUBMITTED.value

        start = client.post(f"{job_url}/start")
        assert start.status_code == 200, start.text
        assert start.json() == {"job_id": job_id, "status": JobStatus.WAITING.value}

        try:
            assert execution_started.wait(timeout=5), get_job()
            running = get_job()
            assert running["status"] == JobStatus.RUNNING.value, running
        finally:
            finish_execution.set()

        deadline = monotonic() + 5
        job_data = get_job()
        while job_data["status"] == JobStatus.RUNNING.value and monotonic() < deadline:
            sleep(0.01)
            job_data = get_job()
        assert job_data["status"] == JobStatus.COMPLETED.value, job_data
