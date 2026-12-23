"""Download the WEF Global Risks Report PDF and read its risk definitions table."""

import os
import re
from io import BytesIO
from pathlib import Path

import httpx
from pypdf import PdfReader

REPORT_URL = os.getenv(
    "RISK_REPORT_URL",
    "https://reports.weforum.org/docs/WEF_Global_Risks_Report_2026.pdf",
)
CACHE_PATH = (
    Path(__file__).resolve().parents[2]
    / "dist"
    / "cache"
    / "wef_global_risks_report_2026.pdf"
)

CATEGORIES = ("Economic", "Environmental", "Geopolitical", "Societal", "Technological")
TABLE_CAPTION = "TABLE A.1 Definitions of global risks"
# Category headings stand alone on a line, in capitals.
HEADING = re.compile(rf"^\s*({'|'.join(c.upper() for c in CATEGORIES)})\s*$", re.MULTILINE)


class ReportSourceError(RuntimeError):
    """The report could not be downloaded or read."""


def load_pdf(refresh: bool = False) -> bytes:
    """Return the PDF bytes, using a local cache so the report is downloaded only once."""
    if CACHE_PATH.exists() and not refresh:
        return CACHE_PATH.read_bytes()
    try:
        response = httpx.get(
            REPORT_URL,
            follow_redirects=True,
            timeout=60.0,
            headers={"User-Agent": "Mozilla/5.0 (risk-trend-analysis)"},
        )
        response.raise_for_status()
    except httpx.HTTPError as exc:
        raise ReportSourceError("Could not download the report") from exc
    if not response.content.startswith(b"%PDF"):
        raise ReportSourceError("Downloaded file is not a PDF")
    CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_bytes(response.content)
    return response.content


def extract_pages(pdf_bytes: bytes) -> list[str]:
    try:
        reader = PdfReader(BytesIO(pdf_bytes))
        return [page.extract_text() or "" for page in reader.pages]
    except Exception as exc:  # pypdf raises many different error types
        raise ReportSourceError("Could not read the PDF") from exc


def risk_sections(pages: list[str]) -> dict[str, str]:
    """Return the text of the definitions table (Appendix A), split by risk category."""
    # The caption is the page footer, so everything after it is cut off.
    table = "\n".join(p.split(TABLE_CAPTION)[0] for p in pages if TABLE_CAPTION in p)
    # split() yields: text before the first heading, heading, text, heading, text, ...
    parts = HEADING.split(table)
    found = {
        name.capitalize(): text.strip()
        for name, text in zip(parts[1::2], parts[2::2], strict=True)
    }
    if set(found) != set(CATEGORIES):
        raise ReportSourceError("Risk definitions table not found in the report")
    return {name: found[name] for name in CATEGORIES}
