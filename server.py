"""Web API for the Compliance Course Builder — self-serve, per-company.

POST /api/build  (multipart form)
  policy_text : str        the policy pasted as text          (optional)
  policy      : file       OR a policy PDF/DOCX/TXT upload     (optional)
  brand       : file       a brand-kit PDF/DOCX/TXT upload     (optional)
  logo        : str        logo URL shown in the branded header (optional)
  -> { course, scenario, quiz, judge, brand, html, scorm_b64 }

The Claude key stays server-side (read from the repo-root .env). Run with:
    uvicorn server:app --port 8000        (from the course-builder/ directory)
"""

import base64
import os
import tempfile
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, File, Form, UploadFile
from fastapi.middleware.cors import CORSMiddleware

import builder
import doc_loader

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

app = FastAPI(title="Compliance Course Builder API")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],          # demo: open. Lock down to the UI origin for prod.
    allow_methods=["*"],
    allow_headers=["*"],
)


def _text_from_upload(file: UploadFile) -> str:
    """Save an upload to a temp file and extract its text via doc_loader."""
    suffix = Path(file.filename or "").suffix or ".txt"
    with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        tmp.write(file.file.read())
        path = tmp.name
    try:
        return doc_loader.load_document(path)
    finally:
        os.unlink(path)


@app.get("/api/health")
def health():
    return {"ok": True, "key_loaded": bool(os.environ.get("ANTHROPIC_API_KEY"))}


# Sync `def` -> FastAPI runs it in a threadpool, so the ~2-3 min build doesn't
# block the event loop.
@app.post("/api/build")
def build_course(
    policy_text: str = Form(None),
    policy: UploadFile = File(None),
    brand: UploadFile = File(None),
    logo: str = Form(None),
):
    text = policy_text or (_text_from_upload(policy) if policy else None)
    if not text or len(text.strip()) < 50:
        return {"error": "Policy is missing or too short to process."}

    brand_text = _text_from_upload(brand) if brand else None

    try:
        bundle, html, scorm_zip = builder.build(text, brand_text, logo or None)
    except Exception as e:  # surface a clean error to the UI
        return {"error": f"Build failed: {type(e).__name__}: {e}"}

    return {
        **bundle,
        "html": html,
        "scorm_b64": base64.b64encode(scorm_zip).decode(),
    }
