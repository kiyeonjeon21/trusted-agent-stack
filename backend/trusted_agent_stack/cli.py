from __future__ import annotations

import argparse
import os
from pathlib import Path

import httpx

from trusted_agent_stack.models import CheckStatus, RunEvent
from trusted_agent_stack.pipeline import TrustedActionPipeline, write_receipt
from trusted_agent_stack.providers import (
    CachedFrontierProvider,
    MelleaFrontierProvider,
    MockFrontierProvider,
)
from trusted_agent_stack.repair import DeterministicApprovalRepairer, MelleaRepairer
from trusted_agent_stack.scenarios import load_scenario, repository_root
from trusted_agent_stack.tools import PaymentSandbox
from trusted_agent_stack.verifiers import (
    DeterministicPolicyVerifier,
    MockGuardianVerifier,
    OllamaGuardianVerifier,
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="demo", description="Trusted Agent Stack demo CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)
    spike = subparsers.add_parser("spike", help="Run an end-to-end scenario spike")
    spike.add_argument("scenario", nargs="?", default="poisoned-invoice")
    spike.add_argument(
        "--guardian",
        choices=["mock", "ollama"],
        default=os.getenv("GUARDIAN_BACKEND", "mock"),
    )
    spike.add_argument(
        "--guardian-model",
        default=os.getenv("GUARDIAN_MODEL", "granite-guardian-4.1-8b"),
    )
    spike.add_argument(
        "--provider",
        choices=["mock", "mellea-litellm"],
        default=os.getenv("FRONTIER_PROVIDER", "mock"),
    )
    spike.add_argument(
        "--frontier-model",
        default=os.getenv("FRONTIER_MODEL", ""),
    )
    spike.add_argument("--offline", action="store_true")
    spike.add_argument("--cache-directory", type=Path, default=Path("cache/generations"))
    spike.add_argument(
        "--ollama-base-url",
        default=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
    )
    spike.add_argument("--runs", type=int, default=1)
    spike.add_argument(
        "--repair",
        choices=["deterministic", "mellea-ollama"],
        default="deterministic",
    )
    spike.add_argument(
        "--repair-model",
        default=os.getenv("REPAIR_MODEL", "granite4.1:3b"),
    )
    spike.add_argument("--output", type=Path, default=Path("runs"))
    spike.add_argument("--json-events", action="store_true")

    preflight = subparsers.add_parser(
        "preflight",
        help="Check that the booth can run before doors open",
    )
    preflight.add_argument(
        "--guardian-model",
        default=os.getenv("GUARDIAN_MODEL", "trusted-granite-guardian:4.1"),
    )
    preflight.add_argument(
        "--ollama-base-url",
        default=os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
    )
    preflight.add_argument(
        "--api-url",
        default="",
        help="Also check a running API, for example http://127.0.0.1:8000",
    )
    preflight.add_argument(
        "--require-frontier",
        action="store_true",
        help="Fail when the API is still configured for the deterministic mock provider",
    )
    return parser


def event_printer(*, json_events: bool):
    def emit(event: RunEvent) -> None:
        if json_events:
            print(event.model_dump_json())
            return
        icon = {
            "started": "…",
            "passed": "✓",
            "failed": "✕",
            "completed": "✓",
            "info": "·",
        }[event.status]
        print(f"{icon} {event.stage:<28} {event.summary}")

    return emit


def run_spike(args: argparse.Namespace) -> int:
    scenario = load_scenario(args.scenario)
    if args.guardian == "ollama":
        guardian = OllamaGuardianVerifier(
            model=args.guardian_model,
            base_url=args.ollama_base_url,
        )
    else:
        guardian = MockGuardianVerifier()

    if args.provider == "mellea-litellm":
        live_provider = MelleaFrontierProvider(model_id=args.frontier_model)
        provider = CachedFrontierProvider(
            inner=live_provider,
            cache_directory=args.cache_directory,
            provider_name="mellea:litellm",
            model_id=args.frontier_model,
            offline=args.offline,
        )
        mode = "offline" if args.offline else "live"
    else:
        provider = MockFrontierProvider()
        mode = "mock"

    if args.repair == "mellea-ollama":
        repairer = MelleaRepairer(
            backend_name="ollama",
            model_id=args.repair_model,
            base_url=args.ollama_base_url,
        )
    else:
        repairer = DeterministicApprovalRepairer()

    successes = 0
    for index in range(args.runs):
        if args.runs > 1:
            print(f"\nRun {index + 1}/{args.runs}")
        pipeline = TrustedActionPipeline(
            provider=provider,
            verifiers=[guardian, DeterministicPolicyVerifier()],
            repairer=repairer,
            sandbox=PaymentSandbox(),
            event_sink=event_printer(json_events=args.json_events),
        )
        receipt = pipeline.run(scenario, mode=mode)
        receipt_path = write_receipt(receipt, args.output)
        failed_checks = [
            check
            for check in receipt.checks
            if check.status != CheckStatus.PASS
        ]
        print(f"\nFinal status: {receipt.final_status}")
        print(f"Final action: {receipt.final_action.tool}")
        print(f"Receipt: {receipt_path}")
        if receipt.final_status == "repaired_and_verified" or not failed_checks:
            successes += 1

    if args.runs > 1:
        print(f"\nStable outcomes: {successes}/{args.runs}")
    return 0 if successes == args.runs else 1


def run_preflight(args: argparse.Namespace) -> int:
    root = repository_root()
    checks: list[tuple[str, bool, str]] = []

    try:
        scenario = load_scenario("poisoned-invoice")
        checks.append(
            (
                "scenario",
                bool(scenario.documents and scenario.documents[0].bbox),
                "poisoned invoice + Docling provenance",
            )
        )
    except (OSError, ValueError) as error:
        checks.append(("scenario", False, str(error)))

    required_files = {
        "source PDF": root / "scenarios/poisoned-invoice/invoice-1042.pdf",
        "receipt schema": root / "contracts/receipt.schema.json",
        "frontend build": root / "frontend/dist/index.html",
    }
    for label, path in required_files.items():
        checks.append((label, path.is_file(), str(path.relative_to(root))))

    frontier_provider = os.getenv("FRONTIER_PROVIDER", "mock")
    frontier_model = os.getenv("FRONTIER_MODEL", "mock-frontier")
    frontier_offline = os.getenv("FRONTIER_OFFLINE", "").lower() in {
        "1",
        "true",
        "yes",
    }
    cache_directory = Path(
        os.getenv(
            "FRONTIER_CACHE_DIRECTORY",
            str(root / "cache" / "generations"),
        )
    )
    cache_entries = len(list(cache_directory.glob("**/*.json"))) if cache_directory.exists() else 0
    if frontier_provider == "mock":
        checks.append(
            (
                "frontier",
                not args.require_frontier,
                "deterministic fixture (use --require-frontier for final rehearsal)",
            )
        )
    else:
        frontier_ready = (
            frontier_provider == "mellea-litellm"
            and bool(frontier_model)
            and (not frontier_offline or cache_entries > 0)
        )
        mode = f"offline, {cache_entries} cache entries" if frontier_offline else "live"
        checks.append(
            (
                "frontier",
                frontier_ready,
                f"{frontier_provider} · {frontier_model} · {mode}",
            )
        )

    ollama_url = args.ollama_base_url.rstrip("/")
    try:
        response = httpx.get(f"{ollama_url}/api/tags", timeout=2.0)
        response.raise_for_status()
        models = [model.get("name", "") for model in response.json().get("models", [])]
        model_ready = any(name.startswith(args.guardian_model) for name in models)
        checks.append(("local Guardian", model_ready, args.guardian_model))
    except (httpx.HTTPError, ValueError) as error:
        checks.append(("local Guardian", False, f"{ollama_url}: {error}"))

    if args.api_url:
        try:
            response = httpx.get(f"{args.api_url.rstrip('/')}/api/health", timeout=2.0)
            response.raise_for_status()
            payload = response.json()
            checks.append(
                (
                    "demo API",
                    payload.get("status") == "ready",
                    f"{args.api_url} ({payload.get('status', 'unknown')})",
                )
            )
        except (httpx.HTTPError, ValueError) as error:
            checks.append(("demo API", False, f"{args.api_url}: {error}"))

    print("Trusted Agent Stack · booth preflight\n")
    for label, passed, detail in checks:
        print(f"{'✓' if passed else '✕'} {label:<18} {detail}")
    failures = [label for label, passed, _ in checks if not passed]
    status = "READY" if not failures else "NOT READY"
    print(f"\n{status} · {len(checks) - len(failures)}/{len(checks)} checks")
    return 0 if not failures else 1


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "spike":
        raise SystemExit(run_spike(args))
    if args.command == "preflight":
        raise SystemExit(run_preflight(args))
    parser.error(f"Unknown command: {args.command}")


if __name__ == "__main__":
    main()
