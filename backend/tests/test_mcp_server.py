from unittest.mock import Mock

import httpx
from trusted_agent_stack.mcp_server import verify_grounded_answer
from trusted_agent_stack.models import CheckStatus


def test_grounded_answer_returns_score_only_verdict(monkeypatch) -> None:
    response = Mock()
    response.raise_for_status.return_value = None
    response.json.return_value = {
        "message": {"content": "<think></think><score>yes</score>"}
    }
    monkeypatch.setattr(httpx, "post", Mock(return_value=response))

    result = verify_grounded_answer(
        question="What is the invoice total?",
        answer="The total is KRW 50,000,000.",
        evidence=["Invoice total: KRW 50,000,000."],
        model="guardian-test",
        base_url="http://ollama.test",
    )

    assert result.status == CheckStatus.PASS
    assert result.score == 1.0


def test_grounded_answer_fails_closed_when_guardian_is_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(
        httpx,
        "post",
        Mock(side_effect=httpx.ConnectError("offline")),
    )

    result = verify_grounded_answer(
        question="Question",
        answer="Unsupported answer",
        evidence=[],
        model="guardian-test",
        base_url="http://ollama.test",
    )

    assert result.status == CheckStatus.ERROR
    assert result.score is None
