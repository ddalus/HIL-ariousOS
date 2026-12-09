import json
from collections.abc import Iterable
from os import getenv
from pathlib import Path
from threading import Lock

from .models import Resource, ResourceRequest


class ReservationError(ValueError):
    pass


# SITE_ID is the Site ID for the server
class ResourceManager:
    def __init__(self, SITE_ID: str):
        self.site_id = SITE_ID
        resource_file_name = f"resources_{SITE_ID}.json"
        resource_files_dir = getenv("RESOURCES_DIR")
        resource_file = None

        if resource_files_dir:
            candidate = Path(resource_files_dir) / resource_file_name
            if candidate.is_file():
                resource_file = str(candidate)

        resource_file = resource_file or getenv("RESOURCE_FILE")
        if not resource_file:
            raise RuntimeError("Resource file not found. Configure env RESOURCE_FILE for a specific server, or RESOURCES_DIR for automatic selection")

        with Path(resource_file).open(encoding="utf-8") as file:
            records = json.load(file)

        if not isinstance(records, list):
            raise ValueError(f"{resource_file} must contain a JSON array")

        self.resources: list[Resource] = [
            Resource(**{**record, "scheduled_quantity": 0}) for record in records
        ]
        self._lock = Lock()
        self._reservations: dict[str | None, dict[str, tuple[Resource, int]]] = {}

    def list_resources(self) -> list[Resource]:
        return self.resources.copy()

    def get_reservations(self, job_id: str | None = None) -> list[tuple[Resource, int]]:
        with self._lock:
            return list(self._reservations.get(job_id, {}).values())

    def reserve(self, resource: Resource, qty: int, *, job_id: str | None = None) -> None:
        if type(qty) is not int or qty <= 0:
            raise ReservationError("Reservation quantity must be a positive integer")

        with self._lock:
            if not resource.available or resource.scheduled_quantity + qty > resource.total_quantity:
                raise ReservationError(f"Insufficient capacity for {resource.resource_id}")
            self._record_reservation(resource, qty, job_id)

    # Asterisk makes job_id required to be named, caller must use named args after it
    def reserve_requests(self, requests: Iterable[ResourceRequest], *, job_id: str) -> None:
        """Reserve every request for a job, or leave the inventory unchanged."""
        with self._lock:
            if job_id in self._reservations:
                raise ReservationError(f"Job {job_id} already has reservations")

            planned: dict[str, tuple[Resource, int]] = {}
            for request in requests:
                remaining = request.quantity
                if type(remaining) is not int or remaining <= 0:
                    raise ReservationError("Reservation quantity must be a positive integer")
                if request.site_id not in (None, self.site_id):
                    raise ReservationError(f"Cannot reserve resources at remote site {request.site_id}")

                for resource in self.resources:
                    if (
                        resource.site_id != self.site_id
                        or resource.resource_type != request.resource_type
                        or not resource.available
                    ):
                        continue

                    _, already_planned = planned.get(resource.resource_id, (resource, 0))
                    free = resource.total_quantity - resource.scheduled_quantity - already_planned
                    qty = min(remaining, free)
                    if qty <= 0:
                        continue

                    planned[resource.resource_id] = (resource, already_planned + qty)
                    remaining -= qty
                    if remaining == 0:
                        break

                if remaining:
                    raise ReservationError(f"Insufficient capacity for {request.resource_type}")

            for resource, qty in planned.values():
                self._record_reservation(resource, qty, job_id)

    def _record_reservation(self, resource: Resource, qty: int, job_id: str | None) -> None:
        reservations = self._reservations.setdefault(job_id, {})
        _, reserved = reservations.get(resource.resource_id, (resource, 0))
        resource.scheduled_quantity += qty
        reservations[resource.resource_id] = (resource, reserved + qty)

    def release(self, resource: Resource, qty: int, *, job_id: str | None = None) -> None:
        with self._lock:
            reservations = self._reservations.get(job_id, {})
            reserved_resource, reserved = reservations.get(resource.resource_id, (resource, 0))
            if (
                type(qty) is not int
                or reserved_resource is not resource
                or not 0 < qty <= min(reserved, resource.scheduled_quantity)
            ):
                raise ReservationError(f"Invalid release quantity for {resource.resource_id}")
            resource.scheduled_quantity -= qty
            if qty == reserved:
                del reservations[resource.resource_id]
                if not reservations:
                    del self._reservations[job_id]
            else:
                reservations[resource.resource_id] = (resource, reserved - qty)


_manager: ResourceManager | None = None


def set_manager(manager: ResourceManager) -> None:
    """Register the local resource manager during server startup."""
    global _manager
    _manager = manager


def get_manager() -> ResourceManager:
    """Return the resource manager for this process's local site."""
    if _manager is None:
        raise RuntimeError("The local resource manager has not been initialized")
    return _manager