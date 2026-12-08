
from src.hilarious.models import Job, ResourceRequest

job1 = Job(
    name="solar-grid-test",
    user_id="researcher01",
    required_resources=[
        ResourceRequest(
            resource_type="cpu_cores",
            quantity=4
        ),
        ResourceRequest(
            resource_type="solar_panels",
            quantity=2,
            site_id="UML"
        ),
        ResourceRequest(
            resource_type="recloser",
            quantity=1,
            site_id="NYU"
        )
    ]
)

print("Job ID:", job1.job_id)
print("Job Name:", job1.name)
print("Status:", job1.status.value)

for resource in job1.required_resources:
    print(
        resource.resource_type,
        resource.quantity,
        resource.site_id
    )
