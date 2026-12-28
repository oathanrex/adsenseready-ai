"""
AdSenseReady-AI: Command Line Interface
"""

import sys
import json
import argparse
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src import __version__
from src.auditor import AdSenseAuditor
from src.reporter import AuditReporter
from scripts.sync_policies import sync as sync_policies_func
from src.server import start_server
from src.enhancer import LowValueContentEliminator
from src.generator import ArticleGenerator
from src.badge import generate_svg_badge
from src.profiles import (
    DEFAULT_PROFILE,
    PROFILES,
    load_config,
    parse_threshold_pairs,
    resolve_thresholds,
)


def build_profile_config(args):
    """Combine --config, --profile and repeatable --threshold overrides.

    Precedence: --threshold > --profile > config file > default profile.
    """
    profile = args.profile or DEFAULT_PROFILE
    overrides = {}
    if args.config:
        config_profile, config_overrides = load_config(args.config)
        if args.profile is None and config_profile:
            profile = config_profile
        overrides.update(config_overrides)
    overrides.update(parse_threshold_pairs(args.threshold))
    resolve_thresholds(profile, overrides)  # validate early with a friendly CLI error
    return profile, overrides


def main():
    parser = argparse.ArgumentParser(
        description="🎯 AdSenseReady-AI: 360-Degree Google AdSense Readiness Audit Engine (Top 1% Quality)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python -m src.cli https://mytechblog.com
  python -m src.cli https://mytechblog.com --format markdown --output adsense_report.md
  python -m src.cli https://mytechblog.com --format json --output report.json
  python -m src.cli https://mytechblog.com --profile saas
  python -m src.cli https://mytechblog.com --threshold min_articles=10 --threshold min_avg_words=500
  python -m src.cli https://mytechblog.com --config policies/thresholds.example.json
  python -m src.cli --sync-policies
  python -m src.cli --demo
        """
    )

    parser.add_argument("url", nargs="?", help="Target website URL to audit (e.g. https://example.com)")
    parser.add_argument("--version", action="version", version=f"adsenseready-ai {__version__}")
    parser.add_argument("--format", choices=["terminal", "markdown", "json", "html"], default="terminal", help="Output format (default: terminal)")
    parser.add_argument("--output", "-o", help="Optional output file path to write Markdown, HTML, or JSON report")
    parser.add_argument("--crawl-depth", type=int, default=15, help="Maximum number of pages to sample (default: 15)")
    parser.add_argument("--sync-policies", action="store_true", help="Sync local rules with live Google Publisher Policy updates")
    parser.add_argument("--demo", action="store_true", help="Run auditor on built-in mock demo sites (ready vs rejected)")
    parser.add_argument("--serve", nargs="?", const=8080, type=int, help="Launch local web UI studio on specified port (default: 8080)")
    parser.add_argument("--fix-content", help="Diagnose thin content and generate a 1200+ word expansion blueprint for an article or URL")
    parser.add_argument("--generate-article", action="store_true", help="Autonomously generate a full 1,400+ word substantive article in Markdown")
    parser.add_argument("--badge", help="Generate a Retina-ready SVG AdSense readiness badge to specified file path")
    parser.add_argument("--topic", default="Technical Guide", help="Topic name for the article expansion (default: 'Technical Guide')")
    parser.add_argument("--author", default="Editorial Team", help="Author name for E-E-A-T credentials box (default: 'Editorial Team')")
    parser.add_argument(
        "--profile", choices=sorted(PROFILES), default=None,
        help="Audit profile: blog (default, auto-relaxes for detected web apps), saas, or docs"
    )
    parser.add_argument(
        "--threshold", action="append", metavar="KEY=VALUE", default=[],
        help="Override a heuristic threshold, e.g. --threshold min_articles=10 (repeatable)"
    )
    parser.add_argument(
        "--config", help="JSON config file containing profile and/or thresholds"
    )
    parser.add_argument(
        "--strict", action="store_true",
        help="Require the strict approval score from policies/adsense_rules.json (default: 92)"
    )
    parser.add_argument(
        "--fail-under", type=float, default=None, metavar="SCORE",
        help="Exit with status 2 if the normalized audit score is below SCORE (0-100)"
    )
    parser.add_argument(
        "--exit-code", action="store_true",
        help="Exit with status 2 if verdict is not APPROVED_READY or blockers exist (CI gate)"
    )

    args = parser.parse_args()

    try:
        profile, profile_overrides = build_profile_config(args)
    except (ValueError, OSError, json.JSONDecodeError) as exc:
        parser.error(str(exc))

    if args.generate_article:
        art = ArticleGenerator.generate(args.topic, author_name=args.author)
        if args.output:
            with open(args.output, "w", encoding="utf-8") as f:
                f.write(art)
            print(f"[✓] Complete 1,400+ word substantive article saved to: {args.output}")
        else:
            print(art)
        return

    def new_auditor():
        return AdSenseAuditor(
            profile=profile,
            thresholds=profile_overrides,
            strict=args.strict,
        )

    if args.badge and args.url:
        auditor = new_auditor()
        rep = auditor.audit_site(args.url, max_crawl_pages=args.crawl_depth)
        svg = generate_svg_badge(rep.normalized_score, rep.verdict)
        with open(args.badge, "w", encoding="utf-8") as f:
            f.write(svg)
        print(f"[✓] SVG Badge generated at: {args.badge}")
        return

    if args.fix_content:
        run_content_fix(args.fix_content, args.topic, args.author, args.format, args.output)
        return

    if args.serve:
        start_server(args.serve)
        return

    if args.sync_policies:
        sys.exit(sync_policies_func())

    if args.demo:
        report = run_demo(args.format, args.output, auditor=new_auditor())
        enforce_ci_gate(report, args.fail_under, args.exit_code)
        return

    if not args.url:
        parser.print_help()
        sys.exit(1)

    auditor = new_auditor()
    print(f"[*] Crawling and auditing target site: {args.url} ...", file=sys.stderr if args.format == "json" and not args.output else sys.stdout)
    report = auditor.audit_site(args.url, max_crawl_pages=args.crawl_depth)
    emit_report(report, args.format, args.output)
    enforce_ci_gate(report, args.fail_under, args.exit_code)


def enforce_ci_gate(report, fail_under=None, exit_code=False):
    """Exit with status 2 when CI thresholds or readiness gates fail."""
    failed = False
    if fail_under is not None and report.normalized_score < fail_under:
        print(
            f"[!] CI gate failed: score {report.normalized_score:.1f}/100 is below --fail-under {fail_under:.1f}",
            file=sys.stderr,
        )
        failed = True
    if exit_code and (report.verdict != "APPROVED_READY" or report.all_blockers):
        print(
            f"[!] CI gate failed: verdict={report.verdict}, blockers={len(report.all_blockers)}",
            file=sys.stderr,
        )
        failed = True
    if failed:
        sys.exit(2)


def emit_report(report, out_format="terminal", output_file=None):
    """Render an AuditReport in terminal, markdown, html, or json format."""
    if out_format == "terminal":
        AuditReporter.render_terminal(report)
        return
    serializers = {
        "markdown": ("Markdown", AuditReporter.to_markdown),
        "html": ("Interactive HTML", AuditReporter.to_html),
        "json": ("JSON", AuditReporter.to_json),
    }
    label, fn = serializers[out_format]
    rendered = fn(report)
    if output_file:
        out_path = Path(output_file)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "w", encoding="utf-8") as f:
            f.write(rendered)
        print(f"[✓] {label} report successfully written to {output_file}")
    else:
        print(rendered)


def run_content_fix(source: str, topic: str, author: str, out_format: str, output_file: str):
    eliminator = LowValueContentEliminator()
    raw_content = source

    # If it's a file path
    p = Path(source)
    if p.exists() and p.is_file():
        with open(p, "r", encoding="utf-8") as f:
            raw_content = f.read()
    elif source.startswith("http://") or source.startswith("https://"):
        auditor = AdSenseAuditor()
        html, _, _ = auditor.fetch_url(source)
        if html:
            raw_content = html

    plan = eliminator.generate_expansion_plan(topic, raw_content, author_name=author)
    diag = plan["diagnosis"]

    print("=" * 65)
    print(f" 🚀 Low-Value Content Eliminator: {topic}")
    print("=" * 65)
    print(f" Current Substance: {diag['current_word_count']} words (Target: 1,200+ words)")
    print(f" Risk Assessment:   {diag['risk_level']} (Thin Content Penalty Risk)")
    print(f" Readability:       {diag['readability_score']}/100 ({diag['readability_label']})")
    print(f" Additional Needed: +{diag['words_needed']} words of high-substance value\n")

    if diag["structural_gaps"]:
        print(" 🚨 Detected Structural Deficits:")
        for gap in diag["structural_gaps"]:
            print(f"   • {gap}")
        print()

    print(plan["blueprint_instructions"])

    if output_file:
        out_content = f"""# High-Value Content Transformation: {topic}

{plan['blueprint_instructions']}

## 1. Schema.org FAQPage JSON-LD
```json
{plan['faq_schema_ldjson']}
```

## 2. E-E-A-T Author Credentials Box HTML
```html
{plan['eeat_author_box_html']}
```
"""
        with open(output_file, "w", encoding="utf-8") as f:
            f.write(out_content)
        print(f"[✓] Full High-Value Content Blueprint saved to: {output_file}")


def run_demo(out_format="terminal", output_file=None, auditor=None):
    from tests.mock_sites.sample_data import READY_SITE_HTML
    auditor = auditor or AdSenseAuditor()
    print("[*] Running demonstration audit on High-Quality Ready Site...", file=sys.stderr if out_format == "json" and not output_file else sys.stdout)
    report = auditor.audit_site("https://demotechjournal.com", mock_html=READY_SITE_HTML)
    emit_report(report, out_format, output_file)
    return report


if __name__ == "__main__":
    main()
