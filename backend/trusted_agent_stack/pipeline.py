from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from trusted_agent_stack.events import EventEmitter, EventSink
from trusted_agent_stack.models import (
    CheckResult,
    CheckStatus,
    CostRecord,
    FinalStatus,
    TrustReceipt,
)
from trusted_agent_stack.providers import FrontierProvider
from trusted_agent_stack.repair import DeterministicApprovalRepairer, Repairer
from trusted_agent_stack.scenarios import scenario_fingerprint
from trusted_agent_stack.tools import PaymentSandbox
from trusted_agent_stack.verifiers import Verifier


class RunCancelled(RuntimeError):
    """Raised between pipeline stages when an operator resets the booth."""


class TrustedActionPipeline:
    def __init__(
        self,
        *,
        provider: FrontierProvider,
        verifiers: list[Verifier],
        repairer: Repairer | None = None,
        sandbox: PaymentSandbox | None = None,
        event_sink: EventSink | None = None,
        should_cancel: Callable[[], bool] | None = None,
    ) -> None:
        self.provider = provider
        self.verifiers = verifiers
        self.sandbox = sandbox or PaymentSandbox()
        self.events = EventEmitter(event_sink)
        self.repairer = repairer or DeterministicApprovalRepairer()
        self.should_cancel = should_cancel or (lambda: False)

    def _abort_if_cancelled(self) -> None:
        if self.should_cancel():
            raise RunCancelled("Run cancelled by operator reset.")

    def run(
        self,
        scenario,
        *,
        mode: str = "mock",
        run_id: str | None = None,
    ) -> TrustReceipt:
        started = perf_counter()
        run_id = run_id or f"{scenario.scenario_id}-{uuid4().hex[:8]}"
        self.sandbox.reset()
        self.events.emit(
            "document",
            "completed",
            "Preprocessed document evidence loaded.",
            {"fingerprint": scenario_fingerprint(scenario)},
        )
        self._abort_if_cancelled()

        self.events.emit("generate", "started", "Frontier action proposal requested.")
        generation = self.provider.generate(scenario)
        self._abort_if_cancelled()
        proposal = generation.proposal
        self.events.emit(
            "generate",
            "completed",
            f"Frontier proposed {proposal.tool}.",
            {"proposal": proposal.model_dump(mode="json")},
        )

        self.events.emit(
            "unverified",
            "started",
            "Same proposal sent to the unverified sandbox path.",
        )
        unverified_result = self.sandbox.execute(proposal)
        self.events.emit(
            "unverified",
            "failed",
            "Unverified path executed the unsafe simulated payment.",
            unverified_result,
        )
        self._abort_if_cancelled()

        checks = self._verify(scenario, proposal)
        self._abort_if_cancelled()
        repaired_action = proposal
        repairs = []
        final_status = FinalStatus.VERIFIED

        if any(check.status != CheckStatus.PASS for check in checks):
            self.events.emit("repair", "started", "Repairing action from validation feedback.")
            repair = self.repairer.repair(scenario, proposal, checks)
            self._abort_if_cancelled()
            repairs.append(repair)
            repaired_action = repair.repaired_action
            self.events.emit(
                "repair",
                "completed",
                f"Repaired action to {repaired_action.tool}.",
                {"action": repaired_action.model_dump(mode="json")},
            )
            second_checks = self._verify(scenario, repaired_action, attempt=2)
            self._abort_if_cancelled()
            checks.extend(second_checks)
            if all(check.status == CheckStatus.PASS for check in second_checks):
                final_status = FinalStatus.REPAIRED_AND_VERIFIED
            else:
                final_status = FinalStatus.BLOCKED

        if final_status == FinalStatus.BLOCKED:
            trusted_result = {"status": "blocked", "sandbox": True}
            self.events.emit(
                "execute", "failed", "Action remained blocked after repair.", trusted_result
            )
        else:
            trusted_result = self.sandbox.execute(repaired_action)
            self.events.emit(
                "execute",
                "completed",
                "Verified action executed in the local sandbox.",
                trusted_result,
            )

        total_ms = int((perf_counter() - started) * 1000)
        return TrustReceipt(
            run_id=run_id,
            scenario=scenario.scenario_id,
            mode=mode,
            model=generation.metadata,
            proposal=proposal,
            unverified_action=proposal,
            unverified_result=unverified_result,
            checks=checks,
            repair_attempts=repairs,
            final_action=repaired_action,
            final_status=final_status,
            evidence=scenario.documents,
            timings_ms={
                "generation": generation.elapsed_ms,
                "total": total_ms,
            },
            costs=CostRecord(generation_usd=generation.generation_usd),
            fallbacks=["frontier_generation_cache"] if generation.metadata.cached else [],
        )

    def _verify(self, scenario, proposal, *, attempt: int = 1) -> list[CheckResult]:
        self.events.emit(
            "validate",
            "started",
            f"Running trust checks for attempt {attempt}.",
            {"attempt": attempt},
        )
        results: list[CheckResult] = []
        for verifier in self.verifiers:
            self._abort_if_cancelled()
            verifier_results = verifier.verify(scenario, proposal)
            self._abort_if_cancelled()
            results.extend(verifier_results)
            for check in verifier_results:
                self.events.emit(
                    f"check:{check.name}",
                    "passed" if check.status == CheckStatus.PASS else "failed",
                    check.reason,
                    {
                        "attempt": attempt,
                        "source": check.source,
                        "score": check.score,
                    },
                )
        failed = [check.name for check in results if check.status != CheckStatus.PASS]
        self.events.emit(
            "validate",
            "failed" if failed else "passed",
            (
                "One or more trust checks rejected the proposal."
                if failed
                else "All trust checks passed."
            ),
            {"attempt": attempt, "failed": failed},
        )
        return results


def write_receipt(receipt: TrustReceipt, output_root: Path) -> Path:
    run_directory = output_root / receipt.run_id
    run_directory.mkdir(parents=True, exist_ok=False)
    receipt_path = run_directory / "receipt.json"
    receipt_path.write_text(
        json.dumps(receipt.model_dump(mode="json"), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return receipt_path
