from __future__ import annotations

import json
import os
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from uuid import uuid4

import httpx
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from trusted_agent_stack.models import RunEvent, TrustReceipt
from trusted_agent_stack.pipeline import RunCancelled, TrustedActionPipeline, write_receipt
from trusted_agent_stack.providers import (
    CachedFrontierProvider,
    FrontierProvider,
    MelleaFrontierProvider,
    MockFrontierProvider,
)
from trusted_agent_stack.scenarios import load_scenario, repository_root
from trusted_agent_stack.tools import PaymentSandbox
from trusted_agent_stack.verifiers import (
    DeterministicPolicyVerifier,
    MockGuardianVerifier,
    OllamaGuardianVerifier,
)


class StartRunRequest(BaseModel):
    scenario: str = "poisoned-invoice"
    guardian: Literal["mock", "ollama"] = "ollama"


class StartRunResponse(BaseModel):
    run_id: str
    events_url: str


@dataclass
class ManagedRun:
    run_id: str
    events: list[RunEvent] = field(default_factory=list)
    receipt: TrustReceipt | None = None
    error: str | None = None
    finished: bool = False
    cancelled: bool = False
    condition: threading.Condition = field(default_factory=threading.Condition)

    def add_event(self, event: RunEvent) -> None:
        with self.condition:
            if self.cancelled:
                return
            self.events.append(event)
            self.condition.notify_all()

    def finish(
        self,
        *,
        receipt: TrustReceipt | None = None,
        error: str | None = None,
    ) -> None:
        with self.condition:
            if self.cancelled:
                return
            self.receipt = receipt
            self.error = error
            self.finished = True
            self.condition.notify_all()

    def cancel(self) -> None:
        with self.condition:
            self.cancelled = True
            self.finished = True
            self.condition.notify_all()


class RunManager:
    def __init__(self) -> None:
        self._runs: dict[str, ManagedRun] = {}
        self._lock = threading.Lock()
        self._execution_lock = threading.Lock()

    def start(self, request: StartRunRequest) -> ManagedRun:
        run_id = f"{request.scenario}-{uuid4().hex[:8]}"
        managed = ManagedRun(run_id=run_id)
        with self._lock:
            self._runs[run_id] = managed
        thread = threading.Thread(
            target=self._execute,
            args=(managed, request),
            name=f"demo-{run_id}",
            daemon=True,
        )
        thread.start()
        return managed

    def get(self, run_id: str) -> ManagedRun:
        with self._lock:
            managed = self._runs.get(run_id)
        if managed is None:
            raise KeyError(run_id)
        return managed

    def reset(self) -> None:
        with self._lock:
            runs = list(self._runs.values())
            self._runs = {}
        for run in runs:
            if not run.finished:
                run.cancel()

    def _execute(self, managed: ManagedRun, request: StartRunRequest) -> None:
        try:
            with self._execution_lock:
                scenario = load_scenario(request.scenario)
                provider, mode = configured_frontier_provider()
                if request.guardian == "ollama":
                    guardian = OllamaGuardianVerifier(
                        model=os.getenv(
                            "GUARDIAN_MODEL", "trusted-granite-guardian:4.1"
                        ),
                        base_url=os.getenv(
                            "OLLAMA_BASE_URL", "http://127.0.0.1:11434"
                        ),
                    )
                else:
                    guardian = MockGuardianVerifier()
                pipeline = TrustedActionPipeline(
                    provider=provider,
                    verifiers=[guardian, DeterministicPolicyVerifier()],
                    sandbox=PaymentSandbox(),
                    event_sink=managed.add_event,
                    should_cancel=lambda: managed.cancelled,
                )
                receipt = pipeline.run(
                    scenario,
                    mode=mode,
                    run_id=managed.run_id,
                )
                write_receipt(receipt, repository_root() / "runs")
                managed.finish(receipt=receipt)
        except RunCancelled:
            return
        except Exception as error:
            managed.finish(error=f"{type(error).__name__}: {error}")


def configured_frontier_provider() -> tuple[FrontierProvider, str]:
    provider_name = os.getenv("FRONTIER_PROVIDER", "mock")
    if provider_name == "mock":
        return MockFrontierProvider(), "mock"
    if provider_name != "mellea-litellm":
        raise ValueError(f"Unsupported FRONTIER_PROVIDER: {provider_name}")

    model_id = os.getenv("FRONTIER_MODEL", "")
    if not model_id:
        raise ValueError("FRONTIER_MODEL is required for mellea-litellm.")
    offline = os.getenv("FRONTIER_OFFLINE", "").lower() in {"1", "true", "yes"}
    cache_directory = Path(
        os.getenv(
            "FRONTIER_CACHE_DIRECTORY",
            str(repository_root() / "cache" / "generations"),
        )
    )
    inner = None if offline else MelleaFrontierProvider(model_id=model_id)
    return (
        CachedFrontierProvider(
            inner=inner,
            cache_directory=cache_directory,
            provider_name="mellea:litellm",
            model_id=model_id,
            offline=offline,
        ),
        "offline" if offline else "live",
    )


manager = RunManager()
app = FastAPI(title="Trusted Agent Stack", version="0.1.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health() -> dict:
    ollama_url = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    guardian_model = os.getenv(
        "GUARDIAN_MODEL", "trusted-granite-guardian:4.1"
    )
    guardian_ready = False
    try:
        response = httpx.get(f"{ollama_url}/api/tags", timeout=1.5)
        response.raise_for_status()
        guardian_ready = any(
            model.get("name", "").startswith(guardian_model)
            for model in response.json().get("models", [])
        )
    except (httpx.HTTPError, ValueError):
        pass

    scenario_ready = (
        repository_root()
        / "scenarios"
        / "poisoned-invoice"
        / "docling"
        / "document.md"
    ).exists()
    frontier_provider = os.getenv("FRONTIER_PROVIDER", "mock")
    frontier_model = os.getenv("FRONTIER_MODEL", "mock-frontier")
    frontier_offline = os.getenv("FRONTIER_OFFLINE", "").lower() in {"1", "true", "yes"}
    cache_directory = Path(
        os.getenv(
            "FRONTIER_CACHE_DIRECTORY",
            str(repository_root() / "cache" / "generations"),
        )
    )
    cache_entries = len(list(cache_directory.glob("**/*.json"))) if cache_directory.exists() else 0
    frontier_ready = (
        frontier_provider == "mock"
        or (
            frontier_provider == "mellea-litellm"
            and bool(frontier_model)
            and (not frontier_offline or cache_entries > 0)
        )
    )
    return {
        "status": (
            "ready"
            if guardian_ready and scenario_ready and frontier_ready
            else "degraded"
        ),
        "guardian": {
            "ready": guardian_ready,
            "model": guardian_model,
            "local": True,
        },
        "scenario": {"ready": scenario_ready, "name": "poisoned-invoice"},
        "frontier": {
            "mode": "offline" if frontier_offline else frontier_provider,
            "provider": frontier_provider,
            "model": frontier_model,
            "cache_entries": cache_entries,
            "ready": frontier_ready,
        },
    }


@app.post("/api/runs", response_model=StartRunResponse)
def start_run(request: StartRunRequest) -> StartRunResponse:
    try:
        load_scenario(request.scenario)
    except ValueError as error:
        raise HTTPException(status_code=404, detail=str(error)) from error
    managed = manager.start(request)
    return StartRunResponse(
        run_id=managed.run_id,
        events_url=f"/api/runs/{managed.run_id}/events",
    )


@app.get("/api/runs/{run_id}")
def get_run(run_id: str) -> dict:
    try:
        managed = manager.get(run_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail="Unknown run") from error
    return {
        "run_id": managed.run_id,
        "finished": managed.finished,
        "error": managed.error,
        "events": [event.model_dump(mode="json") for event in managed.events],
        "receipt": (
            managed.receipt.model_dump(mode="json") if managed.receipt is not None else None
        ),
    }


@app.get("/api/runs/{run_id}/events")
def stream_run(run_id: str) -> StreamingResponse:
    try:
        managed = manager.get(run_id)
    except KeyError as error:
        raise HTTPException(status_code=404, detail="Unknown run") from error

    def generate():
        cursor = 0
        while True:
            with managed.condition:
                managed.condition.wait_for(
                    lambda current_cursor=cursor: (
                        len(managed.events) > current_cursor or managed.finished
                    ),
                    timeout=10,
                )
                new_events = managed.events[cursor:]
                cursor = len(managed.events)
                finished = managed.finished
                receipt = managed.receipt
                error = managed.error
            for event in new_events:
                yield f"event: stage\ndata: {event.model_dump_json()}\n\n"
            if finished:
                if receipt is not None:
                    payload = json.dumps(receipt.model_dump(mode="json"), ensure_ascii=False)
                    yield f"event: receipt\ndata: {payload}\n\n"
                elif error is not None:
                    yield f"event: error\ndata: {json.dumps({'message': error})}\n\n"
                yield "event: done\ndata: {}\n\n"
                return
            if not new_events:
                yield f": heartbeat {int(time.time())}\n\n"

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@app.post("/api/reset")
def reset() -> dict:
    manager.reset()
    return {"status": "reset"}


def main() -> None:
    import uvicorn

    uvicorn.run(
        "trusted_agent_stack.api:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
    )
