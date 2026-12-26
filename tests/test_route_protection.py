"""Every route must refuse callers who have no password or token.

Walks all routes of the real app, included routers, mounted sub-apps and
websockets, and calls each one without credentials. Only ALLOWED may answer.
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

PASSWORD = "route-test-password"
TOKEN = "route-test-token"
PREFIX = f"/s/{TOKEN}"
LOGIN_FORM = 'name="password"'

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


def call(client, kind, path):
    """Return (refused, status, text) for a call without credentials."""
    from starlette.testclient import WebSocketDenialResponse
    from starlette.websockets import WebSocketDisconnect

    needs_token = path.startswith(f"{PREFIX}/")
    url = path.replace(PREFIX, "/s/wrong-token", 1) if needs_token else path
    config = base64.b64encode(b"{}").decode()
    url = re.sub(r"{(\w+)[^}]*}", lambda m: config if m[1] == "b64config" else "1", url)

    if kind == "OPAQUE":
        return False, None, ""
    if kind == "WS":
        try:
            with client.websocket_connect(url):
                return False, "accepted", ""
        except WebSocketDenialResponse as denial:
            return denial.status_code in (401, 403), denial.status_code, ""
        except WebSocketDisconnect as closed:
            return needs_token or closed.code == 1008, closed.code, ""

    data = {"password": "wrong"} if kind == "POST" else None
    response = client.request(kind, url, data=data)
    text = f"{response.headers.get('location', '')}\n{response.text}"
    refused = response.status_code in ((404,) if needs_token else (401, 403))
    return refused, response.status_code, text


def audit(app):
    from starlette.testclient import TestClient

    client = TestClient(app, raise_server_exceptions=False, follow_redirects=False)
    seen, problems = [], []
    for route in walk(app):
        seen.append(route)
        refused, status, text = call(client, *route)
        expected = ALLOWED.get(route)
        if not refused and not (
            expected and status == expected[0] and expected[1] in text
        ):
            problems.append(f"{' '.join(route)} answered {status} without credentials")
        if TOKEN in text or PASSWORD in text:
            problems.append(f"{' '.join(route)} leaks a secret")
        if client.cookies:
            problems.append(f"{' '.join(route)} hands out a session")
            client.cookies.clear()
    problems += [f"{' '.join(r)} is allowed but gone" for r in ALLOWED if r not in seen]
    return {"seen": [" ".join(route) for route in seen], "problems": problems}


def plant_unprotected_routes(app):
    from fastapi import APIRouter, FastAPI, WebSocket

    router = APIRouter()
    mounted = FastAPI(openapi_url=None)

    @router.post("/planted/route")
    async def planted_route():
        return {"token": TOKEN}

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


class RouteProtectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Settings are read at import time, so the app needs its own process.
        with tempfile.TemporaryDirectory() as directory:
            completed = subprocess.run(
                [sys.executable, __file__],
                cwd=Path(__file__).parents[1],
                capture_output=True,
                check=False,
                env=os.environ
                | {
                    "PYTHONPATH": ".",
                    "ADMIN_DASHBOARD_PASSWORD": PASSWORD,
                    "CONFIGURE_PAGE_PASSWORD": PASSWORD,
                    "PUBLIC_API_TOKEN": TOKEN,
                    "PROMETHEUS_ENABLED": "true",
                    "PROMETHEUS_AUTH_TOKEN": PASSWORD,
                    "PROMETHEUS_MULTIPROC_DIR": directory,
                },
                text=True,
            )
        if completed.returncode:
            raise AssertionError(completed.stderr)
        cls.app, cls.planted = json.loads(completed.stdout.splitlines()[-1])

    def test_only_allowed_routes_answer_without_credentials(self):
        self.assertEqual(self.app["problems"], [])

    def test_walk_reaches_every_kind_of_real_route(self):
        for route in (
            "GET /metrics",
            "GET /admin/api/logs",
            f"GET {PREFIX}/manifest.json",
            f"GET {PREFIX}/configure",
        ):
            self.assertIn(route, self.app["seen"])

    def test_new_unprotected_routes_are_caught(self):
        self.assertEqual(
            self.planted["problems"],
            [
                "POST /planted/route answered 200 without credentials",
                "POST /planted/route leaks a secret",
                "WS /planted/ws answered accepted without credentials",
                "GET /planted/app/route answered 200 without credentials",
                "OPAQUE /planted/opaque/{path} answered None without credentials",
            ],
        )


if __name__ == "__main__":
    from comet.api.app import app as comet_app

    before = audit(comet_app)
    plant_unprotected_routes(comet_app)
    print(json.dumps([before, audit(comet_app)]))
