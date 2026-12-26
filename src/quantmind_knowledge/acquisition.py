"""Free-resource acquisition helpers using only Python's standard library."""

from __future__ import annotations

from html.parser import HTMLParser
from urllib.request import Request, urlopen
import hashlib
import re
from typing import Any
from urllib.parse import urlparse


MAX_RESPONSE_BYTES = 2_000_000
USER_AGENT = "QuantMindAI-Research/0.1 (educational source metadata collector)"


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.title_parts: list[str] = []
        self.in_title = False
        self.suppressed = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "title":
            self.in_title = True
        if tag in {"script", "style", "noscript", "svg"}:
            self.suppressed += 1
        if tag in {"p", "li", "h1", "h2", "h3", "div", "br"} and not self.suppressed:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self.in_title = False
        if tag in {"script", "style", "noscript", "svg"} and self.suppressed:
            self.suppressed -= 1
        if tag in {"p", "li", "h1", "h2", "h3", "div", "br"} and not self.suppressed:
            self.parts.append(". ")

    def handle_data(self, data: str) -> None:
        if self.in_title:
            self.title_parts.append(data)
        if not self.suppressed:
            self.parts.append(data)


def parse_html(html: str) -> tuple[str, str]:
    parser = _TextExtractor()
    parser.feed(html)
    title = " ".join(" ".join(parser.title_parts).split())
    text = " ".join(" ".join(parser.parts).split())
    return title, text


def extract_candidates(text: str, taxonomy: list[tuple[str, str]], max_candidates: int = 30) -> list[dict[str, Any]]:
    """Return topic-tagged sentence candidates. Candidates require human/source review."""
    sentences = [part.strip() for part in re.split(r"(?<=[.!?])\s+", text) if len(part.strip()) >= 45]
    keywords = {
        topic_id: [word.casefold() for word in name.replace("-", " ").split() if len(word) > 4]
        for topic_id, name in taxonomy
    }
    aliases = {
        "markets_instruments": ["stock", "bond", "security", "fund", "instrument"],
        "probability_statistics": ["probability", "statistic", "variance", "distribution", "sample"],
        "microeconomics": ["supply", "demand", "consumer", "firm", "equilibrium"],
        "macroeconomics": ["gdp", "inflation", "economy", "unemployment", "aggregate"],
        "corporate_finance_valuation": ["balance sheet", "cash flow", "valuation", "equity", "liability"],
        "portfolio_theory": ["portfolio", "covariance", "diversification", "asset allocation"],
        "quantitative_finance": ["quantitative", "expected return", "covariance", "model"],
        "time_series": ["time series", "autocorrelation", "lag", "forecast"],
        "machine_learning_finance": ["machine learning", "overfit", "training", "out of sample"],
        "algorithmic_trading": ["algorithm", "automated trading", "order routing", "high frequency"],
        "risk_management": ["risk", "stress test", "market risk", "liquidity"],
        "market_microstructure": ["bid-ask", "order book", "spread", "market liquidity", "price impact"],
        "options_derivatives": ["option", "derivative", "call", "put", "strike price"],
    }
    candidates = []
    for sentence in sentences:
        lowered = sentence.casefold()
        matched = [
            topic_id for topic_id, terms in keywords.items()
            if any(term in lowered for term in terms + aliases.get(topic_id, []))
        ]
        if matched:
            candidates.append({"text": sentence, "topic_ids": matched, "status": "pending"})
            if len(candidates) >= max_candidates:
                break
    return candidates


def acquire_url(url: str, timeout: int = 20) -> dict[str, Any]:
    """Fetch one public HTTPS educational page; no credentials or paid endpoints."""
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("Only public HTTPS URLs are supported")
    request = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"})
    with urlopen(request, timeout=timeout) as response:
        content_type = response.headers.get_content_type()
        if content_type not in {"text/html", "application/xhtml+xml", "text/plain"}:
            raise ValueError(f"Unsupported content type: {content_type}")
        raw = response.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError(f"Response exceeds {MAX_RESPONSE_BYTES} bytes")
        charset = response.headers.get_content_charset() or "utf-8"
        body = raw.decode(charset, errors="replace")
        final_url = response.geturl()
    title, text = parse_html(body) if content_type != "text/plain" else ("", body)
    return {
        "url": final_url,
        "title": title,
        "text": text,
        "content_sha256": hashlib.sha256(raw).hexdigest(),
        "content_type": content_type,
        "byte_count": len(raw),
    }
