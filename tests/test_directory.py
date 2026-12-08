from asyncio import run
from datetime import UTC, datetime, timedelta

import pytest
from fastapi import HTTPException
from pydantic import HttpUrl

from src.hilarious import directory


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