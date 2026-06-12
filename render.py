"""Render an assembled course into a single self-contained HTML page.

`render_html(course, scenario, quiz, cvi=None, scorm=True)`:
  - cvi    : an optional CVIOutput (from the CVI agent). When given, the page is
             branded — its `theme_css`, brand colours/fonts, and a company header.
             When None, a neutral default style is used.
  - scorm  : inject a SCORM 1.2 runtime that marks the course complete on
             "Finish". Pass False for the in-app preview.

`stylesheet(...)` is the single source of truth for the course CSS; the CVI agent
calls it with brand values to produce `theme.css`, and the default render path
calls it with neutral values.
"""

import html

from models import DesignResult, Scenario, Quiz, CVIOutput

# Neutral defaults, used when no brand is supplied.
DEFAULT_PRIMARY = "#0b5d8a"
DEFAULT_SECONDARY = "#2e8b57"
DEFAULT_HEADING = "-apple-system, 'Segoe UI', Roboto, sans-serif"
DEFAULT_BODY = "-apple-system, 'Segoe UI', Roboto, sans-serif"

# Minimal SCORM 1.2 runtime: find the LMS API in parent frames, init on load,
# mark complete + commit when the learner finishes.
SCORM_JS = """
<script>
(function () {
  var api = null;
  function find(win) {
    var n = 0;
    while (win.API == null && win.parent != null && win.parent != win && n++ < 10) win = win.parent;
    return win.API;
  }
  try { api = find(window) || (window.opener ? find(window.opener) : null); } catch (e) {}
  window.addEventListener("load", function () {
    if (api) { api.LMSInitialize(""); api.LMSSetValue("cmi.core.lesson_status", "incomplete"); api.LMSCommit(""); }
  });
  window.finishCourse = function () {
    if (api) {
      api.LMSSetValue("cmi.core.lesson_status", "completed");
      api.LMSCommit(""); api.LMSFinish("");
    }
    var b = document.getElementById("finish-btn");
    if (b) { b.textContent = "\\u2713 Completed"; b.disabled = true; }
  };
})();
</script>
"""


def _e(s: str) -> str:
    return html.escape(str(s))


def stylesheet(primary: str = DEFAULT_PRIMARY, secondary: str = DEFAULT_SECONDARY,
               heading_font: str = DEFAULT_HEADING, body_font: str = DEFAULT_BODY) -> str:
    """The full course stylesheet, parameterised by brand. Single source of truth.

    Callers are responsible for passing validated colour/font values
    (the CVI agent sanitises brand input before calling this)."""
    return f"""
:root {{ --ink:#1a2b3c; --muted:#5a6b7c; --accent:{primary}; --accent2:{secondary};
        --line:#e4e9ee; --bg:#f7f9fb; }}
* {{ box-sizing: border-box; }}
body {{ font: 16px/1.6 {body_font}; color: var(--ink); background: var(--bg); margin: 0; }}
.brandbar {{ background: var(--accent); color: #fff; padding: 14px 24px; font-weight: 700;
            font-family: {heading_font}; font-size: 18px; display: flex; align-items: center; gap: 12px; }}
.brandbar img {{ height: 28px; width: auto; }}
.progress {{ height: 4px; background: var(--accent2); width: 100%; }}
.wrap {{ max-width: 760px; margin: 0 auto; padding: 40px 24px 80px; }}
h1, h2, h3 {{ font-family: {heading_font}; }}
h1 {{ font-size: 30px; margin: 0 0 4px; }}
h2 {{ font-size: 22px; margin: 40px 0 8px; padding-top: 24px; border-top: 2px solid var(--line); }}
h3 {{ font-size: 17px; margin: 24px 0 6px; color: var(--accent); }}
.audience {{ color: var(--muted); font-size: 14px; margin-bottom: 8px; }}
.card {{ background: #fff; border: 1px solid var(--line); border-radius: 10px;
        padding: 20px 24px; margin: 16px 0; }}
ul {{ margin: 6px 0; padding-left: 22px; }}
.obj {{ color: var(--accent); font-weight: 600; }}
.scenario {{ background: #fff8ec; border-color: #f0dcb0; }}
.decision {{ border-left: 3px solid var(--accent); padding-left: 16px; margin: 16px 0; }}
.option {{ background: #fff; border: 1px solid var(--line); border-radius: 8px;
          padding: 10px 14px; margin: 8px 0; }}
.option.correct {{ border-color: var(--accent2); background: #f1faf4; }}
.tag {{ font-size: 12px; font-weight: 700; text-transform: uppercase; letter-spacing: .04em; }}
.tag.ok {{ color: var(--accent2); }} .tag.no {{ color: #b04a3a; }}
.consequence {{ color: var(--muted); font-size: 14px; margin-top: 4px; }}
.debrief {{ font-style: italic; color: var(--ink); margin-top: 12px; }}
.q {{ margin: 18px 0; }}
.q .answer {{ color: var(--accent2); font-weight: 600; }}
.q .rationale {{ color: var(--muted); font-size: 14px; }}
#finish-btn {{ margin-top: 32px; background: var(--accent); color: #fff; border: 0;
              border-radius: 8px; padding: 12px 22px; font-size: 16px; cursor: pointer; }}
#finish-btn:disabled {{ background: var(--accent2); cursor: default; }}
.pill {{ display:inline-block; background: var(--accent); color:#fff; font-size:12px;
        border-radius: 20px; padding: 2px 10px; margin-bottom: 12px; }}
"""


def _fonts_link(cvi: CVIOutput | None) -> str:
    if not cvi:
        return ""
    families = []
    for fam in dict.fromkeys([cvi.spec.heading_font, cvi.spec.body_font]):
        families.append("family=" + fam.replace(" ", "+") + ":wght@400;600;700")
    return ('<link rel="preconnect" href="https://fonts.googleapis.com">'
            '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
            f'<link href="https://fonts.googleapis.com/css2?{"&".join(families)}&display=swap" rel="stylesheet">')


def render_html(course: DesignResult, scenario: Scenario, quiz: Quiz,
                cvi: CVIOutput | None = None, scorm: bool = True) -> str:
    css = cvi.theme_css if cvi else stylesheet()
    orig = [m.summary for m in course.modules]
    summaries = (cvi.rewritten_summaries
                 if cvi and len(cvi.rewritten_summaries) == len(orig)
                 else orig)

    p = []
    p.append("<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>")
    p.append("<meta name='viewport' content='width=device-width, initial-scale=1'>")
    p.append(_fonts_link(cvi))
    p.append(f"<title>{_e(course.course_title)}</title><style>{css}</style></head><body>")

    if cvi:
        logo = (f"<img src='{_e(cvi.spec.logo_path)}' alt=''>"
                if cvi.spec.logo_path else "")
        p.append(f"<div class='brandbar'>{logo}<span>{_e(cvi.spec.company_name)}</span></div>")
        p.append("<div class='progress'></div>")
    p.append("<div class='wrap'>")
    p.append("<div class='pill'>AI-generated compliance course</div>")
    p.append(f"<h1>{_e(course.course_title)}</h1>")
    p.append(f"<div class='audience'>For: {_e(course.audience)}</div>")

    # Modules (summary may be brand-voiced; objectives/key points untouched)
    for m, summary in zip(course.modules, summaries):
        p.append(f"<h2>{_e(m.title)}</h2>")
        p.append(f"<p>{_e(summary)}</p>")
        p.append("<div class='card'>")
        p.append("<div class='obj'>Learning objectives</div><ul>")
        for o in m.learning_objectives:
            p.append(f"<li>{_e(o)}</li>")
        p.append("</ul><div class='obj'>Key points</div><ul>")
        for k in m.key_points:
            p.append(f"<li>{_e(k)}</li>")
        p.append("</ul></div>")

    # Scenario (voice-locked — never rewritten)
    p.append(f"<h2>Scenario: {_e(scenario.title)}</h2>")
    p.append("<div class='card scenario'>")
    p.append(f"<p>{_e(scenario.setup)}</p>")
    for d in scenario.decisions:
        p.append("<div class='decision'>")
        p.append(f"<p><strong>{_e(d.situation)}</strong></p>")
        for opt in d.options:
            cls = "option correct" if opt.is_correct else "option"
            tag = ("<span class='tag ok'>Best choice</span>" if opt.is_correct
                   else "<span class='tag no'>Risk</span>")
            p.append(f"<div class='{cls}'>{tag}<div>{_e(opt.choice)}</div>")
            p.append(f"<div class='consequence'>{_e(opt.consequence)}</div></div>")
        p.append("</div>")
    p.append(f"<div class='debrief'>{_e(scenario.debrief)}</div></div>")

    # Quiz (voice-locked — never rewritten)
    p.append("<h2>Knowledge check</h2>")
    for i, q in enumerate(quiz.questions, 1):
        p.append("<div class='card q'>")
        p.append(f"<p><strong>{i}. {_e(q.question)}</strong></p><ul>")
        for j, opt in enumerate(q.options):
            mark = " <span class='answer'>&larr; correct</span>" if j == q.correct_index else ""
            p.append(f"<li>{_e(opt)}{mark}</li>")
        p.append(f"</ul><div class='rationale'>{_e(q.rationale)}</div></div>")

    if scorm:
        p.append("<button id='finish-btn' onclick='finishCourse()'>Finish &amp; mark complete</button>")
        p.append(SCORM_JS)

    p.append("</div></body></html>")
    return "".join(p)
