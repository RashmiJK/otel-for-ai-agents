"""Gradio UI: run Agent L (LangGraph) or Agent C (Claude Agent SDK) on one prompt.

Telemetry starts on import of `otel_setup`, before the agents are imported.
"""

import json
import os
import time
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import config  # noqa: F401 — loads .env as a side effect of import
import otel_setup

import gradio as gr
from claude_agent_sdk import (
    AssistantMessage,
    ResultMessage,
    ToolResultBlock,
    ToolUseBlock,
    UserMessage,
)
from langchain_core.messages import AIMessage, ToolMessage

import agent_c
import agent_l
import telemetry

TITLE = "Observing AI Agents with OpenTelemetry"

# Official OpenTelemetry telescope icon (CNCF artwork repo), inlined into the title.
OTEL_ICON_SVG = (Path(__file__).parent / "assets" / "opentelemetry-icon-color.svg").read_text()

# Short prompts; the first two name each agent's docs MCP server, so they trigger
# an MCP tool call.
EXAMPLES = [
    agent_l.EXAMPLE_PROMPT,
    agent_c.EXAMPLE_PROMPT,
    # Uses the local file tools (Glob, Read) instead of MCP, and works for both agents.
    "List the Python files here, then summarise what telemetry.py sets up.",
    # Spans both projects, so each agent searches the docs server it has.
    "Search the docs: how do I trace a LangGraph agent with OpenTelemetry?",
    # Uses the shell: `wc` is allowed and `whoami` is blocked (see safe_tools.py).
    "Count the lines in telemetry.py with wc, then run whoami.",
]

# Where the telemetry can be viewed, set in .env (see .env.example), so changing the backend
# needs no code change. In the first two, {trace_id} is replaced by the run's id.
TRACE_URL_TEMPLATE = os.getenv("TRACE_URL_TEMPLATE", "")
LOGS_URL_TEMPLATE = os.getenv("LOGS_URL_TEMPLATE", "")
METRICS_URL = os.getenv("METRICS_URL", "")

OTEL_LOGO_BLUE = "#425cc7"  # from the OpenTelemetry logo SVG
OTEL_NAVBAR_BLUE = "#3D4C86"  # opentelemetry.io navbar; darker, used for hover
OTEL_LOGO_ORANGE = "#f5a800"  # from the OpenTelemetry logo SVG
OTEL_ORANGE = "#F5A700"  # opentelemetry.io secondary colour (logo orange)
# Card fill and border: light tints of the OTel orange, mixed with white by the browser.
# Cards: OTel orange at 50% strength (mixed with white), full-orange border.
CARD_FILL = f"color-mix(in srgb, {OTEL_ORANGE} 50%, white)"
CARD_BORDER = OTEL_ORANGE

CSS = f"""
.header h1 {{ margin-bottom: 12px; }}
/* Title in the OpenTelemetry logo's two colours (orange, then blue), telescope icon inline */
.otel-word {{ white-space: nowrap; }}
.otel-word svg {{
    display: inline-block !important;  /* Gradio's base styles make every svg a block */
    height: 1.1em;
    width: 1.1em;
    vertical-align: -0.2em;
    margin-right: 0.1em;
}}
.otel-orange {{ color: {OTEL_LOGO_ORANGE}; }}
.otel-blue {{ color: {OTEL_LOGO_BLUE}; }}
.header {{ text-align: center; }}
.header code {{  /* tag line chip */
    font-size: 15px;
    padding: 3px 10px;
    background: #f1f3f5;
    border: 1px solid #dee2e6;
    border-radius: 6px;
}}
.card {{
    border: 1px solid {CARD_BORDER};
    border-radius: 22px;
    padding: 16px;
    background: {CARD_FILL};
}}
/* "Try:" in its own column; the pills wrap beside it, so every line shares one indent */
.examples {{ align-items: flex-start; gap: 8px; flex-wrap: nowrap !important; }}
.examples > * {{ flex: 0 0 auto !important; width: auto !important; min-width: 0 !important; }}
.examples > .pill-list {{ flex: 1 1 0% !important; flex-wrap: wrap; gap: 8px; }}
.pill-list > * {{ flex: 0 0 auto !important; width: auto !important; min-width: 0 !important; }}
.try-label {{ padding-top: 2px; }}  /* level "Try:" with the first pill's text */
.example-pill {{
    background: white !important;
    border: 1px solid {CARD_BORDER} !important;
    border-radius: 999px !important;
    box-shadow: none !important;
    padding: 4px 14px !important;
    color: {OTEL_NAVBAR_BLUE} !important;  /* darker blue: reads clearly */
    font-weight: 500;
}}
.example-pill:hover {{ border-color: {OTEL_LOGO_BLUE} !important; background: #f8f9fa !important; }}
/* "Try:", the example prompts and the helper line; Gradio defaults are 14px / 12px */
.task-card .prose p, .task-card .example-pill {{ font-size: 15px !important; }}
/* Tile badges (Agent L/C, framework): white chips instead of Gradio's grey code style */
.tile-info code {{
    background: white !important;
    border: 1px solid {CARD_BORDER} !important;
    border-radius: 6px;
    padding: 2px 8px;
}}
/* Side by side, both tiles share the same five rows (description, Launch, status, transcript,
   answer), so each part lines up with its twin whatever the text lengths. Narrower than
   this, Gradio stacks the tiles. */
@media (min-width: 768px) {{
    .tiles {{ display: grid !important; grid-template: repeat(5, auto) / 1fr 1fr; }}
    .tiles > .card {{
        display: grid !important;
        grid-row: span 5;
        grid-template-rows: subgrid;
        min-width: 0 !important;
    }}
}}
/* Status line above the transcript; the final answer in a white box below it */
.status p {{ margin: 0 !important; font-size: 14px; color: #495057; }}
/* Links to the telemetry: one run's on its status line, all runs' above the tiles */
.status a, .metrics-link a {{ color: {OTEL_NAVBAR_BLUE} !important; font-weight: 600; }}
.metrics-link p {{ margin: 0 !important; font-size: 15px; text-align: right; }}
/* Capped with its own scrollbar, so a long answer can't stretch both side-by-side tiles */
.block.answer {{
    background: white;
    border-radius: 12px;
    padding: 4px 14px;
    max-height: 360px;
    overflow-y: auto;
}}
/* Disabled Launch (a run is going): faded blue, not blue-over-orange brown */
.card button.primary:disabled {{
    background: color-mix(in srgb, {OTEL_LOGO_BLUE} 45%, white) !important;
    opacity: 1 !important;
}}
/* Running tile: logo-blue border and glow, set by the handler while the agent works */
.card.running {{
    border-color: {OTEL_LOGO_BLUE};
    box-shadow: 0 0 0 3px color-mix(in srgb, {OTEL_LOGO_BLUE} 30%, transparent);
}}
.gradio-container {{
    width: 100% !important;  /* fill the window up to the cap, whatever the content */
    max-width: 1400px !important;  /* readable line length on wide screens; centred */
    margin: 0 auto !important;
    --button-primary-background-fill: {OTEL_LOGO_BLUE};
    --button-primary-background-fill-hover: {OTEL_NAVBAR_BLUE};
    --button-primary-border-color: {OTEL_LOGO_BLUE};
    --button-primary-text-color: white;
}}
"""
# Light page only: Gradio follows the OS dark mode by adding a "dark" class to <body>,
# which our light-only colours don't cover. Remove it when the page loads.
FORCE_LIGHT_JS = "() => { document.body.classList.remove('dark'); }"


IDLE = "● idle"
RUNNING = "◌ running…"


@dataclass
class Tile:
    """The parts of an agent tile that a run updates."""

    column: gr.Column
    launch: gr.Button
    status: gr.Markdown
    transcript: gr.Textbox
    answer: gr.Markdown

    @property
    def outputs(self) -> list[Any]:
        """Run handlers yield values for these, in this order (see tile_update)."""
        return [self.status, self.transcript, self.answer, self.launch, self.column]


def agent_tile(badge: str, chip: str, title: str, description: str) -> Tile:
    """Build one agent tile (an orange card) in the current gr.Row."""
    with gr.Column(elem_classes="card") as column:
        gr.Markdown(
            f"`{badge}` · `{chip}`\n\n### {title}\n\n{description}", elem_classes="tile-info"
        )
        launch = gr.Button(f"Launch {badge}", variant="primary")
        status = gr.Markdown(IDLE, elem_classes="status")
        # container=False drops Gradio's outer frame (and its label); the placeholder
        # is the handoff's empty-state text instead.
        transcript_id = f"transcript-{badge[-1].lower()}"
        transcript = gr.Textbox(
            elem_id=transcript_id,
            lines=8,
            max_lines=8,  # longer transcripts scroll instead of stretching the tile
            interactive=False,
            container=False,
            placeholder=f"Transcript will stream here once you launch {badge}.",
        )
        # Follow the newest row. Scrolling happens in the browser, so this event runs JS only;
        # requestAnimationFrame waits until the new text is on the page.
        transcript.change(
            fn=None,
            js=f"""() => requestAnimationFrame(() => {{
                const box = document.querySelector("#{transcript_id} textarea");
                box.scrollTop = box.scrollHeight;
            }})""",
        )
        answer = gr.Markdown(visible=False, elem_classes="answer")
    return Tile(column, launch, status, transcript, answer)


def tile_update(status: str, rows: list[str], answer: str, running: bool) -> tuple[Any, ...]:
    """New values for Tile.outputs: status, transcript, answer, button, card."""
    return (
        status,
        "\n".join(rows),
        gr.Markdown(answer, visible=bool(answer)),
        gr.Button(interactive=not running),  # no second click while a run is going
        gr.Column(elem_classes=["card", "running"] if running else ["card"]),
    )


def run_links(trace_id: str) -> str:
    """Links to one run's trace and logs; the bare trace id if no trace address is set."""
    if TRACE_URL_TEMPLATE:
        links = f" · [View trace ↗]({TRACE_URL_TEMPLATE.replace('{trace_id}', trace_id)})"
    else:
        links = f" · trace id `{trace_id}`"
    if LOGS_URL_TEMPLATE:
        links += f" · [View logs ↗]({LOGS_URL_TEMPLATE.replace('{trace_id}', trace_id)})"
    return links


def _short(text: str, limit: int = 80) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


@dataclass
class Step:
    """What one agent message adds to the tile."""

    row: str = ""  # transcript line(s)
    answer: str = ""  # final answer


def tool_call_row(name: str, args: dict[str, Any]) -> str:
    return f"→ Tool call: {name}({_short(json.dumps(args))})"


async def agent_l_steps(prompt: str, on_start: Callable[[str], None]) -> AsyncIterator[Step]:
    """Run Agent L and translate its LangGraph messages into steps."""
    async for message in telemetry.traced_run("L", agent_l.run, prompt, on_start):
        if isinstance(message, AIMessage) and message.tool_calls:
            calls = [tool_call_row(call["name"], call["args"]) for call in message.tool_calls]
            yield Step(row="\n".join(calls))
        elif isinstance(message, AIMessage):
            # str(): LangChain's .text can also be called like a function, and Gradio would call it.
            yield Step(row="✓ Final answer", answer=str(message.text))
        elif isinstance(message, ToolMessage):
            yield Step(row=f"← Tool result: {message.name} ({len(message.text):,} chars)")


async def agent_c_steps(prompt: str, on_start: Callable[[str], None]) -> AsyncIterator[Step]:
    """Run Agent C and translate its Claude Agent SDK messages into steps."""
    tool_names: dict[str, str] = {}  # a result only has its call's id, so remember the names
    async for message in telemetry.traced_run("C", agent_c.run, prompt, on_start):
        if isinstance(message, AssistantMessage):
            for block in message.content:
                if isinstance(block, ToolUseBlock):
                    name = block.name.split("__")[-1]  # mcp__<server>__<tool> -> <tool>
                    tool_names[block.id] = name
                    yield Step(row=tool_call_row(name, block.input))
        elif isinstance(message, UserMessage) and isinstance(message.content, list):
            for block in message.content:
                if isinstance(block, ToolResultBlock):
                    name = tool_names.get(block.tool_use_id, "unknown tool")
                    yield Step(row=f"← Tool result: {name}{_result_size(block)}")
        elif isinstance(message, ResultMessage) and not message.is_error:
            yield Step(row="✓ Final answer", answer=message.result or "")


def _result_size(block: ToolResultBlock) -> str:
    """Size of a text result, or "error" for a failed call; empty if it has no text."""
    if block.is_error:
        return " (error)"
    if isinstance(block.content, str):
        size = len(block.content)
    else:
        size = sum(len(part.get("text", "")) for part in block.content or [])
    return f" ({size:,} chars)" if size else ""


def tile_handler(
    agent_steps: Callable[[str, Callable[[str], None]], AsyncIterator[Step]],
) -> Callable[[str], AsyncIterator[tuple[Any, ...]]]:
    """Make the Launch handler for one agent; both tiles share this code."""

    async def handler(prompt: str) -> AsyncIterator[tuple[Any, ...]]:
        """Stream the agent's steps into its tile.

        `async def` + `yield` on purpose: Gradio runs every step of one click in a
        single task, so traced_run's `agent_run` span stays current for the whole
        run. A plain `def` generator would lose the span after the first step.
        """
        if not prompt.strip():
            yield tile_update("Enter a prompt first.", [], "", running=False)
            return

        rows: list[str] = []
        answer = ""
        links = ""

        def on_start(trace_id: str) -> None:
            nonlocal links
            links = run_links(trace_id)

        start = time.monotonic()
        yield tile_update(RUNNING, rows, answer, running=True)
        try:
            async for step in agent_steps(prompt, on_start):
                rows.append(step.row)
                answer = step.answer or answer
                yield tile_update(RUNNING, rows, answer, running=True)
        except Exception as exc:  # traced_run has already recorded it on the span
            yield tile_update(f"✗ error · {exc}{links}", rows, answer, running=False)
            return
        status = f"✓ done · {time.monotonic() - start:.1f}s{links}"
        yield tile_update(status, rows, answer, running=False)

    return handler


with gr.Blocks(title=TITLE) as demo:
    # Header
    gr.HTML(
        '<h1><span class="otel-orange">Observing</span> '
        '<span class="otel-blue">AI Agents with</span> '
        f'<span class="otel-word">{OTEL_ICON_SVG}'
        '<span class="otel-orange">Open</span><span class="otel-blue">Telemetry</span>'
        "</span></h1>"
        "<code>Agent → OTel Collector → any backend</code>",
        elem_classes="header",
    )

    # Task card: one prompt shared by both tiles
    with gr.Column(elem_classes=["card", "task-card"]):
        prompt = gr.Textbox(
            lines=3, placeholder="Submit a prompt", show_label=False, container=False
        )
        # Example prompts as pills; clicking one fills the prompt box.
        with gr.Row(elem_classes="examples"):
            gr.Markdown("Try:", container=False, elem_classes="try-label")
            with gr.Row(elem_classes="pill-list"):
                for text in EXAMPLES:
                    chip = gr.Button(text, size="sm", elem_classes="example-pill")
                    # Default arg binds this loop's value; a bare closure would see the last one.
                    chip.click(lambda text=text: text, outputs=prompt)
        gr.Markdown("The same prompt is sent to whichever agent you launch.")

    # Metrics add up every run of both agents, so their link sits outside the tiles
    if METRICS_URL:
        gr.Markdown(
            f"Compare all runs: [View metrics ↗]({METRICS_URL})", elem_classes="metrics-link"
        )

    # Agent tiles: independent, side by side; the .tiles CSS lines up their parts
    with gr.Row(elem_classes="tiles"):
        agent_l_tile = agent_tile(
            "Agent L",
            "LangChain instrumentor",
            "LangGraph",
            "Built with LangGraph; tools instrumented automatically via the "
            "LangChain OpenInference instrumentor.",
        )
        agent_c_tile = agent_tile(
            "Agent C",
            "Claude Agent SDK",
            "Claude Agent SDK",
            "Built with the Claude Agent SDK; traced via the Claude CLI's built-in "
            "OpenTelemetry telemetry.",
        )

    for tile, agent_steps in ((agent_l_tile, agent_l_steps), (agent_c_tile, agent_c_steps)):
        tile.launch.click(
            tile_handler(agent_steps),
            inputs=prompt,
            outputs=tile.outputs,
            # Our status line and card glow show progress; Gradio's own overlay would clash.
            show_progress="hidden",
        )


if __name__ == "__main__":
    otel_setup.app_logger.info("%s started", otel_setup.SERVICE_NAME)
    demo.launch(  # Gradio 6: css/theme go to launch(), not gr.Blocks()
        css=CSS,
        js=FORCE_LIGHT_JS,
        # FastAPI (under Gradio) traces every web request with our provider; Gradio's
        # background polling would flood the backend with spans unrelated to the agents.
        app_kwargs={"telemetry": {"tracing": False}},
    )
