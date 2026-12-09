
import uuid
from dataclasses import dataclass, field
from enum import Enum

# Default time a job will take if missing simulated_time field
# in its YAML definition
DEFAULT_SIMULATED_TIME = 0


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
    total_quantity: int
    scheduled_quantity: int
    category: str  # source, sink, interconnect, other


@dataclass
class PowerSource(Resource):
    generation_capacity: int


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
    name: str  # Name of the job
    user_id: str  # UID of the requester
    required_resources: list[ResourceRequest]  # List of required Resources to carry out the job

    # Job ID is created by us
    job_id: str = field(
        default_factory=lambda: str(uuid.uuid4())
    )
    
    # Initialize default status
    status: JobStatus = JobStatus.SUBMITTED

    # Results that will be returned to the caller
    # note: field(default_factory) required if we want defaults in dataclass
    # and not in __init__ function
    results: list[JobResult] = field(
        default_factory=list
    )
    simulated_time: int = DEFAULT_SIMULATED_TIME
