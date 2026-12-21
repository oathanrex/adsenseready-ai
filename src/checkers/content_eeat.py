"""
Pillar 2: Content Depth, Originality & E-E-A-T Quality Checker
Advanced semantic analysis, Flesch Reading Ease, and anti-AI-spam validation.
"""

import re
from typing import List, Dict, Any, Tuple
from ..models import PillarResult, CheckResult, CheckStatus, Severity
from ..profiles import BLOG_THRESHOLDS, resolve_thresholds

try:
    from bs4 import BeautifulSoup
    HAS_BS4 = True
except ImportError:
    HAS_BS4 = False


class ContentEEATChecker:
    def __init__(self, rules: Dict[str, Any]):
        self.rules = rules.get("pillars", {}).get("content_eeat", {})
        self.weight = self.rules.get("weight", 25)
        # Thresholds are heuristics, not Google policy: they come from the
        # selected profile and can be overridden per audit. Direct
        # ContentEEATChecker({}) construction keeps the legacy blog defaults.
        self.thresholds = rules.get("thresholds") or resolve_thresholds()
        self.auto_web_app = bool(self.thresholds.get("auto_web_app", False))
        self.profile_name = self.thresholds.get("profile", "blog")

    def threshold(self, key: str, is_web_app: bool = False):
        """Effective configured value for a threshold key."""
        config = self.thresholds
        if is_web_app and self.auto_web_app:
            config = self.thresholds.get("web_app", self.thresholds)
        return config.get(key, BLOG_THRESHOLDS.get(key))

    def extract_main_text(self, html: str) -> str:
        """Extracts substantive article content, removing headers, footers, nav, and sidebars."""
        if HAS_BS4:
            soup = BeautifulSoup(html, "html.parser")
            # Remove irrelevant or noisy tags
            for tag in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript"]):
                tag.decompose()

            # Look for explicit content containers
            content_container = (
                soup.find("article") or
                soup.find("main") or
                soup.find(class_=re.compile(r"(post|entry|article|content|body)-content", re.I)) or
                soup.find(id=re.compile(r"(post|entry|article|content|body)", re.I)) or
                soup.body
            )
            if content_container:
                return " ".join(content_container.get_text().split())
            return " ".join(soup.get_text().split())
        else:
            cleaned = re.sub(r"<(script|style|nav|footer|header|aside)[^>]*>.*?</\1>", " ", html, flags=re.DOTALL | re.IGNORECASE)
            cleaned = re.sub(r"<[^>]+>", " ", cleaned)
            return " ".join(cleaned.split())

    @staticmethod
    def _count_syllables(word: str) -> int:
        """Estimates syllable count of an English word."""
        word = word.lower().strip(".:;?!")
        if not word:
            return 1
        count = len(re.findall(r"[aeiouy]+", word))
        if word.endswith("e") and not word.endswith("le") and count > 1:
            count -= 1
        return max(1, count)

    def calculate_readability(self, text: str) -> Tuple[float, str]:
        """Calculates Flesch-Kincaid Reading Ease (0-100)."""
        words = text.split()
        if len(words) < 30:
            return 60.0, "Sample too small"

        sentences = re.split(r"[.!?]+", text)
        sentences = [s.strip() for s in sentences if len(s.strip()) > 3]
        total_sentences = max(1, len(sentences))
        total_words = len(words)
        total_syllables = sum(self._count_syllables(w) for w in words)

        # Flesch Reading Ease Formula: 206.835 - 1.015*(words/sentences) - 84.6*(syllables/words)
        score = 206.835 - 1.015 * (total_words / total_sentences) - 84.6 * (total_syllables / total_words)
        score = round(max(0.0, min(100.0, score)), 1)

        if score >= 70:
            rating = "Easy & Engaging (General Audience)"
        elif score >= 50:
            rating = "Optimal & Clear (Standard Web Reader)"
        elif score >= 30:
            rating = "Dense / Professional (Specialized Audience)"
        else:
            rating = "Extremely Complex / Robotic"

        return score, rating

    def run(self, article_urls: List[str], article_pages: Dict[str, str], is_web_app: bool = False) -> PillarResult:
        pillar = PillarResult(
            id="content_eeat",
            name="Content Depth, Originality & E-E-A-T Quality",
            weight=self.weight,
            earned_score=0.0,
            max_score=0.0,
            checks=[]
        )

        total_articles = len(article_urls)

        # 1. Total Article Volume (thresholds from the selected profile)
        min_articles = int(self.threshold("min_articles", is_web_app))
        borderline_articles = min(int(self.threshold("borderline_articles", is_web_app)), min_articles)
        recommended_articles = int(self.threshold("recommended_articles", is_web_app))
        noun = "documentation guides" if is_web_app else "substantive posts"

        if total_articles >= min_articles:
            details = (
                f"Web Application mode: {total_articles} comprehensive documentation guides detected. "
                "Complies with Google AdSense utility tool content standards."
                if is_web_app else
                f"Healthy publication volume detected ({total_articles} substantive posts found). "
                f"Meets the configured profile target of {min_articles}+ posts."
            )
            pillar.checks.append(CheckResult(
                id="minimum_article_count",
                name="Article Inventory Volume",
                status=CheckStatus.PASS,
                severity=Severity.BLOCKER,
                score=6.0,
                max_score=6.0,
                details=details,
                doc_url="https://support.google.com/adsense/answer/10502938"
            ))
            pillar.earned_score += 6.0
        elif total_articles >= borderline_articles:
            pillar.checks.append(CheckResult(
                id="minimum_article_count",
                name="Article Inventory Volume",
                status=CheckStatus.WARNING,
                severity=Severity.BLOCKER,
                score=3.5,
                max_score=6.0,
                details=f"Borderline volume ({total_articles} {noun}); profile expects {min_articles}+.",
                fix_recommendation=(
                    f"Publish at least {min_articles - total_articles} more in-depth guides or how-it-works articles."
                    if is_web_app else
                    f"Publish at least {min_articles - total_articles} more original, high-substance articles "
                    f"({min_articles}-{recommended_articles} is the configured target)."
                ),
                doc_url="https://support.google.com/adsense/answer/10502938"
            ))
            pillar.earned_score += 3.5
        else:
            pillar.checks.append(CheckResult(
                id="minimum_article_count",
                name="Article Inventory Volume",
                status=CheckStatus.FAIL,
                severity=Severity.HIGH,
                score=1.0,
                max_score=6.0,
                details=f"Critically low volume ({total_articles} {noun} found). Immediate risk of 'Site Under Construction' or 'Low Value Content'.",
                fix_recommendation=(
                    f"Publish a minimum of {min_articles} comprehensive technical guides for this site."
                    if is_web_app else
                    f"Publish a minimum of {min_articles}-{recommended_articles} comprehensive, original articles prior to application."
                ),
                doc_url="https://support.google.com/adsense/answer/10502938"
            ))
            pillar.earned_score += 1.0
        pillar.max_score += 6.0

        # Sample word counts across crawled articles
        word_counts = []
        ai_cliches_found = []
        headings_ok = 0
        authors_found = 0
        images_with_alt = 0
        total_images = 0
        readability_scores = []

        ai_cliche_patterns = [
            r"in conclusion,?\s+it is (important|crucial|essential)",
            r"as an ai language model",
            r"delve into the (world|realm|tapestry)",
            r"in this fast-paced (world|digital era|landscape)",
            r"a testament to",
            r"without further ado",
            r"tapestry of modern",
            r"beacon of hope",
            r"ever-evolving landscape",
            r"it is worth noting that",
            r"in summary, it's clear that"
        ]
        # Dynamically load configured markers from policies/adsense_rules.json
        for check_cfg in self.rules.get("checks", []):
            if check_cfg.get("id") == "ai_filler_detection":
                for marker in check_cfg.get("banned_ai_markers", []):
                    escaped = re.escape(marker.strip().lower())
                    if escaped and escaped not in ai_cliche_patterns:
                        ai_cliche_patterns.append(escaped)
                break

        placeholder_pattern = re.compile(
            r"(\[add (?:your )?(?:example|screenshot|image|stat|link)[^\]]*\]|"
            r"\[insert [^\]]+\]|\btodo:\s|\bfixme:\s|\blorem ipsum\b|\bxx%)",
            re.IGNORECASE
        )
        placeholders_found = []

        # Authority-domain outbound links and freshness-signal detection. These two
        # checks generalize the single biggest gaps found in a real-world manual
        # AdSense-readiness audit: guides citing bare numbers/specs with no
        # verifiable primary source, and no visible "last updated/verified" signal
        # that tells a reviewer (or Google) the content isn't stale.
        citation_domain_pattern = re.compile(
            r'href=["\']https?://(?:[\w-]+\.)*(gov(?:\.[a-z]{2})?|nic\.in|iso\.org|who\.int|'
            r'europa\.eu|un\.org|w3\.org|usa\.gov|state\.gov|icao\.int|[\w-]+\.edu)(?:[/"\']|$)',
            re.IGNORECASE
        )
        freshness_pattern = re.compile(
            r'(last[\s-]?updated|last[\s-]?verified|updated\s*on|date\s*modified|datemodified)',
            re.IGNORECASE
        )
        articles_with_citation = 0
        articles_with_freshness = 0

        for url, html in article_pages.items():
            plain_text = self.extract_main_text(html)
            words = plain_text.split()
            word_count = len(words)
            word_counts.append(word_count)

            # Primary-source / authority citation outbound link
            if citation_domain_pattern.search(html):
                articles_with_citation += 1

            # Freshness signal (visible "last updated" text, or dateModified in markup)
            if freshness_pattern.search(html) or re.search(r'<time[^>]+datetime=', html, re.IGNORECASE) or "datemodified" in html.lower():
                articles_with_freshness += 1

            # Readability
            if word_count > 50:
                r_score, _ = self.calculate_readability(plain_text)
                readability_scores.append(r_score)

            # Check AI markers
            lower_text = plain_text.lower()
            for pattern in ai_cliche_patterns:
                if re.search(pattern, lower_text):
                    ai_cliches_found.append(pattern)

            # Check unfinished draft placeholders
            for match in placeholder_pattern.findall(plain_text):
                placeholders_found.append(match)

            # Check Headings
            h1_count = len(re.findall(r"<h1[^>]*>", html, re.IGNORECASE))
            h2_count = len(re.findall(r"<h2[^>]*>", html, re.IGNORECASE))
            if h1_count >= 1 and h2_count >= 1:
                headings_ok += 1

            # Check Author Attribution (E-E-A-T)
            if any(k in lower_text for k in ["written by", "by ", "author:", "author bio", "published by", "reviewed by"]) or "class=\"byline\"" in html.lower() or "rel=\"author\"" in html.lower():
                authors_found += 1

            # Images & Alt
            imgs = re.findall(r"<img[^>]+>", html, re.IGNORECASE)
            total_images += len(imgs)
            for img in imgs:
                if 'alt="' in img.lower() and not 'alt=""' in img.lower():
                    images_with_alt += 1

        avg_words = int(sum(word_counts) / len(word_counts)) if word_counts else 0
        avg_readability = round(sum(readability_scores) / len(readability_scores), 1) if readability_scores else 60.0

        # 2. Average Word Count (Thin Content Check)
        min_depth = int(self.threshold("min_avg_words", is_web_app))
        acceptable_depth = int(self.threshold("acceptable_avg_words", is_web_app))
        recommended_depth = int(self.threshold("recommended_avg_words", is_web_app))

        if avg_words >= min_depth:
            pillar.checks.append(CheckResult(
                id="average_word_count",
                name="Article Depth & Substance (Avg Word Count)",
                status=CheckStatus.PASS,
                severity=Severity.BLOCKER,
                score=5.0,
                max_score=5.0,
                details=f"High substantive depth: Average article length is {avg_words} words.",
                doc_url="https://developers.google.com/search/docs/essentials/spam-policies#thin-content"
            ))
            pillar.earned_score += 5.0
        elif avg_words >= acceptable_depth:
            pillar.checks.append(CheckResult(
                id="average_word_count",
                name="Article Depth & Substance (Avg Word Count)",
                status=CheckStatus.PASS,
                severity=Severity.BLOCKER,
                score=4.0,
                max_score=5.0,
                details=f"Acceptable article depth: Average article length is {avg_words} words.",
                doc_url="https://developers.google.com/search/docs/essentials/spam-policies#thin-content"
            ))
            pillar.earned_score += 4.0
        else:
            pillar.checks.append(CheckResult(
                id="average_word_count",
                name="Article Depth & Substance (Avg Word Count)",
                status=CheckStatus.FAIL,
                severity=Severity.HIGH,
                score=1.5,
                max_score=5.0,
                details=f"Low content substance ({avg_words} words avg). Triggers AdSense 'Thin Content / Low Value' penalty.",
                fix_recommendation=f"Expand articles to at least {min_depth}-{recommended_depth}+ words with unique insights, data, and structured explanations.",
                doc_url="https://developers.google.com/search/docs/essentials/spam-policies#thin-content"
            ))
            pillar.earned_score += 1.5
        pillar.max_score += 5.0

        # 3. Readability & Natural Flow Score (Flesch-Kincaid)
        readability_min = float(self.threshold("readability_min", is_web_app))
        readability_max = float(self.threshold("readability_max", is_web_app))
        if readability_min <= avg_readability <= readability_max:
            pillar.checks.append(CheckResult(
                id="readability_index",
                name="Reading Flow & Natural Prose Index",
                status=CheckStatus.PASS,
                severity=Severity.HIGH,
                score=3.0,
                max_score=3.0,
                details=f"Optimal readability index ({avg_readability}/100 Flesch score) - engaging for human readers.",
                doc_url="https://developers.google.com/search/docs/fundamentals/creating-helpful-content"
            ))
            pillar.earned_score += 3.0
        else:
            pillar.checks.append(CheckResult(
                id="readability_index",
                name="Reading Flow & Natural Prose Index",
                status=CheckStatus.PASS,
                severity=Severity.MEDIUM,
                score=2.0,
                max_score=3.0,
                details=f"Readability score is {avg_readability}/100. Suitable, but could be tuned for clearer audience comprehension.",
                doc_url="https://developers.google.com/search/docs/fundamentals/creating-helpful-content"
            ))
            pillar.earned_score += 2.0
        pillar.max_score += 3.0

        # 4. AI Fluff / Templated Content Detection
        unique_cliches = list(set(ai_cliches_found))
        if len(unique_cliches) == 0:
            pillar.checks.append(CheckResult(
                id="ai_filler_detection",
                name="Human Authenticity & Low AI Boilerplate",
                status=CheckStatus.PASS,
                severity=Severity.HIGH,
                score=4.0,
                max_score=4.0,
                details="Clean natural prose detected. No repetitive automated AI generation cliches flagged.",
                doc_url="https://developers.google.com/search/blog/2023/02/google-search-and-ai-content"
            ))
            pillar.earned_score += 4.0
        elif len(unique_cliches) <= 2:
            pillar.checks.append(CheckResult(
                id="ai_filler_detection",
                name="Human Authenticity & Low AI Boilerplate",
                status=CheckStatus.WARNING,
                severity=Severity.HIGH,
                score=2.5,
                max_score=4.0,
                details=f"Minor AI-sounding phrasing found ({len(unique_cliches)} common patterns like '{unique_cliches[0]}').",
                fix_recommendation="Refactor robotic transitions and replace with personal commentary, real examples, or first-hand perspective.",
                doc_url="https://developers.google.com/search/blog/2023/02/google-search-and-ai-content"
            ))
            pillar.earned_score += 2.5
        else:
            pillar.checks.append(CheckResult(
                id="ai_filler_detection",
                name="Human Authenticity & Low AI Boilerplate",
                status=CheckStatus.FAIL,
                severity=Severity.BLOCKER,
                score=1.0,
                max_score=4.0,
                details=f"Heavy AI boilerplate markers detected across articles ({len(unique_cliches)} patterns found). High risk of unoriginal content flag.",
                fix_recommendation="Heavily edit AI content to include original opinions, case studies, personal voice, and specialized insights. Tip: lint drafts with human-article-writer (check_article.py + check_claims.py).",
                doc_url="https://developers.google.com/search/blog/2023/02/google-search-and-ai-content"
            ))
            pillar.earned_score += 1.0
        pillar.max_score += 4.0

        # 4b. Advisory: Unfinished Draft Placeholders (non-scoring)
        unique_placeholders = list(dict.fromkeys(p.strip() for p in placeholders_found))
        if unique_placeholders:
            pillar.checks.append(CheckResult(
                id="unfinished_draft_placeholders",
                name="Unfinished Draft Placeholders Detected",
                status=CheckStatus.WARNING,
                severity=Severity.HIGH,
                score=0.0,
                max_score=0.0,
                details=f"Advisory: Published content contains unfinished placeholder text ({', '.join(unique_placeholders[:4])}). Strong 'Under Construction' / low-value signal.",
                fix_recommendation="Remove all TODO/FIXME, lorem ipsum, XX%, and [ADD ...] / [insert ...] placeholders before requesting AdSense review.",
                doc_url="https://support.google.com/adsense/answer/10502938"
            ))

        # 5. Heading Hierarchy
        if headings_ok >= max(1, int(len(article_pages) * 0.7)):
            pillar.checks.append(CheckResult(
                id="heading_hierarchy",
                name="Semantic Heading Structure (H1, H2, H3)",
                status=CheckStatus.PASS,
                severity=Severity.MEDIUM,
                score=3.0,
                max_score=3.0,
                details="Articles properly formatted with structured H1 and H2 subheadings.",
                doc_url="https://developers.google.com/search/docs/appearance/title-link"
            ))
            pillar.earned_score += 3.0
        else:
            pillar.checks.append(CheckResult(
                id="heading_hierarchy",
                name="Semantic Heading Structure (H1, H2, H3)",
                status=CheckStatus.WARNING,
                severity=Severity.MEDIUM,
                score=1.5,
                max_score=3.0,
                details="Several articles lack proper H1/H2 heading hierarchy.",
                fix_recommendation="Break down long text walls using H2 and H3 subheadings for better readability.",
                doc_url="https://developers.google.com/search/docs/appearance/title-link"
            ))
            pillar.earned_score += 1.5
        pillar.max_score += 3.0

        # 6. Author Attribution / Bylines (E-E-A-T)
        if authors_found >= max(1, int(len(article_pages) * 0.6)):
            pillar.checks.append(CheckResult(
                id="author_byline",
                name="Author Attribution & E-E-A-T Byline",
                status=CheckStatus.PASS,
                severity=Severity.HIGH,
                score=2.0,
                max_score=2.0,
                details="Articles feature clear author attribution and editorial credit.",
                doc_url="https://developers.google.com/search/docs/fundamentals/creating-helpful-content"
            ))
            pillar.earned_score += 2.0
        else:
            pillar.checks.append(CheckResult(
                id="author_byline",
                name="Author Attribution & E-E-A-T Byline",
                status=CheckStatus.WARNING,
                severity=Severity.HIGH,
                score=0.5,
                max_score=2.0,
                details="Missing clear author bylines or bios on multiple articles.",
                fix_recommendation="Add an author byline box with author name, short bio, and profile avatar to all posts.",
                doc_url="https://developers.google.com/search/docs/fundamentals/creating-helpful-content"
            ))
            pillar.earned_score += 0.5
        pillar.max_score += 2.0

        # 7. Visual Media with Alt Tags
        alt_ratio = (images_with_alt / total_images) if total_images > 0 else 1.0
        if alt_ratio >= 0.7:
            pillar.checks.append(CheckResult(
                id="media_and_alt_attributes",
                name="Visual Media & Descriptive Alt Text",
                status=CheckStatus.PASS,
                severity=Severity.MEDIUM,
                score=2.0,
                max_score=2.0,
                details=f"Visual media present with good alt text coverage ({int(alt_ratio * 100)}%).",
                doc_url="https://developers.google.com/search/docs/appearance/google-images"
            ))
            pillar.earned_score += 2.0
        else:
            pillar.checks.append(CheckResult(
                id="media_and_alt_attributes",
                name="Visual Media & Descriptive Alt Text",
                status=CheckStatus.WARNING,
                severity=Severity.MEDIUM,
                score=1.0,
                max_score=2.0,
                details=f"Some images are missing descriptive alt tags ({images_with_alt}/{total_images} tagged).",
                fix_recommendation="Add descriptive alt attributes to all embedded images.",
                doc_url="https://developers.google.com/search/docs/appearance/google-images"
            ))
            pillar.earned_score += 1.0
        pillar.max_score += 2.0

        # 8. Primary-Source / Authoritative Citation Links
        # Numbers alone ("140x60px", "20-300KB") read as unverifiable claims to
        # both human reviewers and Google's helpful-content systems. Linking out
        # to the actual government/standards-body source (.gov, ISO, WHO, an
        # official notification PDF, etc.) is a direct, checkable E-E-A-T signal
        # that a plain keyword/number scan can never detect on its own.
        if article_pages:
            citation_ratio = articles_with_citation / len(article_pages)
            if citation_ratio >= float(self.threshold("primary_source_ratio", is_web_app)):
                pillar.checks.append(CheckResult(
                    id="primary_source_citations",
                    name="Primary-Source Regulatory / Authority Citations",
                    status=CheckStatus.PASS,
                    severity=Severity.MEDIUM,
                    score=3.0,
                    max_score=3.0,
                    details=f"{articles_with_citation}/{len(article_pages)} sampled articles link out to a recognizable primary-source/authority domain (.gov, ISO, WHO, .edu, etc.).",
                    doc_url="https://developers.google.com/search/docs/fundamentals/creating-helpful-content"
                ))
                pillar.earned_score += 3.0
            elif citation_ratio > 0:
                pillar.checks.append(CheckResult(
                    id="primary_source_citations",
                    name="Primary-Source Regulatory / Authority Citations",
                    status=CheckStatus.WARNING,
                    severity=Severity.MEDIUM,
                    score=1.5,
                    max_score=3.0,
                    details=f"Only {articles_with_citation}/{len(article_pages)} sampled articles link to a primary-source/authority domain.",
                    fix_recommendation="For claims citing specific rules, sizes, or legal limits, link directly to the issuing authority's official page/notification (e.g. a .gov domain, ISO/WHO standard, or regulator circular) rather than stating the number alone.",
                    doc_url="https://developers.google.com/search/docs/fundamentals/creating-helpful-content"
                ))
                pillar.earned_score += 1.5
            else:
                pillar.checks.append(CheckResult(
                    id="primary_source_citations",
                    name="Primary-Source Regulatory / Authority Citations",
                    status=CheckStatus.FAIL,
                    severity=Severity.MEDIUM,
                    score=0.0,
                    max_score=3.0,
                    details="None of the sampled articles link out to a recognizable primary-source/authority domain.",
                    fix_recommendation="Add outbound citation links to official government/standards-body sources for any rule, size, or legal limit the content states as fact.",
                    doc_url="https://developers.google.com/search/docs/fundamentals/creating-helpful-content"
                ))
            pillar.max_score += 3.0
        else:
            pillar.checks.append(CheckResult(
                id="primary_source_citations",
                name="Primary-Source Regulatory / Authority Citations",
                status=CheckStatus.SKIPPED,
                severity=Severity.MEDIUM,
                score=0.0,
                max_score=0.0,
                details="No crawled article content available to check for citations.",
                doc_url="https://developers.google.com/search/docs/fundamentals/creating-helpful-content"
            ))

        # 9. Content Freshness Signal (Last Updated / dateModified)
        # Google has repeatedly said content freshness/recency is a quality
        # signal, and stale-looking pages with no visible update date are a
        # common soft reason for "low value content" rejections even when word
        # count and originality are both fine.
        if article_pages:
            freshness_ratio = articles_with_freshness / len(article_pages)
            if freshness_ratio >= float(self.threshold("freshness_ratio", is_web_app)):
                pillar.checks.append(CheckResult(
                    id="content_freshness_signal",
                    name="Content Freshness Signal (Last Updated / dateModified)",
                    status=CheckStatus.PASS,
                    severity=Severity.LOW,
                    score=2.0,
                    max_score=2.0,
                    details=f"{articles_with_freshness}/{len(article_pages)} sampled articles show a visible freshness signal (last updated/verified text, <time datetime>, or dateModified).",
                    doc_url="https://developers.google.com/search/docs/fundamentals/creating-helpful-content"
                ))
                pillar.earned_score += 2.0
            elif freshness_ratio > 0:
                pillar.checks.append(CheckResult(
                    id="content_freshness_signal",
                    name="Content Freshness Signal (Last Updated / dateModified)",
                    status=CheckStatus.WARNING,
                    severity=Severity.LOW,
                    score=1.0,
                    max_score=2.0,
                    details=f"Only {articles_with_freshness}/{len(article_pages)} sampled articles show a freshness signal.",
                    fix_recommendation="Add a visible 'Last updated: <date>' line (and/or dateModified in JSON-LD) to every article.",
                    doc_url="https://developers.google.com/search/docs/fundamentals/creating-helpful-content"
                ))
                pillar.earned_score += 1.0
            else:
                pillar.checks.append(CheckResult(
                    id="content_freshness_signal",
                    name="Content Freshness Signal (Last Updated / dateModified)",
                    status=CheckStatus.FAIL,
                    severity=Severity.LOW,
                    score=0.0,
                    max_score=2.0,
                    details="No sampled article shows any visible freshness/last-updated signal.",
                    fix_recommendation="Add a visible 'Last updated: <date>' line and/or dateModified JSON-LD to each article so reviewers and Google can see the content is actively maintained.",
                    doc_url="https://developers.google.com/search/docs/fundamentals/creating-helpful-content"
                ))
            pillar.max_score += 2.0
        else:
            pillar.checks.append(CheckResult(
                id="content_freshness_signal",
                name="Content Freshness Signal (Last Updated / dateModified)",
                status=CheckStatus.SKIPPED,
                severity=Severity.LOW,
                score=0.0,
                max_score=0.0,
                details="No crawled article content available to check for freshness signals.",
                doc_url="https://developers.google.com/search/docs/fundamentals/creating-helpful-content"
            ))

        # 10. Cross-Page Template Duplication / Scaled Content Risk
        if len(article_pages) >= 3:
            shingle_sets: List[Tuple[str, set]] = []
            for p_url, p_html in list(article_pages.items())[:12]:
                p_text = self.extract_main_text(p_html).lower()
                p_tokens = re.sub(r"[^a-z0-9\s]", " ", p_text).split()
                if len(p_tokens) >= 40:
                    shingles = {tuple(p_tokens[i:i + 5]) for i in range(len(p_tokens) - 4)}
                    if shingles:
                        shingle_sets.append((p_url, shingles))

            max_sim = 0.0
            dup_pairs = 0
            duplication_limit = float(self.threshold("template_duplication_ratio", is_web_app))
            for i in range(len(shingle_sets)):
                for j in range(i + 1, len(shingle_sets)):
                    s1, s2 = shingle_sets[i][1], shingle_sets[j][1]
                    union = len(s1 | s2)
                    if union > 0:
                        sim = len(s1 & s2) / union
                        if sim > max_sim:
                            max_sim = sim
                        if sim >= duplication_limit:
                            dup_pairs += 1

            if dup_pairs == 0 and max_sim < duplication_limit:
                pillar.checks.append(CheckResult(
                    id="template_duplication_risk",
                    name="Cross-Page Template Originality (Anti-Scaled Content)",
                    status=CheckStatus.PASS,
                    severity=Severity.HIGH,
                    score=3.0,
                    max_score=3.0,
                    details=f"Low cross-page body duplication across {len(shingle_sets)} sampled pages (max 5-gram similarity: {max_sim:.0%}).",
                    doc_url="https://developers.google.com/search/docs/essentials/spam-policies#scaled-content-abuse"
                ))
                pillar.earned_score += 3.0
            else:
                pillar.checks.append(CheckResult(
                    id="template_duplication_risk",
                    name="Cross-Page Template Originality (Anti-Scaled Content)",
                    status=CheckStatus.WARNING,
                    severity=Severity.HIGH,
                    score=0.5,
                    max_score=3.0,
                    details=f"Detected {dup_pairs} near-duplicate page pair(s) (max 5-gram similarity: {max_sim:.0%}). Templated pages with swapped keywords trigger 'Low value content' rejections.",
                    fix_recommendation="Consolidate or add noindex to repetitive/templated tool or locale pages, and write genuinely distinct first-hand content per URL.",
                    doc_url="https://developers.google.com/search/docs/essentials/spam-policies#scaled-content-abuse"
                ))
                pillar.earned_score += 0.5
            pillar.max_score += 3.0

        return pillar
