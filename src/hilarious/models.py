
import uuid
from dataclasses import dataclass, field
from enum import Enum

class JobStatus(str, Enum):
    SUBMITTED = "submitted"
    WAITING = "waiting"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


# hardware req by a job
@dataclass
class ResourceRequest:
    resource_type: str
    quantity: int = 1
    site_id: str | None = None


# hardware in fed
@dataclass
class Resource:
    resource_id: str
    resource_type: str
    site_id: str
    simulator_id: str
    available: bool = True


# instituon workiong on fed
@dataclass
class Site:
    site_id: str
    name: str
    resources: list[Resource] = field(default_factory=list)


# results from one instutuoin
@dataclass
class JobResult:
    job_id: str
    site_id: str
    success: bool
    data: dict = field(default_factory=dict)
    error: str | None = None


# sumbiited HIl excprment
@dataclass
class Job:
    name: str
    user_id: str
    required_resources: list[ResourceRequest]

    job_id: str = field(
        default_factory=lambda: str(uuid.uuid4())
    )

    status: JobStatus = JobStatus.SUBMITTED

    results: list[JobResult] = field(
        default_factory=list
    )
