"""CAPTCHA detection provider (reCAPTCHA, hCaptcha, FunCaptcha, GeeTest)."""

import re
from typing import Dict, List, Optional

from detect_vendor.types import ChallengeType, DetectionResult, no_challenge
from detect_vendor.providers.base import BaseProvider

# Structural captcha — must appear in a DOM/script attribute context.
# "captcha" as a bare word in article text is NOT a challenge signal.
_CAPTCHA_STRUCTURAL_RE: re.Pattern = re.compile(
    r'(class|id|src|action|data-\w+)=["\'][^"\']*captcha'
)

# Captcha injected via inline <script> blocks.
# Exclude <script type="application/ld+json"> blocks — structured data
# (e.g. FAQ schema, Article schema) legitimately discusses captcha as a
# concept and should NOT trigger challenge detection.
# Use (?:(?!</script>)[\s\S])*? instead of [^<]* so that script bodies
# containing comparison operators (e.g. `x < captchaThreshold`) or
# HTML entities still match, while the lookahead prevents crossing into
# subsequent tags.
#
# The tail requires an actual invocation/render context rather than a bare
# "captcha" substring. A bare substring match fires on unrelated compound
# identifiers with no regex word boundary between fused camelCase words —
# e.g. a disabled feature flag `"internationalCaptcha":"0"` or
# `captchaEnabled:false` — which are never a real challenge signal.
# Recognized invocation contexts:
#   - grecaptcha.execute(...) / hcaptcha.render(...) — known SDK calls
#   - new FooCaptcha(...) / new window.captcha.SDK(...) — constructor calls
#   - data-sitekey — CAPTCHA widget attribute, sometimes emitted via JS
#   - captchaFoo.render(...)/.execute(...)/.init(...)/.show(...)/.reset(...)/
#     .open(...)/.display(...)/.create(...)/.load(...) — widget method
#     calls, anchored with \b since "captcha..." genuinely starts the token
#     here. The method-name list covers common CAPTCHA widget lifecycle
#     verbs across vendor SDKs — the word boundary is on "captcha", not on
#     the method name, so broadening this list does not widen the match to
#     non-captcha identifiers.
#
# The invocation alternation is wrapped in a named group ("invocation") so
# its match position can be recovered by the caller — this is what lets
# detect() filter out candidates that sit inside a JS comment without
# touching the alternation's matching semantics. Do not remove the name
# when extending the method whitelist — the finditer()/comment-filter loop
# in detect() depends on it.
#
# Split into two patterns so detect() can enumerate every invocation
# candidate *within* a script block, not just the first one found by
# re-anchoring on the next `<script...>` tag:
#   - _CAPTCHA_SCRIPT_BLOCK_RE finds each non-ld+json <script>...</script>
#     block (tag open through matching close tag).
#   - _CAPTCHA_INVOCATION_RE finds every invocation-shaped candidate within
#     a given block's body via finditer(), so a commented-out decoy
#     followed by a live call in the *same* script block no longer causes
#     the live call to be skipped.
#
# The closing `</script>` is optional — `(?:</script>|\Z)` also matches at
# end-of-string. The pre-split combined pattern never required a close
# tag, so requiring one here would have silently regressed detection on
# truncated or malformed responses (an unclosed `<script>` from a cut-off
# HTTP body, chunked-transfer truncation, or hand-broken markup) — exactly
# the kind of adversarial/edge response an anti-bot page may emit. The
# `(?!</script>)` guard in the body still stops it at the first real close
# tag, so multi-block enumeration is unaffected.
_CAPTCHA_SCRIPT_BLOCK_RE: re.Pattern = re.compile(
    r'<script(?![^>]*type=["\']application/ld\+json)[^>]*>'
    r"(?P<body>(?:(?!</script>)[\s\S])*)(?:</script>|\Z)",
    re.IGNORECASE,
)

_CAPTCHA_INVOCATION_RE: re.Pattern = re.compile(
    r"(?P<invocation>grecaptcha\s*\.\s*execute|hcaptcha\s*\.\s*render"
    r"|new\s+[\w.]*captcha[\w.]*\s*\(|data-sitekey"
    r"|\bcaptcha\w*\s*\.\s*(?:render|execute|init|show|reset|open|display|create|load)\s*\()",
    re.IGNORECASE,
)

# Bound on how far back _invocation_is_commented_out() scans to find a
# preceding "//" or an unterminated "/*". Keeping this fixed-size (rather
# than scanning back to the start of the script body) caps the per-candidate
# cost at O(1) regardless of document size — a crafted document with many
# fake invocation-shaped candidates therefore cannot drive the comment
# filter to O(n*k) cumulative cost. This preserves linear-time scanning
# behavior on large adversarial bodies. Real-world comments sit within a
# few lines of the code they annotate, so this window has no practical
# effect on detection accuracy.
#
# Window-boundary parity: the scanner always initializes its state as
# "normal" (no open string/comment) at ``window_start``. That assumption
# only holds if ``window_start`` is a true JS-parse sync point — nothing
# before it in the scanned range can leave a string/comment open across the
# boundary. The start of a <script> block's body IS such a sync point (no
# open string or comment in valid HTML/JS carries across a <script> tag
# boundary), so detect() passes it in as ``search_floor`` and the window is
# clamped to never start earlier than that. This fixes the common case
# (block body shorter than the window) where the naive ``max(0, ...)`` clamp
# could otherwise let the window start mid-string inside *preceding* markup
# or a prior script block, misreading the true close-quote as an open-quote
# and flipping string-vs-code parity for the rest of the scan.
#
# It does NOT fix the residual case of a *single* script block longer than
# the window that itself contains a >2048-char string literal opened before
# the window start: the clamp only ever narrows the window forward to
# ``search_floor``, it cannot re-derive string state further back without
# an unbounded scan. In that residual case, a fake `/*`-shaped sequence
# embedded in the pre-window portion of the string can still be misread as
# opening a real block comment. This is the same bounded-window-vs-accuracy
# trade-off already accepted for the comment scan itself — fully closing it
# would require scanning back to a true sync point with no upper bound,
# defeating the O(1)-per-candidate guarantee this window exists to provide.
# Real-world CAPTCHA loader snippets are short, so this has no practical
# effect on detection accuracy; it is deliberately left as documented,
# accepted behavior rather than solved with a backtracking/unbounded scan.
_COMMENT_LOOKBACK_WINDOW: int = 2048


def _invocation_is_commented_out(
    html: str, invocation_start: int, search_floor: int = 0
) -> bool:
    """Best-effort heuristic: True if the CAPTCHA invocation candidate at
    ``invocation_start`` in ``html`` sits inside a JS ``//`` line comment or
    an unterminated ``/* ... */`` block comment.

    ``search_floor`` is the absolute offset of the nearest known JS-parse
    sync point at or before ``invocation_start`` — callers should pass the
    start of the enclosing <script> block's body when known, since no open
    string/comment can carry across a <script> tag boundary. The scan
    window is clamped to never start earlier than this floor, so the
    "assume normal state at window_start" heuristic below only ever applies
    at a position that is actually guaranteed to be in normal state (or, if
    the block itself is longer than the window, at least never further back
    than a true sync point). Defaults to 0 (the start of the whole
    document) for backward compatibility. Callers must not pass a
    ``search_floor`` greater than ``invocation_start``: the current sole
    caller (``detect()``) structurally guarantees this, but if it were ever
    violated, ``window_start`` would exceed ``invocation_start``, the
    scanned slice would be empty, and the function would fail open —
    returning ``False`` (treated as a live, not-commented-out invocation).
    That is the safe direction for a detector (risks a false positive, not
    a false negative that lets a real challenge through undetected), but it
    is not intentional behavior to rely on.

    This is a single forward pass over a fixed-size lookback window (no
    regex), so it stays bounded by ``_COMMENT_LOOKBACK_WINDOW`` per call and
    cannot introduce backtracking blowup. It is not a full JS tokenizer, but
    it does track string-literal state (single/double/backtick quotes, with
    backslash-escape handling) so that a "//" or "/*" occurring inside a
    string literal (e.g. ``"note: use // separators"``) is correctly
    treated as ordinary text rather than misread as a comment marker — a
    naive plain-string-scan implementation has this gap, which could cause
    a genuine CAPTCHA invocation adjacent to such a string to be
    misclassified as commented-out (a false negative that lets a real
    challenge page through undetected). The old ``://`` URL-scheme special
    case is subsumed by proper string tracking, since URLs in real markup
    sit inside quoted strings.

    Backtick (template-literal) strings get one further layer: a
    ``${...}`` interpolation hole inside a template literal is *live JS
    code*, not string content — it can itself contain comments, nested
    quoted/backtick strings (including further nested ``${...}`` holes),
    and object-literal ``{}`` braces. A single ``in_string`` flag cannot
    represent "inside a template literal, but currently inside its code
    hole", so string/template context is modeled as a bounded stack of
    frames instead:

    - ``("'",)`` / ``('"',)`` — a simple quoted string (unnested, same
      behavior as before: backslash-escapes, terminates on match or on an
      unescaped newline).
    - ``("`", brace_depth)`` — a backtick template literal. ``brace_depth
      == 0`` means we're scanning literal template text; ``brace_depth >
      0`` means we're inside an active ``${...}`` hole, and the depth
      counts unmatched ``{`` seen since the hole opened (so a nested
      object literal like ``${ {a: 1} }`` doesn't prematurely close the
      hole on its inner ``}``).

    Whenever the top of the stack is *not* a template literal in hole-mode
    (i.e. the stack is empty — top-level code — or the top frame is a
    backtick frame with ``brace_depth > 0``), the scanner is in "code
    mode": comment markers and new quote/backtick opens are recognized.
    Entering a new quote/backtick pushes a new frame, so nesting (including
    nested template literals — a backtick encountered while already inside
    a ``${...}`` hole just pushes another template frame) falls out of the
    model for free rather than needing a special case. Stack depth is
    inherently bounded by ``_COMMENT_LOOKBACK_WINDOW`` (at most one push per
    scanned character), so this remains a single forward pass with no
    unbounded growth and no regex.
    """
    window_start = max(0, search_floor, invocation_start - _COMMENT_LOOKBACK_WINDOW)
    prefix = html[window_start:invocation_start]

    # Stack of enclosing string/template-literal frames. Empty == top-level
    # code. See the docstring above for frame shapes.
    stack: list = []
    in_block_comment = False
    in_line_comment = False
    i = 0
    length = len(prefix)
    while i < length:
        ch = prefix[i]

        if in_line_comment:
            if ch == "\n":
                in_line_comment = False
            i += 1
            continue

        if in_block_comment:
            if ch == "*" and i + 1 < length and prefix[i + 1] == "/":
                in_block_comment = False
                i += 2
                continue
            i += 1
            continue

        # In string/template-text mode? (top frame is a simple quote, or a
        # backtick frame with brace_depth == 0 — i.e. NOT inside a ${} hole)
        if stack and not (stack[-1][0] == "`" and stack[-1][1] > 0):
            quote = stack[-1][0]
            if ch == "\\":
                i += 2  # skip escaped char (handles \" \\ \${ etc.)
                continue
            if quote == "`":
                if ch == "`":
                    stack.pop()
                elif ch == "$" and i + 1 < length and prefix[i + 1] == "{":
                    # Enter the ${...} expression hole: this frame now
                    # represents "live code" until its matching '}'.
                    stack[-1] = ("`", 1)
                    i += 2
                    continue
                # Template-literal text is multiline by design — a bare
                # newline does not terminate it (unlike '/").
                i += 1
                continue
            # Simple single/double-quoted string.
            if ch == quote:
                stack.pop()
            elif ch == "\n":
                # Unterminated single/double-quoted string ends at newline —
                # real JS would be a SyntaxError here, so stop treating the
                # rest of the line as string content.
                stack.pop()
            i += 1
            continue

        # Code mode: either top-level (stack empty) or inside an active
        # ${...} hole (top frame is ("`", brace_depth > 0)).
        if stack and stack[-1][0] == "`" and stack[-1][1] > 0:
            depth = stack[-1][1]
            if ch == "{":
                stack[-1] = ("`", depth + 1)
                i += 1
                continue
            if ch == "}":
                depth -= 1
                # depth == 0 closes the hole and returns to template text;
                # depth > 0 is a nested object-literal brace closing.
                stack[-1] = ("`", depth)
                i += 1
                continue

        if ch in ("'", '"'):
            stack.append((ch,))
            i += 1
            continue
        if ch == "`":
            stack.append(("`", 0))
            i += 1
            continue
        if ch == "/" and i + 1 < length and prefix[i + 1] == "*":
            in_block_comment = True
            i += 2
            continue
        if ch == "/" and i + 1 < length and prefix[i + 1] == "/":
            in_line_comment = True
            i += 2
            continue
        i += 1

    return in_block_comment or in_line_comment


class CaptchaProvider(BaseProvider):
    """Detects various CAPTCHA challenges.

    Handles:
    - reCAPTCHA (v2, v3, Enterprise)
    - hCaptcha
    - FunCaptcha/Arkose Labs
    - GeeTest
    - Generic CAPTCHAs
    """

    # reCAPTCHA patterns
    RECAPTCHA_PATTERNS: List[re.Pattern] = [
        re.compile(r"google\.com/recaptcha", re.IGNORECASE),
        re.compile(r"g-recaptcha", re.IGNORECASE),
        re.compile(r"grecaptcha", re.IGNORECASE),
        re.compile(r"data-sitekey", re.IGNORECASE),
        re.compile(r"recaptcha/api", re.IGNORECASE),
        re.compile(r"recaptcha/enterprise", re.IGNORECASE),
    ]

    # hCaptcha patterns
    HCAPTCHA_PATTERNS: List[re.Pattern] = [
        re.compile(r"hcaptcha\.com", re.IGNORECASE),
        re.compile(r"h-captcha", re.IGNORECASE),
        re.compile(r"data-hcaptcha-sitekey", re.IGNORECASE),
        re.compile(r"hcaptcha\.html", re.IGNORECASE),
    ]

    # FunCaptcha/Arkose Labs patterns
    FUNCAPTCHA_PATTERNS: List[re.Pattern] = [
        re.compile(r"funcaptcha", re.IGNORECASE),
        re.compile(r"arkoselabs", re.IGNORECASE),
        re.compile(r"arkose", re.IGNORECASE),
        re.compile(r"fc-token", re.IGNORECASE),
        re.compile(r"enforcement\.(arkoselabs|arkose)", re.IGNORECASE),
        re.compile(r"client-api\.arkoselabs", re.IGNORECASE),
    ]

    # GeeTest patterns
    GEETEST_PATTERNS: List[re.Pattern] = [
        re.compile(r"geetest", re.IGNORECASE),
        re.compile(r"gt_lib", re.IGNORECASE),
        re.compile(r"initGeetest", re.IGNORECASE),
        re.compile(r"geetest\.com", re.IGNORECASE),
    ]

    def __init__(self):
        super().__init__(name="captcha", priority=60)

    # Minimum content size below which the 200-OK passive-embed guard is skipped.
    # Pages smaller than this threshold may be genuine challenge interstitials that
    # happen to return 200 (e.g. certain robot-check pages, Arkose challenge frames).
    # 10 KB is the practical floor for a content-rich page — challenge pages that
    # slip through to here are almost always <5 KB.
    PASSIVE_EMBED_MIN_SIZE: int = 10_240

    def detect(
        self,
        html: str,
        status_code: int,
        headers: Dict[str, str],
        url: Optional[str] = None,
    ) -> DetectionResult:
        """Detect CAPTCHA challenges."""
        # FunCaptcha and GeeTest are always deployed as active blocking challenges
        # — they are never passively embedded as anti-fraud analytics. Check them
        # unconditionally before the passive-embed guard below.

        # Check FunCaptcha first (most specific)
        pattern = self._check_patterns(html, self.FUNCAPTCHA_PATTERNS)
        if pattern:
            return self._make_result(
                ChallengeType.FUNCAPTCHA,
                confidence=0.95,
                pattern=pattern,
                captcha_type="funcaptcha",
            )

        # Check GeeTest
        pattern = self._check_patterns(html, self.GEETEST_PATTERNS)
        if pattern:
            return self._make_result(
                ChallengeType.GEETEST,
                confidence=0.9,
                pattern=pattern,
                captcha_type="geetest",
            )

        # Passive-embed guard for reCAPTCHA and hCaptcha.
        #
        # reCAPTCHA V3 and invisible reCAPTCHA are routinely embedded as passive
        # anti-fraud analytics on real content pages (news sites, e-commerce, etc.).
        # These pages return HTTP 200 with >10 KB of real content — the reCAPTCHA
        # script is loaded silently in the background and never presents a challenge
        # to the user. Detecting them as RECAPTCHA would produce noisy false positives.
        #
        # The same passive-embed pattern applies to hCaptcha on some publisher sites.
        #
        # Guard: if the response is HTTP 200 AND the body is larger than
        # PASSIVE_EMBED_MIN_SIZE (10 KB), skip reCAPTCHA/hCaptcha detection entirely.
        # Real challenge pages are almost always <5 KB and/or return non-200 status.
        # FunCaptcha and GeeTest are excluded from this guard — they are always
        # deployed as active blocking challenges, never as passive analytics.
        _is_large_200 = status_code == 200 and len(html) > self.PASSIVE_EMBED_MIN_SIZE

        # Check reCAPTCHA
        if not _is_large_200:
            pattern = self._check_patterns(html, self.RECAPTCHA_PATTERNS)
            if pattern:
                return self._make_result(
                    ChallengeType.RECAPTCHA,
                    confidence=0.9,
                    pattern=pattern,
                    captcha_type="recaptcha",
                )

        # Check hCaptcha
        if not _is_large_200:
            pattern = self._check_patterns(html, self.HCAPTCHA_PATTERNS)
            if pattern:
                return self._make_result(
                    ChallengeType.HCAPTCHA,
                    confidence=0.9,
                    pattern=pattern,
                    captcha_type="hcaptcha",
                )

        # Generic CAPTCHA in structural context (not just the word in text).
        # "captcha" as a bare word in article text is NOT a challenge signal —
        # it must appear in a DOM/script context (class, id, src, form action,
        # or inline script content).
        #
        # Guarded by the same passive-embed check as reCAPTCHA/hCaptcha above
        # — without this guard, a large real content page (e.g. a long-form
        # article) with an incidental "...captcha..." DOM attribute would
        # still be misclassified as a genuine challenge even though the
        # specific reCAPTCHA/hCaptcha vendor checks were skipped.
        if not _is_large_200:
            captcha_structural = _CAPTCHA_STRUCTURAL_RE.search(html)
            if captcha_structural:
                return self._make_result(
                    ChallengeType.CAPTCHA_GENERIC,
                    confidence=0.7,
                    captcha_type="unknown",
                )

        # Also catch CAPTCHAs injected via inline <script> blocks — e.g.
        # `captchaWidget.render(...)` or `new window.captcha.SDK()`.
        # These have no DOM attributes containing "captcha" but the script
        # content itself references the CAPTCHA API.
        #
        # Guarded by the same passive-embed check as above.
        #
        # Iterate candidates instead of taking the first .search() hit: an
        # invocation-shaped candidate can appear inside a JS comment
        # (`// captchaOld.render("x");` or a `/* ... */` block) describing
        # old/disabled code — that is not a live challenge signal. Skip
        # commented-out candidates and keep scanning so a genuine,
        # uncommented invocation in a later `<script>` block is still
        # detected.
        #
        # Nested enumeration: the outer loop walks each non-ld+json
        # `<script>` block, and the inner loop walks every invocation
        # candidate within that block's body — so a commented-out decoy
        # immediately followed by a live invocation call *within the same*
        # `<script>` tag is now enumerated and detected, not just the first
        # candidate per block. Invocation offsets from the inner finditer()
        # are relative to the block body, so they're translated to absolute
        # `html` offsets before being passed to
        # _invocation_is_commented_out(), which still does its own bounded
        # backward scan and is otherwise untouched. `body_offset` is also
        # passed as `search_floor` — the start of a <script> block's body
        # is a true JS-parse sync point, so clamping the lookback window to
        # never scan earlier than it prevents the window from starting
        # mid-string/mid-comment inside preceding markup or an earlier
        # script block.
        if not _is_large_200:
            captcha_inline_script_detected = False
            for block_match in _CAPTCHA_SCRIPT_BLOCK_RE.finditer(html):
                body = block_match.group("body")
                body_offset = block_match.start("body")
                for inv_match in _CAPTCHA_INVOCATION_RE.finditer(body):
                    abs_invocation_start = body_offset + inv_match.start("invocation")
                    if not _invocation_is_commented_out(
                        html, abs_invocation_start, search_floor=body_offset
                    ):
                        captcha_inline_script_detected = True
                        break
                if captcha_inline_script_detected:
                    break
            if captcha_inline_script_detected:
                return self._make_result(
                    ChallengeType.CAPTCHA_GENERIC,
                    confidence=0.65,
                    captcha_type="unknown",
                )

        return no_challenge()
