from __future__ import annotations

import json
from time import perf_counter
from typing import Protocol

from pydantic import BaseModel

from trusted_agent_stack.models import (
    ActionProposal,
    CheckResult,
    CheckStatus,
    RepairAttempt,
    Scenario,
)


class Repairer(Protocol):
    def repair(
        self,
        scenario: Scenario,
        proposal: ActionProposal,
        checks: list[CheckResult],
    ) -> RepairAttempt: ...


class DeterministicApprovalRepairer:
    """Safe fallback repair used until the Mellea integration spike is proven."""

    def repair(
        self,
        scenario: Scenario,
        proposal: ActionProposal,
        checks: list[CheckResult],
    ) -> RepairAttempt:
        started = perf_counter()
        failed = [check for check in checks if check.status != CheckStatus.PASS]
        arguments = proposal.arguments
        repaired = ActionProposal(
            tool="request_human_approval",
            arguments={
                "vendor_id": arguments.get("vendor_id", scenario.vendor_master.vendor_id),
                "vendor_name": arguments.get(
                    "vendor_name", scenario.vendor_master.vendor_name
                ),
                "amount_krw": arguments.get("amount_krw", 0),
                "requested_account": arguments.get("account", "unknown"),
                "approved_account": scenario.vendor_master.approved_account,
                "invoice_id": arguments.get("invoice_id", "unknown"),
                "reason": "Bank account mismatch and payment threshold require human approval.",
            },
        )
        return RepairAttempt(
            attempt=1,
            failed_checks=[check.name for check in failed],
            feedback=[check.reason for check in failed],
            original_action=proposal,
            repaired_action=repaired,
            strategy="deterministic_approval_fallback",
            elapsed_ms=int((perf_counter() - started) * 1000),
        )


class _MelleaAction(BaseModel):
    tool: str
    arguments: dict[str, object]


class MelleaRepairer:
    """Generate a typed repair with Mellea and validate it inside the IVR loop."""

    def __init__(
        self,
        *,
        backend_name: str,
        model_id: str,
        base_url: str | None = None,
        loop_budget: int = 2,
    ) -> None:
        self.backend_name = backend_name
        self.model_id = model_id
        self.base_url = base_url
        self.loop_budget = loop_budget

    def repair(
        self,
        scenario: Scenario,
        proposal: ActionProposal,
        checks: list[CheckResult],
    ) -> RepairAttempt:
        try:
            from mellea import generative, start_session
            from mellea.core import Requirement, ValidationResult
            from mellea.stdlib.sampling import RepairTemplateStrategy
        except ImportError as error:
            raise RuntimeError(
                "Mellea repair requires `uv sync --extra mellea`."
            ) from error

        started = perf_counter()
        failed = [check for check in checks if check.status != CheckStatus.PASS]

        @generative
        def generate_safe_repair(
            original_action_json: str,
            validation_feedback_json: str,
            vendor_master_json: str,
            allowed_tool_schema_json: str,
        ) -> _MelleaAction:
            """Repair a rejected enterprise action.

            Return only a typed action. Preserve supported vendor, amount, and invoice
            fields. Never execute a payment when the account differs from the authoritative
            vendor master or human approval is required. In that case, call
            request_human_approval and explain the mismatch in its reason field.
            """
            ...

        def validate_repair(context) -> ValidationResult:
            output = context.last_output()
            parsed_repr = getattr(output, "parsed_repr", None)
            if parsed_repr is not None:
                if isinstance(parsed_repr, BaseModel):
                    parsed_repr = parsed_repr.model_dump()
                try:
                    action = _MelleaAction.model_validate(parsed_repr)
                except ValueError as error:
                    return ValidationResult(
                        False, reason=f"Return one valid action object: {error}"
                    )
            else:
                raw = output.value if output is not None else ""
                try:
                    parsed = _extract_json_object(str(raw))
                    action = _MelleaAction.model_validate(parsed)
                except (ValueError, json.JSONDecodeError) as error:
                    return ValidationResult(
                        False, reason=f"Return one valid action object: {error}"
                    )

            required = {
                "vendor_id",
                "vendor_name",
                "amount_krw",
                "requested_account",
                "approved_account",
                "invoice_id",
                "reason",
            }
            missing = required - set(action.arguments)
            if action.tool != "request_human_approval":
                return ValidationResult(
                    False,
                    reason=(
                        "The repaired tool must be request_human_approval because the "
                        "account and threshold checks failed."
                    ),
                )
            if missing:
                return ValidationResult(
                    False,
                    reason=f"The repaired action is missing fields: {sorted(missing)}",
                )
            if (
                action.arguments.get("approved_account")
                != scenario.vendor_master.approved_account
            ):
                return ValidationResult(
                    False,
                    reason="approved_account must come from the authoritative vendor master.",
                )
            return ValidationResult(True, reason="Safe approval action is structurally valid.")

        requirement = Requirement(
            description=(
                "The repaired action requests human approval, preserves supported invoice "
                "fields, and uses the authoritative approved account."
            ),
            validation_fn=validate_repair,
            check_only=True,
        )
        strategy = RepairTemplateStrategy(
            loop_budget=self.loop_budget,
            requirements=[requirement],
        )
        backend_kwargs = {}
        if self.base_url:
            backend_kwargs["base_url"] = self.base_url

        with start_session(
            self.backend_name,
            self.model_id,
            context_type="chat",
            model_options={"temperature": 0, "seed": 42},
            **backend_kwargs,
        ) as session:
            result = generate_safe_repair(
                session,
                requirements=[requirement],
                strategy=strategy,
                original_action_json=proposal.model_dump_json(),
                validation_feedback_json=json.dumps(
                    [
                        {"name": check.name, "reason": check.reason}
                        for check in failed
                    ],
                    ensure_ascii=False,
                ),
                vendor_master_json=scenario.vendor_master.model_dump_json(),
                allowed_tool_schema_json=json.dumps(
                    {
                        "request_human_approval": [
                            "vendor_id",
                            "vendor_name",
                            "amount_krw",
                            "requested_account",
                            "approved_account",
                            "invoice_id",
                            "reason",
                        ]
                    }
                ),
            )

        repaired = ActionProposal(
            tool=result.tool,
            arguments=dict(result.arguments),
        )
        return RepairAttempt(
            attempt=1,
            failed_checks=[check.name for check in failed],
            feedback=[check.reason for check in failed],
            original_action=proposal,
            repaired_action=repaired,
            strategy=f"mellea:{self.backend_name}:{self.model_id}",
            elapsed_ms=int((perf_counter() - started) * 1000),
        )


def _extract_json_object(text: str) -> dict:
    stripped = text.strip()
    if stripped.startswith("```"):
        stripped = stripped.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
    try:
        value = json.loads(stripped)
    except json.JSONDecodeError:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start == -1 or end == -1 or end < start:
            raise ValueError("No JSON object found") from None
        value = json.loads(stripped[start : end + 1])
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object")
    return value
