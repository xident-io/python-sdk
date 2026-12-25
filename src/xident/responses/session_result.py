"""Verification session result.

Mirrors the v1 tenant result contract -- the frozen `data` shape of
`GET /result/{token}`: `token, status, verified, reason, verification_type,
ip_country, external_user_id, website_public_key, checks{liveness, age, document, face_match},
created_at, completed_at, expires_at`. That contract is additive-only (see the golden
fixture `tests/testdata/tenant_result_v1.golden.json`, copied byte-for-byte
from the API repo), so `from_dict` stays as tolerant of unrecognised or
missing keys as it always was.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .._types import SessionStatus


@dataclass(frozen=True)
class LivenessCheck:
    """Outcome of the liveness check.

    Attributes:
        performed: Whether the check ran at all.
        passed: Whether it passed. Meaningless if ``performed`` is False.
    """

    performed: bool = False
    passed: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> LivenessCheck:
        data = data or {}
        return cls(
            performed=bool(data.get("performed", False)),
            passed=bool(data.get("passed", False)),
        )


@dataclass(frozen=True)
class AgeCheck:
    """Outcome of the age check.

    Attributes:
        performed: Whether the check ran at all.
        passed: Whether it passed. Meaningless if ``performed`` is False.
        gate: The session's ``min_age`` as stored (12 to 25), whatever
            completed the session. A session started at 19 reports 19, also
            when the camera checked it with the 21 model, so a backend that
            requires 21 refuses it. In Auto Mode the gate differs per country
            (the highest of the local rule for the visitor's country, the
            content category's default where there is none, the website's
            saved minimum age and the init ``min_age``). None for an
            ``id_verification``, which has no gate.
    """

    performed: bool = False
    passed: bool = False
    gate: int | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> AgeCheck:
        data = data or {}
        gate_raw = data.get("gate")
        return cls(
            performed=bool(data.get("performed", False)),
            passed=bool(data.get("passed", False)),
            gate=int(gate_raw) if gate_raw is not None else None,
        )


@dataclass(frozen=True)
class DocumentCheck:
    """Outcome of the document verification check.

    Attributes:
        performed: Whether the check ran at all.
        passed: Whether it passed. Meaningless if ``performed`` is False.
        document_type: e.g. "passport", "drivers_license", or None.
        country: ISO 3166-1 alpha-2 issuing country, or None.
    """

    performed: bool = False
    passed: bool = False
    document_type: str | None = None
    country: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> DocumentCheck:
        data = data or {}
        return cls(
            performed=bool(data.get("performed", False)),
            passed=bool(data.get("passed", False)),
            document_type=data.get("document_type"),
            country=data.get("country"),
        )


@dataclass(frozen=True)
class FaceMatchCheck:
    """Outcome of the face-match check (selfie vs. document photo).

    Attributes:
        performed: Whether the check ran at all.
        passed: Whether it passed. Meaningless if ``performed`` is False.
    """

    performed: bool = False
    passed: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> FaceMatchCheck:
        data = data or {}
        return cls(
            performed=bool(data.get("performed", False)),
            passed=bool(data.get("passed", False)),
        )


@dataclass(frozen=True)
class EUWalletCheck:
    """Outcome of an EU Digital Identity Wallet presentation.

    Sent by the API since 2026-08-06. This SDK silently discarded it until
    3.1.0: ``from_dict`` ignores unrecognised keys (deliberately, so an
    additive API change never raises), and the golden fixture was a stale copy
    that did not contain the field either -- so the fixture and the dataclass
    agreed with each other while both disagreed with the API.

    Attributes:
        performed: Whether a wallet presentation was made.
        passed: Whether it verified. Meaningless if ``performed`` is False.
    """

    performed: bool = False
    passed: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> EUWalletCheck:
        data = data or {}
        return cls(
            performed=bool(data.get("performed", False)),
            passed=bool(data.get("passed", False)),
        )


@dataclass(frozen=True)
class AMLCheck:
    """Outcome of sanctions/PEP screening of the extracted identity.

    Document path only, and ``performed`` is False until screening is enabled
    for the tenant. Also sent since 2026-08-06 and also discarded until 3.1.0
    -- see :class:`EUWalletCheck`.

    Attributes:
        performed: Whether screening ran.
        passed: Whether it cleared. Meaningless if ``performed`` is False.
    """

    performed: bool = False
    passed: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> AMLCheck:
        data = data or {}
        return cls(
            performed=bool(data.get("performed", False)),
            passed=bool(data.get("passed", False)),
        )


@dataclass(frozen=True)
class DataMatchFields:
    """One outcome per field you asked about; fields you did not supply are None.

    Each value is ``"match"``, ``"mismatch"`` or ``"not_on_document"`` (the
    document does not carry the field, so it could neither confirm nor
    contradict it; blocks ``passed``).
    """

    first_name: str | None = None
    last_name: str | None = None
    date_of_birth: str | None = None
    document_number: str | None = None
    nationality: str | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> DataMatchFields:
        data = data or {}
        allowed = {"match", "mismatch", "not_on_document"}

        def outcome(key: str) -> str | None:
            v = data.get(key)
            return v if isinstance(v, str) and v in allowed else None

        return cls(
            first_name=outcome("first_name"),
            last_name=outcome("last_name"),
            date_of_birth=outcome("date_of_birth"),
            document_number=outcome("document_number"),
            nationality=outcome("nationality"),
        )


@dataclass(frozen=True)
class DataMatchCheck:
    """Whether the identity data you supplied at init (``expected``) agrees
    with the presented document, field by field.

    Sent since 2026-09-05 and OPTIONAL on the wire: :attr:`Checks.data_match`
    is None when the check was not performed (no ``expected`` supplied, no
    document read, or the reference never reached the session). Gate on
    ``checks.data_match is not None and checks.data_match.passed``, which
    fails closed. The values themselves are never returned.

    Attributes:
        performed: Whether the comparison ran.
        passed: True only when every requested field matched.
        fields: Per-field outcomes -- see :class:`DataMatchFields`.
    """

    performed: bool = False
    passed: bool = False
    fields: DataMatchFields = field(default_factory=DataMatchFields)

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> DataMatchCheck | None:
        """Return None for an absent (or non-object) ``data_match``."""
        if not isinstance(data, dict):
            return None
        return cls(
            performed=bool(data.get("performed", False)),
            passed=bool(data.get("passed", False)),
            fields=DataMatchFields.from_dict(data.get("fields")),
        )


@dataclass(frozen=True)
class Risk:
    """The session's risk assessment.

    An object rather than a bare string, mirroring the wire, so future signals
    get a home without a breaking change.

    Attributes:
        band: Coarse risk bucket -- ``"low"``, ``"medium"`` or ``"high"``.
            Treat the set as open and handle an unrecognised value.
    """

    band: str = ""

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> Risk | None:
        """Return None for an absent risk object.

        The field is omitempty on the wire, so absent means "no risk signals",
        which is materially different from a band of "" -- callers branch on
        ``result.risk is None``.
        """
        if not data:
            return None
        return cls(band=str(data.get("band", "")))


@dataclass(frozen=True)
class Checks:
    """The six checks a verification session can run.

    Any check not required by the session's verification path reports
    ``performed=False`` rather than being omitted -- always safe to read
    every field without a None-check first.
    """

    liveness: LivenessCheck = field(default_factory=LivenessCheck)
    age: AgeCheck = field(default_factory=AgeCheck)
    document: DocumentCheck = field(default_factory=DocumentCheck)
    face_match: FaceMatchCheck = field(default_factory=FaceMatchCheck)
    eu_wallet: EUWalletCheck = field(default_factory=EUWalletCheck)
    aml: AMLCheck = field(default_factory=AMLCheck)
    data_match: DataMatchCheck | None = None

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> Checks:
        data = data or {}
        return cls(
            liveness=LivenessCheck.from_dict(data.get("liveness")),
            age=AgeCheck.from_dict(data.get("age")),
            document=DocumentCheck.from_dict(data.get("document")),
            face_match=FaceMatchCheck.from_dict(data.get("face_match")),
            eu_wallet=EUWalletCheck.from_dict(data.get("eu_wallet")),
            aml=AMLCheck.from_dict(data.get("aml")),
            data_match=DataMatchCheck.from_dict(data.get("data_match")),
        )


@dataclass(frozen=True)
class SessionResult:
    """Verification session result -- the v1 tenant result contract.

    Attributes:
        token: The result token (``xtk_`` prefixed). Primary identifier; use
            this, not the deprecated :attr:`id` alias.
        status: Current session status.
        verified: The pass/fail verdict as a plain bool. Prefer
            :meth:`is_verified`, which reads ``status`` and is unaffected by
            this field also being present -- they always agree in practice, but
            ``status`` is the field every helper on this class is defined
            against.
        reason: Why a non-success terminal status came out that way; empty
            when ``status`` is SUCCESS. Known values: ``age_below_threshold``,
            ``dob_unreadable``, ``face_mismatch``, ``face_not_detected``,
            ``docverify_reject``, ``blacklist_match``. Treat the set as open --
            new reasons may be added, so always handle a default.
        verification_type: Which PATH produced the verdict -- ``"full"``
            (document path: OCR and/or document-to-selfie face match),
            ``"age_check"`` (browser-only: liveness and/or age bracket, no
            document), ``"xident_id"`` (returning user reused a bracket on
            their Xident account) or ``"eu_wallet"``. Read it only for a
            verified result: a session that ended before its first check
            says ``"xident_id"`` too. Treat the set as open.
            NOT the ``verification_mode`` *request* parameter
            (``auto``/``document``/``facial``), which selects methods up
            front. See :meth:`method`.
        ip_country: ISO 3166-1 alpha-2 country the end user connected from,
            IP-derived, or None on sessions created before 2026-08-04 or
            where IP geolocation failed. Distinct from
            ``checks.document.country``, which is the document's issuing
            country -- the two can legitimately differ.
        external_user_id: Your application's user identifier, or None.
        checks: The four checks the session ran (liveness, age, document,
            face_match) -- see :class:`Checks`.
        created_at: ISO 8601 timestamp of session creation.
        completed_at: ISO 8601 timestamp of session completion, or None.
        expires_at: ISO 8601 timestamp of session expiry, or None.
        test: True when the verdict came from a test-mode session (a test
            key settles it at once, with no real check). It grants nothing:
            :meth:`proves_age` refuses it unless you opt in with
            ``allow_test=True``. False on every live session (the API omits
            the field there).
        website_public_key: The public key of the website (project) that
            started the session: ``pk_live_...`` or ``pk_test_...``, or the
            ``akp_...`` key of the grant for a session started with an agent
            OAuth token. When it is not None, check that it equals your own
            public key. None when the API did not send it: on a webhook
            delivery first queued before the API added the field, and on that
            delivery's retries and resends. None never means another website:
            then rely on the key or webhook secret you used.
    """

    token: str
    status: SessionStatus
    verified: bool = False
    reason: str = ""
    verification_type: str | None = None
    ip_country: str | None = None
    external_user_id: str | None = None
    checks: Checks = field(default_factory=Checks)
    risk: Risk | None = None
    created_at: str = ""
    completed_at: str | None = None
    expires_at: str | None = None
    test: bool = False
    website_public_key: str | None = None

    @property
    def id(self) -> str:
        """Deprecated alias of :attr:`token`.

        .. deprecated::
            The wire field was renamed from ``id`` to ``token`` when the
            tenant result contract was frozen at v1. Use :attr:`token`.
        """
        return self.token

    def is_verified(self) -> bool:
        """The user PASSED verification. This is the check to gate on.

        False for a session that ran all the way through the flow but did not
        meet the age threshold -- that session is FAILED with ``reason``
        ``age_below_threshold``.
        """
        return self.status == SessionStatus.SUCCESS

    def is_completed(self) -> bool:
        """Alias of :meth:`is_verified`.

        .. deprecated::
            The docstring used to claim "any outcome", which the code never
            did -- it has always returned the pass verdict only. For "reached
            any terminal state" use :meth:`is_terminal`.
        """
        return self.is_verified()

    def is_failed(self) -> bool:
        """Session failed verification."""
        return self.status == SessionStatus.FAILED

    def is_pending(self) -> bool:
        """There is no outcome yet.

        The visitor is not done (``pending``, ``in_progress``), a person reviews
        the document (``pending_tenant_review``), or the visitor was asked to
        try again (``awaiting_retake``).
        """
        return self.status in (
            SessionStatus.PENDING,
            SessionStatus.IN_PROGRESS,
            SessionStatus.PENDING_TENANT_REVIEW,
            SessionStatus.AWAITING_RETAKE,
        )

    def is_terminal(self) -> bool:
        """The session has ended.

        A ``failed`` one can still change, for example to ``retaken`` when the
        person tries again on the page.
        """
        return self.status.is_terminal

    def age_bracket(self, *, allow_test: bool = False) -> int | None:
        """The minimum age this result proves, or None.

        For the current result shape this is ``checks.age.gate`` of a passed
        session. It is the session's ``min_age`` as stored, for example 19,
        so it is not always one of 12, 15, 18, 21 or 25. The name is
        historical.

        The same rule as :meth:`proves_age`, so the two never disagree:
        ``verified`` is true, the result is not a test-mode verdict (unless
        ``allow_test=True``), and ``checks.age.gate`` is present.
        ``proves_age(n)`` is true exactly when ``age_bracket()`` is not None
        and at least ``n``.

        ``checks.age.passed`` is deliberately not required: a Xident ID reuse
        (``verification_type`` ``xident_id``) and an EU wallet presentation
        (``eu_wallet``) pass with the gate while ``performed`` and ``passed``
        are False, because that session ran no age check of its own.

        None for a failed or unfinished session, whatever its gate; None for
        an ID verification, which has no gate; None for a test-key result
        unless ``allow_test=True``, which only code running with a test key
        during development may pass.
        """
        gate = self.checks.age.gate
        if (
            self.verified is not True
            or (self.test and not allow_test)
            or gate is None
            or gate <= 0
        ):
            return None
        return gate

    def proves_age(self, min_age: int, *, allow_test: bool = False) -> bool:
        """Whether this result proves the person is at least ``min_age``.

        Pass the minimum age YOUR backend requires (the value it sent to
        ``init``, 12 to 25). True only when ``verified`` is true, the result
        is not a test-mode verdict, and the session's stored minimum age
        (``checks.age.gate``) is present and at least ``min_age``. The gate
        is the ``min_age`` you sent, so a session started with your own
        ``min_age`` proves it when it passes. A session started at 19 has
        gate 19: it proves 19, and it does not prove 21.

        In Auto Mode, pass the lowest age your backend itself accepts, or
        compare ``checks.age.gate`` with your own rule for the visitor's
        country. A higher value only refuses visitors the session passed; it
        never lets one through. Never pass 0 (it raises ``ValueError``).

        ``checks.age.passed`` is deliberately not required: a returning user
        who reuses an age already proven on their Xident ID
        (``verification_type`` ``xident_id``) gets a verified result with the
        gate, but ``checks.age.performed`` and ``passed`` are False, because
        that session captured no new evidence.

        A result with ``test`` true came from a test key: the session settled
        at once with no real check, yet it is verified and carries the gate.
        It is refused unless you pass ``allow_test=True``. Use that only in
        code that runs with a test key during development, never in
        production.

        False for an ID verification result: it has no age gate, so it proves
        an identity, not an age threshold, even with ``allow_test``. False for
        a successful result made for a LOWER age, such as an 18+ result shown
        at a 21+ checkout.

        This does not check who the result belongs to. Compare
        ``external_user_id`` with the user your backend started the
        verification for, too.

        Raises:
            ValueError: ``min_age`` is not a whole number from 12 to 25.
        """
        if isinstance(min_age, bool) or not isinstance(min_age, int) or not 12 <= min_age <= 25:
            raise ValueError("min_age must be a whole number from 12 to 25")
        gate = self.checks.age.gate
        return (
            self.verified is True
            and (not self.test or allow_test)
            and gate is not None
            and gate >= min_age
        )

    def method(self) -> str | None:
        """How the session was verified: "full", "age_check", "xident_id" or "eu_wallet"."""
        return self.verification_type

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> SessionResult:
        """Create a SessionResult from an API response data dict.

        Tolerant of missing and unrecognised keys: an old-shaped payload (this
        SDK's pre-2.0.0 response, or a not-yet-migrated deployment) still
        parses without raising, so ``.get()`` is used throughout rather than
        direct indexing.
        """
        # SessionStatus._missing_ maps a legacy "completed" from a
        # pre-July-2026 deployment onto SUCCESS. An unrecognised value still
        # raises and falls back to PENDING, which is neither terminal nor
        # verified -- so a caller polling for an outcome keeps polling rather
        # than treating something it does not understand as a finished
        # verification.
        status_str = str(data.get("status", "pending"))
        try:
            status = SessionStatus(status_str)
        except ValueError:
            status = SessionStatus.PENDING

        # The v1 contract's primary identifier is "token" (xtk_...). "id" is
        # the pre-v1 field name -- kept as a fallback so an old fixture or a
        # lagging deployment still resolves an identifier.
        return cls(
            token=str(data.get("token") or data.get("id", "")),
            status=status,
            verified=bool(data.get("verified", False)),
            reason=str(data.get("reason", "")),
            verification_type=data.get("verification_type"),
            ip_country=data.get("ip_country"),
            external_user_id=data.get("external_user_id"),
            checks=Checks.from_dict(data.get("checks")),
            risk=Risk.from_dict(data.get("risk")),
            created_at=str(data.get("created_at", "")),
            completed_at=data.get("completed_at"),
            expires_at=data.get("expires_at"),
            test=data.get("test") is True,
            website_public_key=data.get("website_public_key"),
        )
