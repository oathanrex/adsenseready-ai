"""
AdSenseReady-AI: Lightweight Embedded Web Dashboard Server
Runs an instant browser UI for entering website URLs and viewing visual audit reports.
"""

import html
import sys
import json
import urllib.parse
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src import __version__
from src.auditor import AdSenseAuditor, validate_public_http_url
from src.profiles import PROFILES
from src.reporter import AuditReporter

INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>AdSenseReady-AI Web Audit Studio</title>
    <style>
        body {
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
            background: #0f172a;
            color: #f8fafc;
            display: flex;
            align-items: center;
            justify-content: center;
            min-height: 100vh;
            margin: 0;
            padding: 1.5rem;
        }
        .card {
            background: #1e293b;
            border: 1px solid #334155;
            border-radius: 16px;
            padding: 2.5rem;
            max-width: 580px;
            width: 100%;
            text-align: center;
            box-shadow: 0 10px 30px rgba(0,0,0,0.4);
        }
        h1 { font-size: 2rem; margin-bottom: 0.5rem; color: #f8fafc; }
        p { color: #94a3b8; font-size: 1rem; margin-bottom: 2rem; }
        input[type="url"] {
            width: 100%;
            box-sizing: border-box;
            padding: 1rem 1.25rem;
            border-radius: 10px;
            border: 1px solid #475569;
            background: #0f172a;
            color: #f8fafc;
            font-size: 1.05rem;
            margin-bottom: 1.25rem;
            outline: none;
        }
        input[type="url"]:focus { border-color: #3b82f6; box-shadow: 0 0 10px rgba(59,130,246,0.3); }
        button {
            width: 100%;
            padding: 1rem;
            border-radius: 10px;
            border: none;
            background: #2563eb;
            color: white;
            font-weight: 700;
            font-size: 1.1rem;
            cursor: pointer;
            transition: background 0.2s;
        }
        button:hover { background: #1d4ed8; }
        select {
            width: 100%;
            box-sizing: border-box;
            padding: 0.85rem 1rem;
            border-radius: 10px;
            border: 1px solid #475569;
            background: #0f172a;
            color: #f8fafc;
            font-size: 1rem;
            margin-bottom: 1.25rem;
        }
        .footer-note { margin-top: 1.5rem; font-size: 0.85rem; color: #64748b; }
    </style>
</head>
<body>
    <div class="card">
        <h1>🎯 AdSenseReady-AI</h1>
        <p>Enter your website URL to run a forensic 360° Google AdSense approval audit.</p>
        <form action="/audit" method="GET" onsubmit="var b=this.querySelector('button');b.disabled=true;b.textContent='Crawling & Auditing...';">
            <input type="url" name="url" placeholder="https://myblog.com" required autofocus>
            <select name="profile" aria-label="Audit profile">
                <option value="blog">Blog / editorial (legacy defaults)</option>
                <option value="saas">SaaS / interactive tool</option>
                <option value="docs">Docs / knowledge base</option>
            </select>
            <button type="submit">Run 360° Readiness Audit 🚀</button>
        </form>
        <div class="footer-note">
            Evaluates 7 Pillars: Legal, E-E-A-T, Tech SEO, UX, Policies, Layout & Schema.
        </div>
    </div>
</body>
</html>
"""


class AuditDashboardHandler(BaseHTTPRequestHandler):
    def _send_json(self, status_code: int, payload: dict):
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers()
        self.wfile.write(body)

    def _run_audit_from_query(self, qs, json_mode: bool):
        url = qs.get("url", [""])[0].strip()
        profile = qs.get("profile", ["blog"])[0].strip()
        strict = qs.get("strict", ["false"])[0].strip().lower() in ("1", "true", "yes")
        try:
            crawl_depth = max(1, min(50, int(qs.get("crawl_depth", ["15"])[0])))
        except ValueError:
            crawl_depth = 15

        if not url:
            if json_mode:
                self._send_json(400, {"error": "URL parameter required."})
            else:
                self.send_response(400)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"Error: URL parameter required.")
            return None

        if profile not in PROFILES:
            if json_mode:
                self._send_json(400, {"error": f"Invalid profile: {profile}"})
            else:
                self.send_response(400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(f"<h2>Invalid Profile</h2><p>{html.escape(profile)}</p>".encode("utf-8"))
            return None

        target = url if url.startswith(("http://", "https://")) else f"https://{url}"
        ok, reason = validate_public_http_url(target)
        if not ok:
            if json_mode:
                self._send_json(400, {"error": reason or "Blocked URL"})
            else:
                self.send_response(400)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(f"<h2>Invalid Target URL</h2><p>{html.escape(reason or 'Blocked URL')}</p>".encode("utf-8"))
            return None

        auditor = AdSenseAuditor(profile=profile, strict=strict)
        return auditor.audit_site(target, max_crawl_pages=crawl_depth)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(INDEX_HTML.encode("utf-8"))
        elif parsed.path == "/health":
            self._send_json(200, {"status": "ok", "version": __version__, "profiles": sorted(PROFILES)})
        elif parsed.path in ("/audit", "/api/audit"):
            json_mode = parsed.path == "/api/audit"
            qs = urllib.parse.parse_qs(parsed.query)
            try:
                report = self._run_audit_from_query(qs, json_mode=json_mode)
                if report is None:
                    return
                if json_mode:
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(AuditReporter.to_json(report).encode("utf-8"))
                else:
                    html_report = AuditReporter.to_html(report)
                    self.send_response(200)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(html_report.encode("utf-8"))
            except Exception as e:
                if json_mode:
                    self._send_json(500, {"error": str(e)})
                else:
                    self.send_response(500)
                    self.send_header("Content-Type", "text/html; charset=utf-8")
                    self.end_headers()
                    self.wfile.write(f"<h2>Audit Error:</h2><p>{html.escape(str(e))}</p>".encode("utf-8"))
        else:
            self.send_response(404)
            self.end_headers()


def start_server(port: int = 8080, host: str = "127.0.0.1"):
    server = ThreadingHTTPServer((host, port), AuditDashboardHandler)
    print("=" * 60)
    print(f" 🚀 AdSenseReady-AI Web Studio running at: http://{host}:{port}")
    print(" Press Ctrl+C to stop the server.")
    print("=" * 60)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[*] Stopping server...")
        server.server_close()


if __name__ == "__main__":
    start_server(8080)
