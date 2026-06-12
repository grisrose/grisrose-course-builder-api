"""AI Course & Compliance Builder — pipeline entry point.

Policy doc in (PDF, DOCX, TXT, or URL) -> 4 Claude agents
(extract -> design -> scenario -> quiz) ->
out/course.json + out/course.html + out/course.zip (SCORM 1.2).

Usage:
    python pipeline.py [path/to/policy.pdf|.docx|.txt|https://...]

Reads ANTHROPIC_API_KEY from the repo-root .env (gitignored).
"""

import argparse
import json
import time
from pathlib import Path

import anthropic
from dotenv import load_dotenv

import agents
import cvi_agent
import doc_loader
import render
import scorm

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "out"


def log(step: str, msg: str) -> None:
    print(f"  [{step}] {msg}", flush=True)


def _run_step(label: str, fn, *args):
    """Run one pipeline step with timing and error reporting."""
    t0 = time.monotonic()
    try:
        result = fn(*args)
        elapsed = time.monotonic() - t0
        return result, elapsed
    except anthropic.APIConnectionError as e:
        raise SystemExit(f"\n[{label}] API connection error: {e}\n"
                         "Check your network and try again.") from e
    except anthropic.AuthenticationError as e:
        raise SystemExit(f"\n[{label}] Authentication error: {e}\n"
                         "Set ANTHROPIC_API_KEY in your .env file.") from e
    except anthropic.RateLimitError as e:
        raise SystemExit(f"\n[{label}] Rate limit hit: {e}\n"
                         "Wait a moment and retry.") from e
    except anthropic.APIStatusError as e:
        raise SystemExit(f"\n[{label}] API error {e.status_code}: {e.message}") from e
    except RuntimeError as e:
        raise SystemExit(f"\n[{label}] Agent error: {e}") from e


def main() -> None:
    load_dotenv(ROOT.parent / ".env")

    ap = argparse.ArgumentParser(description="Build a SCORM course from a policy.")
    ap.add_argument("policy", nargs="?", default=str(ROOT / "sample-policy.txt"),
                    help="path/URL to the policy doc (PDF/DOCX/TXT/URL; default: sample-policy.txt)")
    ap.add_argument("--brand", metavar="PATH",
                    help="brand kit (PDF/DOCX/TXT/URL); runs the CVI agent to brand the course")
    ap.add_argument("--logo", metavar="URL_OR_PATH",
                    help="optional logo URL/path shown in the branded header")
    args = ap.parse_args()

    source = args.policy
    print(f"\nBuilding course from: {source}\n")

    # Load document (PDF / DOCX / TXT / URL)
    log("load", f"reading {'URL' if source.startswith('http') else Path(source).suffix.upper().lstrip('.') or 'TXT'}...")
    try:
        policy_text = doc_loader.load_document(source)
    except FileNotFoundError:
        raise SystemExit(f"\n[load] File not found: {source}")
    except Exception as e:
        raise SystemExit(f"\n[load] Could not load document: {e}")

    if len(policy_text.strip()) < 50:
        raise SystemExit("\n[load] Document appears empty or too short to process.")
    log("load", f"{len(policy_text):,} characters loaded")

    # Load the brand kit upfront (PDF/DOCX/TXT/URL) so a bad path fails fast,
    # before the expensive agent run.
    brand_text = None
    if args.brand:
        try:
            brand_text = doc_loader.load_document(args.brand)
        except FileNotFoundError:
            raise SystemExit(f"\n[brand] Brand file not found: {args.brand}")
        except Exception as e:
            raise SystemExit(f"\n[brand] Could not load brand kit: {e}")
        log("brand", f"loaded brand kit ({len(brand_text):,} chars)")

    client = anthropic.Anthropic()

    # 1 — Extract
    log("1/4 extract", f"pulling obligations (haiku)...")
    extracted, t = _run_step("extract", agents.extract, client, policy_text)
    log("1/4 extract", f"{len(extracted.obligations)} obligations, "
                       f"{len(extracted.key_terms)} key terms ({t:.1f}s)")

    # 2 — Design
    log("2/4 design", "designing modules (sonnet)...")
    course, t = _run_step("design", agents.design, client, extracted)
    log("2/4 design", f"\"{course.course_title}\" — {len(course.modules)} modules ({t:.1f}s)")

    # 3 — Scenario
    log("3/4 scenario", f"writing branching scenario for \"{course.modules[0].title}\" (sonnet)...")
    scen, t = _run_step("scenario", agents.scenario, client, course.modules[0], extracted)
    log("3/4 scenario", f"\"{scen.title}\" — {len(scen.decisions)} decision points ({t:.1f}s)")

    # 4 — Quiz + Judge (retry once if too many questions rejected)
    log("4/5 quiz", "generating knowledge check (sonnet)...")
    qz, t = _run_step("quiz", agents.quiz, client, course, extracted)
    log("4/5 quiz", f"{len(qz.questions)} questions ({t:.1f}s)")

    log("5/5 judge", "adversarially validating quiz quality (sonnet)...")
    verdict, t = _run_step("judge", agents.judge, client, qz, course)
    log("5/5 judge", f"{verdict.accepted_count} accepted, "
                     f"{verdict.rejected_count} rejected ({t:.1f}s)")

    total_questions = len(qz.questions)
    if total_questions > 0 and verdict.rejected_count * 2 >= total_questions:
        log("5/5 judge", f"too many rejections — regenerating quiz...")
        qz, t = _run_step("quiz-retry", agents.quiz, client, course, extracted)
        verdict, t = _run_step("judge-retry", agents.judge, client, qz, course)
        log("5/5 judge", f"retry: {verdict.accepted_count} accepted, "
                         f"{verdict.rejected_count} rejected ({t:.1f}s)")

    # Optional CVI (brand) stage
    cvi = None
    if brand_text is not None:
        log("+ CVI brand", f"applying brand from {Path(args.brand).name}...")
        cvi = cvi_agent.apply(client, course, brand_text, logo_path=args.logo)
        log("+ CVI brand", f"{cvi.spec.company_name}: {cvi.spec.primary_color} / "
                           f"{cvi.spec.heading_font} + {cvi.spec.body_font}")

    # Assemble + emit artifacts
    OUT.mkdir(exist_ok=True)
    bundle = {
        "course": course.model_dump(),
        "scenario": scen.model_dump(),
        "quiz": qz.model_dump(),
        "judge": verdict.model_dump(),
        "brand": cvi.spec.model_dump() if cvi else None,
    }
    (OUT / "course.json").write_text(json.dumps(bundle, indent=2), encoding="utf-8")
    if cvi:
        (OUT / "theme.css").write_text(cvi.theme_css, encoding="utf-8")
        (OUT / "shell.html").write_text(cvi.shell_html, encoding="utf-8")
    else:
        # Remove stale brand assets left by a previous --brand run
        for stale in ("theme.css", "shell.html"):
            (OUT / stale).unlink(missing_ok=True)

    preview_html = render.render_html(course, scen, qz, cvi=cvi, scorm=False)
    (OUT / "course.html").write_text(preview_html, encoding="utf-8")

    scorm_html = render.render_html(course, scen, qz, cvi=cvi, scorm=True)
    scorm.package(scorm_html, course.course_title, str(OUT / "course.zip"))

    print("\nDone. Artifacts in course-builder/out/:")
    print("  - course.json   (structured course data)")
    print("  - course.html   (preview — open in a browser)")
    print("  - course.zip    (SCORM 1.2 — upload to SCORM Cloud to validate)\n")


if __name__ == "__main__":
    main()
