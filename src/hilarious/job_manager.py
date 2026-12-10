
from collections.abc import Iterable, Mapping
from threading import Lock

from .models import Job, JobStatus, Resource
from .remote_resource_manager import RemoteResourceManager
from .resource_manager import ResourceManager

# Allowed job state transititons
_ALLOWED_TRANSITIONS = {
    JobStatus.SUBMITTED: (JobStatus.WAITING,),
    JobStatus.WAITING: (JobStatus.RUNNING,),
    JobStatus.RUNNING: (JobStatus.WAITING, JobStatus.COMPLETED, JobStatus.FAILED),
}


class JobManager:
    # Initialize an empty in-memory job registry.
    def __init__(self):
        self.jobs: dict[str, Job] = {}
        self._schedule_lock = Lock()

    # Register and queue a new job; reject duplicate IDs.
    def submit_job(self, job: Job) -> str:
        if job.job_id in self.jobs:
            raise ValueError("Job ID already exists")
        if job.status is not JobStatus.SUBMITTED:
            raise ValueError("New jobs must have submitted status")

        self.jobs[job.job_id] = job
        self.schedule_job(job.job_id)

        return job.job_id

    # Look up a job by ID, returning None if it is missing.
    def get_job(self, job_id: str) -> Job | None:
        return self.jobs.get(job_id)

    # Change only the status; return False if missing and raise on invalid transitions.
    def update_status(
        self, job_id: str, new_status: JobStatus
    ) -> bool:
        job = self.get_job(job_id)

        if job is None:
            return False

        previous_status = job.status
        if (
            not isinstance(previous_status, JobStatus)
            or not isinstance(new_status, JobStatus)
            or new_status not in _ALLOWED_TRANSITIONS.get(previous_status, ())
        ):
            raise ValueError(f"Invalid job status transition: {previous_status} -> {new_status}")

        job.status = new_status
        return True

    # Move a submitted job to WAITING and enqueue it; return False if missing.
    def schedule_job(self, job_id: str) -> bool:
        from . import scheduler

        with self._schedule_lock:
            job = self.get_job(job_id)
            if job is None:
                return False
            if job.status in (JobStatus.WAITING, JobStatus.RUNNING, JobStatus.COMPLETED):
                return True  # Already scheduled if it has these job statuses
            if job.status is not JobStatus.SUBMITTED:
                raise ValueError("Only submitted jobs can be scheduled")

            if not self.update_status(job_id, JobStatus.WAITING):
                return False
            scheduler.schedulejob(job)
            return True

    # Release local and remote resources from a job
    @staticmethod
    def release(
        job_id: str,
        reservations: Iterable[tuple[Resource, int]],
        *,
        local_manager: ResourceManager,
        remote_managers: Mapping[str, RemoteResourceManager],
    ) -> None:
        """Release each reservation at its owning site, even if one release fails."""
        errors: list[Exception] = []
        for resource, quantity in reservations:
            try:
                if resource.site_id == local_manager.site_id:
                    local_manager.release(resource, quantity, job_id=job_id)
                else:
                    remote_managers[resource.site_id].release(resource, quantity, job_id=job_id)
            except Exception as error:
                error.add_note(f"Job {job_id}, resource {resource.site_id}/{resource.resource_id}")
                errors.append(error)
        if errors:
            raise ExceptionGroup(f"Could not release all resources for job {job_id}", errors)

    # Return all registered jobs.
    def list_jobs(self) -> list[Job]:
        return list(self.jobs.values())
