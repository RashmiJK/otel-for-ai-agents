"""Gradio UI: run Agent L (LangGraph) or Agent C (Claude Agent SDK) on one prompt.

Telemetry starts on import of `otel_setup`. Launch still echoes the prompt.
"""

from pathlib import Path

import config  # noqa: F401 — loads .env as a side effect of import
import otel_setup

import gradio as gr

TITLE = "Observing AI Agents with OpenTelemetry"

# Official OpenTelemetry telescope icon (CNCF artwork repo), inlined into the title.
OTEL_ICON_SVG = (Path(__file__).parent / "assets" / "opentelemetry-icon-color.svg").read_text()

# Short prompts; the first two name each agent's docs MCP server, so they trigger
# an MCP tool call.
EXAMPLES = [
    "Search the LangChain docs: what is a LangGraph checkpointer?",
    "Search the OpenTelemetry docs: what is an exporter? Cite sources.",
    # Uses the local file tools (Glob, Read) instead of MCP, and works for both agents.
    "List the Python files here, then summarise what telemetry.py sets up.",
    # Spans both projects, so each agent searches the docs server it has.
    "Search the docs: how do I trace a LangGraph agent with OpenTelemetry?",
]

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
/* Only the description absorbs spare height; Gradio's equal_height makes every child grow */
.tile-info {{ flex-grow: 1 !important; }}
.card:has(.tile-info) > :not(.tile-info) {{ flex-grow: 0 !important; }}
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


def echo(prompt: str) -> str:
    """Placeholder for a real agent run: show what would be sent."""
    return f"Would send: {prompt}" if prompt.strip() else "Enter a prompt first."


def agent_tile(badge: str, chip: str, title: str, description: str) -> tuple[gr.Button, gr.Textbox]:
    """Build one agent tile inside the current gr.Column; return its button and output."""
    # tile-info grows to fill spare height, so both Launch buttons line up.
    gr.Markdown(f"`{badge}` · `{chip}`\n\n### {title}\n\n{description}", elem_classes="tile-info")
    launch = gr.Button(f"Launch {badge}", variant="primary")
    # container=False drops Gradio's outer frame (and its label); the placeholder
    # is the handoff's empty-state text instead.
    transcript = gr.Textbox(
        lines=8,
        interactive=False,
        container=False,
        placeholder=f"Transcript will stream here once you launch {badge}.",
    )
    return launch, transcript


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

    # Agent tiles: independent, side by side; equal_height makes both cards the same height
    with gr.Row(equal_height=True):
        with gr.Column(elem_classes="card"):
            l_launch, l_transcript = agent_tile(
                "Agent L",
                "LangChain instrumentor",
                "LangGraph",
                "Built with LangGraph; tools instrumented automatically via the "
                "LangChain OpenInference instrumentor.",
            )
        with gr.Column(elem_classes="card"):
            c_launch, c_transcript = agent_tile(
                "Agent C",
                "Claude Agent SDK",
                "Claude Agent SDK",
                "Built with the Claude Agent SDK; traced via the Claude CLI's built-in "
                "OpenTelemetry telemetry.",
            )

    l_launch.click(echo, inputs=prompt, outputs=l_transcript)
    c_launch.click(echo, inputs=prompt, outputs=c_transcript)


if __name__ == "__main__":
    otel_setup.app_logger.info("%s started", otel_setup.SERVICE_NAME)
    demo.launch(  # Gradio 6: css/theme go to launch(), not gr.Blocks()
        css=CSS,
        js=FORCE_LIGHT_JS,
        # FastAPI (under Gradio) traces every web request with our provider; Gradio's
        # background polling would flood the backend with spans unrelated to the agents.
        app_kwargs={"telemetry": {"tracing": False}},
    )
