"""Verification resource -- create init tokens and retrieve session results.

Provides both synchronous and asynchronous interfaces.
Mirrors the PHP SDK's Verification resource exactly.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from urllib.parse import quote

from .._http_client import AsyncHttpClient, SyncHttpClient
from ..errors import ValidationError
from ..responses.init_result import InitResult
from ..responses.session_result import SessionResult

#: The minimum age an age verification may ask for, in years. The browser age
#: models decide only 12, 15, 18, 21 and 25, so the API refuses anything
#: outside 12 to 25. Inside it, the API stores the age exactly (19 stays 19).
#: The SDK checks the range only and sends the value as given.
_MIN_AGE_FLOOR = 12
_MIN_AGE_CEILING = 25

#: The same messages the API answers with, so a caller sees one text per code
#: whether the SDK or the API caught the mistake.
_MISSING_USER_ID_MESSAGE = (
    "user_id is required: pass your own identifier for the person being verified"
)
_INVALID_MIN_AGE_MESSAGE = (
    "min_age must be a whole number from 12 to 25. An id_verification takes no min_age."
)
_INVALID_PURPOSE_MESSAGE = "purpose must be 'age_verification' or 'id_verification'"
_ID_FACIAL_MESSAGE = (
    "verification_mode facial cannot be combined with purpose id_verification, "
    "which always requires a document"
)


def _local_validation_error(message: str, error_code: str) -> ValidationError:
    """A ValidationError raised by the SDK itself, before any request.

    It carries the status code and error code the API would answer with, so
    one ``except ValidationError`` handles both. ``request_id`` stays None:
    no request was sent.
    """
    return ValidationError(message, status_code=400, error_code=error_code)


def _is_whole_number(value: object) -> bool:
    """True for an int that is not a bool (``True`` is an int in Python)."""
    return isinstance(value, int) and not isinstance(value, bool)


def _validate_init(
    *,
    user_id: str | None,
    min_age: int | None,
    purpose: str | None,
    verification_mode: str | None,
) -> None:
    """Refuse, before any request, the init settings the API would refuse.

    The API is the authority and checks the same rules again. Checking here
    first gives the caller the API's error code without a network round trip,
    and keeps a request that can only fail from leaving the process.

    One rule is left to the API: an age verification with no ``min_age``
    (``None`` or 0). A website in Auto Mode (a content category) may leave it
    out, and only the API knows whether the website is in Auto Mode. A
    website that is not gets 400 ``INVALID_MIN_AGE`` from the API itself.

    Raises:
        ValidationError: ``MISSING_USER_ID``, ``INVALID_PURPOSE``,
            ``INVALID_MIN_AGE`` or ``INVALID_VERIFICATION_MODE``, checked in
            the API's order.
    """
    if user_id is None or (isinstance(user_id, str) and not user_id.strip()):
        raise _local_validation_error(_MISSING_USER_ID_MESSAGE, "MISSING_USER_ID")

    # Absent or empty means the default, age_verification, as on the API.
    if purpose not in (None, "", "age_verification", "id_verification"):
        raise _local_validation_error(_INVALID_PURPOSE_MESSAGE, "INVALID_PURPOSE")

    if purpose == "id_verification":
        # An ID verification has no age threshold: min_age absent or 0.
        if min_age is not None and not (_is_whole_number(min_age) and min_age == 0):
            raise _local_validation_error(_INVALID_MIN_AGE_MESSAGE, "INVALID_MIN_AGE")
        if verification_mode == "facial":
            raise _local_validation_error(_ID_FACIAL_MESSAGE, "INVALID_VERIFICATION_MODE")
        return

    # An age verification (the default). A missing age, or a whole-number 0
    # (which the API reads the same way), is left to the API: a website in
    # Auto Mode may leave it out. False and 0.0 are not whole numbers and are
    # still refused here. An age that is sent must be 12 to 25.
    if min_age is None or (_is_whole_number(min_age) and min_age == 0):
        return
    if not _is_whole_number(min_age) or not _MIN_AGE_FLOOR <= min_age <= _MIN_AGE_CEILING:
        raise _local_validation_error(_INVALID_MIN_AGE_MESSAGE, "INVALID_MIN_AGE")


class Verification:
    """Synchronous verification resource.

    Usage::

        client = Xident(api_key="sk_test_...")
        result = client.verification.init(
            callback_url="https://example.com/cb", user_id="user_42", min_age=18
        )
        session = client.verification.get_result("xtk_abc123")
    """

    def __init__(self, http: SyncHttpClient) -> None:
        self._http = http

    def init(
        self,
        *,
        callback_url: str,
        user_id: str,
        min_age: int | None = None,
        success_url: str | None = None,
        failed_url: str | None = None,
        theme: str | None = None,
        locale: str | None = None,
        metadata: str | None = None,
        purpose: str | None = None,
        verification_mode: str | None = None,
        liveness_difficulty: str | None = None,
        expected: Mapping[str, str] | None = None,
        mismatch_policy: str | None = None,
    ) -> InitResult:
        """Create an init token for starting a verification session.

        Returns a token and the full URL to redirect the user to.
        The token is valid for 10 minutes.

        Args:
            callback_url: URL where user is redirected after verification.
            user_id: Required. Your own identifier for the person being
                verified. It comes back on the callback and in the result.
            min_age: For "age_verification": a whole number from 12 to 25,
                unless the website uses Auto Mode (a content category).
                Xident stores it exactly: an ID document is checked at that
                age, and the camera check starts from the next of 12, 15, 18,
                21 or 25 at or above it; the strictness setting and country
                rules can make it use an older model age. So 19 is checked at
                19 on a document and from 21 on the camera. In Auto Mode you
                may leave it out: the session then uses the highest of three
                ages: the local rule for the visitor's country (the content
                category's default where there is none), the website's own
                saved minimum age, and a min_age you send, so a min_age you
                send can only raise it. Without Auto Mode the API refuses a
                missing min_age with INVALID_MIN_AGE. The SDK sends the value
                as given. An "id_verification" takes no min_age (leave it
                out, or pass 0). Xident recommends Auto Mode without min_age.
            success_url: Override redirect URL on success.
            failed_url: Override redirect URL on failure.
            theme: Widget theme ("light", "dark", "system").
            locale: Widget locale (e.g. "en", "de", "fr").
            metadata: Opaque string stored with the session.
            purpose: Verification purpose ("age_verification" or "id_verification").
            verification_mode: Overrides the rule engine's choice of methods
                for this session: "auto" (default), "document" to force
                document + face match, or "facial" to force on-device age
                estimation. Composes with ``min_age`` rather than replacing
                it -- "document" with ``min_age=21`` still enforces 21, it
                just insists the proof be a document. "facial" cannot be
                combined with purpose "id_verification", which always needs a
                document.
            liveness_difficulty: Overrides the number of liveness actions the
                widget requires: "easy", "medium", or "hard".
            expected: Identity data you already hold about the user, to be
                checked against the document they present (data match, since
                2026-09-05). Any subset of ``first_name``, ``last_name``,
                ``date_of_birth`` (YYYY-MM-DD), ``document_number``,
                ``nationality`` (ISO alpha-2). Needs a document: pair it with
                ``purpose="id_verification"`` or ``verification_mode="document"``.
                The values never reach the browser; the result carries only
                verdicts, per field, in ``checks.data_match``.
            mismatch_policy: What a mismatch does. "report" (default):
                reported in the result, outcome unchanged. "review": any
                mismatch sends the session to your review queue with reason
                ``data_mismatch``. Only meaningful with ``expected``.

        Returns:
            InitResult with token and verify_url.

        Raises:
            ValidationError: Before any request, when ``user_id`` is empty
                (``MISSING_USER_ID``), ``purpose`` is not one of the two values
                (``INVALID_PURPOSE``), ``min_age`` is outside the rules above
                (``INVALID_MIN_AGE``), or "id_verification" is combined with
                "facial" (``INVALID_VERIFICATION_MODE``). Also when the API
                refuses a parameter (HTTP 400), for example a missing
                ``min_age`` on a website that is not in Auto Mode.
            AuthenticationError: If the API key is invalid. (A public key,
                ``pk_``, never gets this far: the client refuses it when it is
                built, and the API answers it with 403 ``SECRET_KEY_REQUIRED``.)
        """
        _validate_init(
            user_id=user_id,
            min_age=min_age,
            purpose=purpose,
            verification_mode=verification_mode,
        )
        body = self._build_params(
            callback_url=callback_url,
            min_age=min_age,
            success_url=success_url,
            failed_url=failed_url,
            user_id=user_id,
            theme=theme,
            locale=locale,
            metadata=metadata,
            purpose=purpose,
            verification_mode=verification_mode,
            liveness_difficulty=liveness_difficulty,
            expected=dict(expected) if expected else None,
            mismatch_policy=mismatch_policy,
        )
        data = self._http.post("/init", body=body)
        return InitResult.from_dict(data)

    def get_result(self, token: str) -> SessionResult:
        """Get the verification result for a token.

        Call this after the user returns from the verification widget.
        NEVER trust URL parameters alone -- always re-verify server-side.

        Args:
            token: The verification token from the callback URL.

        Returns:
            SessionResult with the full session state.

        Raises:
            ValueError: If token is empty.
            NotFoundError: If token does not exist.
            AuthenticationError: If API key is invalid.
        """
        if not token:
            raise ValueError("Token cannot be empty")
        data = self._http.get(f"/result/{quote(token, safe='')}")
        return SessionResult.from_dict(data)

    @staticmethod
    def _build_params(**kwargs: Any) -> dict[str, Any]:
        """Build request body, omitting None values."""
        return {k: v for k, v in kwargs.items() if v is not None}


class AsyncVerification:
    """Asynchronous verification resource.

    Usage::

        client = AsyncXident(api_key="sk_test_...")
        result = await client.verification.init(
            callback_url="https://example.com/cb", user_id="user_42", min_age=18
        )
        session = await client.verification.get_result("xtk_abc123")
    """

    def __init__(self, http: AsyncHttpClient) -> None:
        self._http = http

    async def init(
        self,
        *,
        callback_url: str,
        user_id: str,
        min_age: int | None = None,
        success_url: str | None = None,
        failed_url: str | None = None,
        theme: str | None = None,
        locale: str | None = None,
        metadata: str | None = None,
        purpose: str | None = None,
        verification_mode: str | None = None,
        liveness_difficulty: str | None = None,
        expected: Mapping[str, str] | None = None,
        mismatch_policy: str | None = None,
    ) -> InitResult:
        """Create an init token for starting a verification session (async).

        Returns a token and the full URL to redirect the user to.
        The token is valid for 10 minutes.

        Args:
            callback_url: URL where user is redirected after verification.
            user_id: Required. Your own identifier for the person being
                verified. It comes back on the callback and in the result.
            min_age: For "age_verification": a whole number from 12 to 25,
                unless the website uses Auto Mode (a content category).
                Xident stores it exactly: an ID document is checked at that
                age, and the camera check starts from the next of 12, 15, 18,
                21 or 25 at or above it; the strictness setting and country
                rules can make it use an older model age. So 19 is checked at
                19 on a document and from 21 on the camera. In Auto Mode you
                may leave it out: the session then uses the highest of three
                ages: the local rule for the visitor's country (the content
                category's default where there is none), the website's own
                saved minimum age, and a min_age you send, so a min_age you
                send can only raise it. Without Auto Mode the API refuses a
                missing min_age with INVALID_MIN_AGE. The SDK sends the value
                as given. An "id_verification" takes no min_age (leave it
                out, or pass 0). Xident recommends Auto Mode without min_age.
            success_url: Override redirect URL on success.
            failed_url: Override redirect URL on failure.
            theme: Widget theme ("light", "dark", "system").
            locale: Widget locale (e.g. "en", "de", "fr").
            metadata: Opaque string stored with the session.
            purpose: Verification purpose ("age_verification" or "id_verification").
            verification_mode: Overrides the rule engine's choice of methods
                for this session: "auto" (default), "document" to force
                document + face match, or "facial" to force on-device age
                estimation. Composes with ``min_age`` rather than replacing
                it -- "document" with ``min_age=21`` still enforces 21, it
                just insists the proof be a document. "facial" cannot be
                combined with purpose "id_verification", which always needs a
                document.
            liveness_difficulty: Overrides the number of liveness actions the
                widget requires: "easy", "medium", or "hard".
            expected: Identity data you already hold about the user, to be
                checked against the document they present (data match, since
                2026-09-05). Any subset of ``first_name``, ``last_name``,
                ``date_of_birth`` (YYYY-MM-DD), ``document_number``,
                ``nationality`` (ISO alpha-2). Needs a document: pair it with
                ``purpose="id_verification"`` or ``verification_mode="document"``.
                The values never reach the browser; the result carries only
                verdicts, per field, in ``checks.data_match``.
            mismatch_policy: What a mismatch does. "report" (default):
                reported in the result, outcome unchanged. "review": any
                mismatch sends the session to your review queue with reason
                ``data_mismatch``. Only meaningful with ``expected``.

        Returns:
            InitResult with token and verify_url.

        Raises:
            ValidationError: Before any request, when ``user_id`` is empty
                (``MISSING_USER_ID``), ``purpose`` is not one of the two values
                (``INVALID_PURPOSE``), ``min_age`` is outside the rules above
                (``INVALID_MIN_AGE``), or "id_verification" is combined with
                "facial" (``INVALID_VERIFICATION_MODE``). Also when the API
                refuses a parameter (HTTP 400), for example a missing
                ``min_age`` on a website that is not in Auto Mode.
            AuthenticationError: If the API key is invalid. (A public key,
                ``pk_``, never gets this far: the client refuses it when it is
                built, and the API answers it with 403 ``SECRET_KEY_REQUIRED``.)
        """
        _validate_init(
            user_id=user_id,
            min_age=min_age,
            purpose=purpose,
            verification_mode=verification_mode,
        )
        body = Verification._build_params(
            callback_url=callback_url,
            min_age=min_age,
            success_url=success_url,
            failed_url=failed_url,
            user_id=user_id,
            theme=theme,
            locale=locale,
            metadata=metadata,
            purpose=purpose,
            verification_mode=verification_mode,
            liveness_difficulty=liveness_difficulty,
            expected=dict(expected) if expected else None,
            mismatch_policy=mismatch_policy,
        )
        data = await self._http.post("/init", body=body)
        return InitResult.from_dict(data)

    async def get_result(self, token: str) -> SessionResult:
        """Get the verification result for a token (async).

        Call this after the user returns from the verification widget.
        NEVER trust URL parameters alone -- always re-verify server-side.

        Args:
            token: The verification token from the callback URL.

        Returns:
            SessionResult with the full session state.

        Raises:
            ValueError: If token is empty.
            NotFoundError: If token does not exist.
            AuthenticationError: If API key is invalid.
        """
        if not token:
            raise ValueError("Token cannot be empty")
        data = await self._http.get(f"/result/{quote(token, safe='')}")
        return SessionResult.from_dict(data)
