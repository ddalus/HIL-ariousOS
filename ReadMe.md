
## Installation

Requires Python 3.11 or newer.

Create a virtual environment:

```powershell
py -m venv .venv
```

Activate it in PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

Install the dependencies:

```powershell
python -m pip install fastapi uvicorn pyyaml pytest
```

## Running the Home Server

From the project root:

```powershell
python -m uvicorn src.hilarious.server:app --reload
```

The server runs at:

`http://127.0.0.1:8000`

Interactive API documentation:

`http://127.0.0.1:8000/docs`

## Submitting a Job

Jobs are defined using YAML.

Example:

```yaml
name: solar-grid-test
user_id: researcher01

required_resources:
  - resource_type: solar_panels
    quantity: 2
    site_id: UML

  - resource_type: recloser
    quantity: 1
    site_id: NYU
```

Submit the file using PowerShell:

```powershell
$yaml = Get-Content .\examples\test_job.yaml -Raw

Invoke-RestMethod `
  -Uri "http://127.0.0.1:8000/jobs" `
  -Method Post `
  -ContentType "application/x-yaml" `
  -Body $yaml
```

The Home Server returns a generated job ID and initial status.

To submit and queue the example job from Bash, run this from the project root
with `curl` and `jq` installed and both the UML and NYU site servers running:

```bash
site_url='http://127.0.0.1:8000'
submission=$(curl --fail-with-body --silent --show-error \
  --header 'Content-Type: application/x-yaml' \
  --data-binary '@examples/test_job.yaml' \
  "$site_url/jobs") &&
job_id=$(jq -er '.job_id | strings | select(length > 0) | @uri' <<< "$submission") &&
curl --fail-with-body --silent --show-error \
  --request POST "$site_url/jobs/$job_id/start"
```

The first request uploads the YAML file. The second uses the returned job ID
to queue the job for scheduling.

## API Endpoints

| Method | Endpoint         | Description                |
| ------ | ---------------- | -------------------------- |
| GET    | `/`              | Home Server health message |
| GET    | `/jobs`          | List submitted jobs        |
| GET    | `/jobs/{job_id}` | Retrieve a job             |
| POST   | `/jobs`          | Submit a YAML experiment   |
| POST   | `/jobs/{job_id}/start` | Queue a submitted job |
