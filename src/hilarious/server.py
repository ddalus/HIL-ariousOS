import json
from asyncio import to_thread
from contextlib import asynccontextmanager
from http.client import HTTPException as HTTPClientError
from logging import getLogger
from os import getenv
from threading import Event, Thread
from urllib.request import Request, urlopen

import yaml

from fastapi import FastAPI, Body, HTTPException, Depends
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field, ValidationError

from . import scheduler
from .models import DEFAULT_SIMULATED_TIME, Job, JobStatus, Resource, ResourceRequest
from .job_manager import JobManager
from .resource_manager import ReservationError, ResourceManager, set_manager
from .auth import authenticate_user

_logger = getLogger(__name__)


def _register_with_directory(site_id: str) -> None:
    directory_url = getenv("DIRECTORY_URL")
    site_url = getenv("SITE_URL")
    if directory_url and site_url:
        try:
            request = Request(
                f"{directory_url.rstrip('/')}/register",
                data=json.dumps({"site_id": site_id, "base_url": site_url}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(request, timeout=5):
                return
        except (OSError, HTTPClientError, ValueError):
            pass

    _logger.warning(
        "error: unable to register with directory server %s. Jobs must be local-only",
        directory_url or "(DIRECTORY_URL not set)",
    )


# Non-blocking polling for scheduler queue, and registers this server w/ the directory
@asynccontextmanager
async def lifespan(_app: FastAPI):
    await to_thread(_register_with_directory, resource_manager.site_id)
    stop = Event()
    worker = Thread(target=scheduler.poll_queue, args=(stop,), name="scheduler")
    worker.start()
    try:
        yield
    finally:
        stop.set()
        await to_thread(worker.join)


# creates server and job/resource managers
# Lifespan is a handler that runs at the beginning or end of applicaiton lifecycle
# i.e. startup and shutdown. Is from Starlette
app = FastAPI(title="HIL-ariousOS Home Server", lifespan=lifespan)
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


class RemoteReservationInput(BaseModel):
    resource_id: str = Field(min_length=1)
    quantity: int = Field(ge=1, strict=True)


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


@app.get("/resources")
def list_resources():
    return jsonable_encoder([
        resource for resource in resource_manager.list_resources()
        if resource.site_id == resource_manager.site_id
    ])


# lists all submited jobs
@app.get("/jobs")
def list_jobs():
    return jsonable_encoder(job_manager.list_jobs())

# Get the current job queue for this server
@app.get("/queue")
def list_queue():
    queue_snapshot = scheduler._job_queue.copy()
    waiting_jobs = {
        job.job_id: job
        for job in job_manager.list_jobs()
        if job.status is JobStatus.WAITING
    }
    return jsonable_encoder([
        waiting_jobs[job.job_id]
        for job in queue_snapshot
        if job.job_id in waiting_jobs
    ])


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


# Queue the job for the scheduler; execution has not started yet.
@app.post("/jobs/{job_id}/start")
def start_job(
    job_id: str,
    authenticated_user_id: str | None = Depends(authenticate_user)
):
    job = job_manager.get_job(job_id)

    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")

    if (
        authenticated_user_id is not None
        and job.user_id != authenticated_user_id
    ):
        raise HTTPException(
            status_code=403,
            detail="Cannot start another user's job"
        )

    try:
        scheduled = job_manager.schedule_job(job_id)
    except ValueError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    if not scheduled:
        raise HTTPException(status_code=404, detail="Job not found")

    return {"job_id": job_id, "status": JobStatus.WAITING.value}


def _get_local_resource(resource_id: str) -> Resource:
    resource = next(
        (
            item for item in resource_manager.list_resources()
            if item.resource_id == resource_id
            and item.site_id == resource_manager.site_id
        ),
        None,
    )
    if resource is None:
        raise HTTPException(status_code=404, detail="Local resource not found")
    return resource


@app.post("/jobs/{job_id}/reserve_remote")
def reserve_remote(job_id: str, reservation: RemoteReservationInput):
    resource = _get_local_resource(reservation.resource_id)
    try:
        resource_manager.reserve(resource, reservation.quantity, job_id=job_id)
    except ReservationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    return jsonable_encoder(resource)


@app.post("/jobs/{job_id}/release_remote")
def release_remote(job_id: str, reservation: RemoteReservationInput):
    resource = _get_local_resource(reservation.resource_id)
    try:
        resource_manager.release(resource, reservation.quantity, job_id=job_id)
    except ReservationError as error:
        raise HTTPException(status_code=409, detail=str(error)) from error

    return jsonable_encoder(resource)


# submit yaml
@app.post("/jobs", status_code=201)
def submit_job(
    raw_yaml: str = Body(..., media_type="application/x-yaml"),
    authenticated_user_id: str | None = Depends(authenticate_user)
):

    try:
        data = yaml.safe_load(raw_yaml)
        submission = JobInput.model_validate(data)

    except (yaml.YAMLError, ValidationError) as error:
        raise HTTPException(
            status_code=422,
            detail=str(error)
        ) from error

    if (
        authenticated_user_id is not None
        and submission.user_id != authenticated_user_id
    ):
        raise HTTPException(
            status_code=403,
            detail="Cannot submit a job for another user"
        )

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
