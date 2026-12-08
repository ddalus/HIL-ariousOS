import json
from os import getenv
from pathlib import Path

from .models import Resource

# SITE_ID is the Site ID for the server
class ResourceManager:
    def __init__(self, SITE_ID: str):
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

        self.resources: list[Resource] = [Resource(**record) for record in records]

    def list_resources(self) -> list[Resource]:
        return self.resources.copy()