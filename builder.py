"""Reusable course-build orchestration — the pipeline as a callable function.

`build(policy_text, brand_text, logo)` runs the full agent pipeline and returns
the structured bundle, the rendered HTML, and the SCORM zip bytes — all
in-memory, no file writing. Used by the web API (server.py) so any company can
upload its policy + brand kit and get a result branded for them.
"""

import io
import zipfile

import anthropic

import agents
import cvi_agent
import render
import scorm


def _scorm_bytes(html: str, title: str) -> bytes:
    """Build the SCORM 1.2 zip in memory (reuses scorm.py's manifest template)."""
    manifest = scorm.MANIFEST.format(title=scorm._xml_escape(title))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("imsmanifest.xml", manifest)
        z.writestr("index.html", html)
    return buf.getvalue()


def build(policy_text: str, brand_text: str | None = None,
          logo: str | None = None, on_stage=None):
    """Run the pipeline. Returns (bundle: dict, html: str, scorm_bytes: bytes).

    `on_stage(name)` is an optional callback fired as each stage starts, so the
    caller can stream progress.
    """
    def stage(name):
        if on_stage:
            on_stage(name)

    client = anthropic.Anthropic()  # ANTHROPIC_API_KEY from env

    stage("extract")
    extracted = agents.extract(client, policy_text)
    stage("design")
    course = agents.design(client, extracted)
    stage("scenario")
    scen = agents.scenario(client, course.modules[0], extracted)
    stage("quiz")
    qz = agents.quiz(client, course, extracted)
    stage("judge")
    verdict = agents.judge(client, qz, course)

    cvi = None
    if brand_text and brand_text.strip():
        stage("cvi")
        cvi = cvi_agent.apply(client, course, brand_text, logo_path=logo)

    stage("package")
    bundle = {
        "course": course.model_dump(),
        "scenario": scen.model_dump(),
        "quiz": qz.model_dump(),
        "judge": verdict.model_dump(),
        "brand": cvi.spec.model_dump() if cvi else None,
    }
    html = render.render_html(course, scen, qz, cvi=cvi, scorm=True)
    scorm_zip = _scorm_bytes(html, course.course_title)
    return bundle, html, scorm_zip
