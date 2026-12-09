
from pathlib import Path
import yaml

from .models import DEFAULT_SIMULATED_TIME, Job, ResourceRequest


def load_job_from_yaml(file_path: str | Path) -> Job:

    # reading the yaml file
    with open(file_path, "r", encoding="utf-8") as file:
        data = yaml.safe_load(file)

    # check if it contains a dictioanry
    if not isinstance(data, dict):
        raise ValueError("Job YAML must contain a mapping")

    name = data.get("name")
    user_id = data.get("user_id")
    requested_resources = data.get("required_resources")
    simulated_time = data.get("simulated_time")

    # validating firlds
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Job must have a valid name")

    if not isinstance(user_id, str) or not user_id.strip():
        raise ValueError("Job must have a valid user_id")

    if not isinstance(requested_resources, list) or not requested_resources:
        raise ValueError("Job must request at least one resource")

    if type(simulated_time) is not int or simulated_time < 0:
        raise ValueError("simulated_time must be a non-negative integer")

    resource_requests = []

    for index, resource in enumerate(requested_resources):

        if not isinstance(resource, dict):
            raise ValueError(f"Resource {index} must be a mapping")

        resource_type = resource.get("resource_type")
        quantity = resource.get("quantity", 1)
        site_id = resource.get("site_id")

        if not isinstance(resource_type, str) or not resource_type.strip():
            raise ValueError(f"Resource {index} has an invalid type")

        if type(quantity) is not int or quantity < 1:
            raise ValueError(f"Resource {index} needs a positive quantity")

        if site_id is not None and (
            not isinstance(site_id, str) or not site_id.strip()
        ):
            raise ValueError(f"Resource {index} has an invalid site_id")

        request = ResourceRequest(
            resource_type=resource_type,
            quantity=quantity,
            site_id=site_id
        )

        resource_requests.append(request)

    # makes job obj
    job = Job(
        name=name,
        user_id=user_id,
        required_resources=resource_requests,
        simulated_time=simulated_time,
    )

    return job
