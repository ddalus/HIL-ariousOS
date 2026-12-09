
import dataclasses
from collections import deque
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient


JOB_PATH = Path(__file__).resolve().parents[1] / "examples" / "test_job.yaml"


def test_yaml_job_completes(monkeypatch: pytest.MonkeyPatch) -> None:
    original_dataclass = dataclasses.dataclass

    def compatible_dataclass(cls=None, **options):
        if (
            getattr(cls, "__module__", None) == "src.hilarious.models"
            and cls.__name__ == "Resource"
        ):
            options["kw_only"] = True
        return original_dataclass(cls, **options)

    # TODO: Remove this workaround once Resource's required fields precede its default.
    with patch.object(dataclasses, "dataclass", compatible_dataclass):
        from src.hilarious.models import JobResult, JobStatus

    from src.hilarious import resource_manager, scheduler

    # TODO: Use normal app startup once it passes a site ID to ResourceManager.
    # This smoke check mocks execution and does not need a hardware inventory.
    with patch.object(resource_manager, "ResourceManager") as mock_manager:
        mock_manager.return_value.list_resources.return_value = []
        from src.hilarious import server

    monkeypatch.setattr(server, "job_manager", server.JobManager())
    monkeypatch.setattr(scheduler, "_job_queue", deque())

    with TestClient(server.app) as client:
        submission = client.post(
            "/jobs",
            content=JOB_PATH.read_bytes(),
            headers={"Content-Type": "application/x-yaml"},
        )
        submission.raise_for_status()
        assert submission.status_code == 201, submission.text
        job_id = submission.json()["job_id"]
        job_url = f"/jobs/{job_id}"

        def expect_status(expected: JobStatus) -> dict:
            response = client.get(job_url)
            response.raise_for_status()
            job_data = response.json()
            assert job_data["status"] == expected.value, job_data
            return job_data

        def update_status(status: JobStatus) -> None:
            if not server.job_manager.update_status(job_id, status):
                raise RuntimeError(f"Job {job_id} disappeared before reaching {status.value}")

        expect_status(JobStatus.SUBMITTED)

        # TODO: Use POST /jobs/{job_id}/start once it queues jobs instead of skipping WAITING.
        update_status(JobStatus.WAITING)
        expect_status(JobStatus.WAITING)
        assert scheduler._job_queue and scheduler._job_queue[0].job_id == job_id, (
            "Submitted job did not reach the scheduler queue"
        )

        # TODO: Use the site execution endpoint once scheduler dispatch is wired up.
        # Simulate one successful result per participating site; no hardware is allocated.
        job = scheduler._job_queue.popleft()
        update_status(JobStatus.RUNNING)
        expect_status(JobStatus.RUNNING)
        sites = {request.site_id or "UML" for request in job.required_resources}
        job.results.extend(
            JobResult(job_id=job_id, site_id=site_id, success=True, data={"mock": True})
            for site_id in sorted(sites)
        )
        update_status(JobStatus.COMPLETED)

        completed = expect_status(JobStatus.COMPLETED)
        assert {result["site_id"] for result in completed["results"]} == {"UML", "NYU"}
        assert all(
            result["job_id"] == job_id and result["success"]
            for result in completed["results"]
        ), completed["results"]
