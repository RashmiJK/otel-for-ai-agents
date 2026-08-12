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
