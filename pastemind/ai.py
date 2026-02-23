"""
PasteMind — AI Analysis Engine
Uses Claude to silently summarize, tag, and classify clipboard content.
Designed to be fast and cheap — tiny prompts, small responses.
"""

import re
import json
import logging
from typing import Optional, List, Tuple
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# ── Content type detection (fast, local, no API needed) ──────────────────────

URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[a-z]{2,}", re.IGNORECASE)
SQL_RE = re.compile(
    r"\b(SELECT|INSERT|UPDATE|DELETE|CREATE|DROP|ALTER|WITH)\b",
    re.IGNORECASE,
)
CODE_MARKERS = {
    "python": [r"\bdef \w+\(", r"\bimport \w+", r"\bclass \w+:", r"if __name__"],
    "javascript": [r"\bconst \w+\s*=", r"\bfunction \w+\(", r"=>\s*{", r"require\("],
    "typescript": [r":\s*(string|number|boolean|void)\b", r"\binterface \w+"],
    "bash": [r"#!/bin/(bash|sh|zsh)", r"\$\(", r"\becho \b", r"\bgrep \b"],
    "json": [r'^\s*[{\[]', r'":\s*[{\["0-9]'],
    "markdown": [r"^#{1,6} ", r"^\*\*", r"^- \[", r"```"],
    "swift": [r"\bvar \w+:", r"\blet \w+:", r"\bfunc \w+\(", r"@State"],
    "rust": [r"\bfn \w+\(", r"\blet mut \b", r"impl \w+"],
}


def detect_content_type(text: str) -> Tuple[str, Optional[str]]:
    """
    Returns (content_type, language).
    Fast local detection — no API call needed.
    """
    stripped = text.strip()

    # URL
    if URL_RE.match(stripped) and len(stripped.split()) == 1:
        return "url", None

    # Email address
    if EMAIL_RE.match(stripped) and len(stripped.split()) == 1:
        return "email", None

    # JSON
    if (stripped.startswith("{") or stripped.startswith("[")) and len(stripped) > 10:
        try:
            json.loads(stripped)
            return "code", "json"
        except Exception:
            pass

    # SQL
    if SQL_RE.search(stripped):
        return "sql", "sql"

    # Code detection
    for lang, patterns in CODE_MARKERS.items():
        hits = sum(1 for p in patterns if re.search(p, stripped, re.MULTILINE))
        if hits >= 2 or (hits >= 1 and len(stripped) > 200):
            return "code", lang

    # Markdown
    if re.search(r"^#{1,6} ", stripped, re.MULTILINE):
        return "markdown", None

    return "plain", None


# ── AI Analysis via Claude ────────────────────────────────────────────────────

@dataclass
class AnalysisResult:
    summary: str
    tags: List[str]
    content_type: str
    language: Optional[str]


SYSTEM_PROMPT = """You are PasteMind's analysis engine. When given clipboard content, you respond ONLY with a JSON object — no preamble, no explanation.

JSON schema:
{
  "summary": "one sentence, max 15 words, describes what this IS and what it's FOR",
  "tags": ["3-6 lowercase tags, specific and searchable"],
  "content_type": "one of: code, sql, url, email, markdown, plain",
  "language": "programming language if code, else null"
}

Rules:
- summary must be useful for future retrieval — mention key concepts
- tags should be specific: prefer 'postgres-query' over 'database', 'regex-email-validation' over 'regex'
- Be terse. No fluff. Think like a developer's search index."""


def _truncate(text: str, max_chars: int = 2000) -> str:
    if len(text) <= max_chars:
        return text
    half = max_chars // 2
    return text[:half] + f"\n\n[... {len(text) - max_chars} chars truncated ...]\n\n" + text[-half:]


async def analyze_with_claude(
    content: str,
    api_key: str,
    pre_detected_type: Optional[str] = None,
    pre_detected_lang: Optional[str] = None,
) -> Optional[AnalysisResult]:
    """
    Send clipboard content to Claude for analysis.
    Returns structured AnalysisResult or None on failure.
    """
    try:
        import anthropic
        client = anthropic.Anthropic(api_key=api_key)

        user_msg = f"Analyze this clipboard content:\n\n```\n{_truncate(content)}\n```"
        if pre_detected_type:
            user_msg += f"\n\n(Pre-detected type: {pre_detected_type}"
            if pre_detected_lang:
                user_msg += f", language: {pre_detected_lang}"
            user_msg += ")"

        message = client.messages.create(
            model="claude-haiku-4-5-20251001",   # Fast + cheap for background work
            max_tokens=200,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_msg}],
        )

        raw = message.content[0].text.strip()

        # Strip markdown fences if model wrapped it
        raw = re.sub(r"^```json\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)

        data = json.loads(raw)

        return AnalysisResult(
            summary=data.get("summary", "")[:200],
            tags=[t.lower().strip() for t in data.get("tags", [])[:8]],
            content_type=data.get("content_type", pre_detected_type or "plain"),
            language=data.get("language"),
        )

    except Exception as e:
        logger.error(f"Claude analysis failed: {e}")
        return None


def analyze_local(content: str) -> AnalysisResult:
    """
    Fallback analysis without Claude.
    Produces basic type detection + simple summary.
    """
    content_type, language = detect_content_type(content)

    # Simple extractive summary — first non-empty line, trimmed
    lines = [l.strip() for l in content.splitlines() if l.strip()]
    summary = lines[0][:120] if lines else content[:120]

    # Tag from content type + length
    tags = [content_type]
    if language:
        tags.append(language)
    if len(content) > 500:
        tags.append("long")
    if URL_RE.findall(content):
        tags.append("contains-url")

    return AnalysisResult(
        summary=summary,
        tags=tags,
        content_type=content_type,
        language=language,
    )


async def get_embedding(text: str, api_key: str) -> Optional[List[float]]:
    """
    Get embedding for semantic search.
    Uses a simple local TF-IDF-style approach if no embedding model available.
    Real embeddings require sentence-transformers or an embedding API.
    """
    # Placeholder — in production use:
    # from sentence_transformers import SentenceTransformer
    # model = SentenceTransformer('all-MiniLM-L6-v2')
    # return model.encode(text).tolist()
    return None
