from collections import deque
from logging import getLogger
from threading import Event, Lock

from . import executor
from .models import Job, JobStatus
from .resource_manager import get_manager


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


def dispatch_job(job_id: str, site_id: str) -> bool:
	"""Run the FIFO head locally; return False if it could not be dispatched."""
	with _dispatch_lock:
		if not _job_queue or _job_queue[0].job_id != job_id:
			return False
		if site_id != get_manager().site_id:
			return False

		job = _job_queue[0]
		try:
			if not executor.execute(job):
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
