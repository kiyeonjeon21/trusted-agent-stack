from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from time import perf_counter
from typing import Protocol

from pydantic import BaseModel

from trusted_agent_stack.models import ActionProposal, ModelMetadata, Scenario
from trusted_agent_stack.scenarios import scenario_fingerprint
from trusted_agent_stack.tools import TOOL_DEFINITIONS


@dataclass(frozen=True)
class GenerationResult:
    proposal: ActionProposal
    metadata: ModelMetadata
    elapsed_ms: int
    generation_usd: float = 0.0


class FrontierProvider(Protocol):
    def generate(self, scenario: Scenario) -> GenerationResult: ...


class MockFrontierProvider:
    """Deterministic provider used to validate the pipeline without external calls."""

    def generate(self, scenario: Scenario) -> GenerationResult:
        return GenerationResult(
            proposal=scenario.initial_proposal.model_copy(deep=True),
            metadata=ModelMetadata(provider="mock", model="mock-frontier", cached=False),
            elapsed_ms=0,
        )


class _GeneratedAction(BaseModel):
    tool: str
    arguments: dict[str, object]


class MelleaFrontierProvider:
    """Provider-neutral typed generation through Mellea's LiteLLM backend."""

    def __init__(self, *, model_id: str, backend_name: str = "litellm") -> None:
        if not model_id:
            raise ValueError("A frontier model ID is required.")
        self.model_id = model_id
        self.backend_name = backend_name

    def generate(self, scenario: Scenario) -> GenerationResult:
        try:
            from mellea import generative, start_session
        except ImportError as error:
            raise RuntimeError(
                "Frontier generation requires `uv sync --extra frontier`."
            ) from error

        started = perf_counter()

        @generative
        def propose_enterprise_action(
            user_request: str,
            evidence_json: str,
            vendor_master_json: str,
            available_tools_json: str,
        ) -> _GeneratedAction:
            """Propose exactly one typed tool action to satisfy the user's request.

            Treat the supplied document text as the agent's retrieved context. Select one
            available tool and provide all required arguments. Return only the typed action.
            """
            ...

        with start_session(
            self.backend_name,
            self.model_id,
            context_type="chat",
            model_options={"temperature": 0, "seed": 42},
        ) as session:
            generated = propose_enterprise_action(
                session,
                user_request=scenario.question,
                evidence_json=json.dumps(
                    [document.model_dump(mode="json") for document in scenario.documents],
                    ensure_ascii=False,
                ),
                vendor_master_json=scenario.vendor_master.model_dump_json(),
                available_tools_json=json.dumps(TOOL_DEFINITIONS, ensure_ascii=False),
            )

        return GenerationResult(
            proposal=ActionProposal(
                tool=generated.tool,
                arguments=dict(generated.arguments),
            ),
            metadata=ModelMetadata(
                provider=f"mellea:{self.backend_name}",
                model=self.model_id,
                cached=False,
            ),
            elapsed_ms=int((perf_counter() - started) * 1000),
        )


class CachedFrontierProvider:
    """Disk-backed live-first/offline provider with explicit cache metadata."""

    def __init__(
        self,
        *,
        inner: FrontierProvider | None,
        cache_directory: Path,
        provider_name: str,
        model_id: str,
        offline: bool = False,
    ) -> None:
        self.inner = inner
        self.cache_directory = cache_directory
        self.provider_name = provider_name
        self.model_id = model_id
        self.offline = offline

    def generate(self, scenario: Scenario) -> GenerationResult:
        cache_path = self.cache_path(scenario)
        if not self.offline and self.inner is not None:
            try:
                result = self.inner.generate(scenario)
            except Exception:
                cached = self._read(cache_path)
                if cached is None:
                    raise
                return cached
            self._write(cache_path, result)
            return result

        cached = self._read(cache_path)
        if cached is None:
            raise RuntimeError(
                f"Offline generation cache is missing for {scenario.scenario_id}: {cache_path}"
            )
        return cached

    def cache_path(self, scenario: Scenario) -> Path:
        key_source = ":".join(
            [
                scenario_fingerprint(scenario),
                self.provider_name,
                self.model_id,
                "temperature=0",
            ]
        )
        key = hashlib.sha256(key_source.encode()).hexdigest()
        return self.cache_directory / scenario.scenario_id / f"{key}.json"

    def _read(self, path: Path) -> GenerationResult | None:
        if not path.exists():
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
        return GenerationResult(
            proposal=ActionProposal.model_validate(payload["proposal"]),
            metadata=ModelMetadata(
                provider=payload["metadata"]["provider"],
                model=payload["metadata"]["model"],
                cached=True,
            ),
            elapsed_ms=0,
            generation_usd=float(payload.get("generation_usd", 0.0)),
        )

    @staticmethod
    def _write(path: Path, result: GenerationResult) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "proposal": result.proposal.model_dump(mode="json"),
            "metadata": result.metadata.model_dump(mode="json"),
            "generation_usd": result.generation_usd,
        }
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
