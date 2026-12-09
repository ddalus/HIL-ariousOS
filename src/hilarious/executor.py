from time import monotonic, sleep

from .job_manager import JobManager
from .models import SIMULATED_TIME_ENGINE, Job, JobStatus, Resource, ResourceRequest
from .remote_resource_manager import RemoteResourceManager
from .resource_manager import ReservationError, get_manager


def _reserve_remote_request(
	manager: RemoteResourceManager,
	request: ResourceRequest,
	job_id: str,
	reservations: list[tuple[Resource, int]],
) -> None:
	remaining = request.quantity
	if type(remaining) is not int or remaining <= 0:
		raise ReservationError("Reservation quantity must be a positive integer")

	for resource in manager.list_resources():
		if (
			resource.site_id != request.site_id
			or resource.resource_type != request.resource_type
			or not resource.available
		):
			continue
		quantity = min(remaining, resource.total_quantity - resource.scheduled_quantity)
		if quantity <= 0:
			continue
		manager.reserve(resource, quantity, job_id=job_id)
		reservations.append((resource, quantity))
		remaining -= quantity
		if remaining == 0:
			return

	raise ReservationError(f"Insufficient capacity for {request.resource_type} at {request.site_id}")


def execute(job: Job, execution_engine: str) -> bool:
	"""Simulate a waiting job once all local and remote resources are reserved."""
	if execution_engine != SIMULATED_TIME_ENGINE:
		raise ValueError(f"Unsupported execution engine: {execution_engine!r}")
	if job.status is not JobStatus.WAITING:
		raise ValueError("Only waiting jobs can be executed")

	simulated_time = job.simulated_time
	if simulated_time < 0:
		raise ValueError("simulated_time must be non-negative")

	manager = get_manager()
	job_id = job.job_id
	local_requests: list[ResourceRequest] = []
	remote_requests: list[tuple[str, ResourceRequest]] = []
	for request in job.required_resources:
		if request.site_id is None or request.site_id == manager.site_id:
			local_requests.append(request)
		else:
			remote_requests.append((request.site_id, request))

	reservations: list[tuple[Resource, int]] = []
	remote_managers: dict[str, RemoteResourceManager] = {}
	try:
		try:
			if local_requests:
				manager.reserve_requests(local_requests, job_id=job_id)
				reservations.extend(manager.get_reservations(job_id))
			for site_id, request in remote_requests:
				if site_id not in remote_managers:
					remote_managers[site_id] = RemoteResourceManager.for_site(site_id)
				_reserve_remote_request(remote_managers[site_id], request, job_id, reservations)
		except ReservationError:
			return False

		for resource, _ in reservations:
			if resource.execution_engine != execution_engine:
				raise ValueError(
					f"Resource {resource.resource_id} uses unsupported execution engine "
					f"{resource.execution_engine!r}"
				)

		job.status = JobStatus.RUNNING
		started_at = monotonic()
		sleep(simulated_time)
		elapsed_time = int(monotonic() - started_at)
	finally:
		JobManager.release(
			job_id,
			reversed(reservations),
			local_manager=manager,
			remote_managers=remote_managers,
		)

	job.results.elapsed_time = elapsed_time
	job.status = JobStatus.COMPLETED
	return True
