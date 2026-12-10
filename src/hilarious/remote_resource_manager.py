
import json
from http.client import HTTPException
from os import getenv
from urllib.error import HTTPError
from urllib.parse import quote, urlsplit
from urllib.request import Request, urlopen

from .models import Resource
from .resource_manager import ReservationError


def _normalize_base_url(base_url: str) -> str:
    url = urlsplit(base_url)

    if (
        url.scheme not in ("http", "https")
        or not url.hostname
        or url.query
        or url.fragment
    ):
        raise ValueError(
            "base_url must be an HTTP(S) URL without a query or fragment"
        )

    return base_url.rstrip("/")


class RemoteResourceError(RuntimeError):
    """The remote server did not confirm the requested change."""


class RemoteResourceManager:
    """Reserve and release resources at one remote site's server."""

    def __init__(self, base_url: str, *, timeout: float = 5.0) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")

        self.base_url = _normalize_base_url(base_url)
        self.timeout = timeout

    @classmethod
    def for_site(
        cls,
        site_id: str,
        *,
        timeout: float = 5.0
    ) -> "RemoteResourceManager":
        """Resolve a registered peer through the directory at DIRECTORY_URL."""

        directory_url = getenv("DIRECTORY_URL")

        if not directory_url:
            raise ReservationError("DIRECTORY_URL is not configured")

        if timeout <= 0:
            raise ValueError("timeout must be positive")

        try:
            directory_url = _normalize_base_url(directory_url)

        except ValueError as error:
            raise RemoteResourceError("Invalid DIRECTORY_URL") from error

        try:
            request = Request(
                f"{directory_url}/get_list",
                headers={"Accept": "application/json"}
            )

            with urlopen(request, timeout=timeout) as response:
                sites = json.load(response)

            if not isinstance(sites, list) or not all(
                isinstance(site, dict) for site in sites
            ):
                raise ValueError("Expected a list of registered sites")

            for site in sites:
                if site.get("site_id") == site_id:
                    base_url = site.get("base_url")

                    if not isinstance(base_url, str):
                        raise ValueError(
                            f"Invalid base URL for site {site_id}"
                        )

                    return cls(base_url, timeout=timeout)

        except (OSError, HTTPException, ValueError, TypeError) as error:
            raise RemoteResourceError(
                f"Directory lookup for site {site_id}: {error}"
            ) from error

        raise ReservationError(
            f"Site {site_id} is not registered in the directory"
        )

    def list_resources(self) -> list[Resource]:
        """Return the resource inventory advertised by the remote site."""

        request = Request(
            f"{self.base_url}/resources",
            headers={"Accept": "application/json"}
        )

        try:
            with urlopen(request, timeout=self.timeout) as response:
                records = json.load(response)

            if not isinstance(records, list):
                raise ValueError("Expected a resource list")

            return [Resource(**record) for record in records]

        except (OSError, HTTPException, ValueError, TypeError) as error:
            raise RemoteResourceError(
                f"list_resources: {error}"
            ) from error

    def reserve(
        self,
        resource: Resource | str,
        qty: int,
        *,
        job_id: str
    ) -> Resource:
        """Reserve a quantity for a job and return the updated remote resource."""

        return self._change_reservation(
            "reserve_remote",
            resource,
            qty,
            job_id=job_id
        )

    def release(
        self,
        resource: Resource | str,
        qty: int,
        *,
        job_id: str
    ) -> Resource:
        """Release a job's reserved quantity and return the updated remote resource."""

        return self._change_reservation(
            "release_remote",
            resource,
            qty,
            job_id=job_id
        )

    def execute_part(self, job_id: str, simulated_time: int) -> dict:
        """Ask a peer to run its already-reserved part of a job."""

        peer_token = getenv("HIL_PEER_TOKEN")

        if not peer_token:
            raise RemoteResourceError(
                "HIL_PEER_TOKEN is required for distributed execution"
            )

        request = Request(
            f"{self.base_url}/jobs/{quote(job_id, safe='')}/execute_part",
            data=json.dumps({
                "simulated_time": simulated_time
            }).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json",
                "X-HIL-Peer-Token": peer_token,
            },
            method="POST",
        )

        try:
            # Allow the remote task to exceed the inventory lookup timeout.
            with urlopen(
                request,
                timeout=max(self.timeout, simulated_time + 10)
            ) as response:
                result = json.load(response)

            if not isinstance(result, dict) or result.get("success") is not True:
                raise ValueError(
                    "Peer did not return a successful execution result"
                )

            return result

        except HTTPError as error:
            raise RemoteResourceError(
                f"execute_part: HTTP {error.code}"
            ) from error

        except (OSError, HTTPException, ValueError, TypeError) as error:
            raise RemoteResourceError(
                f"execute_part: {error}"
            ) from error

    def _change_reservation(
        self,
        action: str,
        resource: Resource | str,
        qty: int,
        *,
        job_id: str,
    ) -> Resource:
        resource_id = (
            resource if isinstance(resource, str) else resource.resource_id
        )

        if not job_id or not resource_id:
            raise ReservationError(
                "Job ID and resource ID are required"
            )

        if type(qty) is not int or qty <= 0:
            raise ReservationError(
                "Reservation quantity must be a positive integer"
            )

        url = (
            f"{self.base_url}/jobs/"
            f"{quote(job_id, safe='')}/{action}"
        )

        request = Request(
            url,
            data=json.dumps({
                "resource_id": resource_id,
                "quantity": qty
            }).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Accept": "application/json"
            },
            method="POST",
        )

        try:
            with urlopen(request, timeout=self.timeout) as response:
                return Resource(**json.load(response))

        except HTTPError as error:
            with error:
                if error.code in (404, 409):
                    try:
                        detail = json.load(error)["detail"]
                    except (
                        OSError,
                        HTTPException,
                        ValueError,
                        KeyError,
                        TypeError,
                    ):
                        detail = error.reason

                    raise ReservationError(
                        f"{action}: {detail}"
                    ) from error

                raise RemoteResourceError(
                    f"{action}: HTTP {error.code}"
                ) from error

        except (OSError, HTTPException, ValueError, TypeError) as error:
            raise RemoteResourceError(
                f"{action}: {error}"
            ) from error
