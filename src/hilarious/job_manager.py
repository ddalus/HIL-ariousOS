
from . import scheduler
from .models import Job, JobStatus

# Allowed job state transititons
_ALLOWED_TRANSITIONS = {
    JobStatus.SUBMITTED: (JobStatus.WAITING,),
    JobStatus.WAITING: (JobStatus.RUNNING,),
    JobStatus.RUNNING: (JobStatus.WAITING, JobStatus.COMPLETED, JobStatus.FAILED),
}


class JobManager:
    def __init__(self):
        # dictionary to store all jobs
        self.jobs: dict[str, Job] = {}

    def submit_job(self, job: Job) -> str:
        # stops dupe jobs
        if job.job_id in self.jobs:
            raise ValueError("Job ID already exists")

        # store job using uuid
        self.jobs[job.job_id] = job

        return job.job_id

    def get_job(self, job_id: str) -> Job | None:
        # return job none if not fgind 
        return self.jobs.get(job_id)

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
        if previous_status is JobStatus.SUBMITTED and new_status is JobStatus.WAITING:
            self.schedule_job(job_id)
        return True

    def schedule_job(self, job_id: str) -> None:
        job = self.get_job(job_id)
        if job is None:
            raise ValueError(f"Job {job_id} not found")
        scheduler.schedulejob(job)

    def list_jobs(self) -> list[Job]:
        # returns all the store jobs
        return list(self.jobs.values())
