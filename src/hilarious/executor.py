from time import sleep

from .models import Job, JobStatus
from .resource_manager import ReservationError, get_manager

# Returns true if job was executed, false otherwise
def execute(job: Job) -> bool:
	"""Simulate a waiting job locally, or leave it waiting if it cannot run here."""
	if job.status is not JobStatus.WAITING:
		raise ValueError("Only waiting jobs can be executed")

	simulated_time = job.simulated_time
	if simulated_time < 0:
		raise ValueError("simulated_time must be non-negative")

	manager = get_manager()
	job_id = job.job_id
	try:
		manager.reserve_requests(job.required_resources, job_id=job_id)
	except ReservationError:
		return False

	try:
		job.status = JobStatus.RUNNING
		sleep(simulated_time)
	finally:
		for resource, qty in reversed(manager.get_reservations(job_id)):
			manager.release(resource, qty, job_id=job_id)

	job.status = JobStatus.COMPLETED
	return True
