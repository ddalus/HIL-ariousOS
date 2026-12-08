# used ai for this file for teting my job manger


from src.hilarious.models import Job, JobStatus, ResourceRequest
from src.hilarious.job_manager import JobManager

manager = JobManager()

job1 = Job(
    name="solar-grid-test",
    user_id="researcher01",
    required_resources=[
        ResourceRequest("solar_panels", 2, "UML"),
        ResourceRequest("recloser", 1, "NYU")
    ]
)

# Submit the job
manager.submit_job(job1)

print("Submitted job:", job1.job_id)

# Retrieve the job
found_job = manager.get_job(job1.job_id)

print("Job name:", found_job.name)
print("Initial status:", found_job.status.value)

# Update the job status
manager.update_status(job1.job_id, JobStatus.RUNNING)

print("Updated status:", found_job.status.value)

# Display number of stored jobs
print("Total jobs:", len(manager.list_jobs()))
