from asyncio import run
from collections import deque
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from http import HTTPStatus
from json import load
from pathlib import Path
from runpy import run_path
from socket import socket
from threading import Thread
from time import monotonic, sleep
from urllib.request import urlopen

import pytest
import uvicorn
from fastapi import HTTPException
from pydantic import HttpUrl

from src.hilarious import directory, resource_manager, scheduler


@pytest.fixture(autouse=True)
def empty_directory(monkeypatch):
    monkeypatch.setattr(directory, "sites", {})


@pytest.fixture
def registered_site():
    site = directory.RegisteredSite(
        site_id="UML",
        base_url=HttpUrl("http://127.0.0.1:8000"),
        last_seen=datetime.now(UTC) - timedelta(seconds=1),
    )
    directory.sites[site.site_id] = site
    return site


def test_get_list_starts_empty():
    assert run(directory.get_list()) == []


def test_register_adds_site_to_list():
    request = directory.RegistrationInput(
        site_id="NYU", base_url=HttpUrl("http://127.0.0.1:8001")
    )

    site = run(directory.register(request))

    assert site.site_id == request.site_id
    assert site.base_url == request.base_url
    assert run(directory.get_list()) == [site]


def test_register_rejects_duplicate_site(registered_site):
    request = directory.RegistrationInput(
        site_id=registered_site.site_id,
        base_url=HttpUrl("http://127.0.0.1:8001"),
    )

    with pytest.raises(HTTPException) as error:
        run(directory.register(request))

    assert error.value.status_code == 409
    assert run(directory.get_list()) == [registered_site]


def test_unregister_removes_site_and_can_be_retried(registered_site):
    request = directory.SiteInput(site_id=registered_site.site_id)

    assert run(directory.unregister(request)).status_code == 204
    assert run(directory.get_list()) == []
    assert run(directory.unregister(request)).status_code == 204


def test_heartbeat_refreshes_last_seen(registered_site):
    request = directory.SiteInput(site_id=registered_site.site_id)
    previous_last_seen = registered_site.last_seen

    updated_site = run(directory.heartbeat(request))

    assert updated_site.site_id == request.site_id
    assert updated_site.last_seen > previous_last_seen
    assert run(directory.get_list()) == [updated_site]


def test_get_list_removes_site_after_60_seconds_without_heartbeat(monkeypatch):
    registered_at = datetime(2026, 1, 1, tzinfo=UTC)
    current_time = registered_at

    class DirectoryClock(datetime):
        @classmethod
        def now(cls, tz=None):
            if tz is None:
                return current_time.replace(tzinfo=None)
            return current_time.astimezone(tz)

    monkeypatch.setattr(directory, "datetime", DirectoryClock)
    request = directory.RegistrationInput(
        site_id="UML", base_url=HttpUrl("http://127.0.0.1:8000")
    )
    site = run(directory.register(request))

    current_time = registered_at + timedelta(seconds=59)
    assert run(directory.get_list()) == [site]

    current_time = registered_at + timedelta(seconds=60)
    assert run(directory.get_list()) == []


def test_heartbeat_rejects_unregistered_site():
    request = directory.SiteInput(site_id="NYU")

    with pytest.raises(HTTPException) as error:
        run(directory.heartbeat(request))

    assert error.value.status_code == 404


@contextmanager
def _serve(app, listener):
    server = uvicorn.Server(uvicorn.Config(app, lifespan="on", log_config=None))
    worker = Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    worker.start()
    try:
        yield server
    finally:
        server.should_exit = True
        worker.join(timeout=6)
        assert not worker.is_alive(), "Test server did not shut down"


def _wait_for_startup(server, deadline):
    while not server.started and monotonic() < deadline:
        sleep(0.01)
    assert server.started, "Test server did not start before its deadline"


def test_site_registers_with_directory_within_one_second(monkeypatch, tmp_path):
    inventory = tmp_path / "resources.json"
    inventory.write_text("[]", encoding="utf-8")
    monkeypatch.setenv("SITE_ID", "UML")
    monkeypatch.setenv("RESOURCE_FILE", str(inventory))
    monkeypatch.delenv("RESOURCES_DIR", raising=False)
    monkeypatch.setenv("no_proxy", "127.0.0.1")
    monkeypatch.setattr(resource_manager, "_manager", resource_manager._manager)
    monkeypatch.setattr(scheduler, "_job_queue", deque())

    server_path = Path(__file__).resolve().parents[1] / "src" / "hilarious" / "server.py"
    site_app = run_path(str(server_path), run_name="src.hilarious._registration_test_site")["app"]

    with socket() as directory_listener, socket() as site_listener:
        directory_listener.bind(("127.0.0.1", 0))
        site_listener.bind(("127.0.0.1", 0))
        directory_url = f"http://127.0.0.1:{directory_listener.getsockname()[1]}"
        site_url = f"http://127.0.0.1:{site_listener.getsockname()[1]}"
        monkeypatch.setenv("DIRECTORY_URL", directory_url)
        monkeypatch.setenv("SITE_URL", site_url)

        with _serve(directory.app, directory_listener) as directory_server:
            _wait_for_startup(directory_server, monotonic() + 5)
            with urlopen(f"{directory_url}/get_list", timeout=1) as response:
                assert response.status == HTTPStatus.OK
                assert load(response) == []

            # Test that the site registers with the directory server within 1s
            deadline = monotonic() + 1
            with _serve(site_app, site_listener) as site_server:
                _wait_for_startup(site_server, deadline)
                sites = []
                while (remaining := deadline - monotonic()) > 0:
                    with urlopen(f"{directory_url}/get_list", timeout=remaining) as response:
                        assert response.status == HTTPStatus.OK
                        sites = load(response)
                    if any(site["site_id"] == "UML" and site["base_url"] == f"{site_url}/"
                           for site in sites):
                        assert monotonic() <= deadline, "Site registration took more than one second"
                        break
                    sleep(min(0.01, remaining))
                else:
                    pytest.fail(f"UML did not register within one second; directory returned {sites!r}")