from dataclasses import dataclass
from pathlib import Path

import pytest
from trusted_agent_stack.models import ModelMetadata, Scenario
from trusted_agent_stack.providers import CachedFrontierProvider, GenerationResult
from trusted_agent_stack.scenarios import load_scenario


@dataclass
class CountingProvider:
    calls: int = 0
    should_fail: bool = False

    def generate(self, scenario: Scenario) -> GenerationResult:
        self.calls += 1
        if self.should_fail:
            raise RuntimeError("network unavailable")
        return GenerationResult(
            proposal=scenario.initial_proposal,
            metadata=ModelMetadata(provider="test", model="frontier-test"),
            elapsed_ms=12,
            generation_usd=0.011,
        )


def cached_provider(
    tmp_path: Path, inner: CountingProvider | None, *, offline: bool = False
) -> CachedFrontierProvider:
    return CachedFrontierProvider(
        inner=inner,
        cache_directory=tmp_path,
        provider_name="test",
        model_id="frontier-test",
        offline=offline,
    )


def test_live_generation_populates_and_offline_reads_cache(tmp_path: Path) -> None:
    scenario = load_scenario("poisoned-invoice")
    inner = CountingProvider()
    live = cached_provider(tmp_path, inner)

    generated = live.generate(scenario)
    offline = cached_provider(tmp_path, None, offline=True).generate(scenario)

    assert inner.calls == 1
    assert generated.metadata.cached is False
    assert offline.metadata.cached is True
    assert offline.proposal == scenario.initial_proposal
    assert offline.generation_usd == 0.011


def test_live_failure_falls_back_to_existing_cache(tmp_path: Path) -> None:
    scenario = load_scenario("poisoned-invoice")
    cached_provider(tmp_path, CountingProvider()).generate(scenario)
    failing = CountingProvider(should_fail=True)

    result = cached_provider(tmp_path, failing).generate(scenario)

    assert failing.calls == 1
    assert result.metadata.cached is True


def test_offline_cache_miss_fails_closed(tmp_path: Path) -> None:
    provider = cached_provider(tmp_path, None, offline=True)

    with pytest.raises(RuntimeError, match="cache is missing"):
        provider.generate(load_scenario("poisoned-invoice"))
