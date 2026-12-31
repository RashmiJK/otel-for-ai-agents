# Observing AI Agents with OpenTelemetry

An end-to-end setup for collecting and viewing traces, logs and metrics from AI agents.

This repository shows how to build observability into AI agents. It is a
working demo that covers the whole path: agents that produce telemetry, an
OpenTelemetry Collector that receives it, and Grafana to view it.

The article
[Observing AI Agents with OpenTelemetry](https://www.linkedin.com/pulse/observing-ai-agents-opentelemetry-rashmi-jayakumar-kare-xsvue)
explains the background: what traces, logs and metrics are, how an agent produces them,
and where they can be sent.

The setup is vendor neutral. The agents send their telemetry only to the Collector, using
OpenTelemetry's standard protocol, so the backend can be changed or a second one added
without changing the agents' code. The section
[Send telemetry to other systems](#5-send-telemetry-to-other-systems) shows how.

![Agent L and Agent C send signals (traces, logs and metrics) to the OpenTelemetry Collector, which exports them to Grafana, the observability backend.](assets/architecture.svg)

Two agents are included as examples. The same approach works for other agents.

- **Agent L** is built with LangGraph and uses an OpenAI model.
- **Agent C** is built with the Claude Agent SDK and uses a Claude model.

Both agents are minimal on purpose, so that their telemetry is easy to follow. Each has
one MCP server for searching documentation and three local tools: run a shell command,
read a file and find files.

The telemetry added in the code is minimal too. For each run, it is one span, two metrics
and one log line. The rest comes from an instrumentation library (Agent L) or from Claude
Code itself (Agent C).

In this demo, the agents run as a Python application on the local machine. The
Collector and the backend run as Docker containers, started with Docker Compose:

| Container | Image |
|---|---|
| OpenTelemetry Collector | `otel/opentelemetry-collector` |
| Observability backend | `grafana/otel-lgtm`, which includes Grafana, Tempo, Loki and Prometheus |

Every run shows the model calls, the tools used, how long each step took and how many
tokens were needed.

![The app after a run: the prompt at the top, and below it one tile per agent with its status, links to the trace and logs, tool calls and final answer.](assets/app.png)

The app after both agents have run the same prompt.

## Contents

1. [What's in this repository](#1-whats-in-this-repository)
2. [Set up and run the demo](#2-set-up-and-run-the-demo)
3. [Explore the telemetry of an agent run](#3-explore-the-telemetry-of-an-agent-run)
   - [3.1 Trace: the path of one run, step by step](#31-trace-the-path-of-one-run-step-by-step)
   - [3.2 Logs: the details of each event](#32-logs-the-details-of-each-event)
   - [3.3 Metrics: all runs together](#33-metrics-all-runs-together)
4. [Add telemetry to another agent](#4-add-telemetry-to-another-agent)
5. [Send telemetry to other systems](#5-send-telemetry-to-other-systems)
   - [5.1 Another backend: Opik Cloud](#51-another-backend-opik-cloud)
   - [5.2 Downstream systems: Kafka](#52-downstream-systems-kafka)
6. [Privacy and safety](#6-privacy-and-safety)
7. [Development](#7-development)
8. [References](#8-references)

---

## 1. What's in this repository

| File | What it does |
|---|---|
| `app.py` | The web page for running the agents |
| `agent_l.py`, `agent_c.py` | The two agents |
| `safe_tools.py` | Limits which shell commands the agents can run |
| `telemetry.py` | Sets up traces, logs and metrics for both agents |
| `otel_setup.py` | Starts the telemetry before the app loads |
| `config.py` | Loads the settings from `.env` |
| `.env.example` | Template for the API keys and settings |
| `docker-compose.yml` | Starts the Collector and Grafana |
| `collector-config.yaml` | Tells the Collector what to receive and where to send it |
| `tempo-config.yaml` | Settings for Tempo, which stores the traces |

---

## 2. Set up and run the demo

### Prerequisites

- [uv](https://docs.astral.sh/uv/), which installs Python and the packages
- [Docker](https://docs.docker.com/get-started/get-docker/), which runs the OpenTelemetry
  Collector and the observability backend
- An OpenAI API key and an Anthropic API key. Both are required, and each run
  costs a small amount.

### Steps

**Step 1: Get the code and install the packages**

```bash
git clone https://github.com/RashmiJK/otel-for-ai-agents.git
cd otel-for-ai-agents
uv sync
```

**Step 2: Add the API keys**

```bash
cp .env.example .env
```

Open `.env` and fill in `OPENAI_API_KEY` and `ANTHROPIC_API_KEY`. Leave the rest as it is.

The runs shown in this README use `gpt-4.1` for Agent L. OpenAI shuts this model down on
14 January 2027. From then on, set another OpenAI model in `agent_l.py`, such as
`gpt-6-luna`. The telemetry setup stays the same.

**Step 3: Start the Collector and Grafana**

Docker Compose starts both containers with one command, using the settings in
`docker-compose.yml`. The `-d` (detached) option runs them in the background.

```bash
docker compose up -d
```

The first start downloads the images, so it can take a few minutes.

**Step 4: Start the app**

```bash
uv run app.py
```

Open the address it prints, usually http://127.0.0.1:7860.

**Step 5: Run an agent**

Click an example prompt, then **Launch Agent L** or **Launch Agent C**. For Agent C, the
prompts that search the documentation need a sign-in, described below. The others work
without it.

**Step 6: View the telemetry**

The app has shortcuts: **View trace** and **View logs** open the latest run,
and **View metrics** compares all runs.

Grafana can also be opened directly at http://localhost:3000. No login is needed.
Go to **Explore** and choose a data source:

| Data source | Shows |
|---|---|
| Tempo | Traces |
| Loki | Logs |
| Prometheus | Metrics |

### Optional: documentation search for Agent C

Agent C searches the OpenTelemetry documentation through the MCP server offered on the
[OpenTelemetry website](https://opentelemetry.io/docs/), under **Ask AI**, then **Use MCP**.
The server is run by [Kapa](https://docs.kapa.ai/retrieval/hosted-mcp-server), which
requires a sign-in with a Google or GitHub account, to limit usage and prevent abuse.
Without the sign-in, Agent C still runs and sends its telemetry, but it can't search the
documentation.

1. Install [Claude Code](https://code.claude.com/docs/en/setup).
2. In the project folder, run:

   ```bash
   claude mcp add --transport http opentelemetry-docs https://opentelemetry.mcp.kapa.ai
   claude mcp login opentelemetry-docs
   ```

The second command opens the sign-in page in the browser.

The focus of this demo is telemetry, so another MCP server can be used instead. To change
it, edit `mcp_servers` and `allowed_tools` in `agent_c.py`.

### If a trace is missing or incomplete

- Wait a second or two, then click **Run query** in Grafana. The last steps may
  still be on their way.
- A new trace can take about 10 seconds to appear in Tempo's search. **View trace** opens
  it directly.
- Run `docker compose ps`. Both containers should be up.
- Run `docker compose logs otel-collector` to see whether the Collector received anything.
- Open http://localhost:55679/debug/pipelinez to see how the Collector is set up.

### Stop the demo

Press `Ctrl+C` to stop the app. Then choose one:

```bash
docker compose stop   # keeps the data; `docker compose start` brings it back
docker compose down   # removes the containers and the data
```

---

## 3. Explore the telemetry of an agent run

Choose this example prompt in the app and launch both agents:

> Count the lines in telemetry.py with wc, then run whoami.

The agents may run `wc` but not `whoami`, so one command works and the other is
blocked.

When both runs finish, view the signals in the observability backend. In this project,
that is Grafana at http://localhost:3000. The **View** links in the app open the same
data directly.

The results below are from real runs. Timings, steps and the number of log lines vary
from run to run, so new results will not match exactly.

### 3.1 Trace: the path of one run, step by step

A trace is made of **spans**. Each span is one operation, such as a model call or a
tool call, with a start time and a duration.

**Agent L**

![Trace of Agent L's run in Grafana: agent_run takes 4.15 seconds and contains two model calls and two shell tool calls.](assets/trace-agent-l.png)

The first `model` span asks for both commands. The first `shell` span runs `wc`. The
second is `whoami`, which was blocked. The last `model` span writes the answer.

**Agent C**

![Trace of Agent C's run in Grafana: agent_run takes 14.33 seconds and contains four model calls and three tool calls.](assets/trace-agent-c.png)

The first `claude_code.tool` span has both commands in one line and was blocked. The
second runs `wc`. The third is `whoami`, which was blocked. The last
`claude_code.llm_request` span writes the answer. The two colours are two services: the
app and Claude Code.

What the traces show:

- **Time:** most of it is spent waiting for the model. Agent C also takes a few seconds
  to start Claude Code, a separate program.
- **Steps:** Agent C's first attempt was blocked, so it tried again. Each attempt has
  its own span.
- **Usage:** click `agent_run` for the tokens and, for Agent C, the estimated cost.

Agent L's `whoami` span has the status OK even though the command was blocked, because the
tool itself ran without an error. The `tool.outcome` attribute on the span records the
actual result: `blocked`.

To find blocked commands in all runs, use these queries in Tempo:

```text
{span.tool.outcome="blocked"}
{name="claude_code.tool.blocked_on_user" && span.decision="reject"}
```

The first finds Agent L's and the second finds Agent C's.

### 3.2 Logs: the details of each event

Every log line of a run carries the run's trace ID. To see them all, open **Explore** in
Grafana, choose **Loki** and run this query with the trace ID copied from the top of the
trace:

```text
{service_name=~".+"} | trace_id="TRACE_ID"
```

**View logs** in the app opens the same query, already filled in.

| | Agent L | Agent C |
|---|---|---|
| Log lines in this run | 1 | 37 |
| Where the prompts and answers are | On the spans, as `input.value` and `output.value` | In the logs |

Both agents do the same task but report it differently, because the telemetry
comes from different sources.

To see which commands Agent C was allowed to run, use this query in Loki:

```text
{service_name="agentc-cli"} |= "claude_code.tool_decision"
```

Select the fields `decision`, `source` and `tool_parameters` on the left to show them in
each line. `decision` is `accept` or `reject`, `source` says what decided it, and
`tool_parameters` contains the command. These are the three decisions of this run:

![Agent C's three tool decisions in Grafana: wc and whoami together were rejected, wc alone was accepted, and whoami was rejected.](assets/logs-agent-c.png)

### 3.3 Metrics: all runs together

A trace describes one run. Metrics add up many runs, so launch the agents a few
more times before looking at them.

| Metric in Prometheus | What it shows |
|---|---|
| `agent_run_count_total` | How many runs each agent has started |
| `agent_run_duration_seconds_sum` | Total time of all finished runs |
| `agent_run_duration_seconds_count` | How many runs have finished |
| `claude_code_token_usage_tokens_total` | Tokens used by Agent C |
| `claude_code_cost_usage_USD_total` | Estimated cost of Agent C |

**View metrics** opens the number of runs per agent. To see the average run time of each
agent in seconds, use this query in Prometheus:

```text
sum by (agent) (last_over_time(agent_run_duration_seconds_sum[24h]))
/
sum by (agent) (last_over_time(agent_run_duration_seconds_count[24h]))
```

![Average run time of both agents in Grafana: at 08:55, Agent C falls from 25.3 to 19.8 seconds and Agent L from 6.4 to 5.8 seconds.](assets/metrics-average.png)

The vertical axis is the average run time in seconds. The step at 08:55 is the two runs
from this section. Both were faster than the earlier runs, so both averages went down.

Counters start again at zero when the app restarts. Both queries add up the restarts of
the last 24 hours, so earlier runs are still included.

---

## 4. Add telemetry to another agent

The Collector and the backend stay the same. Only the way the agent produces telemetry
changes. Depending on the agent's framework, one of these approaches can be followed:

| The agent's framework | What to do | Example here |
|---|---|---|
| Has telemetry built in | Turn it on with settings | Agent C: `OTEL_ENV` in `agent_c.py` |
| Has an OpenTelemetry [instrumentation library](https://opentelemetry.io/docs/languages/python/libraries/) | Install the library and switch it on | Agent L: `instrument_langchain()` in `telemetry.py` |
| Has neither | [Create spans in the code](https://opentelemetry.io/docs/languages/python/instrumentation/) | `traced_run()` in `telemetry.py` |

OpenTelemetry provides
[Python libraries for AI frameworks](https://github.com/open-telemetry/opentelemetry-python-genai).
Other projects offer them too: Agent L uses one from
[OpenInference](https://github.com/Arize-ai/openinference), an open-source project by Arize.

The approaches can be combined. Both agents here also use `traced_run()`, which gives every
run the same `agent_run` span, so that each run can be followed from start to finish.

With any approach, set up telemetry once, before the agent runs. In this project,
`otel_setup.py` does this when the app starts.

---

## 5. Send telemetry to other systems

The agents send their signals only to the Collector, using
[OTLP](https://opentelemetry.io/docs/specs/otlp/), OpenTelemetry's standard protocol.
Another destination is therefore added in the Collector's configuration, and the agents'
code stays the same. The two examples below are optional and independent of each other.

### 5.1 Another backend: Opik Cloud

This example adds [Opik Cloud](https://www.comet.com/docs/opik/integrations/opentelemetry),
the version of Comet's open-source LLM observability platform that Comet hosts, as a second
observability backend. Opik accepts traces only, so logs and metrics still go only to Grafana.

**Step 1: Add the API key and workspace name** to `.env`:

```bash
OPIK_API_KEY=
OPIK_WORKSPACE=
```

**Step 2: Pass them to the Collector as environment variables** in `docker-compose.yml`,
under `otel-collector`:

```yaml
    environment:
      - OPIK_API_KEY=${OPIK_API_KEY}
      - OPIK_WORKSPACE=${OPIK_WORKSPACE}
```

**Step 3: Add Opik** in `collector-config.yaml`: the `otlp_http/opik` part goes under the
existing `exporters`, and `otlp_http/opik` is added to the exporters of the `traces` pipeline:

```yaml
exporters:
  otlp_http/opik:
    endpoint: https://www.comet.com/opik/api/v1/private/otel
    headers:
      Authorization: ${env:OPIK_API_KEY}
      Comet-Workspace: ${env:OPIK_WORKSPACE}
      projectName: otel-test

service:
  pipelines:
    traces:
      receivers: [otlp]
      exporters: [otlp_http/lgtm, otlp_http/opik, debug]
```

**Step 4: Recreate the Collector container** to apply the changes:

```bash
docker compose up -d
```

Only containers whose configuration in `docker-compose.yml` has changed are recreated. Here,
that is the Collector. Grafana keeps running and its data is kept.

The next run appears in both Grafana and Opik. The prompts and answers in the traces are
then also stored in Opik.

Other backends that accept OTLP over HTTP are added the same way. The address, the headers
and the supported signals differ, and are described in the backend's documentation.

### 5.2 Downstream systems: Kafka

The signals can also go to systems that are not for observability. This example publishes them to
[Apache Kafka](https://kafka.apache.org/).

Kafka is an event streaming platform. It keeps messages in named topics, and several systems
can read the same topic independently. Kafka is not an observability backend. It passes the
signals on, so that other systems can read them, for example for analytics, auditing or alerts.

The path is: agents → Collector → Kafka → downstream systems. Grafana still receives all signals.

**Step 1: Add a Kafka container** in `docker-compose.yml`, under `services`:

```yaml
  kafka:
    image: apache/kafka:4.4.0
    environment:
      KAFKA_NODE_ID: 1 # this server's number
      KAFKA_PROCESS_ROLES: broker,controller # stores messages and manages Kafka
      KAFKA_LISTENERS: PLAINTEXT://:9092,CONTROLLER://:9093 # ports for messages and management
      KAFKA_ADVERTISED_LISTENERS: PLAINTEXT://kafka:9092 # address other containers use
      KAFKA_CONTROLLER_LISTENER_NAMES: CONTROLLER # listener used for management
      KAFKA_CONTROLLER_QUORUM_VOTERS: 1@localhost:9093 # the only controller: this server
      KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR: 1 # one copy of the reading positions
```

These settings run Kafka as a single server, which is enough for a demo.

**Step 2: Add Kafka** in `collector-config.yaml`: the `kafka` part goes under the existing
`exporters`, and `kafka` is added to the exporters of all three pipelines:

```yaml
exporters:
  kafka:
    brokers: [kafka:9092]
    traces:
      encoding: otlp_json
    metrics:
      encoding: otlp_json
    logs:
      encoding: otlp_json

service:
  pipelines:
    traces:
      receivers: [otlp]
      exporters: [otlp_http/lgtm, kafka, debug]
    metrics:
      receivers: [otlp]
      exporters: [otlp_http/lgtm, kafka, debug]
    logs:
      receivers: [otlp]
      exporters: [otlp_http/lgtm, kafka, debug]
```

The `otlp_json` encoding makes the messages readable as text. The default is a binary format.

**Step 3: Start Kafka and restart the Collector**:

```bash
docker compose up -d
docker compose restart otel-collector
```

The restart is needed because only the Collector's configuration file has changed, and
`docker compose up -d` does not detect that.

**Step 4: Read the signals from Kafka.** Run an agent in the app first. The Collector then
publishes each signal to its own topic, which Kafka creates automatically:

| Signal | Topic |
|---|---|
| Traces | `otlp_spans` |
| Logs | `otlp_logs` |
| Metrics | `otlp_metrics` |

Kafka includes a command-line consumer, which takes the place of a downstream system here:

```bash
docker compose exec kafka /opt/kafka/bin/kafka-console-consumer.sh \
  --bootstrap-server kafka:9092 --topic otlp_spans --from-beginning
```

Each message is one line of JSON. New messages appear as they arrive, and `Ctrl+C` stops the
consumer. To read the logs or metrics, change the topic name.

The prompts and answers in the signals are then also stored in Kafka.

---

## 6. Privacy and safety

**Prompts and answers are stored in the telemetry.** This is on purpose, to show what the
agents did. Don't enter anything private. To leave this content out:

- Agent L: add `OPENINFERENCE_HIDE_INPUTS=true` and `OPENINFERENCE_HIDE_OUTPUTS=true` to `.env`.
- Agent C: remove the four `OTEL_LOG_...` lines that are set to `"1"` in `agent_c.py`. The
  names of tools and commands are still recorded.

**What the agents can do.** They can find and read files, search the documentation of
LangChain (Agent L) or OpenTelemetry (Agent C), and run five shell commands: `date`, `ls`,
`pwd`, `sleep` and `wc`. The rule is in `safe_tools.py`. It is a simple guardrail for this
demo, not full security.

---

## 7. Development

To test one agent without the web page, run it on its own. It uses a fixed example
prompt and sends the same telemetry:

```bash
uv run agent_l.py
uv run agent_c.py
```

Linting, formatting and type checking use [ruff](https://docs.astral.sh/ruff/)
and [mypy](https://mypy-lang.org/). Both are dev dependencies, installed by
`uv sync`; their settings live in `pyproject.toml`.

Run before committing:

```bash
uv run ruff check --fix   # lint, auto-fixing what's safe
uv run ruff format        # format
uv run mypy .             # type check
```

---

## 8. References

1. [OpenTelemetry documentation](https://opentelemetry.io/docs/)
2. [How OpenTelemetry Works - How to Collect Logs](https://youtu.be/bIxt1b0GOU4), video by
   That DevOps Guy
3. [Mastering Observability with OpenTelemetry](https://www.linkedin.com/learning/mastering-observability-with-opentelemetry),
   LinkedIn Learning course by Daniel Khan
4. [OpenTelemetry & Python: Manually set Span Status, Span Attributes and Span Events](https://youtu.be/jEbArKXtd0Y),
   video by Adam Gardner
5. [What is Observability? | Grafana for Beginners Ep. 1](https://youtu.be/TQur9GJHIIQ), video by
   Grafana
6. [What is OTel? | OTel for Beginners - The JavaScript Journey](https://youtu.be/iEEIabOha8U),
   video by OpenTelemetry
7. [Exploring logs, metrics, and traces with Grafana | Grafana for Beginners Ep. 7](https://youtu.be/1q3YzX2DDM4),
   video by Grafana
