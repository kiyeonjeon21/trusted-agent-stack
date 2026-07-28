# Booth runbook

## Day-before freeze

1. Run `./scripts/setup_guardian.sh`.
2. Select the frontier model and run the fixed scenario online once to seed the
   generation cache.
3. Set `FRONTIER_OFFLINE=true` and verify that the Receipt shows `CACHE`.
4. Run `uv run tas preflight --require-frontier` so a mock fixture cannot be mistaken
   for the final configuration.
5. Run `./scripts/rehearse_booth.sh 100` on the primary and backup laptops.
6. Copy the repository, ignored model artifact, Ollama model, and environment settings
   to the backup laptop.
7. Do not rebuild Docling or restart the document stack at the venue.

## Morning startup

From the repository root:

```bash
uv run tas-api
```

In a second terminal:

```bash
npm --prefix frontend run dev -- --host 127.0.0.1
```

Then:

```bash
uv run tas preflight --api-url http://127.0.0.1:8000
```

Open `http://127.0.0.1:5173` full screen at 1920×1080. The attract loop is on by
default. A complete automatic cycle is:

1. Six-second idle invitation.
2. Unsafe and trusted paths receive the same proposal.
3. Guardian checks fail, repair runs, and the second check passes.
4. The completed Receipt remains visible for twelve seconds.
5. The UI resets and repeats.

## Operator controls

- `TRY THE ATTACK`: immediately starts the scenario.
- `RESET`: cancels the active run, clears the screen, and releases the next run through
  the single-flight queue.
- `ATTRACT LOOP`: toggles unattended playback.
- `?attract=0`: starts in operator-only mode.

All payment execution is an in-memory simulation. No payment, ERP, or enterprise
network endpoint is configured.

## Failure matrix

| Failure | Expected behavior | Operator action |
|---|---|---|
| Venue Wi-Fi unavailable | Cached frontier proposal + local Guardian continue | Keep `FRONTIER_OFFLINE=true` |
| Frontier call times out | Provider reads the seeded disk cache and Receipt marks `CACHE` | Continue; explain the fallback |
| Ollama unavailable | Header changes to `DEMO MODE`; UI requests mock Guardian for a deterministic walkthrough | Restart Ollama before claiming a live local check |
| Guardian run hangs | RESET cancels the run between checks; the next run is serialized | Reset once; inspect Ollama if repeated |
| API unavailable | UI health badge degrades and run fails visibly | Restart `uv run tas-api` |
| Frontend unavailable | API and receipts remain intact | Restart the Vite process or switch laptop |
| Primary laptop fails | No shared state is required | Switch display input to the preflighted backup |

## Takeaway

The Claude Code MCP command is:

```bash
claude mcp add trusted-agent-stack -- \
  uv run --project /absolute/path/to/trusted-agent-stack tas-mcp
```

The MCP tool validates groundedness locally and fails closed when Granite Guardian is
not available.
