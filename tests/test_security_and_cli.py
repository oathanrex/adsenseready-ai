import io
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.auditor import AdSenseAuditor, validate_public_http_url
from src.badge import generate_svg_badge
from src.mcp_server import main as mcp_main
from src.reporter import AuditReporter
from tests.mock_sites.sample_data import READY_SITE_HTML


def test_ssrf_blocks_private_and_non_http_urls():
    for bad in [
        "file:///etc/passwd",
        "ftp://example.com/resource",
        "http://127.0.0.1:8080/secret",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/admin",
        "http://localhost/healthz",
    ]:
        ok, reason = validate_public_http_url(bad)
        assert not ok, f"Expected SSRF block for {bad}"
        assert reason

    auditor = AdSenseAuditor()
    html, _, err = auditor.fetch_url("http://127.0.0.1:9999")
    assert html is None
    assert err and "Blocked" in err


def test_html_report_escapes_script_injection():
    auditor = AdSenseAuditor()
    xss_url = 'https://example.com/?q=<script>alert("xss")</script>'
    report = auditor.audit_site(xss_url, mock_html=READY_SITE_HTML)
    report.action_plan.append('<img src=x onerror=alert(1)>')
    rendered = AuditReporter.to_html(report)
    assert "<script>alert" not in rendered
    assert "<img src=x onerror=alert(1)>" not in rendered
    assert "&lt;script&gt;alert" in rendered


def test_svg_badge_escapes_xml_characters():
    svg = generate_svg_badge(90, 'Ready<script>')
    assert "<script>" not in svg
    assert "&lt;script&gt;" in svg


def test_cli_demo_supports_json_and_html():
    res_json = subprocess.run(
        [sys.executable, "-m", "src.cli", "--demo", "--format", "json"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert res_json.returncode == 0, res_json.stderr
    parsed = json.loads(res_json.stdout)
    assert parsed["target_url"] == "https://demotechjournal.com"
    assert "pillars" in parsed

    res_html = subprocess.run(
        [sys.executable, "-m", "src.cli", "--demo", "--format", "html"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
    )
    assert res_html.returncode == 0, res_html.stderr
    assert "<!DOCTYPE html>" in res_html.stdout


def test_mcp_server_keeps_stdout_pure_json_rpc_and_preserves_req_id(monkeypatch):
    reqs = "\n".join([
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}}),
        json.dumps({"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "explain_rejection_reason", "arguments": {"reason": "low value content"}}}),
        json.dumps({"jsonrpc": "2.0", "id": 99, "method": "tools/call", "params": {"name": "nonexistent_tool", "arguments": {}}}),
    ]) + "\n"
    fake_in = io.StringIO(reqs)
    fake_out = io.StringIO()
    fake_err = io.StringIO()
    monkeypatch.setattr(sys, "stdin", fake_in)
    monkeypatch.setattr(sys, "stdout", fake_out)
    monkeypatch.setattr(sys, "stderr", fake_err)

    mcp_main()

    lines = [ln for ln in fake_out.getvalue().splitlines() if ln.strip()]
    assert len(lines) == 3
    r1, r2, r3 = [json.loads(ln) for ln in lines]
    assert r1["id"] == 1 and "capabilities" in r1["result"]
    assert r2["id"] == 2 and "Low Value Content" in r2["result"]["content"][0]["text"]
    assert r3["id"] == 99 and r3["error"]["code"] == -32603


def test_cli_version_and_ci_gates():
    res_ver = subprocess.run(
        [sys.executable, "-m", "src.cli", "--version"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res_ver.returncode == 0
    assert "adsenseready-ai" in res_ver.stdout

    res_pass = subprocess.run(
        [sys.executable, "-m", "src.cli", "--demo", "--format", "json", "--fail-under", "50", "--exit-code"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert res_pass.returncode == 0

    res_fail = subprocess.run(
        [sys.executable, "-m", "src.cli", "--demo", "--format", "json", "--fail-under", "100"],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert res_fail.returncode == 2
    assert "CI gate failed" in res_fail.stderr


def test_web_studio_health_and_api_ssrf_guard():
    import threading
    import urllib.error
    import urllib.request
    from http.server import ThreadingHTTPServer
    from src.server import AuditDashboardHandler

    srv = ThreadingHTTPServer(("127.0.0.1", 0), AuditDashboardHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as resp:
            assert resp.status == 200
            data = json.loads(resp.read().decode("utf-8"))
            assert data["status"] == "ok"
            assert "blog" in data["profiles"]

        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/api/audit?url=http://127.0.0.1:8080", timeout=5)
            assert False, "Expected HTTP 400 for SSRF URL"
        except urllib.error.HTTPError as exc:
            assert exc.code == 400
            err_body = json.loads(exc.read().decode("utf-8"))
            assert "error" in err_body
    finally:
        srv.shutdown()
        srv.server_close()
