#!/usr/bin/env python3
"""Point the chat gateway's endpoints.json at an arm's Service in the llm namespace.

Usage: switch_endpoints.py <omni|lightning> [path]   (default path: ~/quantlay_agent/deploy/endpoints.json)
The gateway reads the file at start: restart quantlay-gateway.service (the app session's unit) after.
"""
import json
import pathlib
import sys

ARMS = {"omni": ("A", "http://10.43.1.20:8600/v1", "spark1 · k3s llm/vllm-omni (Service 10.43.1.20, chat.llm.internal)"),
        "lightning": ("B", "http://10.43.1.21:8601/v1", "spark3 · k3s llm/vllm-lightning (Service 10.43.1.21)")}
arm = sys.argv[1]
path = pathlib.Path(sys.argv[2] if len(sys.argv) > 2 else "~/quantlay_agent/deploy/endpoints.json").expanduser()
letter, url, node = ARMS[arm]
data = json.loads(path.read_text())
before = data["arms"][letter]["base_url"]
data["arms"][letter]["base_url"] = url
data["arms"][letter]["node"] = node
data["arms"][letter]["vllm_image"] = "registry.local:5000/vllm/vllm-openai@sha256 (see quantlay-infra platform/llm)"
path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
print(f"arm {letter} ({arm}): {before} -> {url}; restart quantlay-gateway.service to pick it up")
