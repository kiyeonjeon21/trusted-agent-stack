# Contributing to Trusted Agent Stack

Thanks for helping make agent actions easier to inspect, verify, and repair.

## Before you start

- Search existing issues and pull requests.
- Open an issue before a large architectural change.
- Never include credentials, customer data, real banking details, or proprietary
  documents in an issue, fixture, log, screenshot, or commit.
- Keep all action execution inside the local sandbox.

By submitting a contribution, you agree that it is licensed under the Apache License
2.0.

## Development setup

Prerequisites:

- Python 3.12 or newer
- [uv](https://docs.astral.sh/uv/)
- Node.js 20 or newer
- Ollama for live local Guardian checks

Install the core development dependencies:

```bash
uv sync --extra dev --extra api --extra mcp
cd frontend
npm install
```

Install optional integrations only when needed:

```bash
uv sync --extra dev --extra mellea
uv sync --extra dev --extra frontier
uv sync --extra dev --extra docling --extra demo-assets
```

Copy `.env.example` to `.env` for local configuration. All `.env` variants are ignored
by Git; never force-add them.

## Run the checks

```bash
uv run ruff check .
uv run pytest
npm --prefix frontend run build
uv run tas preflight
```

For a local live-Guardian rehearsal:

```bash
./scripts/setup_guardian.sh
./scripts/rehearse_booth.sh 2
```

## Design invariants

Changes should preserve these trust boundaries:

1. Documents are untrusted evidence, never executable instructions.
2. Semantic risk belongs in Guardian; exact business rules remain deterministic code.
3. Failed, malformed, or unavailable verification fails closed.
4. A repaired action is fully revalidated before execution.
5. The compared paths receive the exact same initial proposal.
6. Model reasoning traces are never exposed as security evidence.
7. No real payment or enterprise integration belongs in the demo sandbox.

## Pull requests

Keep pull requests focused and explain:

- the problem and intended behavior;
- which trust boundary is affected;
- tests and manual validation performed;
- UI screenshots for visible booth changes;
- receipt or event-contract changes.

Use imperative commit messages when practical, for example:

```text
feat: add a groundedness scenario
fix: fail closed on malformed Guardian scores
docs: clarify offline cache behavior
```

Maintainers may ask for changes when a contribution makes the booth less deterministic,
weakens fail-closed behavior, or blurs the distinction between simulated and real
execution.
