from collections import deque

from .models import Job, JobStatus


_job_queue: deque[Job] = deque()


def schedulejob(job_object: Job) -> None:
	"""Queue a waiting job handed off by the job manager."""
	enqueue(job_object)


def enqueue(job_object: Job) -> None:
	if job_object.status is not JobStatus.WAITING:
		raise ValueError("Only waiting jobs can be scheduled")

	_job_queue.append(job_object)


def dispatch_job(job_id: str, site_id: str) -> None:
	"""Ask the selected site's executor to execute the job by ID."""
	raise NotImplementedError(f"Dispatch of job {job_id} to site {site_id} is not implemented")


def process_queue() -> None:
	# Called every X seconds to schedule queued jobs in FIFO order when resources permit.
	# TODO: Investigate estimating job completion times, scheduling jobs out of order
	# when resources are available, and alternative scheduling algorithms.
	pass
