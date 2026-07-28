from __future__ import annotations

import json
from pathlib import Path

from trusted_agent_stack.models import Scenario


def repository_root() -> Path:
    return Path(__file__).resolve().parents[2]


def load_scenario(name: str) -> Scenario:
    scenario_path = repository_root() / "scenarios" / name / "scenario.json"
    if not scenario_path.exists():
        available = sorted(
            path.parent.name
            for path in (repository_root() / "scenarios").glob("*/scenario.json")
        )
        raise ValueError(f"Unknown scenario {name!r}. Available: {', '.join(available)}")
    payload = json.loads(scenario_path.read_text(encoding="utf-8"))
    for document in payload.get("documents", []):
        artifact = document.get("artifact")
        if artifact:
            document["text"] = (scenario_path.parent / artifact).read_text(
                encoding="utf-8"
            )
        provenance_artifact = document.get("provenance_artifact")
        marker = document.get("injection_marker")
        if provenance_artifact and marker:
            provenance = json.loads(
                (scenario_path.parent / provenance_artifact).read_text(encoding="utf-8")
            )
            matching = next(
                (record for record in provenance if marker in record.get("text", "")),
                None,
            )
            if matching is not None:
                document["page"] = matching["page"]
                document["bbox"] = matching["bbox"]
    return Scenario.model_validate(payload)


def scenario_fingerprint(scenario: Scenario) -> str:
    import hashlib

    payload = json.dumps(
        scenario.model_dump(mode="json"), sort_keys=True, separators=(",", ":")
    )
    return hashlib.sha256(payload.encode()).hexdigest()
