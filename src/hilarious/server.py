
from os import getenv

import yaml

from fastapi import FastAPI, Body, HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field, ValidationError

from .models import DEFAULT_SIMULATED_TIME, Job, JobStatus, ResourceRequest
from .job_manager import JobManager
from .resource_manager import ResourceManager, set_manager


# creates server and job/resource managers
app = FastAPI(title="HIL-ariousOS Home Server")
job_manager = JobManager()
site_id = getenv("SITE_ID")
if not site_id:
    raise RuntimeError("SITE_ID is not configured")
resource_manager = ResourceManager(site_id)
set_manager(resource_manager)



class ResourceInput(BaseModel):
    resource_type: str = Field(min_length=1)
    quantity: int = Field(default=1, ge=1)
    site_id: str | None = None


# descibes incoming experments
class JobInput(BaseModel):
    name: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    required_resources: list[ResourceInput] = Field(min_length=1)
    simulated_time: int = Field(default=DEFAULT_SIMULATED_TIME, ge=0, strict=True)


# checks server is running
@app.get("/")
def home():
    return {"message": "HIL-ariousOS Home Server online"}


@app.get("/site_id")
def get_id():
    return {"site_id": resource_manager.site_id}


# lists all submited jobs
@app.get("/jobs")
def list_jobs():
    return jsonable_encoder(job_manager.list_jobs())


# find one job by uuid
@app.get("/jobs/{job_id}")
def get_job(job_id: str):
    job = job_manager.get_job(job_id)

    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Job not found"
        )

    return jsonable_encoder(job)


@app.post("/jobs/{job_id}/start")
def start_job(job_id: str):
    if not job_manager.update_status(job_id, JobStatus.RUNNING):
        raise HTTPException(status_code=404, detail="Job not found")

    return {"job_id": job_id, "status": JobStatus.RUNNING.value}


# submit yaml
@app.post("/jobs", status_code=201)
def submit_job(
    raw_yaml: str = Body(..., media_type="application/x-yaml")
):
    try:
        data = yaml.safe_load(raw_yaml)
        submission = JobInput.model_validate(data)

    except (yaml.YAMLError, ValidationError) as error:
        raise HTTPException(
            status_code=422,
            detail=str(error)
        ) from error


    resources = [
        ResourceRequest(
            resource_type=item.resource_type,
            quantity=item.quantity,
            site_id=item.site_id
        )
        for item in submission.required_resources
    ]

    # makes a job with uuid auto gen
    job = Job(
        name=submission.name,
        user_id=submission.user_id,
        required_resources=resources,
        simulated_time=submission.simulated_time,
    )

    # Store the job
    job_manager.submit_job(job)

    return {
        "job_id": job.job_id,
        "name": job.name,
        "status": job.status.value
    }

