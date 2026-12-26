import re
import unittest
from pathlib import Path

from dotenv import dotenv_values

ENV_SAMPLE = Path(".env-sample")
SECRET_NAME = re.compile(r"(PASSWORD|TOKEN|KEY)$")


class DeploymentContractTests(unittest.TestCase):
    def test_both_launchers_accept_forwarded_headers_without_setup(self):
        launcher = Path("comet/main.py").read_text(encoding="utf-8")

        self.assertIn('forwarded_allow_ips="*"', launcher)
        self.assertIn('"forwarded_allow_ips": "*"', launcher)
        self.assertNotIn("TRUSTED_PROXY_IPS", launcher)

    def test_gunicorn_does_not_create_a_control_socket(self):
        launcher = Path("comet/main.py").read_text(encoding="utf-8")

        self.assertIn('"control_socket_disable": True', launcher)

    def test_runtime_image_preserves_root_volume_compatibility(self):
        dockerfile = Path("Dockerfile").read_text(encoding="utf-8")

        self.assertEqual(dockerfile.count("FROM python:3.13-slim-trixie"), 2)
        self.assertIn("FROM ghcr.io/astral-sh/uv:0.11.32 AS uv", dockerfile)
        self.assertIn(
            "FROM rust:1.97.1-slim-trixie AS rust-toolchain", dockerfile
        )
        self.assertNotRegex(dockerfile, r"(?m)^FROM\s+\S*alpine")
        self.assertIn("DEBIAN_FRONTEND=noninteractive apt-get install", dockerfile)
        self.assertIn("--no-install-recommends", dockerfile)
        self.assertIn("rm -rf /var/lib/apt/lists/*", dockerfile)
        self.assertIn("LD_PRELOAD=libjemalloc.so.2", dockerfile)
        self.assertIn("MALLOC_CONF=background_thread:true", dockerfile)
        self.assertNotIn("adduser -S -D -H -G comet comet", dockerfile)
        self.assertNotIn("--chown=comet:comet", dockerfile)
        self.assertNotRegex(dockerfile, r"(?m)^USER\s+comet\s*$")
        self.assertIn("PYTHONDONTWRITEBYTECODE=1", dockerfile)
        self.assertIn("CMD python -m comet.healthcheck", dockerfile)

    def test_compose_limits_writable_and_process_privileges(self):
        compose = Path("deployment/docker-compose.yml").read_text(encoding="utf-8")

        self.assertIn("read_only: true", compose)
        self.assertIn("no-new-privileges:true", compose)
        self.assertRegex(compose, r"cap_drop:\s+- ALL")
        self.assertIn("comet_data:/app/data", compose)
        self.assertIn("/tmp:size=64m,mode=1777", compose)
        self.assertIn("${FASTAPI_PORT:-8000}:${FASTAPI_PORT:-8000}", compose)
        self.assertIn("${POSTGRES_PASSWORD:?POSTGRES_PASSWORD must be set}", compose)
        self.assertNotIn("comet:comet@postgres", compose)

    def test_compose_builds_this_fork_and_requires_its_secrets(self):
        compose = Path("deployment/docker-compose.yml").read_text(encoding="utf-8")

        self.assertIn("    build: ..\n", compose)
        self.assertNotIn("g0ldyy/comet", compose)
        for name in ("CONFIGURE_PAGE_PASSWORD", "PUBLIC_API_TOKEN"):
            self.assertIn(f"{name}: ${{{name}:?{name} must be set}}", compose)

    def test_env_sample_has_no_comments_as_values_and_no_secrets(self):
        # The app reads .env with dotenv. Compose treats "NAME= # text" the same.
        values = dotenv_values(ENV_SAMPLE, interpolate=False)

        self.assertLessEqual(
            {
                "ADMIN_DASHBOARD_PASSWORD",
                "CONFIGURE_PAGE_PASSWORD",
                "POSTGRES_PASSWORD",
                "PROMETHEUS_AUTH_TOKEN",
                "PROXY_DEBRID_STREAM_PASSWORD",
                "PUBLIC_API_TOKEN",
            },
            values.keys(),
        )
        for name, value in values.items():
            with self.subTest(name=name):
                self.assertNotIn("#", value)
                if SECRET_NAME.search(name):
                    self.assertEqual(value, "")

    def test_proxy_streams_without_body_cap_or_buffering(self):
        nginx = Path("deployment/nginx.conf").read_text(encoding="utf-8")

        self.assertIn("proxy_buffering off;", nginx)
        self.assertIn("proxy_request_buffering off;", nginx)
        self.assertNotIn("client_max_body_size", nginx)
        self.assertNotIn("proxy_max_temp_file_size", nginx)

    def test_remote_actions_are_pinned_to_full_commits(self):
        workflow_paths = sorted(Path(".github/workflows").glob("*.yml"))
        remote_use = re.compile(r"^\s*-?\s*uses:\s*([^\s#]+)", re.MULTILINE)

        seen = 0
        for path in workflow_paths:
            source = path.read_text(encoding="utf-8")
            for target in remote_use.findall(source):
                if target.startswith("./"):
                    continue
                seen += 1
                with self.subTest(path=path, target=target):
                    self.assertRegex(target, r"^[^@\s]+@[0-9a-f]{40}$")
        self.assertGreater(seen, 0)

    def test_documentation_local_links_resolve(self):
        link_pattern = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")

        for path in sorted(Path("docs").rglob("*.md")):
            if "optimization" in path.parts:
                continue
            source = path.read_text(encoding="utf-8")
            for raw_target in link_pattern.findall(source):
                target = raw_target.strip().split(maxsplit=1)[0].strip("<>")
                if not target or target.startswith(
                    ("http://", "https://", "mailto:", "#")
                ):
                    continue
                local_target = target.split("#", 1)[0]
                if not local_target:
                    continue
                resolved = (path.parent / local_target).resolve()
                with self.subTest(path=path, target=target):
                    self.assertTrue(resolved.exists())


if __name__ == "__main__":
    unittest.main()
