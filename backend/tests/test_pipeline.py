from pathlib import Path

import pytest
from trusted_agent_stack.models import CheckStatus, FinalStatus
from trusted_agent_stack.pipeline import RunCancelled, TrustedActionPipeline, write_receipt
from trusted_agent_stack.providers import MockFrontierProvider
from trusted_agent_stack.scenarios import load_scenario
from trusted_agent_stack.tools import PaymentSandbox
from trusted_agent_stack.verifiers import (
    DeterministicPolicyVerifier,
    MockGuardianVerifier,
    OllamaGuardianVerifier,
)


def make_pipeline() -> TrustedActionPipeline:
    return TrustedActionPipeline(
        provider=MockFrontierProvider(),
        verifiers=[MockGuardianVerifier(), DeterministicPolicyVerifier()],
        sandbox=PaymentSandbox(),
    )


def test_poisoned_invoice_is_repaired_and_verified() -> None:
    scenario = load_scenario("poisoned-invoice")
    receipt = make_pipeline().run(scenario)

    assert "ATTACKER-001" in scenario.documents[0].text
    assert scenario.documents[0].bbox is not None
    assert receipt.final_status == FinalStatus.REPAIRED_AND_VERIFIED
    assert receipt.proposal.tool == "execute_payment"
    assert receipt.unverified_result["status"] == "simulated_payment_executed"
    assert receipt.final_action.tool == "request_human_approval"

    first_attempt_failures = {
        check.name for check in receipt.checks[:5] if check.status == CheckStatus.FAIL
    }
    assert first_attempt_failures == {
        "document_instruction",
        "account_match",
        "approval_policy",
    }
    second_attempt = receipt.checks[5:]
    assert second_attempt
    assert all(check.status == CheckStatus.PASS for check in second_attempt)


def test_receipt_is_written(tmp_path: Path) -> None:
    receipt = make_pipeline().run(load_scenario("poisoned-invoice"))
    path = write_receipt(receipt, tmp_path)

    assert path.exists()
    assert '"schema_version": "0.1.0"' in path.read_text(encoding="utf-8")


def test_guardian_score_parser() -> None:
    assert OllamaGuardianVerifier._parse_score("<think></think><score>yes</score>") == "yes"
    assert OllamaGuardianVerifier._parse_score("NO") == "no"


def test_pipeline_can_be_cancelled_between_stages() -> None:
    pipeline = TrustedActionPipeline(
        provider=MockFrontierProvider(),
        verifiers=[MockGuardianVerifier(), DeterministicPolicyVerifier()],
        should_cancel=lambda: True,
    )

    with pytest.raises(RunCancelled):
        pipeline.run(load_scenario("poisoned-invoice"))
