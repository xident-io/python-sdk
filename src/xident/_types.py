"""Type definitions for the Xident SDK.

Contains TypedDicts for API parameters and the SessionStatus enum.
"""

from __future__ import annotations

from enum import Enum
from typing import Any, TypedDict

#: The value the pass verdict carried before July 2026.
#:
#: Kept only so an SDK pointed at a deployment older than that rename still
#: behaves -- an SDK outlives a rollout window, and gets aimed at self-hosted
#: and lagging installs long after our own migration finished.
_LEGACY_SUCCESS = "completed"


class SessionStatus(str, Enum):
    """Verification session states.

    The result endpoint and the webhooks use these words. The ``?status=`` of
    the browser callback has only three of them: ``success``, ``failed`` and
    ``canceled``. It can say ``canceled`` while the result says
    ``pending_tenant_review``: the visitor left while a person still checks the
    document.
    """

    PENDING = "pending"
    IN_PROGRESS = "in_progress"

    #: The PASS verdict: the user met the age threshold and every required
    #: check passed.
    #:
    #: This is a verdict, not a lifecycle marker. A session that ran to the end
    #: of the flow but did not meet the threshold is ``FAILED``, not this.
    SUCCESS = "success"

    FAILED = "failed"
    CANCELED = "canceled"

    #: The API never sends this word: it reports such a session as ``success``.
    #: It stays here so that older code still works.
    CLAIMED = "claimed"

    #: The time ran out: the visitor did not finish, or nobody decided the
    #: review. Terminal.
    EXPIRED = "expired"

    #: A document waits for a person's review. Not terminal. Show the visitor
    #: "under review", and do not start a new verification: the decision comes as
    #: the webhook ``review.approved`` or ``review.rejected``.
    PENDING_TENANT_REVIEW = "pending_tenant_review"

    #: The reviewer asked for new photos. Not terminal, and not a refusal.
    #: Xident starts nothing by itself: a person who still has the page open can
    #: take the photos there. If the person has left the page, start a new
    #: verification.
    AWAITING_RETAKE = "awaiting_retake"

    #: The person tried again on the page, and a new session replaced this one.
    #: Terminal, and not a refusal. The new token comes with the next callback or
    #: webhook: match it by the external user id.
    RETAKEN = "retaken"

    #: .. deprecated::
    #:     The API renamed this verdict from ``"completed"`` to ``"success"``
    #:     in July 2026, because "completed" described a lifecycle and was read
    #:     by at least one integrator as "the flow finished" regardless of the
    #:     age result. Use :attr:`SUCCESS`.
    #:
    #: Because this repeats SUCCESS's value, Python makes it an ALIAS rather
    #: than a distinct member: ``SessionStatus.COMPLETED is
    #: SessionStatus.SUCCESS``. So existing ``status == SessionStatus.COMPLETED``
    #: code keeps working AND keeps being correct. Had it kept the old literal
    #: it would still run and quietly report every verified user as unverified.
    #: Being an alias, it is also excluded from ``list(SessionStatus)``.
    COMPLETED = "success"

    @classmethod
    def _missing_(cls, value: object) -> SessionStatus | None:
        """Map a legacy wire value onto the current vocabulary.

        Python calls this when value lookup fails, so ``SessionStatus(raw)``
        handles a pre-rename deployment anywhere it is called -- including in
        user code we cannot see, which a helper in our own parser would miss.

        Returning ``None`` for anything else preserves the normal ``ValueError``
        so an unrecognised status is never silently turned into a verdict.
        """
        if value == _LEGACY_SUCCESS:
            return cls.SUCCESS
        return None

    @property
    def is_terminal(self) -> bool:
        """Whether the session has ended.

        A ``FAILED`` one can still change, for example to ``RETAKEN`` when the
        person tries again on the page.
        """
        return self in (
            SessionStatus.SUCCESS,
            SessionStatus.FAILED,
            SessionStatus.CANCELED,
            SessionStatus.CLAIMED,
            SessionStatus.EXPIRED,
            SessionStatus.RETAKEN,
        )


class _InitParamsRequired(TypedDict):
    """The keys every init call must carry. See :class:`InitParams`."""

    callback_url: str
    user_id: str


class InitParams(_InitParamsRequired, total=False):
    """Parameters for creating an init token.

    ``callback_url`` and ``user_id`` are required; every other key is optional.

    Attributes:
        callback_url: URL where user is redirected after verification (required).
        user_id: Required. Your own identifier for the person being verified.
            It comes back on the callback and in the result.
        min_age: For "age_verification": a whole number from 12 to 25,
            unless the website uses Auto Mode (a content category). Xident
            stores it exactly: an ID document is checked at that age, and the
            camera check starts from the next of 12, 15, 18, 21 or 25 at or
            above it; the strictness setting and country rules can make it
            use an older model age. So 19 is checked at 19 on a document and
            from 21 on the camera. In Auto Mode you may leave it out: the
            session then uses the highest of three ages: the local rule for
            the visitor's country (the content category's default where there
            is none), the website's own saved minimum age, and a min_age you
            send, so a min_age you send can only raise it. Without Auto Mode
            the API refuses a missing min_age with INVALID_MIN_AGE. An
            "id_verification" takes no min_age (leave it out, or pass 0).
            Xident recommends Auto Mode without min_age.
        success_url: Override redirect URL on success.
        failed_url: Override redirect URL on failure.
        theme: Widget theme ("light", "dark", "system").
        locale: Widget locale (e.g. "en", "de", "fr").
        metadata: Opaque string stored with the session.
        purpose: Verification purpose ("age_verification" or "id_verification").
        verification_mode: Overrides the rule engine's choice of methods for
            this session: "auto" (default), "document" to force document +
            face match, or "facial" to force on-device age estimation.
            Composes with ``min_age`` rather than replacing it -- "document"
            with ``min_age`` 21 still enforces 21, it just insists the proof
            be a document. "facial" cannot be combined with purpose
            "id_verification", which always needs a document.
        liveness_difficulty: Overrides the number of liveness actions the
            widget requires: "easy", "medium", or "hard".
    """

    min_age: int
    success_url: str
    failed_url: str
    theme: str
    locale: str
    metadata: str
    purpose: str
    verification_mode: str
    liveness_difficulty: str


class _APIResponseData(TypedDict, total=False):
    """Internal: parsed API response envelope."""

    success: bool
    data: dict[str, Any] | None
    error: dict[str, Any] | None
    meta: dict[str, Any] | None
