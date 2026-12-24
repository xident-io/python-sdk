"""Guard the session-status vocabulary against the API contract.

The API renamed the pass verdict from "completed" to "success" and dropped the
British "cancelled" from the browser callback. This SDK kept the old
vocabulary and so reported every verified user as unverified.

The api repo has a guard for this, but it walks only the api module and is
structurally incapable of seeing a sibling repo -- which is exactly how all
seven SDKs missed the rename. There is no CI spanning the eight repos, so each
one needs its own copy.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from xident._types import SessionStatus
from xident.responses.session_result import SessionResult

#: The value the pass verdict carried before July 2026.
LEGACY_SUCCESS = "completed"

ROOT = Path(__file__).resolve().parent.parent
# examples/ is shipped documentation -- an integrator copies it verbatim, so a
# stale comparison there is as harmful as one in the library.
SOURCE_DIRS = [ROOT / "src", ROOT / "examples"]


def _source_files() -> list[Path]:
    files: list[Path] = []
    for directory in SOURCE_DIRS:
        if directory.is_dir():
            files.extend(
                p for p in directory.rglob("*.py") if "__pycache__" not in p.parts
            )
    return files


class TestWireValues:
    def test_current_vocabulary(self) -> None:
        # These strings are the API contract. Changing one here without
        # changing the API is how an SDK stops recognising a real verdict.
        assert SessionStatus.PENDING.value == "pending"
        assert SessionStatus.IN_PROGRESS.value == "in_progress"
        assert SessionStatus.SUCCESS.value == "success"
        assert SessionStatus.FAILED.value == "failed"
        assert SessionStatus.CANCELED.value == "canceled"
        assert SessionStatus.CLAIMED.value == "claimed"

    def test_retired_literal_is_not_a_member_value(self) -> None:
        assert LEGACY_SUCCESS not in {m.value for m in SessionStatus}


class TestDeprecatedAlias:
    def test_completed_is_the_success_member(self) -> None:
        """The alias must resolve to the CURRENT member.

        Existing consumer code comparing against it has to keep being correct,
        not merely keep running. Python makes a same-valued member an alias
        automatically, so this is identity, not equality.
        """
        assert SessionStatus.COMPLETED is SessionStatus.SUCCESS

    def test_alias_is_excluded_from_iteration(self) -> None:
        assert [m.name for m in SessionStatus] == [
            "PENDING",
            "IN_PROGRESS",
            "SUCCESS",
            "FAILED",
            "CANCELED",
            "CLAIMED",
            "EXPIRED",
            "PENDING_TENANT_REVIEW",
            "AWAITING_RETAKE",
            "RETAKEN",
        ]

    def test_pre_rename_consumer_comparison_still_matches(self) -> None:
        result = SessionResult.from_dict({"token": "xtk_a", "status": "success"})
        assert result.status == SessionStatus.COMPLETED


class TestLegacyNormalisation:
    def test_value_lookup_maps_legacy_forward(self) -> None:
        """A deployment older than the rename still sends "completed".

        _missing_ handles it at the enum, so user code doing its own
        ``SessionStatus(raw)`` lookup is covered too -- not just our parser.
        """
        assert SessionStatus(LEGACY_SUCCESS) is SessionStatus.SUCCESS

    def test_unknown_value_still_raises(self) -> None:
        with pytest.raises(ValueError):
            SessionStatus("quarantined")

    def test_legacy_status_normalises_through_session_result(self) -> None:
        result = SessionResult.from_dict({"token": "xtk_a", "status": LEGACY_SUCCESS})
        assert result.status is SessionStatus.SUCCESS
        assert result.is_verified() is True
        assert result.is_terminal() is True
        assert result.is_pending() is False

    def test_unknown_status_is_neither_verified_nor_terminal(self) -> None:
        result = SessionResult.from_dict({"token": "xtk_a", "status": "quarantined"})
        assert result.is_verified() is False
        assert result.is_terminal() is False


#: Every word that this package knows, its member, and if the session is over.
#: The API sends all of them but ``claimed``, which it reports as ``success``.
#: The four words of the review came later: until then they all read as
#: ``pending``, so a site could not tell "a person is checking the document"
#: from "the visitor is not done yet", and waited for ever on a session that
#: was over.
WORDS = [
    ("pending", "PENDING", False),
    ("in_progress", "IN_PROGRESS", False),
    ("pending_tenant_review", "PENDING_TENANT_REVIEW", False),
    ("awaiting_retake", "AWAITING_RETAKE", False),
    ("success", "SUCCESS", True),
    ("failed", "FAILED", True),
    ("canceled", "CANCELED", True),
    ("claimed", "CLAIMED", True),
    ("expired", "EXPIRED", True),
    ("retaken", "RETAKEN", True),
]


class TestEveryWordOfTheApi:
    @pytest.mark.parametrize(("word", "member", "over"), WORDS)
    def test_a_result_keeps_the_word(self, word: str, member: str, over: bool) -> None:
        result = SessionResult.from_dict({"token": "xtk_a", "status": word})

        assert result.status.value == word
        assert result.status is SessionStatus[member]
        assert result.is_pending() is not over
        assert result.is_terminal() is over
        # None of the new words is a pass or a refusal.
        assert result.is_verified() is (word == "success")
        assert result.is_failed() is (word == "failed")

    def test_the_list_names_every_member(self) -> None:
        assert {word for word, _, _ in WORDS} == {m.value for m in SessionStatus}

    def test_an_unknown_word_reads_as_pending(self) -> None:
        result = SessionResult.from_dict({"token": "xtk_a", "status": "a_word_of_next_year"})
        assert result.status is SessionStatus.PENDING
        assert result.is_pending() is True

    @pytest.mark.parametrize(
        ("name", "review", "again"),
        [
            (
                "basic.py",
                'print("A person still checks the document...")',
                'print("The reviewer asked for new photos, please start again")',
            ),
            (
                "django_view.py",
                'return JsonResponse({"status": "under_review"}, status=202)',
                'return JsonResponse({"status": "verify_again"}, status=202)',
            ),
            (
                "fastapi_app.py",
                'return JSONResponse({"status": "under_review"}, status_code=202)',
                'return JSONResponse({"status": "verify_again"}, status_code=202)',
            ),
            (
                "flask_app.py",
                'return jsonify({"status": "under_review"}), 202',
                'return jsonify({"status": "verify_again"}), 202',
            ),
        ],
    )
    def test_a_callback_example_answers_a_review_and_new_photos(
        self, name: str, review: str, again: str
    ) -> None:
        """The result says it, not the address: anyone can edit an address.

        A review is no pass, and new photos are no refusal. Both must be asked
        before ``is_pending()``, which is true for the two words too.
        """
        code = (ROOT / "examples" / name).read_text()
        # The comments go, so that an answer stands right behind its question.
        code = re.sub(r"^\s*#.*\n", "", code, flags=re.M)
        for member, answer in (("PENDING_TENANT_REVIEW", review), ("AWAITING_RETAKE", again)):
            asked = re.search(
                rf"if \w+\.status is SessionStatus\.{member}:\n\s+{re.escape(answer)}\n", code
            )
            assert asked, f"{member} is answered with {answer}"
            assert code.index(".get_result(") < asked.start() < code.index(".is_pending()")
        assert re.search(r"^from xident import .*\bSessionStatus\b", code, re.M)

    @pytest.mark.parametrize(
        "name",
        [
            "README.md",
            "examples/django_view.py",
            "examples/fastapi_app.py",
            "examples/flask_app.py",
        ],
    )
    def test_a_webhook_example_knows_a_decision(self, name: str) -> None:
        """A decision sends ``review.approved`` or ``review.rejected`` only.

        A site that knows only ``session.success`` never lets the person in whom
        a reviewer passed.
        """
        code = (ROOT / name).read_text()
        code = code[code.index("construct_event(") :]
        # The two events stand on one line, so they share one branch.
        passed = re.search(r'^.*"session\.success".*"review\.approved".*:\n', code, re.M)
        assert passed, "both events share one branch"
        refused = re.search(r'^.*"review\.rejected".*:\n', code, re.M)
        assert refused, "review.rejected has a branch"

        branch = code[passed.end() : code.index('"session.failed"', passed.end())]
        assert "result = SessionResult.from_dict(event[\"data\"])" in branch
        assert "result.proves_age(REQUIRED_MIN_AGE)" in branch
        assert "result.external_user_id" in branch
        # The event comes for a refusal and for new photos. Only the status tells.
        assert '== "awaiting_retake"' in code[refused.end() : refused.end() + 200]


class TestReason:
    def test_reason_is_carried_for_non_success_terminal_status(self) -> None:
        result = SessionResult.from_dict(
            {"token": "xtk_a", "status": "failed", "reason": "age_below_threshold"}
        )
        assert result.is_verified() is False
        assert result.reason == "age_below_threshold"

    def test_reason_defaults_to_empty(self) -> None:
        result = SessionResult.from_dict({"token": "xtk_a", "status": "success"})
        assert result.reason == ""


class TestNoStaleVocabularyInSource:
    def test_scans_a_non_zero_number_of_files(self) -> None:
        assert _source_files(), "scanned no files -- the guard would pass vacuously"

    def test_never_uses_the_british_spelling(self) -> None:
        # The British spelling is gone from every surface including the
        # callback, so it is stale in prose as well as in code.
        offenders = [
            str(p.relative_to(ROOT))
            for p in _source_files()
            if "cancelled" in p.read_text()
        ]
        assert offenders == [], 'the API uses "canceled" on every surface'

    def test_never_hardcodes_the_retired_literal(self) -> None:
        offenders = []
        for path in _source_files():
            source = path.read_text()
            # Strip docstrings and comments: a docstring may legitimately
            # explain the rename, and the constant naming the legacy wire
            # value is the one place the literal belongs.
            code = re.sub(r'"""[\s\S]*?"""', "", source)
            code = re.sub(r"#.*$", "", code, flags=re.MULTILINE)
            code = re.sub(r'_LEGACY_SUCCESS = "[^"]*"', "", code)
            # The face-2FA CHALLENGE lifecycle legitimately uses "completed"
            # on the wire -- there it is a lifecycle state, not a verdict
            # (the verdict is the separate `passed` field), which is exactly
            # the design the session rename moved toward. The named constant
            # is the one place that literal belongs.
            code = re.sub(r'FACE_2FA_STATUS_COMPLETED = "[^"]*"', "", code)
            if re.search(r"""['"]completed['"]""", code):
                offenders.append(str(path.relative_to(ROOT)))
        assert offenders == [], 'the pass verdict is "success"'
