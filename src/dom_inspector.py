"""
Headless Playwright DOM Inspection & Dynamic Offer Verification Engine for CertPulse.

Capabilities:
1. Dynamic Single-Page App (SPA) DOM Rendering:
   Launches headless Chromium, navigates with resilient timeouts and tracker/media blocking,
   awaits DOM hydration, and captures client-rendered text and interactive elements.
2. Capacity & Cohort Saturation Invariant:
   Detects client-rendered alerts ("capacity has been reached", "cohort full", "seats no longer available", "waitlist active").
3. Expired Coupon & Promo Code Invariant:
   Detects dynamic checkout/coupon validation errors ("coupon has expired", "promo code invalid", "redemption limit reached").
4. Concluded Campaigns & Closed Registration Invariant:
   Detects JS-rendered banners ("registration closed", "campaign has concluded", "offer is over").
5. Redundant & Broken Redirection Invariant:
   Detects client-side SPA 404s, error routes, or silent bounces to generic portals.
6. Seamless Graceful Degradation:
   Falls back to standard HTTP multi-layer verification if browser automation is restricted or in offline environments.
"""

import io
import logging
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from src.authenticity import audit_offer_authenticity, check_domain_authenticity
from src.constants import MIN_READABLE_CHARS
from src.evidence_check import SHADOW_DOM_TEXT_JS, normalize_text

logger = logging.getLogger("certpulse.dom_inspector")

SCREENSHOT_MAX_AGE_DAYS = 7
_CAPTURE_DATE_KEY = "captured_on"
_CAPTURE_URL_KEY = "captured_url"

COOKIE_DISMISS_JS = """() => {
    const selectors = [
        '#onetrust-reject-all-handler',
        '#onetrust-accept-btn-handler',
        '#onetrust-close-btn-container button',
        '#CybotCookiebotDialogBodyButtonDecline',
        '.osano-cm-denyAll',
        '.truste_overlay .close',
        'button[id*="reject" i]',
        'button[id*="decline" i]',
        'button[id*="accept" i]',
        '[role="dialog"] button[aria-label*="close" i]',
        '[aria-modal="true"] button[aria-label*="close" i]',
        'button[aria-label="Close" i][class*="cookie" i]',
        'button[aria-label="Dismiss" i]',
        'button.modal-close',
        '[data-dismiss="modal"]'
    ];
    const exactTexts = new Set([
        'reject all', 'reject', 'decline', 'no thanks', 'no, thanks',
        'dismiss', 'okay', 'got it', 'accept all', 'close'
    ]);
    let clicked = 0;

    function isVisible(el) {
        if (!el) return false;
        const style = window.getComputedStyle(el);
        if (!style || style.display === 'none' || style.visibility === 'hidden') return false;
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
    }

    function scanRoot(root) {
        if (!root || !root.querySelectorAll) return;
        for (const sel of selectors) {
            try {
                for (const el of root.querySelectorAll(sel)) {
                    if (el.tagName === 'A' && el.getAttribute('href') && !el.getAttribute('href').startsWith('#')) continue;
                    if (isVisible(el)) {
                        el.click();
                        clicked += 1;
                    }
                }
            } catch (e) {}
        }
        try {
            for (const btn of root.querySelectorAll('button, [role="button"]')) {
                if (!isVisible(btn)) continue;
                const txt = (btn.innerText || btn.textContent || '').replace(/\\s+/g, ' ').trim().toLowerCase();
                if (exactTexts.has(txt)) {
                    const inDialog = !!btn.closest('[role="dialog"], [aria-modal="true"], [id*="cookie" i], [class*="cookie" i], [id*="consent" i], [class*="consent" i], [class*="modal" i], [class*="banner" i], [id*="onetrust" i]');
                    if (inDialog) {
                        btn.click();
                        clicked += 1;
                    }
                }
            }
        } catch (e) {}
        try {
            for (const node of root.querySelectorAll('*')) {
                if (node.shadowRoot) scanRoot(node.shadowRoot);
            }
        } catch (e) {}
    }
    scanRoot(document);
    return clicked;
}"""

HYDRATION_STATUS_JS = """(expectedQuote) => {
    const root = document.body || document.documentElement;
    const base = root ? (root.innerText || '') : '';
    const extra = [];
    let spinnerVisible = false;

    function isVisible(el) {
        if (!el) return false;
        const style = window.getComputedStyle(el);
        if (!style || style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
        const rect = el.getBoundingClientRect();
        return rect.width > 0 && rect.height > 0;
    }

    function walk(node) {
        if (!node || !node.querySelectorAll) return;
        for (const el of node.querySelectorAll('*')) {
            if (el.shadowRoot) {
                const t = (el.shadowRoot.innerText || el.shadowRoot.textContent || '').trim();
                if (t) extra.push(t);
                walk(el.shadowRoot);
            }
            if (!spinnerVisible && (
                el.matches('[role="progressbar"], [aria-busy="true"], .spinner, .loading-spinner, .mat-mdc-progress-spinner, .loader')
            )) {
                if (isVisible(el)) spinnerVisible = true;
            }
        }
    }
    walk(document);
    const fullText = extra.length ? base + '\\n' + extra.join('\\n') : base;
    const norm = (s) => (s || '').normalize('NFKC').replace(/[\\u2018\\u2019]/g, "'").replace(/[\\u201C\\u201D]/g, '"').replace(/[\\u2013\\u2014\\u2212]/g, '-').replace(/\\u00A0/g, ' ').replace(/\\s+/g, ' ').trim().toLowerCase();
    const nText = norm(fullText);
    const nQuote = norm(expectedQuote || '');
    return {
        textLen: fullText.trim().length,
        spinnerVisible,
        quoteFound: nQuote ? nText.includes(nQuote) : false,
    };
}"""

OVERLAY_SUPPRESS_FOR_SCREENSHOT_JS = """() => {
    const target = document.querySelector('[data-certpulse-anchor="true"]');
    const targetRect = target ? target.getBoundingClientRect() : null;
    const vw = window.innerWidth || 1280;
    const vh = window.innerHeight || 800;

    for (const el of document.querySelectorAll('*')) {
        if (target && (el === target || el.contains(target))) continue;
        const tag = (el.tagName || '').toLowerCase();
        if (['html', 'body', 'main', 'app-root'].includes(tag) || el.getAttribute('role') === 'main') continue;
        if (el.querySelector && (el.querySelector('[data-certpulse-anchor="true"]') || el.querySelector('main, [role="main"]'))) continue;

        let style;
        try {
            style = window.getComputedStyle(el);
        } catch (e) {
            continue;
        }
        if (!style || style.display === 'none' || style.visibility === 'hidden') continue;
        const pos = style.position;
        if (pos !== 'fixed' && pos !== 'sticky') continue;

        const rect = el.getBoundingClientRect();
        if (rect.width <= 0 || rect.height <= 0) continue;

        if (pos === 'sticky' && rect.top <= 120 && rect.height <= 180) {
            el.style.setProperty('position', 'static', 'important');
            continue;
        }

        const hint = ((el.id || '') + ' ' + (el.className || '') + ' ' + (el.getAttribute('role') || '') + ' ' + (el.getAttribute('aria-label') || '')).toLowerCase();
        const isConsentOrWidget = /onetrust|cookie|consent|privacy|gdpr|trustarc|osano|cybot|newsletter|intercom|drift|ask-ai|chat-widget|feedback/.test(hint);
        const isModalPopup = (el.getAttribute('role') === 'dialog' || el.getAttribute('aria-modal') === 'true') && rect.height <= vh * 0.85;
        const isCornerFloat = pos === 'fixed' && rect.width <= 340 && rect.height <= 180 && (rect.bottom >= vh - 40 || rect.right >= vw - 40);
        const isFullScreenShell = rect.width >= vw * 0.8 && rect.height >= vh * 0.7;

        if (isFullScreenShell && !isConsentOrWidget) continue;

        if (isConsentOrWidget || isModalPopup || isCornerFloat) {
            el.style.setProperty('display', 'none', 'important');
            continue;
        }

        if (targetRect && rect.height <= vh * 0.4 && !(rect.right < targetRect.left || rect.left > targetRect.right || rect.bottom < targetRect.top || rect.top > targetRect.bottom)) {
            el.style.setProperty('display', 'none', 'important');
        }
    }

    if (target) {
        const updated = target.getBoundingClientRect();
        if (updated.top < 20) {
            window.scrollBy(0, updated.top - 32);
        } else if (updated.bottom > vh - 20) {
            window.scrollBy(0, updated.bottom - vh + 32);
        }
    }
}"""

SCROLL_TO_EVIDENCE_JS = """(payload) => {
    const quote = (payload && payload.quote) || '';
    const terms = (payload && payload.terms) || [];

    const norm = (s) => (s || '')
        .normalize('NFKC')
        .replace(/[\\u2018\\u2019]/g, "'")
        .replace(/[\\u201C\\u201D]/g, '"')
        .replace(/[\\u2013\\u2014\\u2212]/g, '-')
        .replace(/\\u00A0/g, ' ')
        .replace(/\\s+/g, ' ')
        .trim()
        .toLowerCase();

    const normQuote = norm(quote);

    function walkNodes(root, out) {
        if (!root || !root.querySelectorAll) return;
        for (const el of root.querySelectorAll('*')) {
            out.push(el);
            if (el.shadowRoot) {
                walkNodes(el.shadowRoot, out);
            }
        }
    }

    function isVisibleBox(el) {
        if (!el) return false;
        const style = window.getComputedStyle(el);
        if (!style || style.display === 'none' || style.visibility === 'hidden' || style.opacity === '0') return false;
        const rect = el.getBoundingClientRect();
        return rect.height >= 16 && rect.width >= 40;
    }

    function getAllText() {
        const all = [];
        walkNodes(document, all);
        const chunks = [];
        const bodyText = document.body ? (document.body.innerText || '') : '';
        chunks.push(bodyText);
        for (const el of all) {
            if (el.shadowRoot) {
                chunks.push(el.shadowRoot.innerText || el.shadowRoot.textContent || '');
            }
        }
        return norm(chunks.join('\\n'));
    }

    function findQuoteMatch() {
        if (!normQuote) return null;
        const all = [];
        walkNodes(document, all);
        let best = null;
        let bestLen = Infinity;

        for (const el of all) {
            const tag = (el.tagName || '').toLowerCase();
            if (['html', 'body', 'head', 'script', 'style', 'noscript', 'svg'].includes(tag)) continue;
            if (!isVisibleBox(el)) continue;
            const raw = (el.innerText || el.textContent || '').trim();
            if (raw.length < normQuote.length || raw.length > 2200) continue;
            const n = norm(raw);
            if (!n.includes(normQuote)) continue;

            // Prefer compact card/paragraph containers (60..700 chars) so context stays visible without grabbing the whole page.
            const effectiveScore = raw.length >= 60 && raw.length <= 750 ? raw.length : raw.length + 800;
            if (effectiveScore < bestLen) {
                bestLen = effectiveScore;
                best = el;
            }
        }

        // If the matched element is just a tiny inline span/p, step up once to its compact card/section wrapper if still <= 900 chars.
        if (best && best.parentElement) {
            const parent = best.parentElement;
            const pText = (parent.innerText || parent.textContent || '').trim();
            if (pText.length >= 80 && pText.length <= 900 && isVisibleBox(parent)) {
                const pTag = (parent.tagName || '').toLowerCase();
                if (['section', 'article', 'div', 'li', 'blockquote', 'td'].includes(pTag)) {
                    best = parent;
                }
            }
        }
        return best;
    }

    // 1. If quote is supplied and not yet visible, expand only relevant collapsed tabs/accordions until quote appears.
    if (normQuote && !getAllText().includes(normQuote)) {
        try {
            const all = [];
            walkNodes(document, all);
            const tabPriority = ['accreditation', 'voucher', 'benefit', 'free', 'student', 'pricing', 'faq', 'certification', 'exam'];
            for (const el of all) {
                if (!el.matches || !el.matches('button, [role="tab"], summary, .tab, .nav-link')) continue;
                const isCollapsed = el.getAttribute('aria-selected') === 'false' || el.getAttribute('aria-expanded') === 'false' || (el.tagName === 'SUMMARY' && el.parentElement && !el.parentElement.open);
                if (!isCollapsed || !isVisibleBox(el)) continue;
                const txt = norm(el.innerText || el.textContent || '');
                if (!tabPriority.some((kw) => txt.includes(kw))) continue;
                el.click();
                if (getAllText().includes(normQuote)) break;
            }
        } catch (e) {}
    }

    const quoteMatch = findQuoteMatch();
    if (quoteMatch) {
        quoteMatch.setAttribute('data-certpulse-anchor', 'true');
        quoteMatch.scrollIntoView({ behavior: 'instant', block: 'center' });
        quoteMatch.style.outline = '3px solid #10b981';
        quoteMatch.style.outlineOffset = '4px';
        quoteMatch.style.borderRadius = '8px';
        quoteMatch.style.boxShadow = '0 0 20px rgba(16, 185, 129, 0.35)';
        return {
            scrolled: true,
            exactQuote: true,
            score: 1000,
            textSnippet: (quoteMatch.innerText || quoteMatch.textContent || '').slice(0, 120)
        };
    }

    // 2. Fallback heuristic scoring for unquoted leads (no misleading highlight ring; exclude footers/nav/sales).
    const all = [];
    walkNodes(document, all);
    const candidateSelector = 'section, article, div[class*="card"], div[class*="tier"], div[class*="offer"], div[class*="cert"], div[class*="benefit"], div[class*="item"], div[class*="content"], tr, li, p, h1, h2, h3, h4';
    const negativeSignals = ['contact us', 'cookie', 'privacy policy', 'terms of use', 'talk to sales', 'contact sales', 'magic quadrant', 'all rights reserved'];

    let bestEl = null;
    let bestScore = 0;

    for (const el of all) {
        if (!el.matches || !el.matches(candidateSelector)) continue;
        if (!isVisibleBox(el)) continue;
        if (el.closest && el.closest('footer, nav, header')) continue;
        const rect = el.getBoundingClientRect();
        if (rect.height < 20 || rect.width < 50) continue;

        const text = (el.innerText || el.textContent || '').trim();
        if (text.length < 20 || text.length > 2000) continue;
        const lower = norm(text);
        if (negativeSignals.some((neg) => lower.includes(neg)) && text.length < 300) continue;

        let score = 0;
        for (const term of terms) {
            if (term.length >= 3 && lower.includes(term)) {
                if (term.includes('1z0') || term.includes('az-') || term.includes('ai-') || term.includes('voucher') || term.includes('waiver')) {
                    score += 30;
                } else if (term.includes('free exam') || term.includes('100%') || term.includes('$0') || term.includes('discount')) {
                    score += 25;
                } else if (term === 'free') {
                    score += 12;
                } else {
                    score += 10;
                }
            }
        }

        if (text.length >= 60 && text.length <= 750) {
            score += 15;
        }

        if (score > bestScore) {
            bestScore = score;
            bestEl = el;
        }
    }

    if (bestEl && bestScore >= 35) {
        bestEl.setAttribute('data-certpulse-anchor', 'true');
        bestEl.scrollIntoView({ behavior: 'instant', block: 'center' });
        return {
            scrolled: true,
            exactQuote: false,
            score: bestScore,
            textSnippet: (bestEl.innerText || bestEl.textContent || '').slice(0, 120)
        };
    }
    return { scrolled: false, exactQuote: false, score: bestScore };
}"""


def is_blank_or_invalid_png(path_or_bytes: Path | bytes) -> bool:
    """Returns True if PNG is missing, < 4KB, corrupt, undersized, or visually uniform (blank)."""
    try:
        if isinstance(path_or_bytes, Path):
            if not path_or_bytes.exists() or path_or_bytes.stat().st_size < 4096:
                return True
            raw = path_or_bytes.read_bytes()
        else:
            raw = path_or_bytes
            if not raw or len(raw) < 4096:
                return True
        if raw[:8] != b"\x89PNG\r\n\x1a\n":
            return True
        from PIL import Image, ImageStat

        with Image.open(io.BytesIO(raw)) as img:
            w, h = img.size
            if w < 320 or h < 200:
                return True
            stat = ImageStat.Stat(img.convert("RGB"))
            if max(stat.stddev) < 3.0:
                return True
        return False
    except Exception:
        return True


def _capture_age_days(path: Path) -> float:
    """Days since the PNG at `path` was captured, read from its own text field; infinite if unknown."""
    try:
        from PIL import Image

        with Image.open(path) as img:
            stamp = img.info.get(_CAPTURE_DATE_KEY)
        captured = datetime.fromisoformat(stamp)
    except Exception:
        return float("inf")
    if captured.tzinfo is None:
        captured = captured.replace(tzinfo=UTC)
    return (datetime.now(UTC) - captured).total_seconds() / 86400


def _read_capture_url(path: Path) -> str:
    """Reads the recorded capture URL stored inside a PNG's text metadata, or empty string."""
    try:
        from PIL import Image

        with Image.open(path) as img:
            return str(img.info.get(_CAPTURE_URL_KEY) or "").strip().rstrip("/")
    except Exception:
        return ""


def _store_with_capture_date(temp_path: Path, target_path: Path, source_url: str | None = None) -> None:
    """Moves a new capture into place, recording capture timestamp and URL inside the PNG."""
    try:
        from PIL import Image
        from PIL.PngImagePlugin import PngInfo

        info = PngInfo()
        info.add_text(_CAPTURE_DATE_KEY, datetime.now(UTC).isoformat())
        if source_url:
            info.add_text(_CAPTURE_URL_KEY, source_url.strip().rstrip("/"))
        with Image.open(temp_path) as img:
            img.save(target_path, format="PNG", pnginfo=info)
        temp_path.unlink(missing_ok=True)
    except Exception as err:
        # Without the date the capture is still valid; it will just be retaken next run.
        logger.debug("Could not record capture date for %s: %s", target_path, err)
        temp_path.replace(target_path)


def extract_playwright_redirect_chain(response: Any, initial_url: str, final_url: str = "") -> list[str]:
    """Builds the ordered HTTP + final navigation redirect chain from a Playwright response."""
    hops: list[str] = []
    try:
        req = getattr(response, "request", None) if response is not None else None
        seen_ids: set[int] = set()
        raw_hops: list[str] = []
        for _ in range(15):
            if req is None or id(req) in seen_ids:
                break
            seen_ids.add(id(req))
            req_url = getattr(req, "url", None)
            if isinstance(req_url, str) and req_url.startswith(("http://", "https://")):
                raw_hops.append(req_url)
            req = getattr(req, "redirected_from", None)
        hops = list(reversed(raw_hops))
    except Exception:
        hops = []

    if initial_url and (not hops or hops[0] != initial_url):
        hops.insert(0, initial_url)
    if final_url and (not hops or hops[-1] != final_url):
        hops.append(final_url)
    return hops


def get_evidence_target(offer: dict[str, Any] | None) -> tuple[str, str]:
    """Returns (evidence_url, evidence_quote) from offer policy_note or curated_policies.json."""
    if not isinstance(offer, dict):
        return "", ""
    pn = offer.get("policy_note") if isinstance(offer.get("policy_note"), dict) else {}
    ev_url = str(pn.get("evidence_url") or "").strip()
    ev_quote = str(pn.get("evidence_quote") or "").strip()
    oid = str(offer.get("id") or "").strip()
    if oid and (not ev_url or not ev_quote):
        try:
            from src.policy_engine import CURATED_POLICY_OVERRIDES

            pol = CURATED_POLICY_OVERRIDES.get(oid, {})
            if isinstance(pol, dict):
                ev_url = ev_url or str(pol.get("evidence_url") or "").strip()
                ev_quote = ev_quote or str(pol.get("evidence_quote") or "").strip()
        except Exception:
            pass
    return ev_url, ev_quote


def build_evidence_scroll_payload(offer_id: str, offer: dict[str, Any] | None = None) -> dict[str, Any]:
    """Builds `{quote, terms}` payload for `SCROLL_TO_EVIDENCE_JS`."""
    _, ev_quote = get_evidence_target(offer)
    target_terms = [
        "free certification",
        "free exam",
        "exam voucher",
        "fee waiver",
        "$0.00",
        "100% discount",
        "100% off",
        "zero cost",
        "scholarship",
        "voucher",
        "waiver",
        "discount",
    ]
    if offer:
        exam_code = offer.get("exam_code") or ""
        if exam_code:
            target_terms.insert(0, str(exam_code).lower())
        title = offer.get("title") or offer.get("certification_name") or ""
        for word in re.findall(r"[A-Za-z0-9\-]{3,}", str(title)):
            if word.lower() not in {"the", "and", "for", "with", "free", "all", "via", "exam"}:
                target_terms.append(word.lower())
        provider = offer.get("provider") or offer.get("platform") or ""
        if provider:
            target_terms.append(str(provider).lower())

    deduped_terms = list(dict.fromkeys(target_terms))
    return {"quote": normalize_text(ev_quote), "terms": deduped_terms}


# Specific heuristic phrases indicating capacity limits or full cohorts
CAPACITY_PATTERNS = [
    "capacity has been reached",
    "capacity reached",
    "cohort is full",
    "cohort full",
    "seats no longer available",
    "seats are full",
    "all seats have been filled",
    "all seats are filled",
    "waitlist active",
    "waitlist only",
    "join the waitlist",
    "joined the waitlist",
    "registration limit reached",
    "capacity has been filled",
    "maximum capacity reached",
    "maximum capacity",
    "maximum attendees reached",
    "session is full",
    "sessions are full",
    "no seats remaining",
    "no seats left",
    "sold out",
]

# Heuristic phrases indicating expired coupon / promo code / redemption limit
COUPON_EXPIRED_PATTERNS = [
    "coupon has expired",
    "coupon expired",
    "promo code invalid",
    "promo code has expired",
    "code is no longer valid",
    "redemption limit reached",
    "redemption limit has been reached",
    "discount no longer valid",
    "promotional code is no longer active",
    "voucher code expired",
    "voucher code is expired",
    "voucher is no longer valid",
    "voucher has expired",
    "promotion code invalid",
    "offer has expired",
    "promotion has ended",
    "discount code expired",
    "voucher code invalid",
    "redemption code has expired",
    "discount code is invalid",
    "invalid discount code",
    "coupon code is not valid",
    "promotion is no longer available",
]

# Heuristic phrases indicating registration is closed or campaign concluded
REGISTRATION_CLOSED_PATTERNS = [
    "has concluded",
    "has been retired",
    "retired or obsolete",
    "closed new enrollments",
    "has closed new enrollments",
    "registration is closed",
    "registrations are closed",
    "registration has closed",
    "registration closed",
    "all vouchers have been claimed",
    "all vouchers are claimed",
    "vouchers are no longer available",
    "this promotion has ended",
    "promotion has ended",
    "this offer has expired",
    "the event has ended",
    "this event has ended",
    "event has concluded",
    "program is closed",
    "program has closed",
    "program concluded",
    "program has concluded",
    "program has ended",
    "no longer accepting submissions",
    "no longer accepting applications",
    "no longer accepting new enrollments",
    "enrollments are closed",
    "enrollment is closed",
    "campaign concluded",
    "campaign has concluded",
    "offer ended",
    "offer is over",
    "milestone achieved",
]

# Heuristic phrases indicating redundant or broken promotional links
REDUNDANT_LINK_PATTERNS = [
    "link is redundant",
    "redundant link",
    "this link is redundant",
    "this link is no longer active",
    "this link is no longer valid",
    "link is no longer active",
    "link is no longer valid",
    "this link has expired",
    "link has expired",
    "link expired",
    "link is broken",
    "link is inactive",
    "link is no longer available",
]

# Soft 404 & Dead-End Redirection Patterns
DEAD_END_PATTERNS = [
    "page not found",
    "error 404",
    "404 error",
    "404 - page not found",
    "not found",
    "couldn't find what you're looking for",
    "no longer exists",
    "requires registration/login or no longer exists",
    "we couldn't find that page",
    "page you're looking for doesn't exist",
    "the page has been removed",
    "this page is not available",
    "looks like this page doesn't exist",
    "requested url was not found",
    "sorry, we can't find that page",
    "access denied",
    "403 forbidden",
    "unauthorized",
    *REDUNDANT_LINK_PATTERNS,
]

# Specific heuristic phrases indicating downtime or scheduled maintenance
MAINTENANCE_PATTERNS = [
    "down for maintenance",
    "website is currently down for maintenance",
    "our website is currently down",
    "our website is down",
    "site is currently down",
    "scheduled maintenance",
    "under scheduled maintenance",
    "performing scheduled maintenance",
    "system maintenance",
    "under maintenance",
    "maintenance window",
    "routine maintenance",
    "planned maintenance",
    "site maintenance",
    "service maintenance",
    "service is currently unavailable",
    "temporarily unavailable due to maintenance",
    "system is undergoing maintenance",
    "we'll be back shortly",
    "page is currently unavailable",
    "system downtime",
    "portal is currently unavailable",
    "maintenance in progress",
]

# Patterns detecting standard commercial checkout catalogs and exam fees lacking zero-dollar waivers
PAID_CATALOG_PATTERNS = [
    r"\$70(?:\.50)?\b",  # HashiCorp standard exam fee
    r"\$99(?:\.00)?\b",  # Fundamental cert standard price
    r"\$100(?:\.00)?\b",  # AWS Foundational / Cloud Practitioner fee
    r"\$110(?:\.00)?\b",  # Entry security cert standard fee
    r"\$125(?:\.00)?\b",  # GCP Associate fee
    r"\$130(?:\.00)?\b",  # Splunk Core fee
    r"\$150(?:\.00)?\b",  # AWS Associate exam fee
    r"\$165(?:\.00)?\b",  # Microsoft standard associate fee
    r"\$175(?:\.00)?\b",  # Palo Alto exam fee
    r"\$200(?:\.00)?\b",  # Databricks / Juniper Associate fee
    r"\$245(?:\.00)?\b",  # Oracle standard exam fee
    r"\$300(?:\.00)?\b",  # AWS Professional / Cisco fee
    r"\$375(?:\.00)?\b",  # CKA / LFCS exam fee
    r"\$395(?:\.00)?\b",  # Linux Foundation standard catalog fee
    r"\$400(?:\.00)?\b",  # Red Hat EX200 fee
    r"\badd to cart\b",
    r"\bproceed to checkout\b",
    r"\bbuy exam\b",
    r"\bpurchase exam\b",
    r"\benter credit card to purchase\b",
    r"\bregistration fee\s*:\s*\$",
    r"\bexam fee\s*:\s*\$",
]

# Explicit proctored exam waiver/discount signals (excludes generic "free training" or "free account")
PROCTORED_EXAM_OFFER_PATTERNS = [
    re.compile(r"\bfree\s+(?:\w+\s+){0,2}(?:exam|exams|retake)\b", re.IGNORECASE),
    re.compile(r"\bexam\s+voucher\b", re.IGNORECASE),
    re.compile(r"\b100%\s*(?:off|discount|waiver)\b", re.IGNORECASE),
    re.compile(r"\b(?:exam\s+)?fee\s+waiv(?:ed|er)\b", re.IGNORECASE),
    re.compile(r"\bwaiver\s+code\b", re.IGNORECASE),
    re.compile(r"\bsponsored\s+seat\b", re.IGNORECASE),
    re.compile(r"\bscholarship\b", re.IGNORECASE),
    re.compile(r"\bvoucher\s+assessment\b", re.IGNORECASE),
    re.compile(r"\$0\.00\b", re.IGNORECASE),
    re.compile(r"\b0\.00\s*usd\b", re.IGNORECASE),
    re.compile(r"\b\d{1,2}%\s*(?:off|discount)\b[^.\n]{0,40}\b(?:exam|voucher|certification)\b", re.IGNORECASE),
    re.compile(r"\b(?:exam|voucher|certification)\b[^.\n]{0,40}\b\d{1,2}%\s*(?:off|discount)\b", re.IGNORECASE),
]

_PARTIAL_DISCOUNT_RE = re.compile(r"\b([1-9]\d?)\s*%\s*(?:off|discount)\b", re.IGNORECASE)
_GENERIC_HUB_SLUGS = {"home", "login", "signin", "search", "catalog", "learning-catalog"}

# Signals affirmatively proving a zero-dollar waiver or 100% discount
ZERO_DOLLAR_SIGNALS = [
    "100% discount",
    "100% off",
    "100% free",
    "$0.00",
    "0.00 usd",
    "zero-dollar",
    "zero cost",
    "fee waiver",
    "free voucher",
    "free exam voucher",
    "scholarship",
    "challenge voucher",
    "no cost",
    "complimentary voucher",
    "waiver code",
    "sponsored seat",
]

# Strict confirmed zero-dollar checkout signals required to override paid catalog pricing
CONFIRMED_ZERO_DOLLAR_CART = ["$0.00", "0.00 usd", "100% discount", "100% off", "fee waiver", "waiver code"]

AFFIRMATIVE_OFFER_SIGNALS = [
    "free",
    "voucher",
    "scholarship",
    "challenge",
    "no cost",
    "waiver",
    "discount",
    "reward",
    "credits",
    "badge",
    "grant",
    "complimentary",
    "100%",
    "level up",
    "applied skills",
    "$0.00",
]

# Patterns indicating corporate enterprise marketing, sales-pitch, or lead-capture landing pages
MARKETING_LEAD_PATTERNS = [
    "speak to an ai expert",
    "speak to an expert",
    "talk to an expert",
    "speak to our experts",
    "speak to sales",
    "talk to sales",
    "contact sales",
    "connect with sales",
    "contact an expert",
    "request a demo",
    "request demo",
    "schedule a demo",
    "download whitepaper",
    "download datasheet",
    "idc marketscape",
    "gartner magic quadrant",
    "forrester wave",
    "see what analysts are saying",
    "contact us for enterprise pricing",
    "book a sales meeting",
]

# Signals indicating genuine actionable educational or certification fulfillment
ACTIONABLE_FULFILLMENT_SIGNALS = [
    "enroll",
    "enroll in path",
    "enroll for free",
    "start course",
    "start learning",
    "schedule exam",
    "schedule free exam",
    "book exam",
    "take assessment",
    "start assessment",
    "claim voucher",
    "apply voucher",
    "register for exam",
    "start lab",
    "launch lab",
    "take exam",
    "begin course",
    "view learning path",
    "mylearn",
    "course curriculum",
    "learning path",
    "exam details",
]

# Chromium launch arguments optimized for sandboxed headless execution
PLAYWRIGHT_LAUNCH_ARGS = [
    "--disable-gpu",
    "--disable-dev-shm-usage",
    "--dns-result-order=ipv4first",
    "--no-first-run",
    "--no-zygote",
]

# Allow images and webfonts so screenshots render faithfully; block only heavy audio/video media
BLOCKED_RESOURCE_TYPES = {"media"}

BLOCKED_URL_REGEX = re.compile(
    r"(analytics|googletagmanager|hotjar|segment|telemetry|doubleclick|clarity\.ms|facebook\.net|adservice)",
    re.IGNORECASE,
)


def is_silent_reroute(original_url: str, final_url: str) -> bool:
    """Detects silent bounces from a specific promo/exam URL to a generic root or catalog hub."""
    if not original_url or not final_url:
        return False
    orig_parsed = urlparse(original_url)
    final_parsed = urlparse(final_url)
    orig_parts = [p for p in orig_parsed.path.split("/") if p]
    final_parts = [p for p in final_parsed.path.split("/") if p]

    if (
        len(orig_parts) >= 2
        and len(final_parts) <= 1
        and any(kw in original_url.lower() for kw in ["promo", "challenge", "voucher", "free", "lift"])
    ):
        return True

    if len(orig_parts) >= 3 and len(final_parts) < len(orig_parts):
        final_tail = final_parts[-1].lower() if final_parts else ""
        orig_tail = orig_parts[-1].lower()
        if (len(final_parts) <= 1 or final_tail in _GENERIC_HUB_SLUGS) and orig_tail != final_tail:
            return True

    return False


def inspect_rendered_dom(
    rendered_text: str,
    rendered_title: str = "",
    final_url: str = "",
    original_url: str = "",
    interactive_elements: list[str] | None = None,
    credential_tier: str | None = None,
    policy_type: str | None = None,
    expected_quote: str = "",
) -> dict[str, Any]:
    """
    Analyzes dynamically rendered DOM text, page title, and URL navigation
    against five invariant categories:
    1. Capacity Limits / Cohort Saturation
    2. Expired Coupon / Promo Code
    3. Closed Registration / Campaign Concluded
    4. Soft 404 / Dead-End Redirection / Redundant Links
    5. Silent Reroute Detection
    """
    clean_text = rendered_text.lower()
    title_text = rendered_title.lower()
    combined_content = f"{title_text} {clean_text}"

    result = {
        "status": "Active",
        "reason": "DOM verified: Active opportunity rendered with valid credentials signals",
        "final_url": final_url or original_url,
        "is_capacity_reached": False,
        "is_coupon_expired": False,
        "is_campaign_closed": False,
        "is_dead_end": False,
        "is_redundant_link": False,
        "is_maintenance": False,
        "maintenance_detected": False,
        "is_paid_catalog": False,
        "paid_catalog_detected": False,
        "partial_discount_detected": False,
        "zero_dollar_confirmed": True,
        "matched_phrase": None,
        "category": "active",
    }

    # Empty text guard
    if not clean_text.strip():
        result["status"] = "Review Needed"
        result["reason"] = "DOM Render Invariant: Empty rendered DOM or failed client-side hydration"
        result["zero_dollar_confirmed"] = False
        result["category"] = "empty_dom"
        return result

    # 0. Maintenance & Downtime Detection Invariant (Evaluated first unless live expected_quote block is open)
    live_quote_open = False
    if expected_quote and expected_quote.strip():
        from src.evidence_check import extract_quote_context

        qctx = extract_quote_context(expected_quote, rendered_text, rendered_title)
        if qctx is not None:
            block_low = (qctx.get("matched_block") or qctx["snippet"]).lower()
            closure_in_block = any(
                p in block_low
                for p in (MAINTENANCE_PATTERNS + CAPACITY_PATTERNS + COUPON_EXPIRED_PATTERNS + REGISTRATION_CLOSED_PATTERNS)
            )
            if not closure_in_block:
                live_quote_open = True

    if not live_quote_open:
        for pat in MAINTENANCE_PATTERNS:
            if pat in combined_content:
                result["status"] = "Review Needed"
                result["reason"] = f"Maintenance Invariant: Portal currently down for maintenance ('{pat}')"
                result["is_maintenance"] = True
                result["maintenance_detected"] = True
                result["zero_dollar_confirmed"] = False
                result["matched_phrase"] = pat
                result["category"] = "maintenance"
                return result

    # 1. Soft 404 / Redundant Link / Dead-end Detection
    for pat in DEAD_END_PATTERNS:
        if pat in combined_content:
            is_redundant = any(rw in pat for rw in ["redundant", "link"])
            result["status"] = "Broken Link"
            result["reason"] = (
                f"DOM Redundant Link Invariant: Detected redundant or defunct link ('{pat}')"
                if is_redundant
                else f"DOM Dead-End: Detected soft-404 or access barrier in rendered DOM ('{pat}')"
            )
            result["is_dead_end"] = True
            result["is_redundant_link"] = is_redundant
            result["zero_dollar_confirmed"] = False
            result["matched_phrase"] = pat
            result["category"] = "redundant_link" if is_redundant else "dead_end"
            return result

    # 2. Capacity Reached / Cohort Full
    for pat in CAPACITY_PATTERNS:
        if pat in combined_content:
            result["status"] = "Registrations Closed"
            result["reason"] = f"Capacity Invariant: Cohort capacity limit reached ('{pat}')"
            result["is_capacity_reached"] = True
            result["zero_dollar_confirmed"] = False
            result["matched_phrase"] = pat
            result["category"] = "capacity_reached"
            return result

    # 3. Expired Coupon / Promo Code
    for pat in COUPON_EXPIRED_PATTERNS:
        if pat in combined_content:
            result["status"] = "Expired"
            result["reason"] = f"Coupon Invariant: Promo code expired or redemption limit hit ('{pat}')"
            result["is_coupon_expired"] = True
            result["zero_dollar_confirmed"] = False
            result["matched_phrase"] = pat
            result["category"] = "coupon_expired"
            return result

    # 4. Closed Registration / Campaign Concluded
    for pat in REGISTRATION_CLOSED_PATTERNS:
        if pat in combined_content:
            result["status"] = "Registrations Closed"
            result["reason"] = f"Closure Invariant: Campaign concluded or registrations closed ('{pat}')"
            result["is_campaign_closed"] = True
            result["zero_dollar_confirmed"] = False
            result["matched_phrase"] = pat
            result["category"] = "campaign_closed"
            return result

    # 5. Silent Reroute Detection in SPA Client Routing
    if is_silent_reroute(original_url, final_url):
        # A moved page does not say the offer ended; someone has to look for the new address.
        result["status"] = "Review Needed"
        result["reason"] = f"Silent Reroute: Navigated from deep promo to root ({final_url})"
        result["zero_dollar_confirmed"] = False
        result["matched_phrase"] = "silent_reroute_to_root"
        result["category"] = "silent_reroute"
        return result

    # 5b. Marketing Funnel & Sales Lead Trap Invariant
    has_marketing_lead = any(pat in combined_content for pat in MARKETING_LEAD_PATTERNS)
    if has_marketing_lead:
        has_actionable = any(sig in combined_content for sig in ACTIONABLE_FULFILLMENT_SIGNALS)
        if isinstance(interactive_elements, list):
            has_actionable = has_actionable or any(
                any(sig in el for sig in ACTIONABLE_FULFILLMENT_SIGNALS) for el in interactive_elements
            )
        if not has_actionable:
            matched_pat = next(pat for pat in MARKETING_LEAD_PATTERNS if pat in combined_content)
            result["status"] = "Review Needed"
            result["reason"] = (
                f"Marketing Funnel Invariant: Page is a corporate marketing/sales lead portal ('{matched_pat}') without actionable course enrollment or exam scheduling CTAs"
            )
            result["is_marketing_lead"] = True
            result["marketing_lead_detected"] = True
            result["zero_dollar_confirmed"] = False
            result["matched_phrase"] = matched_pat
            result["category"] = "marketing_lead"
            return result

    # 5c. Paid Catalog & Standard Fee Barrier Invariant (Evaluated before generic affirmative signals)
    has_signals = any(sig in combined_content for sig in AFFIRMATIVE_OFFER_SIGNALS)
    has_exam_waiver = any(pat.search(combined_content) for pat in PROCTORED_EXAM_OFFER_PATTERNS)
    has_paid_terms = any(re.search(pat, combined_content) for pat in PAID_CATALOG_PATTERNS)
    if not has_paid_terms and has_signals:
        has_paid_terms = bool(
            re.search(r"\b(?:exam|registration|certification|retake)\s+(?:fee|cost|price)\b[^.\n]{0,35}\$\s*\d+", combined_content)
        )
    has_confirmed_zero = any(sig in combined_content for sig in CONFIRMED_ZERO_DOLLAR_CART)
    has_checkout_action = bool(
        re.search(r"\b(?:add to cart|proceed to checkout|buy exam|purchase exam|enter credit card to purchase)\b", combined_content)
    )
    has_free_badge_copy = bool(
        re.search(
            r"\b(?:badges?\s+(?:are|is)\s+free|free\s+(?:on-demand\s+|self-paced\s+)?training|free\s+courses?|no-cost\s+subscription|completely\s+for\s+free|free\s+skills?\s+assessment)\b",
            combined_content,
        )
    )
    is_badge_with_contrast_faq = (
        (credential_tier == "skill_badge_lab" or policy_type == "free_unproctored_badge")
        and has_free_badge_copy
        and not has_checkout_action
    )
    if has_paid_terms and not has_confirmed_zero and not (has_exam_waiver and "100%" in combined_content) and not is_badge_with_contrast_faq:
        if policy_type == "partial_discount_copay" and has_exam_waiver:
            result["partial_discount_detected"] = True
            result["zero_dollar_confirmed"] = False
            result["category"] = "partial_discount_copay"
            result["reason"] = "Documented partial discount offer with candidate co-pay"
            return result
        result["status"] = "Review Needed"
        result["reason"] = (
            "Catalog Pricing Invariant: Detected standard paid catalog / exam fee pricing without affirmative zero-dollar waiver terms"
        )
        result["is_paid_catalog"] = True
        result["paid_catalog_detected"] = True
        result["zero_dollar_confirmed"] = False
        result["category"] = "paid_catalog"
        return result

    # 5d. Partial discount check (< 100% off / copay without full free waiver)
    partial_match = _PARTIAL_DISCOUNT_RE.search(combined_content)
    has_copay_word = bool(re.search(r"\bco-?pay\b|\bhalf\s+(?:off|price)\b|\bmaking\s+it\s+just\s+\$\s*\d+", combined_content))
    if (partial_match or has_copay_word) and not has_confirmed_zero and "100%" not in combined_content and "free exam" not in combined_content:
        result["partial_discount_detected"] = True
        result["zero_dollar_confirmed"] = False
        if policy_type == "partial_discount_copay":
            result["category"] = "partial_discount_copay"
            result["reason"] = "Documented partial discount offer with candidate co-pay"
            return result
        if credential_tier == "proctored_exam":
            result["status"] = "Review Needed"
            result["reason"] = "Partial Discount Invariant: Partial exam discount detected (not $0.00 free); requires policy review"
            result["category"] = "partial_discount"
            return result

    # 6. Title-only affirmative signal on unreadable body shell (e.g. NetAcad header+spinner with "Free" in <title>)
    clean_body = clean_text.strip()
    if has_signals and len(clean_body) < MIN_READABLE_CHARS and not any(sig in clean_body for sig in AFFIRMATIVE_OFFER_SIGNALS):
        result["status"] = "Review Needed"
        result["reason"] = (
            f"DOM Render Invariant: Rendered DOM unreadable (< {MIN_READABLE_CHARS} visible chars; spinner or unhydrated shell)"
        )
        result["zero_dollar_confirmed"] = False
        result["category"] = "unreadable_dom"
        return result

    # 6a. Check for affirmative signals in rendered text
    if not has_signals:
        result["status"] = "Review Needed"
        result["reason"] = "DOM Catalog Check: No active free voucher or waiver signal found in rendered DOM"
        result["zero_dollar_confirmed"] = False
        result["category"] = "no_offer_signal"
        return result

    # 6b. For proctored_exam offers, generic "free training/course" without exam-level waiver/discount is not Active $0
    # unless the recorded vendor wording, found on this page just now, itself names the exam as free
    # (Oracle MyLearn prints a bare "Free" label on the exam's own card).
    quote_low = (expected_quote or "").lower()
    quoted_free_exam = (
        live_quote_open
        and policy_type == "verified_100pct_free"
        and bool(re.search(r"\bexam\b", quote_low))
        and bool(re.search(r"\bfree\b", quote_low))
    )
    if credential_tier == "proctored_exam" and not has_exam_waiver and not quoted_free_exam:
        result["status"] = "Review Needed"
        result["reason"] = (
            "Training / Course Gate: Free training or badge signals found without proctored exam voucher, discount, or fee waiver"
        )
        result["zero_dollar_confirmed"] = False
        result["category"] = "training_only_no_exam_waiver"
        return result

    result["zero_dollar_confirmed"] = True
    return result


def evaluate_dual_gate(
    dom_status: str,
    has_zero_dollar: bool,
    screenshot_valid: bool,
    auth_score: int = 95,
    http_status: int = 200,
) -> tuple[str, str]:
    """
    Evaluates the page check gate:
    DOM check passed + affirmative terms + valid screenshot (>= 4KB non-blank PNG) + auth score >= 80.
    """
    if dom_status != "Active":
        return dom_status, "DOM failed affirmative check"
    if not has_zero_dollar:
        return "Review Needed", "DOM failed affirmative check: missing affirmative zero-dollar waiver"
    if auth_score < 80:
        return "Review Needed", f"Authenticity score below threshold ({auth_score}/100)"
    if not screenshot_valid:
        return (
            "Review Needed",
            "Visual Proof Gate Invariant: DOM confirmed offer, but visual screenshot proof is missing or invalid",
        )

    return (
        "Active",
        f"Page check passed: HTTP {http_status}, no closure notice found, screenshot captured",
    )


class HeadlessDOMInspector:
    """
    Persistent Headless Chromium Inspector.
    Shares a single browser process across multiple inspections for sub-second execution,
    spins up isolated BrowserContext instances, blocks heavy assets and trackers,
    captures hero viewport screenshots, and extracts rendered client-side DOM.
    """

    def __init__(self, headless: bool = True, timeout_ms: int = 15000):
        self.headless = headless
        self.timeout_ms = timeout_ms
        self._playwright = None
        self._browser = None
        self._routes: dict[str, Any] = {}

    def route(self, url_or_pattern: str, handler: Any):
        """Registers a route handler for request interception/mocking."""
        self._routes[url_or_pattern] = handler

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.close()

    def start(self):
        try:
            from playwright.sync_api import sync_playwright

            self._playwright = sync_playwright().start()
            self._browser = self._playwright.chromium.launch(headless=self.headless, args=PLAYWRIGHT_LAUNCH_ARGS)
            logger.info("Headless Chromium DOM Inspector initialized successfully.")
        except Exception as e:
            logger.warning(f"Could not initialize Playwright Chromium: {e}. Fallback to HTTP inspection active.")
            self._browser = None

    def close(self):
        if self._browser:
            try:
                self._browser.close()
            except Exception as close_err:
                logger.debug("Headless browser close notice: %s", close_err)
            self._browser = None
        if self._playwright:
            try:
                self._playwright.stop()
            except Exception as stop_err:
                logger.debug("Headless playwright stop notice: %s", stop_err)
            self._playwright = None

    @property
    def is_available(self) -> bool:
        return self._browser is not None

    def wait_for_hydration(self, page: Any, expected_quote: str = "", max_polls: int = 40, step_ms: int = 400) -> None:
        """Waits for Light + Shadow DOM text hydration and visible loading spinners to settle."""
        if not page or not hasattr(page, "evaluate"):
            return
        for _ in range(max_polls):
            try:
                status = page.evaluate(HYDRATION_STATUS_JS, expected_quote)
            except Exception:
                # The page may be reloading itself (Oracle MyLearn does this once). Wait and look again.
                try:
                    page.wait_for_timeout(step_ms)
                except Exception:
                    break
                continue
            if not isinstance(status, dict):
                break
            text_len = int(status.get("textLen") or 0)
            spinner = bool(status.get("spinnerVisible"))
            quote_found = bool(status.get("quoteFound"))
            if expected_quote and quote_found and not spinner:
                break
            if not expected_quote and text_len >= 250 and not spinner:
                break
            try:
                page.wait_for_timeout(step_ms)
            except Exception:
                break

    def scroll_to_evidence(
        self,
        page: Any,
        offer_id: str,
        offer: dict[str, Any] | None = None,
    ) -> bool:
        """
        Locates the exact quoted vendor sentence (or best matching offer terms block)
        in Light or Shadow DOM and centers it in the viewport prior to screenshot capture.
        """
        if not page or not hasattr(page, "evaluate"):
            return False

        try:
            payload = build_evidence_scroll_payload(offer_id, offer=offer)
            res = page.evaluate(SCROLL_TO_EVIDENCE_JS, payload)
            if isinstance(res, dict) and res.get("scrolled"):
                try:
                    page.wait_for_timeout(200)
                except Exception:
                    pass
                logger.info(
                    f"Anchored viewport to evidence for {offer_id} "
                    f"(exact={res.get('exactQuote')}, score={res.get('score')}): {res.get('textSnippet')!r}"
                )
                return True
        except Exception as e:
            logger.debug(f"Evidence scroll attempt notice for {offer_id}: {e}")
        return False

    def capture_screenshot(
        self,
        page,
        offer_id: str,
        old_status: str = "Active",
        new_status: str = "Active",
        offer: dict[str, Any] | None = None,
        **kwargs: Any,
    ) -> tuple[bool, str]:
        """
        Captures 1280x800 viewport screenshot into docs/screenshots/<offer_id>.png.
        Reuses recent captures (< 7d) only when status and source URL match; otherwise refreshes.
        Asserts PNG magic bytes, minimum file size >= 4096 bytes, and non-blank content.
        """
        if not offer_id:
            return False, ""
        screenshots_dir = Path(__file__).resolve().parent.parent / "docs" / "screenshots"
        screenshots_dir.mkdir(parents=True, exist_ok=True)
        target_path = screenshots_dir / f"{offer_id}.png"
        rel_path = f"docs/screenshots/{offer_id}.png"

        current_page_url = str(kwargs.get("source_url") or getattr(page, "url", "") or "").strip().rstrip("/")
        recorded_url = _read_capture_url(target_path) if target_path.exists() else ""
        url_matches = bool(recorded_url and (not current_page_url or recorded_url == current_page_url))

        if (
            old_status == new_status
            and url_matches
            and _capture_age_days(target_path) < SCREENSHOT_MAX_AGE_DAYS
            and not is_blank_or_invalid_png(target_path)
        ):
            return True, rel_path

        temp_path = target_path.with_suffix(".tmp.png")
        try:
            _, ev_quote = get_evidence_target(offer or kwargs.get("offer"))
            self.wait_for_hydration(page, expected_quote=ev_quote)

            # Anti-404 / error-page protection: never capture a 404 or access denied page
            try:
                page_title = page.title() or ""
                body_sample = page.evaluate("() => document.body ? document.body.innerText.slice(0, 500) : ''")
                if not isinstance(body_sample, str):
                    body_sample = ""
                if (
                    "404" in page_title
                    or "page not found" in page_title.lower()
                    or "access denied" in page_title.lower()
                    or "404 - not found" in body_sample.lower()
                    or "page could not be found" in body_sample.lower()
                ):
                    logger.warning(f"Aborting screenshot for {offer_id}: page is a 404 or error page ('{page_title}')")
                    if target_path.exists() and not is_blank_or_invalid_png(target_path):
                        return True, rel_path
                    return False, ""
            except Exception as err_check:
                logger.debug("Error page detection notice: %s", err_check)

            try:
                page.evaluate(COOKIE_DISMISS_JS)
                page.wait_for_timeout(150)
            except Exception:
                pass

            # Anchor viewport to quoted vendor terms (or best offer block) before capture
            try:
                self.scroll_to_evidence(page, offer_id, offer=offer or kwargs.get("offer"))
            except Exception as scroll_err:
                logger.debug("Evidence scroll notice for %s: %s", offer_id, scroll_err)

            # Hide fixed banners/popups and unstick top headers right before capture
            try:
                page.evaluate(OVERLAY_SUPPRESS_FOR_SCREENSHOT_JS)
                page.wait_for_timeout(150)
            except Exception:
                pass

            screenshot_bytes = page.screenshot(path=str(temp_path), full_page=False)
            if (not screenshot_bytes or not isinstance(screenshot_bytes, bytes)) and temp_path.exists():
                screenshot_bytes = temp_path.read_bytes()

            if temp_path.exists() and not is_blank_or_invalid_png(temp_path):
                new_size = temp_path.stat().st_size
                if (
                    target_path.exists()
                    and not is_blank_or_invalid_png(target_path)
                    and target_path.stat().st_size >= 30000
                    and new_size < 18000
                ):
                    logger.info(
                        f"Preserving existing substantive screenshot for {offer_id} ({target_path.stat().st_size} bytes vs {new_size} bytes)"
                    )
                    temp_path.unlink(missing_ok=True)
                    return True, rel_path

                _store_with_capture_date(temp_path, target_path, source_url=current_page_url)
                return True, rel_path
            if temp_path.exists():
                temp_path.unlink(missing_ok=True)
            if target_path.exists() and not is_blank_or_invalid_png(target_path):
                return True, rel_path
            return False, rel_path
        except Exception as e:
            if temp_path.exists():
                try:
                    temp_path.unlink()
                except OSError as unlink_err:
                    logger.debug("Temp path unlink notice: %s", unlink_err)
            logger.warning(f"Failed to capture screenshot for {offer_id}: {e}")
            if target_path.exists() and not is_blank_or_invalid_png(target_path):
                return True, rel_path
            return False, rel_path

    def inspect_url(self, url: str, offer: dict[str, Any] | None = None) -> tuple[str, str, str, dict[str, Any]]:
        """
        Navigates to URL in an isolated context, awaits DOM hydration,
        analyzes rendered DOM invariants and full redirect chain,
        and captures visual screenshot proof anchored to quoted evidence.
        Returns: (status, reason, final_canonical_url, auth_result)
        """
        # Enforce strict HTTPS URL requirement for all browser navigation (VULN-02 Defense)
        if not url or not isinstance(url, str) or not url.strip().lower().startswith("https://"):
            logger.warning(f"Rejected non-HTTPS or file URL for browser inspection: {url}")
            return (
                "Review Needed",
                f"Security Alert: Insecure or forbidden URL scheme (strictly https:// required): {url}",
                url or "",
                {
                    "is_authentic_vendor": False,
                    "authenticity_score": 0,
                    "verdict": "SUSPICIOUS_UNTRUSTED",
                    "summary": "Non-HTTPS or file scheme rejected by security policy",
                    "domain_verified": False,
                    "ssl_verified": False,
                },
            )

        if offer is None:
            offer = {"url": url}
        else:
            offer["url"] = url

        # 1. Pre-inspection authenticity gate
        pre_auth = audit_offer_authenticity(offer)
        if pre_auth.get("verdict") in ["DECEPTIVE_SCAM", "SUSPICIOUS_UNTRUSTED"]:
            return "Review Needed", f"Security Alert: Domain authenticity failed ({pre_auth['summary']})", url, pre_auth

        if not self._browser:
            from src.inspector import inspect_url_with_retry

            return inspect_url_with_retry(url, offer=offer)

        context = None
        offer_id = offer.get("id", "")
        screenshots_dir = Path(__file__).resolve().parent.parent / "docs" / "screenshots"
        screenshots_dir.mkdir(parents=True, exist_ok=True)
        screenshot_ok = False
        screenshot_path = f"docs/screenshots/{offer_id}.png" if offer_id else ""
        ev_url, ev_quote = get_evidence_target(offer)
        policy_note = offer.get("policy_note") if isinstance(offer.get("policy_note"), dict) else {}
        policy_type = policy_note.get("policy_type")

        try:
            context = self._browser.new_context(
                viewport={"width": 1280, "height": 800},
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
            )
            page = context.new_page()

            # Route blocking: abort analytics trackers and heavy media
            def handle_route(route):
                try:
                    req = route.request
                    if req.resource_type in BLOCKED_RESOURCE_TYPES or BLOCKED_URL_REGEX.search(req.url):
                        route.abort()
                    else:
                        route.continue_()
                except Exception as route_err:
                    logger.debug("Route continue notice: %s", route_err)

            page.route("**/*", handle_route)

            # Apply any registered route handlers (e.g. for offline testing or route interception)
            for pattern, handler in self._routes.items():
                page.route(pattern, handler)

            nav_target = url
            if offer:
                nav_target = offer.get("direct_verified_url") or offer.get("verified_vendor_url") or url
            redirect_chain = [nav_target]
            rendered_title = ""
            rendered_text = ""
            final_url = nav_target
            http_status = 200

            try:
                response = page.goto(nav_target, wait_until="domcontentloaded", timeout=self.timeout_ms)
                http_status = response.status if response else 200
                final_url = page.url or nav_target
                redirect_chain = extract_playwright_redirect_chain(response, nav_target, final_url)

                try:
                    page.wait_for_load_state("networkidle", timeout=2500)
                except Exception as load_err:
                    logger.debug("Load state wait notice: %s", load_err)
                self.wait_for_hydration(page, expected_quote=ev_quote if ev_url.rstrip("/") == final_url.rstrip("/") else "")
                try:
                    page.evaluate(COOKIE_DISMISS_JS)
                    page.wait_for_timeout(150)
                except Exception:
                    pass
                rendered_title = page.title() or ""
                rendered_text = page.evaluate(SHADOW_DOM_TEXT_JS) or ""
                if not isinstance(rendered_text, str):
                    rendered_text = ""
            except Exception as nav_err:
                logger.info(f"Playwright direct navigation failed for {url} ({nav_err}). Attempting HTTPX fallback...")
                import httpx

                try:
                    from src.inspector import BROWSER_HEADERS

                    with httpx.Client(headers=BROWSER_HEADERS, timeout=12.0, follow_redirects=True) as client:
                        resp = client.get(url)
                        http_status = resp.status_code
                        final_url = str(resp.url)
                        redirect_chain = [str(r.url) for r in resp.history] + [final_url]
                        page.set_content(resp.text, wait_until="domcontentloaded")
                        try:
                            page.wait_for_load_state("networkidle", timeout=1500)
                        except Exception as idle_err:
                            logger.debug("Network idle wait notice: %s", idle_err)
                        rendered_title = page.title() or ""
                        rendered_text = page.evaluate(SHADOW_DOM_TEXT_JS) or ""
                except Exception as fb_err:
                    logger.warning(f"Both direct navigation and HTTPX fallback failed for {url}: {fb_err}")
                    rendered_title = ""
                    rendered_text = ""
                    final_url = url
                    http_status = 500

            # Extract interactive elements BEFORE any screenshot DOM styling
            interactive_ctas = []
            try:
                raw_ctas = page.evaluate("""() => {
                    const ctas = [];
                    document.querySelectorAll('button, a, [role="button"], input[type="submit"]').forEach(el => {
                        const txt = (el.innerText || el.textContent || el.value || '').trim().toLowerCase();
                        if (txt.length > 2 && txt.length < 80) ctas.push(txt);
                    });
                    return ctas;
                }""")
                if isinstance(raw_ctas, list):
                    interactive_ctas = raw_ctas
            except Exception:
                interactive_ctas = []

            # Analyze rendered DOM
            dom_eval = inspect_rendered_dom(
                rendered_text=rendered_text,
                rendered_title=rendered_title,
                final_url=final_url,
                original_url=url,
                interactive_elements=interactive_ctas,
                credential_tier=offer.get("credential_tier"),
                policy_type=policy_type,
            )

            # Authenticity verification on rendered DOM
            auth_result = audit_offer_authenticity(offer=offer, body_text=rendered_text, redirect_chain=redirect_chain)
            auth_score = auth_result.get("authenticity_score", 90)

            # Check HTTP status codes
            if http_status in [404, 410]:
                status = "Broken Link"
                reason = f"HTTP {http_status} Page Not Found"
            elif http_status >= 500:
                status = "Server Error"
                reason = f"HTTP {http_status} Host Down"
            elif http_status == 429:
                status = "Review Needed"
                reason = f"Rate Limit Invariant: HTTP {http_status} Too Many Requests / Bot Protection"
            elif http_status in [401, 403]:
                if dom_eval["status"] != "Active":
                    status = dom_eval["status"]
                    reason = dom_eval["reason"]
                else:
                    status = "Review Needed"
                    reason = f"Restricted Gateway: HTTP {http_status} encountered without verified promotional terms"
            else:
                status = dom_eval["status"]
                reason = dom_eval["reason"]

            maintenance_detected = dom_eval.get("maintenance_detected", False)
            paid_catalog_detected = dom_eval.get("paid_catalog_detected", False)
            zero_dollar_confirmed = dom_eval.get("zero_dollar_confirmed", True)
            old_st = offer.get("status", "Active") if offer else "Active"

            # Capture visual screenshot proof AFTER evaluating DOM status
            capture_url = final_url
            if offer_id and status not in ("Broken Link", "Server Error"):
                target_capture_page = page
                ev_page = None
                try:
                    if (
                        ev_url
                        and ev_url.startswith("https://")
                        and ev_url.rstrip("/") != final_url.rstrip("/")
                        and check_domain_authenticity(ev_url, offer.get("platform", ""))[0]
                    ):
                        ev_page = context.new_page()
                        ev_resp = ev_page.goto(ev_url, wait_until="domcontentloaded", timeout=self.timeout_ms)
                        if not ev_resp or ev_resp.status < 400:
                            try:
                                ev_page.wait_for_load_state("networkidle", timeout=2500)
                            except Exception:
                                pass
                            self.wait_for_hydration(ev_page, expected_quote=ev_quote)
                            target_capture_page = ev_page
                            capture_url = ev_page.url or ev_url
                    screenshot_ok, screenshot_path = self.capture_screenshot(
                        target_capture_page,
                        offer_id,
                        old_status=old_st,
                        new_status=status,
                        offer=offer,
                        source_url=capture_url,
                    )
                except Exception as sc_err:
                    logger.debug("Screenshot capture notice for %s: %s", offer_id, sc_err)
                finally:
                    if ev_page is not None:
                        try:
                            ev_page.close()
                        except Exception:
                            pass

            if status == "Active":
                if not auth_result.get("is_authentic_vendor", True) or auth_score < 80:
                    status = "Review Needed"
                    reason = f"Authenticity Check Failed: {auth_result.get('summary', 'Score below threshold')}"
                elif (
                    (not zero_dollar_confirmed and policy_type != "partial_discount_copay")
                    or maintenance_detected
                    or paid_catalog_detected
                ):
                    status = "Review Needed"
                    reason = dom_eval.get("reason", "DOM failed zero-dollar confirmation")
                elif offer_id and not screenshot_ok:
                    status = "Review Needed"
                    reason = "Visual Proof Gate Invariant: DOM confirmed offer, but visual screenshot proof is missing or invalid"
                else:
                    reason = f"Page check passed: HTTP {http_status}, no closure notice found, screenshot captured"

            if status != "Active" or policy_type == "partial_discount_copay":
                zero_dollar_confirmed = False

            # Populate visual_proof metadata on offer
            if offer is not None:
                target_file = screenshots_dir / f"{offer_id}.png" if offer_id else None
                has_valid_capture = bool(target_file and not is_blank_or_invalid_png(target_file))
                if status in ["Broken Link", "Server Error"]:
                    proof_status = "failed"
                elif has_valid_capture:
                    proof_status = "verified"
                else:
                    proof_status = "missing"

                stored_path = screenshot_path if proof_status == "verified" else None
                offer["visual_proof"] = {
                    "screenshot_path": stored_path,
                    "screenshot_url": stored_path,
                    "captured_url": (_read_capture_url(target_file) if has_valid_capture else None) or capture_url,
                    "captured_at": datetime.now(UTC).isoformat(),
                    "status": proof_status,
                    "zero_dollar_confirmed": zero_dollar_confirmed,
                    "maintenance_detected": maintenance_detected,
                    "paid_catalog_detected": paid_catalog_detected,
                }
                if offer_id:
                    offer["screenshot_path"] = stored_path

            return status, reason, final_url, auth_result

        except Exception as e:
            logger.warning(f"Playwright navigation error for {url}: {e}. Falling back to HTTP inspection.")
            from src.inspector import inspect_url_with_retry

            return inspect_url_with_retry(url, offer=offer)

        finally:
            if context:
                try:
                    context.close()
                except Exception as ctx_err:
                    logger.debug("Context close notice: %s", ctx_err)


def inspect_url_with_playwright(
    url: str, offer: dict[str, Any] | None = None, timeout_ms: int = 15000
) -> tuple[str, str, str, dict[str, Any]]:
    """
    Convenience one-shot inspection function utilizing headless Playwright.
    Launches a dedicated inspector instance and safely evaluates the target URL.
    """
    with HeadlessDOMInspector(headless=True, timeout_ms=timeout_ms) as inspector:
        return inspector.inspect_url(url, offer=offer)


# Class alias for DOMInspector
DOMInspector = HeadlessDOMInspector
