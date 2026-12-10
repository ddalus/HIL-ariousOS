import json
import os
from http.client import HTTPException
from urllib.parse import urlsplit
from urllib.request import urlopen

from flask import Flask, render_template_string


app = Flask(__name__, static_folder=None)
REQUEST_TIMEOUT = 2

PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Hilarious Simulator</title>
  <style>
    body { font: 1rem/1.5 sans-serif; margin: 2rem auto; max-width: 64rem; padding: 0 1rem; }
    table { border-collapse: collapse; width: 100%; }
    th, td { border-bottom: 1px solid #ccc; padding: .4rem; text-align: left; overflow-wrap: anywhere; }
    pre { background: #f4f4f4; padding: .75rem; overflow-x: auto; }
    summary { cursor: pointer; font-weight: bold; }
    .error { color: #a52323; }
  </style>
</head>
<body>
  <main>
    <h1>Hilarious Simulator</h1>
    <h2>Directory</h2>
    <p><code>{{ directory_url }}</code></p>
    {% if directory_error %}
      <p class="error">Could not load the directory: {{ directory_error }}</p>
    {% elif not sites %}
      <p>No sites registered.</p>
    {% else %}
      <table>
        <thead>
          <tr><th scope="col">Site</th><th scope="col">URL</th><th scope="col">Last seen</th></tr>
        </thead>
        <tbody>
          {% for site in sites %}
            <tr><td>{{ site.site_id }}</td><td>{{ site.base_url }}</td><td>{{ site.last_seen }}</td></tr>
          {% endfor %}
        </tbody>
      </table>
      <h2>Site State</h2>
      {% for site in sites %}
        <section>
          <h3>{{ site.site_id }}</h3>
          {% for label, records, error in site.sections %}
            {% if label == "Resources" %}
              <details>
                <summary>{{ label }}</summary>
            {% else %}
              <h4>{{ label }}</h4>
            {% endif %}
            {% if error %}
              <p class="error">Could not load {{ label|lower }}: {{ error }}</p>
            {% elif not records %}
              <p>No {{ label|lower }}.</p>
            {% else %}
              <pre>{{ records|tojson(indent=2) }}</pre>
            {% endif %}
            {% if label == "Resources" %}
              </details>
            {% endif %}
          {% endfor %}
        </section>
      {% endfor %}
    {% endif %}
  </main>
</body>
</html>
"""


def fetch_list(base_url: str, endpoint: str) -> tuple[list, str | None]:
    try:
        url = f"{base_url.rstrip('/')}/{endpoint}"
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname:
            raise ValueError("Expected an HTTP or HTTPS URL")
        with urlopen(url, timeout=REQUEST_TIMEOUT) as response:
            records = json.load(response)
        if not isinstance(records, list):
            raise ValueError("Expected a JSON list")
    except (OSError, HTTPException, ValueError) as error:
        return [], str(error) or type(error).__name__
    return records, None


@app.get("/")
def dashboard():
    directory_url = os.environ.get("DIRECTORY_URL", "http://127.0.0.1:8002")
    registrations, directory_error = fetch_list(directory_url, "get_list")
    sites = []
    if any(
        not isinstance(registration, dict)
        or not all(
            isinstance(registration.get(field), str)
            for field in ("site_id", "base_url", "last_seen")
        )
        for registration in registrations
    ):
        directory_error = "Unexpected site record in /get_list"

    if not directory_error:
        for registration in registrations:
            base_url = registration["base_url"]
            sites.append(
                {
                    **registration,
                    "sections": [
                        ("Resources", *fetch_list(base_url, "resources")),
                        ("Jobs", *fetch_list(base_url, "jobs")),
                    ],
                }
            )

    return render_template_string(
        PAGE, directory_url=directory_url, directory_error=directory_error, sites=sites
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)