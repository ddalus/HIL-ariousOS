
from . import scheduler
from .models import Job, JobStatus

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

    # Register a job without scheduling it; reject duplicate IDs.
    def submit_job(self, job: Job) -> str:
        if job.job_id in self.jobs:
            raise ValueError("Job ID already exists")

        self.jobs[job.job_id] = job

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
        job = self.get_job(job_id)
        if job is None:
            return False
        if job.status is not JobStatus.SUBMITTED:
            raise ValueError("Only submitted jobs can be scheduled")

        if not self.update_status(job_id, JobStatus.WAITING):
            return False
        scheduler.schedulejob(job)
        return True

    # Return all registered jobs.
    def list_jobs(self) -> list[Job]:
        return list(self.jobs.values())
