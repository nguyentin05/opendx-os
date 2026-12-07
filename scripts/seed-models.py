#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Set up the AI providers, models and slots of a running stack from
environment variables, through the same AI Management API the UI calls.

    scripts/seed-models.py                     apply .env.models (re-runnable)
    scripts/seed-models.py --env-file FILE     use another file
    scripts/seed-models.py --dry-run           print what would change

The model variables live in their own file, `.env.models` (copy
`.env.models.example`; Git ignores it), not in `.env`; a variable exported in
the shell overrides the file. The stack's ports and the Keycloak admin
password still come from `.env`, as for seed-demo.py. For each slot LLM,
EMBEDDING, VLM and RERANKER (a slot without AI_<SLOT>_MODEL is skipped):

    AI_<SLOT>_MODEL          model name served by the provider
    AI_<SLOT>_ENDPOINT       provider base URL (HOSTED needs https)
    AI_<SLOT>_EXECUTION      HOSTED or LOCAL
    AI_<SLOT>_PROTOCOL       a gateway protocol: openai, groq, deepseek,
                             ollama, vllm, huggingface, nvidia_nim, anthropic,
                             gemini, cohere, jina_ai or infinity
    AI_<SLOT>_API_KEY        optional; never printed
    AI_<SLOT>_DIMENSION      vector length, required for EMBEDDING
    AI_<SLOT>_INPUT_CHARS    optional (API default 24000)
    AI_<SLOT>_OUTPUT_TOKENS  optional (API default 1024)

    AI_ALLOW_HOSTED_PERSONAL, AI_ALLOW_HOSTED_APPLICATION   true or false, optional
    AI_SEED_ADMIN            Platform Admin account (default quan.tri)

Slots with the same endpoint, execution and protocol share one provider. An
existing provider or model revision with the same values is reused, and a slot
is bound only after its probe succeeds. The API validates endpoints, encrypts
keys and records the audit, as it does for the UI. Run `seed-demo.py seed`
first so the admin account exists.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
SLOTS = ("LLM", "EMBEDDING", "VLM", "RERANKER")
DEFAULT_INPUT_CHARS = 24000
DEFAULT_OUTPUT_TOKENS = 1024
ADMIN = "/api/cap/ai/admin"
OPERATOR = "role_operator"


@dataclass(frozen=True)
class Slot:
    purpose: str
    model: str
    endpoint: str
    execution: str
    protocol: str
    api_key: str | None
    dimension: int | None
    input_chars: int
    output_tokens: int

    @property
    def provider_key(self) -> tuple[str, str, str]:
        return self.endpoint, self.execution, self.protocol


def _int(env: dict[str, str], name: str, default: int | None) -> int | None:
    raw = env.get(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        raise ValueError(f"{name} must be a whole number, got {raw!r}") from None


def _bool(env: dict[str, str], name: str) -> bool | None:
    raw = env.get(name, "").strip().lower()
    if not raw:
        return None
    if raw in ("true", "1", "yes"):
        return True
    if raw in ("false", "0", "no"):
        return False
    raise ValueError(f"{name} must be true or false, got {raw!r}")


def read_slots(env: dict[str, str]) -> list[Slot]:
    """The declared slots, in SLOTS order. Raises ValueError naming the variable."""
    slots = []
    for purpose in SLOTS:
        p = f"AI_{purpose}_"
        model = env.get(p + "MODEL", "").strip()
        if not model:
            continue
        missing = [p + k for k in ("ENDPOINT", "EXECUTION", "PROTOCOL") if not env.get(p + k, "").strip()]
        dimension = _int(env, p + "DIMENSION", None)
        if purpose == "EMBEDDING" and dimension is None:
            missing.append(p + "DIMENSION")
        if missing:
            raise ValueError(f"{purpose}: set {', '.join(missing)}")
        execution = env[p + "EXECUTION"].strip().upper()
        if execution not in ("HOSTED", "LOCAL"):
            raise ValueError(f"{p}EXECUTION must be HOSTED or LOCAL")
        slots.append(Slot(
            purpose=purpose,
            model=model,
            endpoint=env[p + "ENDPOINT"].strip(),
            execution=execution,
            protocol=env[p + "PROTOCOL"].strip().lower(),
            api_key=env.get(p + "API_KEY", "").strip() or None,
            dimension=dimension if purpose == "EMBEDDING" else None,
            input_chars=_int(env, p + "INPUT_CHARS", DEFAULT_INPUT_CHARS),
            output_tokens=_int(env, p + "OUTPUT_TOKENS", DEFAULT_OUTPUT_TOKENS),
        ))
    return slots


def read_switches(env: dict[str, str]) -> dict[str, bool]:
    """Only the switches that are set; the others keep their current value."""
    switches = {}
    for key in ("allow_hosted_personal", "allow_hosted_application"):
        value = _bool(env, f"AI_{key.upper()}")
        if value is not None:
            switches[key] = value
    return switches


def provider_name(slot: Slot, taken: set[str]) -> str:
    url = urlsplit(slot.endpoint)
    base = url.hostname or "provider"
    if url.port:
        base += f":{url.port}"
    name, n = base, 2
    while name in taken:
        name, n = f"{base}-{n}", n + 1
    return name


def find_provider(slot: Slot, providers: list[dict]) -> dict | None:
    for p in providers:
        if (p["endpoint"], p["execution"], p["protocol"]) == slot.provider_key:
            return p
    return None


def find_model(slot: Slot, provider_id: str, models: list[dict]) -> dict | None:
    for m in models:
        if (str(m["provider_id"]) == str(provider_id) and m["purpose"] == slot.purpose
                and m["name"] == slot.model and m.get("dimension") == slot.dimension
                and m["input_chars"] == slot.input_chars and m["output_tokens"] == slot.output_tokens):
            return m
    return None


def bound_revision(purpose: str, slots: list[dict]) -> str | None:
    for s in slots:
        if s["purpose"] == purpose:
            return str(s["revision"]) if s.get("revision") else None
    return None


def protocol_errors(slots: list[Slot], registry: dict) -> list[str]:
    """Configuration the gateway would reject, found before any write.

    The registry publishes the same protocol list as ``GET /admin/protocols``.
    An older gateway that does not publish one is left to validate the slot
    itself, so this check never invents a protocol restriction.
    """
    served = {
        entry["name"]: set(entry.get("purposes", []))
        for entry in registry.get("protocols", [])
    }
    if not served:
        return []
    problems = []
    for slot in slots:
        purposes = served.get(slot.protocol)
        if purposes is None:
            problems.append(
                f"{slot.purpose}: protocol {slot.protocol!r} is not served by this gateway"
            )
        elif slot.purpose not in purposes:
            offered = ", ".join(sorted(purposes)) or "no purpose"
            problems.append(
                f"{slot.purpose}: protocol {slot.protocol!r} serves {offered}, not {slot.purpose}"
            )
    return problems


# --- talking to the running stack -------------------------------------------

def _load_seed_demo():
    spec = importlib.util.spec_from_file_location("seed_demo", ROOT / "scripts" / "seed-demo.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Api:
    def __init__(self, gateway: str, token: str):
        self.gateway, self.token = gateway, token

    def call(self, method: str, path: str, body: dict | None = None, timeout: float = 30):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.gateway + ADMIN + path, data=data, method=method, headers={
            "Authorization": "Bearer " + self.token, "X-Hasura-Role": OPERATOR,
            **({"Content-Type": "application/json"} if data is not None else {}),
        })
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw) if raw else None
        except urllib.error.HTTPError as err:
            raw = err.read()
            try:
                return err.code, json.loads(raw)
            except ValueError:
                return err.code, raw.decode(errors="replace")

    def must(self, method: str, path: str, body: dict | None = None, timeout: float = 30):
        status, result = self.call(method, path, body, timeout)
        if status >= 300:
            # The body is the API's error; it never contains a submitted key.
            sys.exit(f"{method} {ADMIN}{path}: {status} {result}")
        return result


def apply(api: Api | None, slots: list[Slot], switches: dict[str, bool], registry: dict) -> bool:
    """Brings the registry in line with the slots. With api=None, only prints. True when every probe passed."""
    problems = protocol_errors(slots, registry)
    if problems:
        # Fail before the first write: a partially seeded stack is harder to
        # understand than one that reported every invalid slot up front.
        for problem in problems:
            print(problem)
        return False
    providers, models = list(registry["providers"]), list(registry["models"])
    ok = True
    for slot in slots:
        provider = find_provider(slot, providers)
        if provider is None:
            name = provider_name(slot, {p["name"] for p in providers})
            print(f"{slot.purpose}: add provider {name} ({slot.execution} {slot.protocol} {slot.endpoint})")
            new_id = "(new)"
            if api:
                body = {"name": name, "execution": slot.execution, "endpoint": slot.endpoint,
                        "protocol": slot.protocol, "api_key": slot.api_key}
                new_id = str(api.must("POST", "/providers", body)["id"])
            # Later slots with the same endpoint find and share it.
            provider = {"id": new_id, "name": name, "endpoint": slot.endpoint, "execution": slot.execution,
                        "protocol": slot.protocol, "enabled": True, "has_api_key": bool(slot.api_key)}
            providers.append(provider)
        elif not provider.get("enabled", True):
            print(f"{slot.purpose}: provider {provider['name']} is disabled; enable it in AI Management")
            ok = False
            continue
        elif slot.api_key and not provider.get("has_api_key"):
            print(f"{slot.purpose}: set the API key of provider {provider['name']}")
            if api:
                api.must("PATCH", f"/providers/{provider['id']}",
                         {"name": provider["name"], "enabled": True, "api_key": slot.api_key})
            provider["has_api_key"] = True
        provider_id = str(provider["id"])

        model = find_model(slot, provider_id, models)
        if model is None:
            print(f"{slot.purpose}: add model {slot.model}")
            if api:
                body = {"provider_id": provider_id, "purpose": slot.purpose, "name": slot.model,
                        "dimension": slot.dimension, "input_chars": slot.input_chars,
                        "output_tokens": slot.output_tokens}
                revision = str(api.must("POST", "/models", body)["revision"])
            else:
                revision = "(new)"
            models.append({"revision": revision, "provider_id": provider_id, "purpose": slot.purpose,
                           "name": slot.model, "dimension": slot.dimension,
                           "input_chars": slot.input_chars, "output_tokens": slot.output_tokens})
        else:
            revision = str(model["revision"])

        if bound_revision(slot.purpose, registry["slots"]) == revision:
            print(f"{slot.purpose}: {slot.model} already bound")
            continue
        print(f"{slot.purpose}: probe {slot.model}, then bind it")
        if not api:
            continue
        # A probe waits for the model itself, so it gets the longest model limit.
        state = api.must("POST", f"/models/{slot.purpose}/{revision}/probe", timeout=200)["state"]
        if state != "SUCCEEDED":
            print(f"{slot.purpose}: probe of {slot.model} ended {state}; slot binding not changed")
            ok = False
            continue
        api.must("PUT", f"/slots/{slot.purpose}", {"revision": revision})
        print(f"{slot.purpose}: bound {slot.model}")

    current = registry.get("processing_settings", {})
    changes = {k: v for k, v in switches.items() if current.get(k) != v}
    if changes:
        print("processing settings: " + ", ".join(f"{k}={str(v).lower()}" for k, v in changes.items()))
        if api:
            api.must("PATCH", "/processing-settings", changes)
    return ok


def read_env_file(path: Path, environ: dict[str, str]) -> dict[str, str]:
    """KEY=VALUE lines of the file, then the shell's AI_* variables on top."""
    env: dict[str, str] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                env[key.strip()] = value.strip()
    env.update({k: v for k, v in environ.items() if k.startswith("AI_")})
    return env


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--env-file", type=Path, default=ROOT / ".env.models",
                        help="model variables (default .env.models)")
    parser.add_argument("--dry-run", action="store_true", help="print what would change, change nothing")
    args = parser.parse_args()

    if not args.env_file.exists():
        print(f"{args.env_file} not found; copy .env.models.example to start", file=sys.stderr)
    models_env = read_env_file(args.env_file, dict(os.environ))
    demo = _load_seed_demo()
    try:
        slots, switches = read_slots(models_env), read_switches(models_env)
    except ValueError as err:
        sys.exit(f"configuration: {err}")
    if not slots and not switches:
        sys.exit(f"nothing to do: set AI_<SLOT>_MODEL and its variables in {args.env_file} (see --help)")

    admin = models_env.get("AI_SEED_ADMIN", "quan.tri")
    token = demo.with_demo_client(lambda: demo.sign_in(admin))
    api = Api(demo.GATEWAY, token)
    status, registry = api.call("GET", "/registry")
    if status != 200:
        sys.exit(f"reading the AI registry as {admin}: {status} {registry}; is cap-ai up and "
                 f"is {admin} a Platform Admin ({OPERATOR})?")
    if not apply(None if args.dry_run else api, slots, switches, registry):
        sys.exit(1)


if __name__ == "__main__":
    main()
