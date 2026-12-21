"""Tests for late-2026 Google AdSense & Search policy updates (v2026.12.0)."""

import json
from pathlib import Path

from src.checkers.ad_layout import AdLayoutChecker
from src.checkers.content_eeat import ContentEEATChecker
from src.checkers.legal_trust import LegalTrustChecker
from src.models import CheckStatus

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_rules():
    return json.loads((BASE_DIR / "policies/adsense_rules.json").read_text(encoding="utf-8"))


def test_rules_include_2026_12_updates():
    rules = _load_rules()
    version_tuple = tuple(int(part) for part in rules["version"].split("."))
    assert version_tuple >= (2026, 12, 0)
    cookie_check = next(
        c for c in rules["pillars"]["legal_trust"]["checks"]
        if c["id"] == "google_cookie_disclosure"
    )
    assert "global privacy control" in cookie_check["required_keywords"]
    assert "restricted data processing" in cookie_check["required_keywords"]
    ad_ids = [c["id"] for c in rules["pillars"]["ad_layout_readiness"]["checks"]]
    assert "video_inventory_compliance" in ad_ids


def test_us_state_privacy_gpc_advisory_is_non_scoring():
    checker = LegalTrustChecker(_load_rules())

    html_without_gpc = "<html><body><a href='/privacy'>Privacy Policy</a></body></html>"
    res_warn = checker.run("https://example.com", html_without_gpc, {"https://example.com/privacy": html_without_gpc})
    check_warn = next(c for c in res_warn.checks if c.id == "us_state_privacy_gpc")
    assert check_warn.status == CheckStatus.WARNING
    assert check_warn.max_score == 0.0

    html_with_gpc = (
        "<html><body><a href='/privacy'>Privacy Policy</a>"
        "<p>We honor Global Privacy Control (GPC) via Restricted Data Processing.</p></body></html>"
    )
    res_pass = checker.run("https://example.com", html_with_gpc, {"https://example.com/privacy": html_with_gpc})
    check_pass = next(c for c in res_pass.checks if c.id == "us_state_privacy_gpc")
    assert check_pass.status == CheckStatus.PASS
    assert check_pass.max_score == 0.0


def test_video_inventory_compliance_advisory():
    checker = AdLayoutChecker(_load_rules())

    # No video tag -> check omitted
    res_none = checker.run("<html><body><main>Hello</main></body></html>")
    assert all(c.id != "video_inventory_compliance" for c in res_none.checks)

    # Native controls -> PASS advisory
    res_pass = checker.run('<html><body><main><video src="a.mp4" controls></video></main></body></html>')
    check_pass = next(c for c in res_pass.checks if c.id == "video_inventory_compliance")
    assert check_pass.status == CheckStatus.PASS
    assert check_pass.max_score == 0.0

    # Missing controls -> WARNING advisory
    res_warn = checker.run('<html><body><main><video src="a.mp4" autoplay muted></video></main></body></html>')
    check_warn = next(c for c in res_warn.checks if c.id == "video_inventory_compliance")
    assert check_warn.status == CheckStatus.WARNING
    assert check_warn.max_score == 0.0


def test_content_eeat_loads_rules_ai_markers_and_flags_placeholders():
    checker = ContentEEATChecker(_load_rules())
    dirty_article = (
        "<html><body><main><h1>Guide</h1><h2>Setup</h2>"
        "<p>In today's digital world, look no further for a game-changer. "
        "So there you have it. [ADD YOUR EXAMPLE] TODO: add real benchmark.</p>"
        "</main></body></html>"
    )
    res = checker.run(["https://example.com/guide"], {"https://example.com/guide": dirty_article})
    ai_check = next(c for c in res.checks if c.id == "ai_filler_detection")
    assert ai_check.status == CheckStatus.FAIL

    placeholder_check = next(c for c in res.checks if c.id == "unfinished_draft_placeholders")
    assert placeholder_check.status == CheckStatus.WARNING
    assert placeholder_check.max_score == 0.0
