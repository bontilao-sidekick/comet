"""Every route must refuse callers who have no valid password or token.

Walks all routes of the real app, included routers, mounted sub-apps and
websockets, and calls each one without credentials and with wrong ones. Only
ALLOWED may answer. The app has finished starting, and is checked with its
default settings and again with every on/off setting on.
"""

import base64
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from dotenv import dotenv_values

PASSWORD = "route-test-password"
TOKEN = "route-test-token"
PREFIX = f"/s/{TOKEN}"
LOGIN_FORM = 'name="password"'
SECRETS = {
    "ADMIN_DASHBOARD_PASSWORD": PASSWORD,
    "CONFIGURE_PAGE_PASSWORD": PASSWORD,
    "PUBLIC_API_TOKEN": TOKEN,
    "PROMETHEUS_AUTH_TOKEN": PASSWORD,
    "PROXY_DEBRID_STREAM_PASSWORD": PASSWORD,
}
# These only start jobs that download from the internet.
SKIPPED_SETTINGS = {
    "BACKGROUND_SCRAPER_ENABLED",
    "DMM_INGEST_ENABLED",
    "DOWNLOAD_GENERIC_TRACKERS",
}
# Middleware can answer any path, so a new one needs a look before it is listed.
MIDDLEWARE = ["CORSMiddleware", "LoguruMiddleware"]

# (method, path) -> (status, text expected in the body or Location header).
# Adding a line here makes a route public: say why.
ALLOWED = {
    # Container health check.
    ("GET", "/health"): (200, '{"status":"ok"}'),
    # Setup: a redirect and the login form, never the page itself.
    ("GET", "/"): (307, "/configure"),
    ("GET", "/configure"): (200, LOGIN_FORM),
    ("GET", "/{b64config}/configure"): (200, LOGIN_FORM),
    ("POST", "/configure/login"): (200, "Invalid password"),
    # Admin: the login form, and a logout that only clears the caller's cookie.
    ("GET", "/admin"): (200, LOGIN_FORM),
    ("POST", "/admin/login"): (200, "Invalid password"),
    ("GET", "/admin/dashboard"): (303, "/admin"),
    ("POST", "/admin/logout"): (303, "/admin"),
}

ALL_ATTACKS = ("no credentials", "made-up credentials", "forged sessions")


def walk(app, prefix=""):
    """Yield (kind, path) for every route; kind is a method, WS or OPAQUE."""
    from fastapi.routing import iter_route_contexts
    from starlette.routing import Mount, Route, WebSocketRoute

    router = getattr(app, "router", app)
    for context in iter_route_contexts(router.routes):
        route = getattr(context, "starlette_route", None) or context.route
        if isinstance(route, Mount):
            if hasattr(route.app, "routes"):
                yield from walk(route.app, prefix + route.path)
            else:
                yield "OPAQUE", f"{prefix}{route.path}/{{path}}"
        elif isinstance(route, WebSocketRoute):
            yield "WS", prefix + route.path
        elif isinstance(context.original_route, Route):
            for method in sorted(context.methods or {"GET", "POST"}):
                yield method, prefix + context.path
        else:
            yield "OPAQUE", f"{prefix}{type(route).__name__}"
    # FastAPI keeps app.frontend() routes apart from the normal list.
    if hasattr(router, "_iter_low_priority_routes"):
        for _ in router._iter_low_priority_routes():
            yield "OPAQUE", f"{prefix}frontend"


def attacks():
    """Map a name to the wrong API token and the headers it sends."""
    from comet.api.endpoints.admin import ADMIN_SESSION_COOKIE
    from comet.api.endpoints.config import CONFIGURE_SESSION_COOKIE
    from comet.utils.signed_session import derive_session_secret, encode_signed_session

    def headers(admin, configure):
        cookies = f"{ADMIN_SESSION_COOKIE}={admin}; {CONFIGURE_SESSION_COOKIE}={configure}"
        return {"Cookie": cookies, "Authorization": "Bearer wrong"}

    def forge(scope):
        return encode_signed_session(derive_session_secret("wrong", scope), 3600)

    return {
        "no credentials": ("wrong", {}),
        "made-up credentials": (TOKEN[:-1], headers("wrong", "wrong")),
        "forged sessions": (
            f"{TOKEN}x",
            headers(forge("admin-dashboard"), forge("configure-page")),
        ),
    }


def call(client, kind, path, token, headers):
    """Return (refused, status, text) for a call with wrong credentials."""
    from starlette.testclient import WebSocketDenialResponse
    from starlette.websockets import WebSocketDisconnect

    needs_token = path.startswith(f"{PREFIX}/")
    url = path.replace(PREFIX, f"/s/{token}", 1) if needs_token else path
    config = base64.b64encode(b"{}").decode()
    url = re.sub(r"{(\w+)[^}]*}", lambda m: config if m[1] == "b64config" else "1", url)

    if kind == "OPAQUE":
        return False, None, ""
    if kind == "WS":
        try:
            with client.websocket_connect(url, headers=headers):
                return False, "accepted", ""
        except WebSocketDenialResponse as denial:
            return denial.status_code in (401, 403), denial.status_code, ""
        except WebSocketDisconnect as closed:
            return needs_token or closed.code == 1008, closed.code, ""

    data = {"password": "wrong"} if kind == "POST" else None
    response = client.request(kind, url, data=data, headers=headers)
    text = f"{response.headers.get('location', '')}\n{response.text}"
    refused = response.status_code in ((404,) if needs_token else (401, 403))
    return refused, response.status_code, text


def audit(client):
    app = client.app
    seen, problems = [], []
    middleware = [entry.cls.__name__ for entry in app.user_middleware]
    if middleware != MIDDLEWARE:
        problems.append(f"middleware changed to {middleware}")
    missing = client.get("/no-such-path")
    if missing.status_code != 404 or TOKEN in missing.text or PASSWORD in missing.text:
        problems.append(f"a missing path answered {missing.status_code}")
    for route in walk(app):
        seen.append(route)
        expected = ALLOWED.get(route)
        for attack, credentials in attacks().items():
            refused, status, text = call(client, *route, *credentials)
            if not refused and not (
                expected and status == expected[0] and expected[1] in text
            ):
                problems.append(f"{' '.join(route)} answered {status} to {attack}")
            if TOKEN in text or PASSWORD in text:
                problems.append(f"{' '.join(route)} leaked a secret to {attack}")
            if client.cookies:
                problems.append(f"{' '.join(route)} gave a session to {attack}")
                client.cookies.clear()
    problems += [f"{' '.join(r)} is allowed but gone" for r in ALLOWED if r not in seen]
    return {"seen": [" ".join(route) for route in seen], "problems": problems}


def plant_unprotected_routes(app):
    from fastapi import APIRouter, FastAPI, HTTPException, Request, WebSocket

    router = APIRouter()
    mounted = FastAPI(openapi_url=None)

    @router.post("/planted/route")
    async def planted_route():
        return {"token": TOKEN}

    @router.get("/planted/any-{header}")
    async def planted_weak_check(request: Request):
        if not {"cookie", "authorization"} & set(request.headers):
            raise HTTPException(401)

    @router.websocket("/planted/ws")
    async def planted_ws(websocket: WebSocket):
        await websocket.accept()

    @mounted.get("/route")
    async def mounted_route():
        return {}

    async def opaque(scope, receive, send):
        pass

    app.include_router(router)
    app.mount("/planted/app", mounted)
    app.mount("/planted/opaque", opaque)


def run_python(*arguments, **environment):
    # Settings are read at import time, so every configuration needs a process.
    with tempfile.TemporaryDirectory() as directory:
        return subprocess.run(
            [sys.executable, *arguments],
            cwd=Path(__file__).parents[1],
            capture_output=True,
            check=False,
            env=os.environ
            | {
                "PYTHONPATH": ".",
                "ANIME_MAPPING_ENABLED": "false",
                "DATABASE_TYPE": "sqlite",
                "DATABASE_PATH": f"{directory}/comet.db",
                "PROMETHEUS_MULTIPROC_DIR": f"{directory}/metrics",
            }
            | environment,
            text=True,
            timeout=120,
        )


class RouteProtectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from comet.core.models import AppSettings

        switches = {
            name: "true"
            for name, field in AppSettings.model_fields.items()
            if field.default is False and name not in SKIPPED_SETTINGS
        }
        cls.audits = {}
        for name, options in (("default", {}), ("all switches on", switches)):
            completed = run_python(__file__, **SECRETS, **options)
            if completed.returncode:
                raise AssertionError(completed.stderr)
            cls.audits[name] = json.loads(completed.stdout.splitlines()[-1])

    def test_only_allowed_routes_answer_without_valid_credentials(self):
        for name, (app, _) in self.audits.items():
            with self.subTest(configuration=name):
                self.assertEqual(app["problems"], [])

    def test_walk_reaches_every_kind_of_real_route(self):
        seen = self.audits["all switches on"][0]["seen"]
        for route in (
            "GET /metrics",
            "GET /admin/api/logs",
            f"GET {PREFIX}/manifest.json",
            f"GET {PREFIX}/configure",
        ):
            self.assertIn(route, seen)

    def test_new_unprotected_routes_are_caught(self):
        for name, (_, planted) in self.audits.items():
            with self.subTest(configuration=name):
                self.assertEqual(
                    planted["problems"],
                    [
                        f"{route} {result} to {attack}"
                        for route, results, caught_by in (
                            (
                                "POST /planted/route",
                                ("answered 200", "leaked a secret"),
                                ALL_ATTACKS,
                            ),
                            (
                                "GET /planted/any-{header}",
                                ("answered 200",),
                                ALL_ATTACKS[1:],
                            ),
                            ("WS /planted/ws", ("answered accepted",), ALL_ATTACKS),
                            ("GET /planted/app/route", ("answered 200",), ALL_ATTACKS),
                            (
                                "OPAQUE /planted/opaque/{path}",
                                ("answered None",),
                                ALL_ATTACKS,
                            ),
                        )
                        for attack in caught_by
                        for result in results
                    ],
                )


class StartupTests(unittest.TestCase):
    def test_app_refuses_to_start_without_both_secrets(self):
        names = ("CONFIGURE_PAGE_PASSWORD", "PUBLIC_API_TOKEN")
        for missing in (names[:1], names[1:], names):
            with self.subTest(missing=missing):
                completed = run_python(
                    "-m", "comet.main", **SECRETS | dict.fromkeys(missing, "")
                )

                self.assertNotEqual(completed.returncode, 0)
                self.assertIn(
                    f"Comet refuses to start: set {' and '.join(missing)}\n",
                    completed.stderr,
                )

    def test_app_refuses_to_start_from_the_sample_settings(self):
        sample = dotenv_values(".env-sample") | {"DATABASE_TYPE": "sqlite"}
        names = (
            "ADMIN_DASHBOARD_PASSWORD",
            "CONFIGURE_PAGE_PASSWORD",
            "PUBLIC_API_TOKEN",
        )
        for name in names:
            others = {other: SECRETS[other] for other in names if other != name}
            with self.subTest(left_as_in_sample=name):
                completed = run_python("-m", "comet.main", **sample | others)

                self.assertNotEqual(completed.returncode, 0)
                self.assertIn(name, completed.stderr)


if __name__ == "__main__":
    from starlette.testclient import TestClient

    from comet.api.app import app as comet_app

    # Entering the client runs start-up, so routes added there are seen too.
    with TestClient(
        comet_app, raise_server_exceptions=False, follow_redirects=False
    ) as test_client:
        before = audit(test_client)
        plant_unprotected_routes(comet_app)
        after = audit(test_client)
    print(json.dumps([before, after]))
