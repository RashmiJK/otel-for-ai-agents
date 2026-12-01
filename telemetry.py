"""Shared, app-level telemetry setup for both agents.

- Defines functions only; importing this module has no side effects.
- Callers (each agent's __main__, later app.py) call the setup once at startup.
- Providers are process-wide globals: after setup, any code calling
  trace.get_tracer(...) exports through the same pipeline.
"""

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor

OTLP_ENDPOINT = "http://localhost:4318"  # the OpenTelemetry Collector

_tracer_provider: TracerProvider | None = None


def build_resource(service_name: str) -> Resource:
    return Resource.create(
        {
            "service.name": service_name,
            "service.version": "0.0.1",
            "deployment.environment": "dev",
        }
    )


def setup_tracing(service_name: str) -> TracerProvider:
    """Create and register the global TracerProvider. Safe to call more than once."""
    global _tracer_provider
    if _tracer_provider is not None:
        return _tracer_provider

    provider = TracerProvider(resource=build_resource(service_name))
    provider.add_span_processor(
        SimpleSpanProcessor(OTLPSpanExporter(endpoint=f"{OTLP_ENDPOINT}/v1/traces"))
    )
    trace.set_tracer_provider(provider)
    _tracer_provider = provider
    return provider


_langchain_instrumented = False


def instrument_langchain() -> None:
    """Auto-instrument LangChain/LangGraph with OpenInference (after setup_tracing)."""
    global _langchain_instrumented
    if _langchain_instrumented:
        return
    if _tracer_provider is None:
        raise RuntimeError("Call setup_tracing() before instrument_langchain().")

    # Imported here so Agent C runs never load LangChain.
    from openinference.instrumentation.langchain import LangChainInstrumentor

    LangChainInstrumentor().instrument(tracer_provider=_tracer_provider)
    _langchain_instrumented = True
