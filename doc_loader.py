"""Document loading — PDF, DOCX, plain text, and URL → clean string for the extract agent.

Heading structure is preserved where detectable so the extract agent can
orient itself within large compliance handbooks.
"""

from pathlib import Path


def load_document(source: str) -> str:
    """Load a policy document from a file path or URL and return plain text.

    Supported formats: .pdf, .docx/.doc, .txt (and any other plain-text file).
    URLs are fetched and the visible text is extracted.
    """
    if source.startswith("http://") or source.startswith("https://"):
        return _load_url(source)
    path = Path(source)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _load_pdf(path)
    if suffix in (".docx", ".doc"):
        return _load_docx(path)
    return path.read_text(encoding="utf-8")


# ---------------------------------------------------------------------------

def _load_pdf(path: Path) -> str:
    import fitz  # PyMuPDF

    pages = []
    with fitz.open(str(path)) as doc:
        for page in doc:
            text = page.get_text("text")
            if text.strip():
                pages.append(text.strip())
    return "\n\n".join(pages)


def _load_docx(path: Path) -> str:
    from docx import Document

    doc = Document(str(path))
    parts = []
    for para in doc.paragraphs:
        text = para.text.strip()
        if not text:
            continue
        if para.style.name.startswith("Heading"):
            level = para.style.name.split()[-1] if para.style.name != "Heading" else "1"
            prefix = "#" * int(level) if level.isdigit() else "#"
            parts.append(f"\n{prefix} {text}")
        else:
            parts.append(text)
    return "\n".join(parts)


def _load_url(url: str) -> str:
    import urllib.request
    from bs4 import BeautifulSoup

    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        html = resp.read().decode(resp.headers.get_content_charset() or "utf-8", errors="replace")
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "nav", "footer", "header"]):
        tag.decompose()
    return soup.get_text(separator="\n", strip=True)
