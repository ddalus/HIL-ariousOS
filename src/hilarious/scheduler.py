from collections import deque
from logging import getLogger
from threading import Event, Lock

from . import executor
from .models import Job, JobStatus
from .remote_resource_manager import RemoteResourceManager
from .resource_manager import ReservationError, ResourceManager, get_manager


SCHEDULER_QUEUE_POLL = 1
_logger = getLogger(__name__)
_job_queue: deque[Job] = deque()
_dispatch_lock = Lock()


def schedulejob(job_object: Job) -> None:
	"""Queue a waiting job handed off by the job manager."""
	enqueue(job_object)


def enqueue(job_object: Job) -> None:
	if job_object.status is not JobStatus.WAITING:
		raise ValueError("Only waiting jobs can be scheduled")

	_job_queue.append(job_object)


def _execution_engine(job: Job, local_manager: ResourceManager) -> str:
	if not job.required_resources:
		raise ValueError("Cannot select an execution engine without a resource request")
	for resource_req in job.required_resources:
		site_id = resource_req.site_id
		if site_id is None:
			site_id = local_manager.site_id
		if site_id == local_manager.site_id:
			resources = local_manager.list_resources()
		else:
			resources = RemoteResourceManager.for_site(site_id).list_resources()
		for resource in resources:
			if (
				resource.site_id == site_id
				and resource.resource_type == resource_req.resource_type
				and resource.available
				and resource.scheduled_quantity < resource.total_quantity
			):
				return resource.execution_engine
	raise ReservationError("No available resource from which to select an execution engine")


def dispatch_job(job_id: str, site_id: str) -> bool:
	"""Run the FIFO head locally; return False if it could not be dispatched."""
	with _dispatch_lock:
		if not _job_queue or _job_queue[0].job_id != job_id:
			return False
		local_manager = get_manager()
		if site_id != local_manager.site_id:
			return False

		# Tell the executor we want to execute the job
		job = _job_queue[0]
		try:
			try:
				execution_engine = _execution_engine(job, local_manager)
			except ReservationError:
				return False
			if not executor.execute(job, execution_engine=execution_engine):
				return False
		except Exception:
			job.status = JobStatus.FAILED
			_job_queue.popleft()
			raise

		_job_queue.popleft()
		return True


def process_queue() -> None:
	"""Try the oldest waiting job without skipping it if resources are unavailable."""
	try:
		job = _job_queue[0]
	except IndexError:
		return

	dispatch_job(job.job_id, get_manager().site_id)


def poll_queue(stop: Event) -> None:
	"""Poll once per interval while idle, without overlapping executions."""
	while not stop.wait(SCHEDULER_QUEUE_POLL):
		try:
			process_queue()
		except Exception:
			_logger.exception("Failed to process the scheduler queue")
