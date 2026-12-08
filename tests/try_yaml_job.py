
from src.hilarious.job_loader import load_job_from_yaml
from src.hilarious.job_manager import JobManager

manager = JobManager()

job = load_job_from_yaml("examples/test_job.yaml")

job_id = manager.submit_job(job)

print("Job submitted successfully!")
print("Job ID:", job_id)
print("Name:", job.name)
print("User:", job.user_id)
print("Status:", job.status.value)

print("\nRequired resources:")

for resource in job.required_resources:
    print(
        f"  {resource.resource_type}: "
        f"{resource.quantity} at "
        f"{resource.site_id or 'any site'}"
    )

print("\nTotal jobs:", len(manager.list_jobs()))
