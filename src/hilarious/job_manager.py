
from .models import Job, JobStatus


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

        job.status = new_status
        return True

    def list_jobs(self) -> list[Job]:
        # returns all the store jobs
        return list(self.jobs.values())
