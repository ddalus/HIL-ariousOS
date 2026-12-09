from datetime import UTC, datetime
from asyncio import Lock

from fastapi import FastAPI, HTTPException, Response
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field, HttpUrl

sites_lock = Lock() # Lock for accesses to the dictionary site
app = FastAPI(title="HIL-ariousOS Mock Site Directory")
# TODO: Put in config
MAX_HEARTBEAT_DURATION: int = 60 # Seconds

class SiteInput(BaseModel):
    site_id: str = Field(min_length=1)


class RegistrationInput(SiteInput):
    base_url: HttpUrl


class RegisteredSite(RegistrationInput):
    last_seen: datetime


sites: dict[str, RegisteredSite] = {}

# Return a "pretty list" of registered sites
@app.get("/", response_class=PlainTextResponse)
async def get_root() -> str:
    registered_sites = sorted(await get_list(), key=lambda site: site.site_id)
    lines = ["Directory server", "", "Registered sites:"]
    if registered_sites:
        lines.extend(f"- {site.site_id}: {site.base_url}" for site in registered_sites)
    else:
        lines.append("No sites registered.")
    return "\n".join(lines) + "\n"


# Return list of registered Sites
@app.get("/get_list")
async def get_list() -> list[RegisteredSite]:
    # TODO: see if purge_old_entries better to be async, responsibility should be callee not caller
    async with sites_lock: # Acquire the sites lock before modifying the dictionary
        purge_old_entries()
    return list(sites.values())

# Register a site on the directory listing
@app.post("/register")
async def register(registration: RegistrationInput) -> RegisteredSite:
    async with sites_lock:
        if registration.site_id in sites:
            raise HTTPException(
                status_code=409, # Conflict
                detail=f"Site {registration.site_id} already registered"
            )
        site = RegisteredSite(
            site_id=registration.site_id,
            base_url=registration.base_url,
            last_seen=datetime.now(UTC),
        )
        sites[site.site_id] = site
        return site

# Remove a Site's registration from the directory
@app.post("/unregister", status_code=204)
async def unregister(request: SiteInput) -> Response:
    async with sites_lock:
        sites.pop(request.site_id, None)
    return Response(status_code=204)

# Update last seen time for a given Site
# Sites are required to send a heartbeat every 30s. If two consecutve heartbeats are missed,
# the site is unregistered and must re-register
@app.post("/heartbeat")
async def heartbeat(request: SiteInput) -> RegisteredSite:
    async with sites_lock:
        site = sites.get(request.site_id)
        if site is None:
            raise HTTPException(status_code=404, detail="Site is not registered")

        site.last_seen = datetime.now(UTC)
        return site

# TODO: are dicts() thread-safe?
# Precondition: sites_lock MUST be held before calling this function
def purge_old_entries():
    if not sites_lock.locked():
        raise RuntimeError("purge_old_entries: sites_lock not locked")
    sites_to_remove = []
    for site_id, site_data in sites.items(): # Copy to separate dict, otherwise dictionary can change when this runs
        duration = datetime.now(UTC) - site_data.last_seen
        if duration.seconds >= MAX_HEARTBEAT_DURATION:
            sites_to_remove.append(site_id)

    for site_id in sites_to_remove:
        try:
            sites.pop(site_id)
        except KeyError: # Was already removed
            return