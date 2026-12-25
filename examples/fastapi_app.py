"""
Xident Python SDK -- FastAPI Integration Example (Async)

This example needs version 3.5.0 or later of this package.

Usage:
    pip install fastapi uvicorn itsdangerous xident
    XIDENT_SECRET_KEY=sk_test_xxx SESSION_SECRET=change-me uvicorn examples.fastapi_app:app
"""

import logging
import os
import secrets

from fastapi import FastAPI, Header, Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.middleware.sessions import SessionMiddleware

from xident import AsyncXident, SessionResult, SessionStatus, XidentError

logger = logging.getLogger(__name__)
app = FastAPI(title="Xident FastAPI Example")
# Starlette signs the session cookie with this key, so a visitor cannot forge
# the user id kept in it.
app.add_middleware(SessionMiddleware, secret_key=os.environ["SESSION_SECRET"])

# Use AsyncXident for non-blocking I/O
xident_client = AsyncXident(api_key=os.environ["XIDENT_SECRET_KEY"])

# The age YOUR site requires, decided here on the server and never taken from
# the request. 12 to 25. Checked exactly on a document (19 stays 19); the camera
# check starts from the next of 12, 15, 18, 21 or 25 at or above it.
REQUIRED_MIN_AGE = 18

TRY_AGAIN = (
    "We cannot read your result right now."
    " Please open this page again in a few minutes."
)


@app.on_event("shutdown")
async def shutdown():
    """Clean up the async client on app shutdown."""
    await xident_client.aclose()


def current_user_id(request: Request) -> str:
    """Your own identifier for the signed-in person.

    Replace this with your login. The example has no login, so it gives each
    visitor a random id in the signed session. Xident requires a user_id on
    every init and returns it in the result as external_user_id.
    """
    if "user_id" not in request.session:
        request.session["user_id"] = "user-" + secrets.token_hex(8)
    return str(request.session["user_id"])


@app.get("/verify")
async def start_verification(request: Request):
    """Start verification -- redirect user to Xident widget.

    This pilot integration forces the document path: `verification_mode=
    "document"` skips the rule engine's on-device age-estimation option and
    always requires document + face match. Drop the argument (or pass
    "auto") to let the rule engine choose.
    """
    try:
        result = await xident_client.verification.init(
            callback_url=str(request.url_for("verification_callback")),
            user_id=current_user_id(request),
            min_age=REQUIRED_MIN_AGE,
            theme="system",
            verification_mode="document",
        )
        return RedirectResponse(url=result.verify_url)
    except XidentError as e:
        return JSONResponse({"error": str(e)}, status_code=500)


@app.get("/verify/callback")
async def verification_callback(request: Request, token: str | None = None):
    """Handle callback -- verify result server-side.

    Decide only from the result the secret key reads, never from the
    ``status`` or ``user_id`` in the URL: anyone can edit a URL.
    """
    # A person who leaves before the check starts comes back without a token.
    if not token:
        return JSONResponse({"error": "Missing token"}, status_code=400)

    try:
        result = await xident_client.verification.get_result(token)
    except XidentError:
        # Nobody knows yet how it ended, so say neither "failed" nor "under review".
        logger.exception("Could not read the Xident result")
        return JSONResponse({"error": TRY_AGAIN}, status_code=503)

    # Ask first whose result it is: a token copied from another person's callback
    # can be a real success, or a real review, for somebody else.
    if result.external_user_id != current_user_id(request):
        return JSONResponse({"error": "This verification belongs to another user"}, status_code=403)

    # A person still checks the document. Do not start a new verification: the
    # decision comes as the webhook review.approved or review.rejected.
    if result.status is SessionStatus.PENDING_TENANT_REVIEW:
        return JSONResponse({"status": "under_review"}, status_code=202)
    # The reviewer asked for new photos. That is not a refusal: let the person
    # start a new verification.
    if result.status is SessionStatus.AWAITING_RETAKE:
        return JSONResponse({"status": "verify_again"}, status_code=202)
    if result.is_pending():
        return JSONResponse({"status": "in_progress"}, status_code=202)

    # Verified, and its gate covers REQUIRED_MIN_AGE. An
    # ID verification result (no age gate) or an 18+ result at a 21+ site is
    # not enough.
    if result.proves_age(REQUIRED_MIN_AGE):
        return {
            "status": "verified",
            "age_bracket": result.age_bracket(),
            "method": result.method(),  # "full", "age_check", "xident_id", ...
            "document_country": result.checks.document.country,
        }
    return JSONResponse({"status": "failed"}, status_code=403)


@app.post("/webhook")
async def webhook(
    request: Request,
    x_xident_signature: str = Header(""),
):
    """Handle Xident webhook events (async)."""
    payload = await request.body()
    webhook_secret = os.environ.get("XIDENT_WEBHOOK_SECRET", "")

    try:
        event = xident_client.webhooks.construct_event(
            payload, x_xident_signature, webhook_secret
        )

        match event["type"]:
            # "session.completed" is the pre-July-2026 name; an endpoint
            # registered before then still receives it.
            # A reviewer's decision sends only review.approved or
            # review.rejected, never also session.success or session.failed.
            case "session.success" | "session.completed" | "review.approved":
                # A signed webhook can be trusted, but a success is not enough:
                # do the callback's checks. data is the same result as get_result().
                result = SessionResult.from_dict(event["data"])
                if result.external_user_id and result.proves_age(REQUIRED_MIN_AGE):
                    pass  # mark result.external_user_id as age-verified
            case "session.failed":
                # Handle failed verification
                pass
            case "review.rejected":
                if event["data"].get("status") == "awaiting_retake":
                    pass  # new photos needed, not a refusal: let the person verify again
                else:
                    pass  # refused by the reviewer: handle it like session.failed

        return {"status": "ok"}
    except ValueError:
        # Not a plain dict: FastAPI would send it with 200, and Xident counts every
        # 2xx as delivered, so it would not send the event again.
        return JSONResponse({"error": "Invalid signature"}, status_code=400)
