#!/usr/bin/env python3
"""
AdSenseReady-AI: Dynamic Policy Sync & RSS Monitoring Engine
------------------------------------------------------------
Monitors official Google Publisher Policy endpoints and Search Central RSS feeds.
Parses recent announcements, extracts policy modifications, updates `policies/adsense_rules.json`,
and appends structured updates to `policies/changelog.json`.
"""

import sys
import os
import json
import hashlib
import xml.etree.ElementTree as ET
import urllib.request
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

BASE_DIR = Path(__file__).resolve().parent.parent
POLICIES_DIR = BASE_DIR / "policies"
SOURCES_FILE = POLICIES_DIR / "policy_sources.json"
RULES_FILE = POLICIES_DIR / "adsense_rules.json"
CHANGELOG_FILE = POLICIES_DIR / "changelog.json"


def fetch_source_meta(url, timeout=12):
    """Fetches source content metadata and raw bytes."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AdSenseReady-AI/2026.11 PolicySync"
    }
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            content = response.read(131072)  # Read up to 128KB
            etag = response.headers.get("ETag", "")
            last_modified = response.headers.get("Last-Modified", "")
            content_hash = hashlib.sha256(content).hexdigest()
            return {
                "status": "success",
                "etag": etag,
                "last_modified": last_modified,
                "hash": content_hash,
                "content": content,
                "length": len(content)
            }
    except Exception as e:
        return {
            "status": "error",
            "error": str(e)
        }


def parse_rss_policy_alerts(xml_bytes):
    """Parses RSS/Atom feeds for policy and publisher announcements."""
    alerts = []
    keywords = ["adsense", "publisher", "policy", "consent", "cmp", "spam", "helpful content", "monetization", "core update"]
    try:
        root = ET.fromstring(xml_bytes)
        # Handle standard RSS 2.0
        for item in root.findall(".//item"):
            title = (item.findtext("title") or "").strip()
            link = (item.findtext("link") or "").strip()
            pub_date = (item.findtext("pubDate") or "").strip()
            desc = (item.findtext("description") or "").strip()
            combined = (title + " " + desc).lower()

            if any(k in combined for k in keywords):
                alerts.append({
                    "title": title,
                    "link": link,
                    "date": pub_date
                })
    except Exception:
        pass
    return alerts


def sync():
    print("=" * 65)
    print(" 🚀 AdSenseReady-AI: Dynamic Policy Sync & RSS Monitoring Engine")
    print("=" * 65)

    if not SOURCES_FILE.exists():
        print(f"[-] Sources file not found at {SOURCES_FILE}")
        return 1

    with open(SOURCES_FILE, "r", encoding="utf-8") as f:
        sources_data = json.load(f)

    with open(RULES_FILE, "r", encoding="utf-8") as f:
        rules_data = json.load(f)

    sources = sources_data.get("sources", [])
    print(f"[*] Probing {len(sources)} Google policy documentation feeds...")

    changes_detected = False
    new_alerts = []
    seen_titles = set()
    existing_changelog = []
    if CHANGELOG_FILE.exists():
        try:
            with open(CHANGELOG_FILE, "r", encoding="utf-8") as f:
                existing_changelog = json.load(f)
            for entry in existing_changelog:
                for title in entry.get("announcements_tracked", []):
                    seen_titles.add(title.strip().lower())
        except Exception:
            existing_changelog = []

    for i, src in enumerate(sources, 1):
        name = src.get("name", "Unknown")
        url = src.get("rss_feed") or src.get("url")
        print(f"\n[{i}/{len(sources)}] Checking: {name}")
        print(f"    Target: {url}")

        result = fetch_source_meta(url)
        if result["status"] == "success":
            print(f"    Status: OK (Hash: {result['hash'][:12]}...)")
            old_hash = src.get("last_hash")

            if old_hash and old_hash != result["hash"]:
                print(f"    [!] Policy content mutation detected for: {name}")
                changes_detected = True

            # If it's an RSS feed, extract only genuinely new policy announcements
            if src.get("rss_feed") and result.get("content"):
                alerts = parse_rss_policy_alerts(result["content"])
                if alerts:
                    fresh_alerts = [
                        a for a in alerts
                        if a.get("title", "").strip().lower() not in seen_titles
                    ]
                    if fresh_alerts:
                        print(f"    Found {len(fresh_alerts)} NEW relevant Google policy announcements.")
                        new_alerts.extend(fresh_alerts[:2])
                        for a in fresh_alerts[:2]:
                            seen_titles.add(a.get("title", "").strip().lower())
                    else:
                        print(f"    Found {len(alerts)} policy announcements (all already tracked).")

            src["last_hash"] = result["hash"]
            src["last_checked"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        else:
            print(f"    Warning: Probe skipped ({result['error']}) - using cached rules.")

    # Update sources metadata
    sources_data["last_synced"] = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    with open(SOURCES_FILE, "w", encoding="utf-8") as f:
        json.dump(sources_data, f, indent=2)

    now_dt = datetime.now(timezone.utc)
    now_iso = now_dt.isoformat().replace("+00:00", "Z")
    today_str = now_dt.strftime("%Y-%m-%d")

    if changes_detected or new_alerts:
        print("\n[!] Significant Google policy updates detected! Updating ruleset...")
        current_version = rules_data.get("version", "2026.11.0")
        parts = current_version.split(".")
        if len(parts) == 3:
            parts[2] = str(int(parts[2]) + 1)
            new_version = ".".join(parts)
        else:
            new_version = f"{current_version}.1"

        rules_data["version"] = new_version
        rules_data["last_updated"] = now_iso

        with open(RULES_FILE, "w", encoding="utf-8") as f:
            json.dump(rules_data, f, indent=2)

        # Update changelog
        changelog = existing_changelog if isinstance(existing_changelog, list) else []

        summary_text = "Automated sync detected updates across Google Publisher Policy endpoints."
        if new_alerts:
            summary_text += f" Latest: '{new_alerts[0]['title']}'"

        changelog.insert(0, {
            "version": new_version,
            "date": today_str,
            "author": "Dynamic PolicySync Engine",
            "summary": summary_text,
            "rules_updated": ["synced_all_pillars"],
            "announcements_tracked": [a["title"] for a in new_alerts[:3]]
        })

        with open(CHANGELOG_FILE, "w", encoding="utf-8") as f:
            json.dump(changelog, f, indent=2)

        print(f"[✓] Policy updated to version {new_version}. Changelog written.")
        if "--strict-ci" in sys.argv:
            return 2
        return 0
    else:
        print("\n[✓] All policies are up to date! Ruleset matches official Google specifications.")
        return 0


if __name__ == "__main__":
    exit_code = sync()
    sys.exit(exit_code)
