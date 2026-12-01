# otel-for-ai-agents

A beginner-friendly, **vendor-neutral** OpenTelemetry (OTel) sample for AI agents.

Two goals:

1. Help people new to observability learn OpenTelemetry fundamentals.
2. Provide a runnable sample app whose telemetry backend can be swapped
   without code changes.

Two agents with roughly the same tool access are built for comparison — one
with **LangGraph**, one with the **Claude Agent SDK** — both instrumented with
OpenTelemetry. A Gradio UI lets you trigger either agent and watch its
telemetry flow through an OpenTelemetry Collector to a backend of your choice
(Jaeger, Phoenix, SigNoz, Grafana Tempo, ...), so swapping backends is a
Collector config change, not a code change.

## Setup

This project uses [uv](https://docs.astral.sh/uv/) to manage dependencies and
the virtual environment.

```bash
uv sync
```

Add your API keys to a `.env` file in the project root (never commit this
file):

```
OPENAI_API_KEY=...
ANTHROPIC_API_KEY=...
```

## Running the app

```bash
uv run app.py
```

Or, for auto-reload during development:

```bash
uv run gradio app.py
```

No manual virtual environment activation needed — `uv run <cmd>` sets up the
correct environment first.

### Observing telemetry (traces, metrics, logs)

`app.py`'s Gradio UI isn't built yet, so `agent_c.py` is today's stand-in
for "the app" — it's the one script currently wired up to emit telemetry.
To see it, bring the pipeline up **destination-first**: the backend, then
the Collector forwarding to it, then the agent sending to that. Running the
agent last matters — its OTLP exporters have no retry queue of their own, so
anything sent before the rest of the chain is up is just lost. (The
Collector itself *does* retry automatically, so starting it before the
backend wouldn't lose data either — destination-first is just simpler to
reason about and avoids a several-second window where nothing shows up yet.)

Check `docker ps` first if any of this looks familiar — a `--name` collision
from an already-running container is the most common snag here.

1. Start the backend (bundles Tempo/Prometheus/Loki + a Grafana UI in one
   container), mounting this repo's `tempo-config.yaml`:

   ```bash
   docker run -d --name otel-lgtm \
     -p 127.0.0.1:3000:3000 \
     -p 127.0.0.1:6317:4317 \
     -p 127.0.0.1:6318:4318 \
     -v "$(pwd)/tempo-config.yaml:/otel-lgtm/tempo-config.yaml" \
     grafana/otel-lgtm
   ```

   `tempo-config.yaml` is the image's own Tempo config plus one line,
   `max_attribute_bytes: 131072`. Tempo's default (2048 bytes) silently
   truncates long span attributes — on Agent L's LLM/tool spans that cuts
   prompts and tool outputs (`input.value`/`output.value`) mid-sentence.

2. Start the Collector, mounting this repo's `collector-config.yaml`:

   ```bash
   docker run -d --name otel-collector \
     -p 127.0.0.1:4317:4317 \
     -p 127.0.0.1:4318:4318 \
     -p 127.0.0.1:55679:55679 \
     -v "$(pwd)/collector-config.yaml:/etc/otelcol/config.yaml" \
     otel/opentelemetry-collector:0.158.0 \
     --config /etc/otelcol/config.yaml
   ```

3. Run the agent:

   ```bash
   uv run agent_c.py
   ```

4. Open `http://localhost:3000` (login `admin`/`admin`) → **Explore** →
   pick a data source: **Tempo** for traces, **Prometheus** for metrics,
   **Loki** for logs.

## Development

Linting, formatting and type checking use [ruff](https://docs.astral.sh/ruff/)
and [mypy](https://mypy-lang.org/). Both are dev dependencies, installed by
`uv sync`; their settings live in `pyproject.toml`.

Run before committing:

```bash
uv run ruff check --fix   # lint, auto-fixing what's safe
uv run ruff format        # format
uv run mypy .             # type check
```
