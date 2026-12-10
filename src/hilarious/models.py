
import uuid
from dataclasses import dataclass, field
from enum import Enum

# Default time a job will take if missing simulated_time field
# in its YAML definition
DEFAULT_SIMULATED_TIME = 0
SIMULATED_TIME_ENGINE = "SimulatedTime"
LOCAL_EXECUTION_MODE = "local"
DISTRIBUTED_EXECUTION_MODE = "distributed"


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
    total_quantity: int
    scheduled_quantity: int
    category: str  # source, sink, interconnect, other
    available: bool
    resource_description: str = field(default="", kw_only=True)
    execution_engine: str = field(default=SIMULATED_TIME_ENGINE, kw_only=True)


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


@dataclass
class Results:
    """Job execution time in whole seconds and any output it produced."""

    elapsed_time: int = 0
    data: list[object] = field(default_factory=list)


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
    results: Results = field(default_factory=Results)
    simulated_time: int = DEFAULT_SIMULATED_TIME
    execution_mode: str = LOCAL_EXECUTION_MODE
