"""
Xident Python SDK -- Django Integration Example

This example needs version 3.5.0 or later of this package.

Add these views to your Django project:
1. Add URL patterns to urls.py
2. Configure XIDENT_SECRET_KEY in settings.py
3. Use Django REST Framework or a dedicated webhook URL with signature verification

Usage in urls.py:
    from . import views
    urlpatterns = [
        path("verify/", views.start_verification, name="verify"),
        path("verify/callback/", views.verification_callback, name="verify_callback"),
        path("webhook/", views.webhook, name="xident_webhook"),
    ]
"""

import logging
import os

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.http import HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from xident import SessionResult, SessionStatus, Xident, XidentError

logger = logging.getLogger(__name__)

# Initialize once -- reuse across requests
xident_client = Xident(
    api_key=getattr(settings, "XIDENT_SECRET_KEY", None) or os.environ["XIDENT_SECRET_KEY"]
)

# The age YOUR site requires, decided here on the server and never taken from
# the request. 12 to 25. Checked exactly on a document (19 stays 19); the camera
# check starts from the next of 12, 15, 18, 21 or 25 at or above it.
REQUIRED_MIN_AGE = 18

TRY_AGAIN = (
    "We cannot read your result right now."
    " Please open this page again in a few minutes."
)


@login_required
@require_GET
def start_verification(request: HttpRequest) -> HttpResponse:
    """Start verification -- redirect user to Xident widget.

    user_id is required on every init, so this view needs a signed-in user.
    """
    try:
        callback_url = request.build_absolute_uri("/verify/callback/")
        result = xident_client.verification.init(
            callback_url=callback_url,
            user_id=str(request.user.pk),
            min_age=REQUIRED_MIN_AGE,
            theme="system",
        )
        return redirect(result.verify_url)
    except XidentError:
        return JsonResponse({"error": "Failed to start verification"}, status=500)


@login_required
@require_GET
def verification_callback(request: HttpRequest) -> HttpResponse:
    """Handle callback -- verify result server-side.

    Decide only from the result the secret key reads, never from the
    ``status`` or ``user_id`` in the URL: anyone can edit a URL. The result
    must belong to the signed-in user, and must prove REQUIRED_MIN_AGE.
    """
    token = request.GET.get("token")
    if not token:
        return JsonResponse({"error": "Missing token"}, status=400)

    try:
        session = xident_client.verification.get_result(token)
    except XidentError:
        # Nobody knows yet how it ended, so say neither "failed" nor "under review".
        logger.exception("Could not read the Xident result")
        return JsonResponse({"error": TRY_AGAIN}, status=503)

    # Ask first whose result it is: a token copied from another person's callback
    # can be a real success, or a real review, for somebody else.
    if session.external_user_id != str(request.user.pk):
        return JsonResponse({"error": "This verification belongs to another user"}, status=403)

    # A person still checks the document. Do not start a new verification: the
    # decision comes as the webhook review.approved or review.rejected.
    if session.status is SessionStatus.PENDING_TENANT_REVIEW:
        return JsonResponse({"status": "under_review"}, status=202)
    # The reviewer asked for new photos. That is not a refusal: let the person
    # start a new verification.
    if session.status is SessionStatus.AWAITING_RETAKE:
        return JsonResponse({"status": "verify_again"}, status=202)
    if session.is_pending():
        return JsonResponse({"status": "in_progress"}, status=202)

    # Verified, and its gate covers REQUIRED_MIN_AGE. An
    # ID verification result (no age gate) or an 18+ result at a 21+ site is
    # not enough.
    if session.proves_age(REQUIRED_MIN_AGE):
        request.user.age_verified = True  # type: ignore[attr-defined]
        request.user.age_bracket = session.age_bracket()  # type: ignore[attr-defined]
        request.user.save()  # type: ignore[attr-defined]
        return redirect("/verify/success/")
    return redirect("/verify/failed/")


@csrf_exempt  # Xident has no CSRF token to send: construct_event() checks its signature instead
@require_POST
def webhook(request: HttpRequest) -> HttpResponse:
    """Handle Xident webhook events."""
    payload = request.body.decode("utf-8")
    signature = request.META.get("HTTP_X_XIDENT_SIGNATURE", "")
    webhook_secret = getattr(settings, "XIDENT_WEBHOOK_SECRET", "")

    try:
        event = xident_client.webhooks.construct_event(payload, signature, webhook_secret)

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
            # Handle failed verification
            pass
        elif event["type"] == "review.rejected":
            if event["data"].get("status") == "awaiting_retake":
                pass  # new photos needed, not a refusal: let the person verify again
            else:
                pass  # refused by the reviewer: handle it like session.failed

        return JsonResponse({"status": "ok"})
    except ValueError:
        return JsonResponse({"error": "Invalid signature"}, status=400)
