
from os import getenv

import yaml

from fastapi import FastAPI, Body, HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field, ValidationError

from .models import Job, ResourceRequest
from .job_manager import JobManager


# creates server and job mangaer
app = FastAPI(title="HIL-ariousOS Home Server")
manager = JobManager()


class ResourceInput(BaseModel):
    resource_type: str = Field(min_length=1)
    quantity: int = Field(default=1, ge=1)
    site_id: str | None = None


# descibes incoming experments
class JobInput(BaseModel):
    name: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    required_resources: list[ResourceInput] = Field(min_length=1)


# checks server is running
@app.get("/")
def home():
    return {"message": "HIL-ariousOS Home Server online"}


@app.get("/site_id")
def get_id():
    site_id = getenv("SITE_ID")
    if not site_id:
        raise HTTPException(status_code=503, detail="Server site ID is not configured")

    return {"site_id": site_id}


# lists all submited jobs
@app.get("/jobs")
def list_jobs():
    return jsonable_encoder(manager.list_jobs())


# find one job by uuid
@app.get("/jobs/{job_id}")
def get_job(job_id: str):
    job = manager.get_job(job_id)

    if job is None:
        raise HTTPException(
            status_code=404,
            detail="Job not found"
        )

    return jsonable_encoder(job)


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
        required_resources=resources
    )

    # Store the job
    manager.submit_job(job)

    return {
        "job_id": job.job_id,
        "name": job.name,
        "status": job.status.value
    }
