
from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep

from .job_manager import JobManager
from .models import (
    SIMULATED_TIME_ENGINE, LOCAL_EXECUTION_MODE, DISTRIBUTED_EXECUTION_MODE,
    Job, JobResult, JobStatus, Resource, ResourceRequest,
)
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

        quantity = min(
            remaining,
            resource.total_quantity - resource.scheduled_quantity
        )

        if quantity <= 0:
            continue

        manager.reserve(resource, quantity, job_id=job_id)
        reservations.append((resource, quantity))
        remaining -= quantity

        if remaining == 0:
            return

    raise ReservationError(
        f"Insufficient capacity for {request.resource_type} at {request.site_id}"
    )


def _local_part(job: Job, site_id: str) -> JobResult:
    started_at = monotonic()
    sleep(job.simulated_time)

    return JobResult(
        job_id=job.job_id,
        site_id=site_id,
        success=True,
        data={
            "elapsed_time": int(monotonic() - started_at),
            "simulated_time": job.simulated_time,
        },
    )


def _distributed_parts(
    job: Job,
    local_site_id: str,
    has_local_requests: bool,
    remote_managers: dict[str, RemoteResourceManager],
) -> list[JobResult]:
    """Execute at each participating site; wait for every site to finish."""

    results: list[JobResult] = []
    worker_count = len(remote_managers) + int(has_local_requests)

    if worker_count == 0:
        raise ValueError("Distributed job has no execution participants")

    with ThreadPoolExecutor(max_workers=worker_count) as pool:
        futures = {}

        if has_local_requests:
            futures[
                pool.submit(_local_part, job, local_site_id)
            ] = local_site_id

        for peer_site_id, remote_manager in remote_managers.items():
            futures[
                pool.submit(
                    remote_manager.execute_part,
                    job.job_id,
                    job.simulated_time
                )
            ] = peer_site_id

        for future, expected_site in futures.items():
            payload = future.result()

            if isinstance(payload, JobResult):
                result = payload
            else:
                if (
                    payload.get("site_id") != expected_site
                    or payload.get("job_id") != job.job_id
                ):
                    raise ValueError(
                        f"Invalid execution result from {expected_site}"
                    )

                result = JobResult(**payload)

            if not result.success:
                raise RuntimeError(
                    f"Execution failed at site {expected_site}: {result.error}"
                )

            results.append(result)

    return results


def execute(job: Job, execution_engine: str) -> bool:
    """Simulate a waiting job once all local and remote resources are reserved."""

    if execution_engine != SIMULATED_TIME_ENGINE:
        raise ValueError(
            f"Unsupported execution engine: {execution_engine!r}"
        )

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

                _reserve_remote_request(
                    remote_managers[site_id],
                    request,
                    job_id,
                    reservations
                )

        except ReservationError:
            return False

        for resource, _ in reservations:
            if resource.execution_engine != execution_engine:
                raise ValueError(
                    f"Resource {resource.resource_id} uses unsupported "
                    f"execution engine {resource.execution_engine!r}"
                )

        job.status = JobStatus.RUNNING
        started_at = monotonic()

        if job.execution_mode == DISTRIBUTED_EXECUTION_MODE:
            job.results.data = _distributed_parts(
                job,
                manager.site_id,
                bool(local_requests),
                remote_managers,
            )

        elif job.execution_mode == LOCAL_EXECUTION_MODE:
            sleep(simulated_time)

        else:
            raise ValueError(
                f"Unsupported execution mode: {job.execution_mode!r}"
            )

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
