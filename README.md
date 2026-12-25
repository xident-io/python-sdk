# Xident Python SDK

Official Python SDK for [Xident](https://xident.io) age and identity verification. Try it live at [demo.xident.io](https://demo.xident.io).

[![PyPI version](https://img.shields.io/pypi/v/xident.svg)](https://pypi.org/project/xident/)
[![Python versions](https://img.shields.io/pypi/pyversions/xident.svg)](https://pypi.org/project/xident/)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

## Installation

```bash
pip install xident
```

Requires Python 3.10+.

This README needs version 3.5.0 or later of this package: `PENDING_TENANT_REVIEW`,
`AWAITING_RETAKE`, `EXPIRED` and `RETAKEN` are new there.

## Quick Start

```python
from xident import Xident

client = Xident(api_key="sk_live_...")

REQUIRED_MIN_AGE = 18  # the age YOUR site requires, decided on the server
OUR_PUBLIC_KEY = "pk_live_..."  # YOUR website's public key (pk_live_... or pk_test_...)

# Create an init token (server side only, with your secret key)
result = client.verification.init(
    callback_url="https://example.com/callback",
    user_id=str(current_user.id),  # required, a string: your own id for the signed-in person
    min_age=REQUIRED_MIN_AGE,   # 12 to 25, stored exactly (19 stays 19), see below
)
print(result.verify_url)  # Redirect user here

# On your callback: read the xtk_ token from the URL, then decide server-side
session = client.verification.get_result(token_from_callback)
if (
    session.external_user_id == str(current_user.id)  # the result is this user's
    and session.proves_age(REQUIRED_MIN_AGE)         # and proves the age you need
    # and, when it names a website, names yours (None is an old webhook
    # delivery, never another website)
    and session.website_public_key in (None, OUR_PUBLIC_KEY)
):
    print(f"Verified! Minimum age proven: {session.checks.age.gate}+")
```

Check both: a success can belong to somebody else (a token copied from
another person's callback), and a success can prove a lower age (an 18+
result at a 21+ site) or no age at all (an ID verification).

`user_id` is a string on the wire. If your user ids are numbers, convert them
with `str()` both when you send them and when you compare
`external_user_id`, or the comparison `"42" == 42` refuses a real
verification.

> **v2.0.0 changed the shape of the verification result.** See
> [v2 breaking changes](#v2-breaking-changes) below before upgrading.

## Async Support

```python
from xident import AsyncXident

client = AsyncXident(api_key="sk_live_...")

result = await client.verification.init(
    callback_url="https://example.com/callback",
    user_id="user_42",
    min_age=18,
)

session = await client.verification.get_result("xtk_abc123")
```

## Configuration

```python
client = Xident(
    api_key="sk_live_...",       # Required: sk_live_, sk_test_, ak_live_ or ak_test_
    base_url="https://...",      # Override API URL
    timeout=30,                  # Request timeout (seconds)
    max_retries=3,               # Retry on 5xx errors
    headers={"X-Custom": "..."},  # Extra headers
)
```

## Verification

### Create Init Token

```python
result = client.verification.init(
    callback_url="https://example.com/callback",  # Required
    user_id="user_42",       # Required: your own identifier for the person
    min_age=18,              # For age_verification: 12 to 25, unless Auto Mode (see below)
    theme="dark",            # Widget theme (light, dark, system)
    locale="de",             # Widget locale
    metadata="custom_data",  # Opaque metadata string
    purpose="age_verification",  # "age_verification" (default) or "id_verification"
    verification_mode="document",  # Force document + face match, skip on-device age estimation
    liveness_difficulty="hard",    # "easy", "medium", or "hard" -- more liveness actions
    expected={"first_name": "Jane", "date_of_birth": "1990-05-14"},  # data match, see below
    mismatch_policy="report",      # or "review"
)

print(result.token)       # "xit_abc123" (init token, 10-minute TTL)
print(result.verify_url)  # Full URL to redirect user to
```

`verification_mode` composes with `min_age` rather than replacing it --
`verification_mode="document"` with `min_age=21` still enforces 21, it just
insists the proof be a document instead of letting the rule engine pick
on-device age estimation.

**Rules for `init()`.** Every setting of the session comes from this call,
which only your backend can make:

- **Server key only.** `init` needs a server key: a secret key (`sk_live_`,
  `sk_test_`) or an agent key (`ak_live_`, `ak_test_`). A public key (`pk_`)
  gets 403 `SECRET_KEY_REQUIRED`, and this client refuses one when it is built.
  Never put a server key in a browser or a mobile app.
- **`user_id`** is required. Your own identifier for the person being
  verified. It comes back on the callback and in the result.
- **`min_age`**, for `age_verification`: a whole number from 12 to 25, unless
  the website uses Auto Mode (a content category). Xident stores it exactly:
  an ID document is checked at that age, and the camera check starts from the
  next of 12, 15, 18, 21 or 25 at or above it; the strictness setting and
  country rules can make it use an older model age. So 19 is checked at 19 on
  a document and from 21 on the camera. In Auto Mode you may leave it out: the
  session then uses the highest of three ages: the local rule for the
  visitor's country (the content category's default where there is none), the
  website's own saved minimum age, and a `min_age` you send, so a `min_age`
  you send can only raise it. Without Auto Mode the API refuses a missing
  `min_age` with `INVALID_MIN_AGE`. The SDK sends the value as given. Xident
  recommends Auto Mode without `min_age`.
- **`id_verification`** takes no `min_age` (leave it out, or pass 0). It always
  needs a document and a face match, so `verification_mode="facial"` cannot be
  combined with it.

The SDK checks these rules before it sends anything and raises
`ValidationError` with the same error code and message the API would answer
with (`request_id` is then `None`). One rule is left to the API: a missing
`min_age` (or 0) on an age verification, because only the API knows whether
the website is in Auto Mode.

| `error_code` | When |
|---|---|
| `MISSING_USER_ID` | `user_id` is `None`, empty or only spaces |
| `INVALID_MIN_AGE` | `min_age` is not a whole number from 12 to 25 for an age verification (0 or missing is sent to the API; `True`, `False`, `18.0`, `0.0` and `"18"` are refused here), or is not 0 for an ID verification. A missing `min_age` on a website that is not in Auto Mode gets the same code from the API. |
| `INVALID_VERIFICATION_MODE` | `purpose="id_verification"` with `verification_mode="facial"` |

The API checks the same rules again and has a few of its own, which reach you
as `ValidationError` (400) too: `INVALID_LIVENESS_DIFFICULTY` (not `easy`,
`medium` or `hard`) and `INVALID_USER_ID` (a `user_id` that looks like a
Xident key). Reusing an `Idempotency-Key` with a different body gets 422
`IDEMPOTENCY_KEY_MISMATCH`.

To make a test session fail on purpose, use a test key and a `user_id` that
ends in `+fail`.

After verification the widget redirects the browser back to `callback_url` with
query parameters: `status` (`success` | `failed` | `canceled`; the result has
more words, see below), `token` (the **result** token `xtk_...`, which
is different from the init token `xit_...`), and `user_id`. When the visitor
left while a person still checks the document, `status` is `canceled` and there
is also `xident_review=pending`. Ignore a parameter that you do not know: a later
release can add one.
Always re-verify the result server-side with `get_result()` — never trust the
callback query parameters, and never take the user from the `user_id` in the
URL: anyone can edit a URL. Grant access only when all of these hold:

- `session.external_user_id` is the user your backend started the
  verification for (from your own session or login);
- when `session.website_public_key` is not `None`, it equals your own public
  key (`pk_live_...` or `pk_test_...`). It is `None` on a webhook delivery
  first queued before the API added the field, and on that delivery's
  retries and resends. `None` never means another website: then rely on the
  key or webhook secret you used. For a session started with an agent OAuth
  access token (`xat_...`), the value is the `akp_...` public key of the key
  that the token's grant created. It never equals a website's `pk_` key, nor
  the key of another grant (a new consent creates a new grant with a new
  `akp_` key). A result read with an `xat_` token finds only sessions of the
  token's own grant (any other session answers 404), so such a result always
  carries that grant's key. To compare it, the agent can read the same key in
  the `api_key` field of `GET /verify/v1/init/{token}` for the init token it
  received, until that token expires 10 minutes after the init;
- `session.proves_age(REQUIRED_MIN_AGE)`: `verified` is true and the gate
  (`checks.age.gate`) is present and at least the age your backend requires.
  An ID verification result has no gate and proves no age. It does not need
  `checks.age.passed`, which is false on a Xident ID reuse and an EU wallet
  pass: a returning user who reuses an age proven earlier on their Xident ID
  (`verification_type` `xident_id`) gets a verified result with the gate, but
  no new age check ran in that session.

`checks.age.gate` is the session's `min_age` as stored (12 to 25), whatever
completed the session. A session started at 19 reports 19, also when the
camera checked it with the 21 model, so a backend that requires 21 refuses
it. In Auto Mode the gate differs per country (the highest of the local rule
for the visitor's country, the content category's default where there is
none, the website's saved minimum age and the init `min_age`). In Auto Mode,
pass `proves_age()` the lowest age your backend itself accepts, or compare
`checks.age.gate` with your own rule for the visitor's country. A higher value
only refuses visitors the session passed; it never lets one through.

A result from a test key carries `test: true` (`session.test`): the session
settled at once with no real check, yet it is verified and carries the gate.
`proves_age()` refuses it. In local development with a test key you can opt in
with `session.proves_age(REQUIRED_MIN_AGE, allow_test=True)`; never do that in
production code.

### Get Verification Result

```python
session = client.verification.get_result("xtk_abc123")

session.is_verified()    # True if completed successfully
session.is_failed()      # True if verification failed
session.is_pending()     # True while there is no outcome yet
session.is_terminal()    # True when the session has ended (see the table of statuses)

session.proves_age(21)   # True only if verified, not a test-key result, AND checks.age.gate >= 21
session.test             # True for a test-key result: it grants nothing
session.external_user_id # the user_id your backend sent to init: compare it with your user
session.website_public_key # the public key of the website that started the session
                         # (pk_live_... / pk_test_..., or akp_... for agent OAuth), or None when absent
session.age_bracket()    # the minimum age proved (e.g. 19: the stored min_age, not always a band), by the
                         # same rule as proves_age(): verified, not a test-key result, checks.age.gate
                         # present; None for id_verification
session.method()         # "full" | "age_check" | "xident_id" | "eu_wallet"
session.status           # SessionStatus.SUCCESS
session.reason           # "" on success; e.g. "age_below_threshold" on failure
session.token            # "xtk_abc123" -- the result token, primary identifier

# Full detail on what ran and what passed:
session.checks.liveness.performed   # bool
session.checks.liveness.passed      # bool
session.checks.age.performed        # bool
session.checks.age.passed           # bool
session.checks.age.gate             # the session's minimum age, exact (for example 19), or None (None for id_verification)
session.checks.document.performed   # bool
session.checks.document.passed      # bool
session.checks.document.document_type  # "passport", "drivers_license", or None
session.checks.document.country     # ISO 3166-1 alpha-2, or None
session.checks.face_match.performed  # bool
session.checks.face_match.passed     # bool
session.checks.data_match            # DataMatchCheck or None unless you sent expected=
```

`session.status` is a `SessionStatus` with one of these values:

| Member | Value | `is_pending()` | `is_terminal()` |
|--------|-------|----------------|-----------------|
| `PENDING`, `IN_PROGRESS` | `pending`, `in_progress` | True | False |
| `PENDING_TENANT_REVIEW` | `pending_tenant_review`: a person checks the document | True | False |
| `AWAITING_RETAKE` | `awaiting_retake`: the reviewer asked for new photos. Not a refusal: if the person has left the page, start a new verification | True | False |
| `SUCCESS`, `FAILED`, `CANCELED` | `success`, `failed`, `canceled` | False | True |
| `CLAIMED` | `claimed`: the API never sends it, it reports `success` | False | True |
| `EXPIRED` | `expired`: the time ran out | False | True |
| `RETAKEN` | `retaken`: the person tried again, and a new session replaced this one. Not a refusal: the new token comes with the next callback or webhook, matched by `external_user_id` | False | True |

`PENDING_TENANT_REVIEW`, `AWAITING_RETAKE`, `EXPIRED` and `RETAKEN` are new in
3.5.0. Up to 3.4.0 this SDK turned each of these four words into `PENDING`. What
changes for your code:

- `is_pending()` is now False for an expired or retaken session.
- `session.status == SessionStatus.PENDING` no longer matches any of the four.
- A dict with a text for each status, read as `LABELS[session.status]`, raises
  `KeyError` for the four until you add them. `LABELS.get(session.status, "...")`
  is safe.

`is_terminal()` says that this session has ended. A `failed` one can still
change, for example to `retaken` when the person tries again on the page.

A value that this SDK does not know still reads as `PENDING`. (The Go package
differs: it passes such a word on, and there both helpers are false.)

Give a review, and a reviewer's wish for new photos, an answer of its own in your
callback. Ask first whose result it is: a review is not for a stranger either.

```python
from xident import SessionStatus

if session.external_user_id != str(current_user.id):
    # Somebody else's result: answer 403 and say nothing about it.
    ...
elif session.status is SessionStatus.PENDING_TENANT_REVIEW:
    # "Under review". Do not start a new verification: the decision comes as the
    # webhook review.approved or review.rejected.
    ...
elif session.status is SessionStatus.AWAITING_RETAKE:
    # New photos needed. That is not a refusal: let the person start a new
    # verification.
    ...
```

When `get_result()` raises, nobody knows yet how the check ended. Answer 503 and
ask the person to open the page again in a few minutes. Say neither "failed" nor
"under review".

### Data Match

Send what you already know about the user and let the document confirm it.
The values travel server to server and never reach the browser; the result
carries only verdicts, one per field you asked about.

```python
result = client.verification.init(
    callback_url="https://example.com/callback",
    user_id="user_42",
    purpose="id_verification",  # a data match needs a document
    expected={
        "first_name": "Jane",
        "last_name": "Smith",
        "date_of_birth": "1990-05-14",  # YYYY-MM-DD
        "nationality": "GB",            # ISO 3166-1 alpha-2
    },
    mismatch_policy="review",  # "report" (default): reported, outcome unchanged
                               # "review": any mismatch goes to your review queue (reason data_mismatch)
)

# Later, on the result:
dm = session.checks.data_match
if dm is not None and dm.passed:
    ...  # every field you sent matched the document
# dm.fields.date_of_birth is "match", "mismatch", "not_on_document" or None
```

`checks.data_match` is `None` when the check was not performed (no
`expected`, no document read). Gate on `dm is not None and dm.passed`; that
fails closed.

## Webhooks

```python
import os

# Verify and parse a webhook event
event = client.webhooks.construct_event(
    payload=request_body,        # Raw JSON string or bytes
    signature=x_xident_signature,  # X-Xident-Signature header
    secret=os.environ["XIDENT_WEBHOOK_SECRET"],  # Webhook secret from dashboard
    tolerance=300,               # Max age in seconds (default: 5 min)
)

print(event["type"])  # "session.success"
print(event["data"])  # the same result get_result() returns, as a dict

from xident import SessionResult

if event["type"] in ("session.success", "review.approved"):
    # Apply the callback's rules before you grant anything:
    result = SessionResult.from_dict(event["data"])
    if (
        result.external_user_id == str(your_user_id)
        and result.proves_age(REQUIRED_MIN_AGE)
        and result.website_public_key in (None, OUR_PUBLIC_KEY)
    ):
        ...
elif event["type"] == "session.failed":
    ...
elif event["type"] == "review.rejected":
    if event["data"]["status"] == "awaiting_retake":
        ...  # new photos needed, not a refusal: let the person verify again
    else:
        ...  # refused by the reviewer: handle it like session.failed

# Or verify signature only
client.webhooks.verify_signature(payload, signature, secret)
```

**A reviewer's decision sends `review.approved` or `review.rejected`, and never
also `session.success` or `session.failed`.** Subscribe to both, or a person
whom a reviewer passed never gets in.

- `review.approved`: the data is the same result as for `session.success`. Do
  the same checks on it.
- `review.rejected` comes for a refusal and for new photos. Read
  `event["data"]["status"]`: `failed` is a refusal, `awaiting_retake` is not. If
  the person has left the page, start a new verification.
- Find the person with `external_user_id`, or the session with `token`.
- `session.expired` comes when nobody decides in time, and also when the new
  photos never came.
- A person can have more than one session. A yes for any of them counts, also for
  an older one. An expired or canceled session never takes access away, and a
  fail does so only when it is about the newest session and came after the yes.

## Face 2FA

Enroll a face for one of your users, then verify a new selfie against it
(1:1 comparison). Processing is asynchronous — both calls return a challenge
you poll for the pass/fail verdict. The API never returns confidence scores
or biometric data.

Your users are per website: a secret key registers, verifies, reads and
deletes only the users of its own website (project). Agent credentials (`ak_`,
`xat_`) cannot use face 2FA: verify and the user lookup answer
`403 AGENT_KEY_CANNOT_USE_FACE_2FA`, register and delete answer
`403 AGENT_KEY_FORBIDDEN`, and the status of a challenge answers `404` (only
a challenge created before this change, in December 2026, can still be
read, for 30 days).

```python
# Enroll (or replace) a user's face — free of charge
challenge = client.face_2fa.register(user_id="user_42", image=base64_selfie)

# Verify a new selfie against the enrolled face
challenge = client.face_2fa.verify(user_id="user_42", image=base64_selfie)

# Poll the outcome
status = client.face_2fa.get_status(challenge.challenge_id)
if status.is_processing():
    ...  # poll again shortly
elif status.is_passed():
    ...  # 2FA passed
else:
    print(status.failure_reason)  # "face_mismatch", "no_face_detected", ...

# Check enrollment
enrollment = client.face_2fa.get_user("user_42")
print(enrollment.enrolled, enrollment.enrolled_at)

# Delete the enrollment (GDPR hard delete, idempotent)
client.face_2fa.delete_user("user_42")
```

All methods are also available on `AsyncXident` (`await client.face_2fa...`).

## Blacklist

Manage your website's face blacklist. Each entry belongs to one website
(project): the website of the session it came from, or of the key that added
the image. Only that website's verifications are checked against it, and
`list()` and `remove()` see only your own website's entries. An agent
credential (`ak_`, `xat_`) gets `403 AGENT_KEY_FORBIDDEN` on every blacklist
call, `list()` included. Entries are added
by **session** or by **image** — the face embedding is derived server-side and
never returned.
Adding is asynchronous: the entry appears in `list()` once processed.

```python
# Blacklist the person from one of YOUR completed verification sessions
client.blacklist.add_by_session(session_token="xtk_abc123", reason="chargeback fraud")

# Or blacklist the face in an image
client.blacklist.add_by_image(image=base64_image, reason="fake document")

# List entries (paginated)
page = client.blacklist.list(page=1, per_page=20)
for entry in page:
    print(entry.id, entry.reason, entry.source, entry.created_at)
print(page.total, page.has_more)

# Remove an entry (un-ban)
client.blacklist.remove(entry_id=42)
```

All methods are also available on `AsyncXident` (`await client.blacklist...`).

## Error Handling

```python
from xident import (
    XidentError,          # Base for all errors
    AuthenticationError,  # 401/403
    ValidationError,      # 400
    NotFoundError,        # 404
    RateLimitError,       # 429 (has retry_after)
    ServerError,          # 5xx
    NetworkError,         # Connection failed
)

try:
    result = client.verification.init(callback_url="...", user_id="user_42", min_age=18)
except ValidationError as e:
    print(f"Bad parameter: {e.error_code}")  # e.g. INVALID_MIN_AGE
except AuthenticationError as e:
    print(f"Bad API key: {e.error_code}")
except RateLimitError as e:
    print(f"Rate limited, retry in {e.retry_after}s")
except NetworkError as e:
    print(f"Connection failed: {e}")
except XidentError as e:
    print(f"SDK error: {e}")
```

## Context Manager

```python
# Auto-close HTTP client
with Xident(api_key="sk_live_...") as client:
    result = client.verification.init(callback_url="...", user_id="user_42", min_age=18)

# Async
async with AsyncXident(api_key="sk_live_...") as client:
    result = await client.verification.init(callback_url="...", user_id="user_42", min_age=18)
```

## Framework Examples

See the `examples/` directory for complete integrations:

- **[basic.py](examples/basic.py)** -- Pure Python
- **[flask_app.py](examples/flask_app.py)** -- Flask
- **[django_view.py](examples/django_view.py)** -- Django
- **[fastapi_app.py](examples/fastapi_app.py)** -- FastAPI (async)

## v2 breaking changes

`2.0.0` migrates `SessionResult` (what `get_result()` returns) onto the
**frozen v1 tenant result contract** -- the same shape the Go API, and every
other Xident SDK, now return. It replaces the old loose "blob" fields with
typed, always-present `checks`.

**What changed:**

- `session.id` -> `session.token`. `.id` still works as a **deprecated**
  read-only alias -- it is not removed, just superseded.
- `session.liveness_result`, `session.age_result`, `session.ocr_result`,
  `session.face_match_result` (untyped dicts) -> `session.checks.liveness`,
  `session.checks.age`, `session.checks.document`, `session.checks.face_match`
  (typed, always present, `performed`/`passed` on every one).
- `session.age_bracket()` now reads `checks.age.gate`, by the same rule as
  `proves_age()`: the session is verified and is no test-key result. It does
  not read `checks.age.passed`, which is False when a person reuses the age of
  their Xident ID. Previously it read `age_result["verified_bracket"]`
  or `age_result["estimated_age"]`.
- `session.method()` now returns `verification_type` directly (`"full"`,
  `"age_check"`, `"xident_id"`, `"eu_wallet"`) instead of the old `age_result["method"]` values
  (`"ml_fast"`, `"ocr"`, `"self_declaration"`).
- `session.country_code`, `session.regime`, `session.min_age`,
  `session.required_methods`, `session.remaining_attempts`,
  `session.ocr_task_id`, `session.started_at` are **removed** -- they were
  never part of the tenant-facing result contract. Document country is now
  `session.checks.document.country`.
- `client.verification.init()` gained two new optional keyword arguments:
  `verification_mode` and `liveness_difficulty` (see
  [Create Init Token](#create-init-token) above). This closes a gap where the
  SDK accepted `verification_mode` in name only -- 1.x parsed it but never sent
  it to the API.

**What did not change:** `session.is_verified()`, `session.is_failed()`,
`session.is_pending()`, `session.is_terminal()`, `session.status`,
`session.reason`, `session.external_user_id`, `session.created_at`,
`session.completed_at`, `session.expires_at`. `session.is_completed()` remains
as a deprecated alias of `is_verified()`.

## Development

```bash
# Install dev dependencies
pip install -e ".[dev]"

# Run tests
pytest

# Run tests with coverage
pytest --cov=xident

# Type checking
mypy src/xident

# Linting
ruff check src/ tests/
```

## License

MIT
