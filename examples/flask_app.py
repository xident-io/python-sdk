"""
Xident Python SDK -- Flask Integration Example

This example needs version 3.5.0 or later of this package.

Usage:
    pip install flask xident
    XIDENT_SECRET_KEY=sk_test_xxx FLASK_SECRET_KEY=change-me flask run --app examples/flask_app
"""

import os
import secrets

from flask import Flask, jsonify, redirect, request, session

from xident import SessionResult, SessionStatus, Xident, XidentError

app = Flask(__name__)
# Flask signs its session cookie with this key, so a visitor cannot forge the
# user id kept in it.
app.secret_key = os.environ["FLASK_SECRET_KEY"]

xident_client = Xident(api_key=os.environ["XIDENT_SECRET_KEY"])

# The age YOUR site requires, decided here on the server and never taken from
# the request. 12 to 25. Checked exactly on a document (19 stays 19); the camera
# check starts from the next of 12, 15, 18, 21 or 25 at or above it.
REQUIRED_MIN_AGE = 18

TRY_AGAIN = (
    "We cannot read your result right now."
    " Please open this page again in a few minutes."
)


def current_user_id() -> str:
    """Your own identifier for the signed-in person.

    Replace this with your login. The example has no login, so it gives each
    visitor a random id in Flask's signed session. Xident requires a user_id
    on every init and returns it in the result as external_user_id.
    """
    if "user_id" not in session:
        session["user_id"] = "user-" + secrets.token_hex(8)
    return str(session["user_id"])


@app.route("/verify")
def start_verification():
    """Start verification -- redirect user to Xident widget."""
    try:
        result = xident_client.verification.init(
            callback_url=request.url_root.rstrip("/") + "/verify/callback",
            user_id=current_user_id(),
            min_age=REQUIRED_MIN_AGE,
            theme="system",
        )
        return redirect(result.verify_url)
    except XidentError as e:
        return jsonify({"error": str(e)}), 500


@app.route("/verify/callback")
def verification_callback():
    """Handle callback -- verify result server-side.

    Decide only from the result the secret key reads, never from the
    ``status`` or ``user_id`` in the URL: anyone can edit a URL.
    """
    token = request.args.get("token")
    if not token:
        return jsonify({"error": "Missing token"}), 400

    try:
        result = xident_client.verification.get_result(token)
    except XidentError:
        # Nobody knows yet how it ended, so say neither "failed" nor "under review".
        app.logger.exception("Could not read the Xident result")
        return jsonify({"error": TRY_AGAIN}), 503

    # Ask first whose result it is: a token copied from another person's callback
    # can be a real success, or a real review, for somebody else.
    if result.external_user_id != current_user_id():
        return jsonify({"error": "This verification belongs to another user"}), 403

    # A person still checks the document. Do not start a new verification: the
    # decision comes as the webhook review.approved or review.rejected.
    if result.status is SessionStatus.PENDING_TENANT_REVIEW:
        return jsonify({"status": "under_review"}), 202
    # The reviewer asked for new photos. That is not a refusal: let the person
    # start a new verification.
    if result.status is SessionStatus.AWAITING_RETAKE:
        return jsonify({"status": "verify_again"}), 202
    if result.is_pending():
        return jsonify({"status": "in_progress"}), 202

    # Verified, and its gate covers REQUIRED_MIN_AGE. An
    # ID verification result (no age gate) or an 18+ result at a 21+ site is
    # not enough.
    if result.proves_age(REQUIRED_MIN_AGE):
        return jsonify({"status": "verified", "age_bracket": result.age_bracket()})
    return jsonify({"status": "failed"}), 403


@app.route("/webhook", methods=["POST"])
def webhook():
    """Handle Xident webhook events."""
    payload = request.get_data(as_text=True)
    signature = request.headers.get("X-Xident-Signature", "")
    webhook_secret = os.environ.get("XIDENT_WEBHOOK_SECRET", "")

    try:
        event = xident_client.webhooks.construct_event(payload, signature, webhook_secret)
        print(f"Webhook event: {event['type']}")
        # "session.completed" is the pre-July-2026 name; an endpoint
        # registered before then still receives it.
        # A reviewer's decision sends only review.approved or review.rejected,
        # never also session.success or session.failed.
        if event["type"] in ("session.success", "session.completed", "review.approved"):
            # A signed webhook can be trusted, but a success is not enough:
            # do the callback's checks. data is the same result as get_result().
            result = SessionResult.from_dict(event["data"])
            if result.external_user_id and result.proves_age(REQUIRED_MIN_AGE):
                pass  # mark result.external_user_id as age-verified
        elif event["type"] == "session.failed":
            pass  # handle a failed verification
        elif event["type"] == "review.rejected":
            if event["data"].get("status") == "awaiting_retake":
                pass  # new photos needed, not a refusal: let the person verify again
            else:
                pass  # refused by the reviewer: handle it like session.failed
        return jsonify({"status": "ok"})
    except ValueError as e:
        return jsonify({"error": str(e)}), 400
