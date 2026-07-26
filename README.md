# Draft notes (not final — working notes for the README and the LinkedIn article)

1. The OpenTelemetry docs MCP server requires authorization (OAuth) before it can be used.

2. Observability is already built into the Claude Agent SDK:
   https://code.claude.com/docs/en/agent-sdk/observability

3. Run a local instance of the OpenTelemetry Collector:
   https://opentelemetry.io/docs/collector/quick-start/

   ```
   docker run \
     -p 127.0.0.1:4317:4317 \
     -p 127.0.0.1:4318:4318 \
     -p 127.0.0.1:55679:55679 \
     otel/opentelemetry-collector:0.157.0 \
     2>&1 | tee collector-output.txt
   ```

4. Terminology to not miss in the LinkedIn article:
   - Observability
   - Trace ID, span ID, W3C Trace Context
   - Monitoring vs. Observability — monitoring tells you there is an error;
     tracing tells you where it is, but not necessarily why.
   - The three pillars: metrics, traces, logs
     - Metrics — quantitative information about your system
     - Logs — understand errors by looking at stack traces
     - Traces — show you where a problem appears
   - Instrumentation — code added to an app to: start a trace, extract trace
     context from inbound requests, create spans representing operations,
     collect telemetry data, add trace context to outbound requests, and send
     telemetry data to a backend.
   - Auto-instrumentation

5. Run Jaeger locally as a backend:

   ```
   docker run --rm --name jaeger \
     -e COLLECTOR_OTLP_ENABLED=true \
     -p 5778:5778 \
     -p 16686:16686 \
     -p 4317:4317 \
     -p 4318:4318 \
     jaegertracing/all-in-one:1.54
   ```

   - `5778` — HTTP: agent serves configs (sampling, etc.)
   - `16686` — HTTP: query service frontend (the Jaeger UI)
   - `4317` — gRPC: collector accepts OTLP over gRPC
   - `4318` — HTTP: collector accepts OTLP over HTTP
