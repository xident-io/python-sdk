"""People copy the examples, so each one runs here.

The package is the real one, and ``respx`` answers its requests. Flask, FastAPI and
Django are small stand-ins with only what the examples use. Every address carries
``xident_review=pending``: the result decides, never the address.
"""

import asyncio
import hashlib
import hmac
import inspect
import json
import re
import sys
import time
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any

import httpx
import pytest
import respx

ROOT = Path(__file__).resolve().parents[1]
ME = "7"
SECRET = "whsec_right"
API = "https://api.xident.io/verify/v1"
TRY_AGAIN = "We cannot read your result right now. Please open this page again in a few minutes."
QUERY = {"token": "xtk_a", "status": "canceled", "xident_review": "pending"}
FRAMEWORKS = ("flask_app", "fastapi_app", "django_view")
xident_api = respx.mock(assert_all_called=False)


class Answer:
    def __init__(self, body: Any = None, status: int = 200, status_code: int = 200) -> None:
        self.body, self.status = body, max(status, status_code)


class Account:
    """The signed-in person of the Django example. ``changes`` holds what it sets and saves."""

    def __init__(self, pk: str, changes: list[str]) -> None:
        self.__dict__.update(pk=pk, changes=changes)

    def __setattr__(self, name: str, value: Any) -> None:
        self.changes.append(f"{name} = {value}")

    def save(self) -> None:
        self.changes.append("save()")


def _module(name: str, **values: Any) -> ModuleType:
    module = ModuleType(name)
    module.__dict__.update(values)
    return module


def _app(*_: Any, **__: Any) -> SimpleNamespace:
    """A Flask or FastAPI app that takes every route and starts nothing."""

    def keep(*_: Any, **__: Any) -> Any:
        return lambda view: view

    return SimpleNamespace(
        route=keep, get=keep, post=keep, on_event=keep, add_middleware=lambda *_, **__: None,
        logger=SimpleNamespace(exception=lambda *_: None),
    )


def _login_required(view: Any) -> Any:
    return lambda request: view(request) if request.user else Answer("the login", 302)


def _same(view: Any) -> Any:
    return view


def load(name: str, monkeypatch: pytest.MonkeyPatch, request: SimpleNamespace) -> SimpleNamespace:
    """Runs the file of an example and gives back what it defines."""
    stand_ins = [
        _module(
            "flask", Flask=_app, jsonify=lambda body: body, request=request,
            redirect=lambda to: Answer(to, 302), session={"user_id": request.user},
        ),
        _module("fastapi", FastAPI=_app, Request=object, Header=lambda default: default),
        _module("fastapi.responses", JSONResponse=Answer, RedirectResponse=Answer),
        _module("starlette"),
        _module("starlette.middleware"),
        _module("starlette.middleware.sessions", SessionMiddleware=object),
        *(_module(n) for n in ("django", "django.contrib", "django.contrib.auth")),
        *(_module(n) for n in ("django.views", "django.views.decorators")),
        _module("django.conf", settings=SimpleNamespace(**request.settings)),
        _module("django.contrib.auth.decorators", login_required=_login_required),
        _module("django.http", HttpRequest=object, HttpResponse=object, JsonResponse=Answer),
        _module("django.shortcuts", redirect=lambda to: Answer(to, 302)),
        _module("django.views.decorators.csrf", csrf_exempt=_same),
        _module("django.views.decorators.http", require_GET=_same, require_POST=_same),
    ]
    for module in stand_ins:
        monkeypatch.setitem(sys.modules, module.__name__, module)
    names: dict[str, Any] = {"__name__": name}
    path = ROOT / "examples" / f"{name}.py"
    exec(compile(path.read_text(), str(path), "exec"), names)
    return SimpleNamespace(**names)


def answer_of(value: Any) -> Answer:
    if inspect.iscoroutine(value):
        value = asyncio.run(value)
    if isinstance(value, tuple):
        return Answer(*value)
    return value if isinstance(value, Answer) else Answer(value)


@pytest.fixture
def changes() -> list[str]:
    return []


@pytest.fixture
def site(monkeypatch: pytest.MonkeyPatch, changes: list[str]) -> Any:
    monkeypatch.setattr(time, "sleep", lambda _: None)

    async def at_once(_: float) -> None:
        return None

    monkeypatch.setattr(asyncio, "sleep", at_once)
    for name in ("XIDENT_SECRET_KEY", "FLASK_SECRET_KEY", "SESSION_SECRET"):
        monkeypatch.setenv(name, "sk_test_x")

    def run(name: str, view: str, user: str | None = ME, secret: str | None = SECRET,
            payload: bytes = b"", signature: str = "", query: dict[str, str] = QUERY) -> Answer:
        if secret is None:
            monkeypatch.delenv("XIDENT_WEBHOOK_SECRET", raising=False)
        else:
            monkeypatch.setenv("XIDENT_WEBHOOK_SECRET", secret)

        account = Account(user, changes) if user else None

        async def body() -> bytes:
            return payload

        request = SimpleNamespace(
            user=user if name != "django_view" else account,
            session={"user_id": user} if user else {},
            args=query, GET=query, headers={"X-Xident-Signature": signature},
            META={"HTTP_X_XIDENT_SIGNATURE": signature}, get_data=lambda as_text: payload.decode(),
            settings={} if secret is None else {"XIDENT_WEBHOOK_SECRET": secret},
            body=body if name == "fastapi_app" else payload,
        )
        function = getattr(load(name, monkeypatch, request), view)
        if name == "flask_app":
            return answer_of(function())
        if name == "django_view":
            return answer_of(function(request))
        if view == "webhook":
            return answer_of(function(request, signature))
        if "token" in query:
            return answer_of(function(request, query["token"]))
        # FastAPI answers 422 itself when the address lacks a parameter without a default.
        if inspect.signature(function).parameters["token"].default is inspect.Parameter.empty:
            return Answer({"detail": "Field required"}, 422)
        return answer_of(function(request))

    with xident_api:
        yield run


def result(
    status: str, gate: int | None = None, user: str | None = ME, test: bool = False
) -> dict[str, Any]:
    passed = status == "success"
    return {
        "token": "xtk_a", "status": status, "verified": passed, "external_user_id": user,
        "test": test,
        "checks": {"age": {"performed": True, "passed": passed, "gate": gate}},
    }


def api(data: dict[str, Any] | None = None, status: int = 200, token: str = "xtk_a") -> None:
    error = {"code": "X", "message": "internal words"}
    body = {"success": True, "data": data} if data else {"success": False, "error": error}
    xident_api.get(f"{API}/result/{token}").mock(return_value=httpx.Response(status, json=body))


@pytest.mark.parametrize("name", FRAMEWORKS)
class TestCallback:
    @pytest.mark.parametrize(
        ("data", "status", "said"),
        [
            (result("success", 18), 200, "verified"),
            (result("success", 15), 403, "failed"),
            (result("success"), 403, "failed"),
            (result("success", 18, test=True), 403, "failed"),
            (result("failed"), 403, "failed"),
            (result("pending_tenant_review"), 202, "under_review"),
            (result("awaiting_retake"), 202, "verify_again"),
            (result("in_progress"), 202, "in_progress"),
        ],
    )
    def test_each_result_of_the_signed_in_person_has_its_own_answer(
        self, site: Any, changes: list[str], name: str, data: dict[str, Any], status: int, said: str
    ) -> None:
        api(data)
        answer = site(name, "verification_callback")
        if name == "django_view" and said in ("verified", "failed"):
            page = {"verified": "/verify/success/", "failed": "/verify/failed/"}[said]
            assert (answer.status, answer.body) == (302, page)
        else:
            assert (answer.status, answer.body["status"]) == (status, said)
        # Only the Django example keeps the answer, and only a pass is one to keep.
        kept = ["age_verified = True", "age_bracket = 18", "save()"]
        assert changes == (kept if name == "django_view" and said == "verified" else [])

    @pytest.mark.parametrize("owner", ["8", None])
    @pytest.mark.parametrize(
        "status", ["success", "pending_tenant_review", "awaiting_retake", "in_progress", "failed"]
    )
    def test_a_result_of_somebody_else_says_nothing_about_it(
        self, site: Any, changes: list[str], name: str, owner: str | None, status: str
    ) -> None:
        """The owner is asked before anything else: a review is not for a stranger."""
        api(result(status, 18, owner))
        answer = site(name, "verification_callback")
        error = "This verification belongs to another user"
        assert (answer.status, answer.body) == (403, {"error": error})
        assert changes == []

    @pytest.mark.parametrize("status", [401, 402, 404, 500])
    def test_a_result_that_cannot_be_read_is_no_verdict(
        self, site: Any, changes: list[str], name: str, status: int
    ) -> None:
        """Nobody knows how it ended: not "failed", and "under review" would be a guess."""
        api(status=status)
        answer = site(name, "verification_callback")
        assert (answer.status, answer.body) == (503, {"error": TRY_AGAIN})
        assert changes == []

    def test_without_a_signed_in_person_nothing_is_granted(self, site: Any, name: str) -> None:
        api(result("success", 18, None))
        answer = site(name, "verification_callback", user=None)
        assert answer.status == (302 if name == "django_view" else 403)
        assert answer.body == "the login" or "error" in answer.body


@pytest.mark.parametrize("name", FRAMEWORKS)
def test_a_callback_without_a_token_is_answered_in_words(site: Any, name: str) -> None:
    """A person who leaves before the check starts comes back without one."""
    answer = site(name, "verification_callback", query={"status": "canceled"})
    assert (answer.status, answer.body) == (400, {"error": "Missing token"})


@pytest.mark.parametrize("name", FRAMEWORKS)
@pytest.mark.parametrize(
    ("secret", "signed_with", "status"),
    [(SECRET, SECRET, 200), (SECRET, "whsec_wrong", 400), (None, "", 400), (None, SECRET, 400)],
)
def test_a_webhook_with_a_wrong_signature_gets_a_400(
    site: Any, name: str, secret: str | None, signed_with: str, status: int
) -> None:
    """Xident counts every 2xx as delivered, so a 200 here would lose the event."""
    payload = json.dumps({"type": "session.success", "data": result("success", 18)}).encode()
    at = int(time.time())
    code = hmac.new(signed_with.encode(), f"{at}.".encode() + payload, hashlib.sha256).hexdigest()
    answer = site(name, "webhook", secret=secret, payload=payload, signature=f"t={at},v1={code}")
    assert answer.status == status
    assert ("error" in answer.body) is (status == 400)


@pytest.mark.parametrize(
    ("data", "status", "said"),
    [
        (result("success", 18, "demo_user_1"), 200, "Verified! Minimum age proven: 18+"),
        (result("success", 15, "demo_user_1"), 200, "Not verified for 18+"),
        (result("pending_tenant_review", None, "demo_user_1"), 200, "still checks the document"),
        (result("awaiting_retake", None, "demo_user_1"), 200, "asked for new photos"),
        (result("success", 18, "8"), 200, "This result belongs to another user"),
        (result("pending_tenant_review", None, "8"), 200, "This result belongs to another user"),
        (result("awaiting_retake", None, None), 200, "This result belongs to another user"),
        (None, 402, "Cannot read the result right now, try again in a few minutes"),
    ],
)
def test_the_basic_example(
    site: Any, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
    data: dict[str, Any] | None, status: int, said: str,
) -> None:
    started = {"token": "xit_a", "verify_url": "https://verify.xident.io?t=xit_a"}
    xident_api.post(f"{API}/init").mock(
        return_value=httpx.Response(200, json={"success": True, "data": started})
    )
    api(data, status, "xtk_demo_token")
    load("basic", monkeypatch, SimpleNamespace(user=ME, settings={}))
    assert said in capsys.readouterr().out.split("Redirect the user")[1]


def test_a_webhook_example_needs_its_secret() -> None:
    """Without one the package refuses every webhook, so nothing may stand in for it."""
    for name in FRAMEWORKS:
        code = (ROOT / "examples" / f"{name}.py").read_text()
        assert re.findall(r'"XIDENT_WEBHOOK_SECRET"(.*?)\)', code) == [', ""'], name


def test_a_file_that_needs_a_new_version_says_so_at_its_top() -> None:
    """With 3.4.0 a member of the review is an ``AttributeError``."""
    new = r"SessionStatus\.(PENDING_TENANT_REVIEW|AWAITING_RETAKE|EXPIRED|RETAKEN)"
    named = []
    for path in [*sorted((ROOT / "examples").glob("*.py")), ROOT / "README.md"]:
        text = path.read_text()
        if re.search(new, text):
            named.append(path.name)
            assert "eeds version 3.5.0 or later of this package" in " ".join(text[:900].split())
    assert named == ["basic.py", "django_view.py", "fastapi_app.py", "flask_app.py", "README.md"]
