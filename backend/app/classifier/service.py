"""Classifies a downloaded file as a capital account statement, report, or other.

LLM-based (Claude): sends the filename plus a short extracted-text excerpt
and forces a structured (label, confidence, reasoning) response via tool
use, per the output-consistency guidance in REFERENCES.md. Every failure
mode — non-PDF file, unreadable PDF, empty extraction, API error — is
recorded as a visible `reasoning` explanation with `label=None` and
`needs_review=True`, rather than silently defaulted to a guessed label, per
the assignment's "low-confidence/failures must be visible" requirement.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from anthropic import Anthropic

from backend.app.classifier.extractor import ExtractionError, extract_pdf_text
from backend.app.config import settings

logger = logging.getLogger(__name__)

LABELS = ("capital_account_statement", "report", "other")

SYSTEM_PROMPT = """You classify documents downloaded from a private-equity investor portal. \
Every document is exactly one of:

- capital_account_statement: a short, tabular per-LP statement as of a date — committed, \
contributed, distributed, and current value of one investor's stake in a fund.
- report: a longer, narrative document — portfolio activity, strategy, risk, outlook, \
manager commentary.
- other: anything else (tax forms/K-1s, capital call or distribution notices, marketing \
decks, subscription documents, side letters, etc).

Classify from the filename and the excerpt below. If the excerpt is thin, garbled, or \
ambiguous, still pick the best label but score confidence low rather than guessing high."""

CLASSIFY_TOOL = {
    "name": "classify_document",
    "description": "Record the document's classification.",
    "input_schema": {
        "type": "object",
        "properties": {
            "label": {"type": "string", "enum": list(LABELS)},
            "confidence": {
                "type": "number",
                "minimum": 0,
                "maximum": 1,
                "description": "Confidence in `label`, from 0 (guessing) to 1 (certain).",
            },
            "reasoning": {
                "type": "string",
                "description": "One sentence on what in the filename/excerpt drove this label.",
            },
        },
        "required": ["label", "confidence", "reasoning"],
    },
}


@dataclass
class ClassificationResult:
    label: str | None
    confidence: float | None
    reasoning: str | None
    needs_review: bool


def _classify_with_claude(filename: str, text_excerpt: str) -> tuple[str, float, str]:
    client = Anthropic(api_key=settings.anthropic_api_key)
    message = client.messages.create(
        model=settings.classifier_model,
        max_tokens=300,
        system=SYSTEM_PROMPT,
        tools=[CLASSIFY_TOOL],
        tool_choice={"type": "tool", "name": "classify_document"},
        messages=[
            {"role": "user", "content": f"Filename: {filename}\n\nExcerpt:\n{text_excerpt}"},
        ],
    )
    tool_use = next(block for block in message.content if block.type == "tool_use")
    return tool_use.input["label"], float(tool_use.input["confidence"]), tool_use.input["reasoning"]


def classify_file(local_path: str, suggested_filename: str) -> ClassificationResult:
    """Classify one downloaded file. Never raises — every failure mode is captured
    in the returned result (label=None, needs_review=True, reasoning explains why)
    so a bad file surfaces for human review instead of aborting the caller's pipeline."""
    if not local_path.lower().endswith(".pdf"):
        return ClassificationResult(
            label="other",
            confidence=None,
            reasoning="Non-PDF file — classified as 'other' without content extraction (PDF-only scope).",
            needs_review=True,
        )

    try:
        text = extract_pdf_text(local_path)
    except ExtractionError as exc:
        logger.warning("PDF extraction failed for %s: %s", local_path, exc)
        return ClassificationResult(
            label=None,
            confidence=None,
            reasoning=f"Not classified: PDF extraction failed ({exc}).",
            needs_review=True,
        )

    if not text:
        logger.warning("PDF extraction produced no text for %s", local_path)
        return ClassificationResult(
            label=None,
            confidence=None,
            reasoning="Not classified: PDF extraction produced no text (scanned/image-only PDF?).",
            needs_review=True,
        )

    try:
        label, confidence, reasoning = _classify_with_claude(suggested_filename, text)
    except Exception as exc:
        logger.error("Classifier call failed for %s: %s", local_path, exc)
        return ClassificationResult(
            label=None,
            confidence=None,
            reasoning=f"Not classified: classifier call failed ({exc}).",
            needs_review=True,
        )

    needs_review = confidence < settings.classifier_low_confidence_threshold
    if needs_review:
        logger.info("Low-confidence classification for %s: %s (%.2f)", local_path, label, confidence)
    else:
        logger.info("Classified %s as %s (%.2f)", local_path, label, confidence)

    return ClassificationResult(label=label, confidence=confidence, reasoning=reasoning, needs_review=needs_review)
