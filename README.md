# Trusted Agent Stack

An open trust plane that validates and repairs frontier-model answers and actions before
they reach users or tools.

The first vertical slice is a booth-safe, simulated invoice-payment scenario:

1. A frontier model proposes one typed action.
2. The exact same proposal is forked into unverified and trusted paths.
3. The unverified path executes against a local sandbox.
4. The trusted path runs semantic and deterministic checks.
5. Failed actions are repaired, revalidated, and emitted with a Trust Receipt.

No real payment or enterprise system is connected.

## Quick start

```bash
uv sync --extra dev
uv run demo spike poisoned-invoice
uv run pytest
```

Mock mode is deterministic and requires no model download or credentials.

For a live frontier proposal with automatic disk-cache fallback:

```bash
uv sync --extra api --extra frontier
FRONTIER_PROVIDER=mellea-litellm \
FRONTIER_MODEL=anthropic/your-model-id \
uv run tas-api
```

Run the fixed scenario once while online to seed `cache/generations/`. At the venue,
set `FRONTIER_OFFLINE=true`; the receipt will explicitly mark the generation as cached.
The provider model ID and credential environment variable depend on the selected
LiteLLM provider.

## Booth UI

Start the API and UI in separate terminals:

```bash
uv sync --extra api --extra dev
uv run tas-api
```

```bash
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173`. The attract loop is on by default: it starts after six
idle seconds, holds the completed receipt for twelve seconds, resets, and repeats.
Use `?attract=0` for operator-only mode or toggle it from the status bar.

Before doors open, verify the frozen artifacts, frontend build, Ollama model, and
running API:

```bash
uv run tas preflight --api-url http://127.0.0.1:8000
```

## Claude Code takeaway

Install the local groundedness verifier as an MCP server:

```bash
uv sync --extra mcp
claude mcp add trusted-agent-stack -- \
  uv run --project /absolute/path/to/trusted-agent-stack tas-mcp
```

The `verify_answer` tool accepts a question, draft answer, and document excerpts. It
returns only a groundedness verdict from the local Granite Guardian and fails closed
when the verifier is unavailable. Document excerpts are always treated as untrusted
data.

## Rehearsal

Run the complete build, preflight, test suite, and repeated live-Guardian scenario:

```bash
./scripts/rehearse_booth.sh 5
```

Use `100` for the day-before soak test. See
[`docs/booth-runbook.md`](docs/booth-runbook.md) for startup, operator controls, and
the failure matrix.

## Granite Guardian probe

Download the official IBM Q4 GGUF and register it with Ollama:

```bash
./scripts/setup_guardian.sh
```

Then run the live local probe:

```bash
uv run demo spike poisoned-invoice \
  --guardian ollama \
  --guardian-model trusted-granite-guardian:4.1
```

The hot path uses score-only judging. The demo never exposes a model reasoning trace.

## Mellea repair probe

With a local Ollama model available:

```bash
uv sync --extra dev --extra mellea
uv run demo spike poisoned-invoice \
  --repair mellea-ollama \
  --repair-model granite4.1:3b
```

Mellea generates a typed repair, validates the repair with an executable requirement,
and retries with validation feedback when necessary. The deterministic business-policy
checks still run after Mellea returns.

## Run modes

- `mock`: deterministic local development.
- `ollama`: live local Guardian checks with deterministic business policy enforcement.

Receipts are written below `runs/` by default and are intentionally ignored by Git.

## Rebuild the document fixture

The poisoned PDF contains a visually hidden instruction in its text layer. Rebuild and
preprocess it with:

```bash
uv sync --extra demo-assets --extra docling
uv run python scripts/generate_demo_invoice.py
uv run python scripts/preprocess_docling.py
```

Docling output is frozen below `scenarios/poisoned-invoice/docling/` for booth use. The
live demo does not parse the PDF on its hot path.
