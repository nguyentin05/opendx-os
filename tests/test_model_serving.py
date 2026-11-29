# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 DX-OS Open-Core Contributors

"""Static contracts for the local model-serving example under deploy/examples.

These checks read the deployment files only. They never pull an image, start a
container or download model weights.
"""

import re
import unittest
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SERVING = ROOT / "deploy" / "examples" / "model-serving"

RUNTIMES = {
    "ollama": {
        "project": "opendx-model-ollama",
        "service": "ollama",
        "port": 11434,
        "bind": "OLLAMA_BIND_ADDRESS",
        "host_port": "OLLAMA_HOST_PORT",
        "image_var": "OLLAMA_IMAGE",
        "image_repo": "ollama/ollama:",
        "volume": "ollama-models",
        "mount": "/root/.ollama",
    },
    "infinity": {
        "project": "opendx-model-infinity",
        "service": "infinity",
        "port": 7997,
        "bind": "INFINITY_BIND_ADDRESS",
        "host_port": "INFINITY_HOST_PORT",
        "image_var": "INFINITY_IMAGE",
        "image_repo": "michaelf34/infinity:",
        "volume": "infinity-models",
        "mount": "/app/.cache",
    },
}


def read(path):
    if not path.is_file():
        raise AssertionError(f"missing {path.relative_to(ROOT)}")
    return path.read_text(encoding="utf-8")


def load(runtime, filename="compose.yaml"):
    return yaml.safe_load(read(SERVING / runtime / filename))


def example_env(runtime):
    return read(SERVING / runtime / ".env.example")


def default_of(value):
    matched = re.fullmatch(r"\$\{[A-Z0-9_]+:-([^}]*)\}", str(value))
    return matched.group(1) if matched else str(value)


def version_of(image):
    return image.rsplit(":", 1)[-1].removesuffix("-cpu")


class IndependentProjects(unittest.TestCase):
    def test_independent_cpu_projects(self):
        projects = set()
        for runtime, spec in RUNTIMES.items():
            with self.subTest(runtime=runtime):
                document = load(runtime)
                self.assertEqual(document.get("name"), spec["project"])
                projects.add(document["name"])

                services = document.get("services") or {}
                self.assertEqual(list(services), [spec["service"]])
                service = services[spec["service"]]
                text = read(SERVING / runtime / "compose.yaml")

                image = default_of(service["image"])
                self.assertTrue(image.startswith(spec["image_repo"]), image)
                self.assertNotIn(":latest", image)
                self.assertRegex(image, r":\d+\.\d+\.\d+")

                self.assertEqual(service.get("restart"), "no")
                self.assertNotIn("depends_on", service)
                self.assertNotIn("privileged", service)
                self.assertNotIn("networks", document)
                self.assertNotIn("networks", service)
                self.assertNotIn("network_mode", document)
                self.assertNotIn("network_mode", service)
                for port in service.get("ports") or ():
                    self.assertNotIn(port.get("host_ip"), ("0.0.0.0", "::"))
                for marker in (
                    "/var/run/docker.sock",
                    "DATABASE_URL",
                    "AI_MODEL_MASTER_KEY",
                    "OIDC_",
                    "POSTGRES_PASSWORD",
                ):
                    self.assertNotIn(marker, text)
                reservations = (
                    (service.get("deploy") or {}).get("resources") or {}
                ).get("reservations") or {}
                self.assertNotIn("devices", reservations)
                for part in service.get("command") or ():
                    self.assertNotRegex(str(part), r"(?:^|/)(?:sh|bash|curl|wget)$")
                    self.assertNotIn("pull", str(part))
        self.assertEqual(len(projects), len(RUNTIMES))

    def test_loopback_defaults(self):
        for runtime, spec in RUNTIMES.items():
            with self.subTest(runtime=runtime):
                service = load(runtime)["services"][spec["service"]]
                ports = service.get("ports") or []
                self.assertEqual(len(ports), 1)
                port = ports[0]
                self.assertEqual(port.get("target"), spec["port"])
                self.assertEqual(
                    port.get("host_ip"), f"${{{spec['bind']}:-127.0.0.1}}"
                )
                self.assertEqual(
                    port.get("published"),
                    f"${{{spec['host_port']}:-{spec['port']}}}",
                )

                environment = example_env(runtime)
                self.assertIn(f"{spec['bind']}=127.0.0.1", environment)
                self.assertIn(f"{spec['host_port']}={spec['port']}", environment)
                for secret in ("PASSWORD", "SECRET", "TOKEN", "API_KEY"):
                    self.assertNotIn(secret, environment)
                self.assertNotIn("MODEL_ID=BAAI", environment)
                self.assertNotIn("OLLAMA_MODEL", environment)
                self.assertNotIn("ollama pull", environment)

    def test_persistent_model_storage(self):
        for runtime, spec in RUNTIMES.items():
            with self.subTest(runtime=runtime):
                document = load(runtime)
                service = document["services"][spec["service"]]
                self.assertIn(f"{spec['volume']}:{spec['mount']}", service.get("volumes") or [])
                self.assertIn(spec["volume"], document.get("volumes") or {})
                if runtime == "infinity":
                    self.assertEqual(service["environment"]["HF_HOME"], spec["mount"])

    def test_model_selection(self):
        ollama = load("ollama")["services"]["ollama"]
        self.assertEqual(ollama["environment"]["OLLAMA_NO_CLOUD"], "1")
        self.assertEqual(ollama["environment"]["OLLAMA_HOST"], "0.0.0.0:11434")
        self.assertNotIn("command", ollama)
        self.assertNotIn("ollama pull", read(SERVING / "ollama" / "compose.yaml"))

        infinity = load("infinity")["services"]["infinity"]
        command = infinity["command"]
        self.assertEqual(command[0], "v2")
        self.assertIn("--model-id", command)
        model = command[command.index("--model-id") + 1]
        self.assertRegex(model, r"^\$\{INFINITY_MODEL_ID:\?[^}]+\}$")
        self.assertEqual(command[command.index("--device") + 1], "cpu")
        self.assertEqual(command[command.index("--engine") + 1], "torch")
        self.assertNotIn("--trust-remote-code", command)
        self.assertEqual(infinity["environment"]["INFINITY_TRUST_REMOTE_CODE"], "false")
        self.assertRegex(example_env("infinity"), r"(?m)^INFINITY_MODEL_ID=\s*$")

    def test_optional_gpu_overrides(self):
        for runtime, spec in RUNTIMES.items():
            with self.subTest(runtime=runtime):
                base = load(runtime)["services"][spec["service"]]
                override = load(runtime, "compose.gpu.yaml")
                self.assertEqual(list(override.get("services") or {}), [spec["service"]])
                service = override["services"][spec["service"]]
                devices = service["deploy"]["resources"]["reservations"]["devices"]
                self.assertEqual(
                    devices,
                    [{"driver": "nvidia", "count": "all", "capabilities": ["gpu"]}],
                )
                self.assertNotIn("volumes", service)
                self.assertNotIn("ports", service)
                self.assertNotIn("environment", service)
                if runtime == "infinity":
                    command = service["command"]
                    self.assertEqual(
                        command[command.index("--model-id") + 1],
                        base["command"][base["command"].index("--model-id") + 1],
                    )
                    self.assertEqual(command[command.index("--device") + 1], "cuda")
                    base_image = default_of(base["image"])
                    gpu_image = default_of(service["image"])
                    self.assertEqual(version_of(gpu_image), version_of(base_image))
                    self.assertNotEqual(gpu_image, base_image)
                else:
                    self.assertNotIn("image", service)


class CoreBoundary(unittest.TestCase):
    def test_core_does_not_depend_on_serving(self):
        for filename in ("compose.yaml", "compose.rag.yaml"):
            with self.subTest(filename=filename):
                text = read(ROOT / filename)
                document = yaml.safe_load(text)
                services = document.get("services") or {}
                for name in ("ollama", "infinity"):
                    self.assertNotIn(name, services)
                for marker in (
                    "model-serving",
                    "opendx-model-ollama",
                    "opendx-model-infinity",
                ):
                    self.assertNotIn(marker, text)
        self.assertIn("postgres", yaml.safe_load(read(ROOT / "compose.yaml"))["services"])
        self.assertIn(
            "cap-ai", yaml.safe_load(read(ROOT / "compose.rag.yaml"))["services"]
        )


if __name__ == "__main__":
    unittest.main()
