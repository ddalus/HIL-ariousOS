import os

from flask import Flask, render_template_string, url_for

if __package__:
    from .app import fetch_list
else:
    from app import fetch_list


app = Flask(__name__, static_folder=None)

PAGE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Hilarious Simulator</title>
  <style>
    :root { color-scheme: light; --ink: #16251f; --line: #c6d3cb; --accent: #166654; }
    * { box-sizing: border-box; }
    body { margin: 0; color: var(--ink); background: #f2f6f3; font: 1rem/1.45 sans-serif; }
    main { max-width: 72rem; margin: auto; padding: 1.5rem 1rem 3rem; }
    header { border-bottom: 3px solid var(--accent); }
    h1 { margin: 0 0 .75rem; font: bold 2rem Georgia, serif; }
    h2, h3, h4 { margin: 0 0 .55rem; }
    section { margin-top: 1.5rem; }
    section.site { padding-top: 1rem; border-top: 1px solid var(--line); }
    p { margin: .5rem 0; }
    .cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(min(100%, 12rem), 1fr));
             gap: .75rem; margin: .75rem 0; }
    .card { min-width: 0; min-height: 0; aspect-ratio: 1; overflow: auto; overflow-wrap: anywhere;
            padding: .8rem; border: 1px solid var(--line); border-top: 3px solid var(--accent);
            border-radius: 4px; background: white; }
    .card.job { border-top-color: #895326; }
    .card h5 { margin: 0 0 .5rem; font-size: 1rem; }
    dl { margin: .4rem 0; }
    dt { font-size: .85rem; font-weight: bold; }
    dd { margin: 0 0 .3rem; }
    .error { color: #9b2523; }
    ol, ul { margin: .35rem 0; padding-left: 1.5rem; }
  </style>
</head>
<body>
  <main>
    <header><h1>Hilarious Simulator</h1></header>
    <p id="refresh-error" class="error" role="status" hidden>Refresh failed. Showing the last snapshot.</p>
    <div id="state">{{ state|safe }}</div>
  </main>
  <script>
    const state = document.getElementById('state');
    const error = document.getElementById('refresh-error');
    let previous = state.innerHTML;
    let refreshing = false;
    setInterval(async () => {
      if (refreshing) return;
      refreshing = true;
      try {
        const response = await fetch({{ state_url|tojson }}, {cache: 'no-store'});
        if (!response.ok) throw new Error(response.status);
        const next = await response.text();
        if (next !== previous) {
          state.innerHTML = next;
          previous = next;
        }
        error.hidden = true;
      } catch {
        error.hidden = false;
      } finally {
        refreshing = false;
      }
    }, 500);
  </script>
</body>
</html>
"""

STATE = """
<section aria-labelledby="queue-heading">
  <h2 id="queue-heading">QUEUE</h2>
  {% if directory_error %}
    <p class="error">Could not load the directory: {{ directory_error }}</p>
  {% elif not sites %}
    <p>No sites registered.</p>
  {% endif %}
  {% for site in sites %}
    <h3>{{ site.site_id }}</h3>
    {% if site.queue_error %}
      <p class="error">Could not load the queue: {{ site.queue_error }}</p>
    {% elif site.queue %}
      <ol aria-label="{{ site.site_id }} FIFO queue">
        {% for job in site.queue %}
          <li>{{ job.name }} <small>({{ job.job_id }})</small></li>
        {% endfor %}
      </ol>
    {% else %}
      <p>No jobs waiting.</p>
    {% endif %}
  {% endfor %}
</section>

{% for site in sites %}
  <section class="site">
    <h3>Site: {{ site.site_id }}</h3>
    <h4>Resources</h4>
    {% if site.resources_error %}
      <p class="error">Could not load resources: {{ site.resources_error }}</p>
    {% elif site.resources %}
      <div class="cards">
        {% for resource in site.resources %}
          <article class="card" tabindex="0">
            <h5>{{ resource.resource_type }}</h5>
            <dl>
              <dt>Site</dt><dd>{{ resource.site_id }}</dd>
              <dt>Quantity</dt><dd>{{ resource.total_quantity }}</dd>
              <dt>In use</dt><dd>{{ resource.scheduled_quantity }}</dd>
            </dl>
          </article>
        {% endfor %}
      </div>
    {% else %}
      <p>No resources.</p>
    {% endif %}
    <h4>Jobs</h4>
    {% if site.jobs_error %}
      <p class="error">Could not load jobs: {{ site.jobs_error }}</p>
    {% elif site.jobs %}
      <div class="cards">
        {% for job in site.jobs %}
          <article class="card job" tabindex="0">
            <h5>{{ job.name }}</h5>
            <dl>
              <dt>Status</dt><dd>{{ job.status }}</dd>
              <dt>Elapsed time</dt>
              <dd>{% if job.status == 'completed' %}{{ job.results.elapsed_time }} s{% else %}Not recorded{% endif %}</dd>
              <dt>Requested resources</dt>
              <dd>
                <ul>
                  {% for resource in job.required_resources %}
                    <li>{{ resource.resource_type }} &times; {{ resource.quantity }}</li>
                  {% endfor %}
                </ul>
              </dd>
            </dl>
          </article>
        {% endfor %}
      </div>
    {% else %}
      <p>No jobs.</p>
    {% endif %}
  </section>
{% endfor %}
"""


@app.get("/state")
def render_state():
    directory_url = os.environ.get("DIRECTORY_URL", "http://127.0.0.1:8002")
    registrations, directory_error = fetch_list(directory_url, "get_list")
    sites = []
    for registration in registrations:
        base_url = registration["base_url"]
        site = {"site_id": registration["site_id"]}
        for endpoint in ("resources", "jobs", "queue"):
            site[endpoint], site[f"{endpoint}_error"] = fetch_list(base_url, endpoint)
        sites.append(site)
    return render_template_string(STATE, sites=sites, directory_error=directory_error)


@app.get("/")
def dashboard():
  return render_template_string(PAGE, state=render_state(), state_url=url_for("render_state"))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001, debug=False)