"""Start OpenTelemetry for app.py. Importing this module runs the setup.

- app.py imports it right after `config`, before everything else, so logs and
  warnings emitted by later imports (e.g. the agents) reach the Collector.
  Note: Python hides DeprecationWarnings raised inside imported modules by
  default, so those don't appear at all.
- Pinned in that position by ruff's "env" isort section (pyproject.toml).
- The agents' own `__main__` blocks still call telemetry.py directly, so
  `uv run agent_c.py` / `uv run agent_l.py` keep working on their own.
"""

import telemetry

SERVICE_NAME = "otel-agents-app"

tracer_provider = telemetry.setup_tracing(SERVICE_NAME)
meter_provider = telemetry.setup_metrics(SERVICE_NAME)
logger_provider = telemetry.setup_logging(SERVICE_NAME)
telemetry.instrument_langchain()  # Agent L's LangChain/LangGraph spans

# Logger for app.py's own messages (INFO and above go to the Collector).
app_logger = telemetry.get_app_logger(SERVICE_NAME)
