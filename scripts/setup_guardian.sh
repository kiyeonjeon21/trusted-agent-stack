#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MODEL_DIR="${REPO_ROOT}/artifacts/models/granite-guardian-4.1-8b"
MODEL_FILE="${MODEL_DIR}/granite-guardian-4.1-8b-Q4_K_M.gguf"
MODEL_REPO="ibm-granite/granite-guardian-4.1-8b-GGUF"
MODEL_TAG="trusted-granite-guardian:4.1"

if [[ ! -f "${MODEL_FILE}" ]]; then
  mkdir -p "${MODEL_DIR}"
  HF_HUB_DISABLE_XET=1 hf download \
    "${MODEL_REPO}" \
    "granite-guardian-4.1-8b-Q4_K_M.gguf" \
    --local-dir "${MODEL_DIR}"
fi

ollama create "${MODEL_TAG}" \
  --file "${REPO_ROOT}/ops/ollama/Modelfile.guardian-4.1"

ollama show "${MODEL_TAG}"
