# Course Builder — the pipeline

Policy text in → 4 Claude agents → a complete e-learning course, exported as a
real SCORM 1.2 package.

```
sample-policy.txt
      │
   pipeline.py
      ├─ agents.extract   → obligations + key terms
      ├─ agents.design    → modules + learning objectives
      ├─ agents.scenario  → branching workplace scenario  (the hero)
      ├─ agents.quiz      → knowledge check
      ├─ render.render_html → course.html
      └─ scorm.package      → course.zip (SCORM 1.2)
```

## Run it

```bash
pip install -r requirements.txt                  # one-time
python pipeline.py                               # uses sample-policy.txt
python pipeline.py path/to/policy.txt            # plain text
python pipeline.py path/to/policy.pdf            # PDF (PyMuPDF)
python pipeline.py path/to/policy.docx           # Word doc
python pipeline.py https://example.com/policy    # URL
```

Outputs land in `out/`:
- `course.json` — structured course data (what the v0 UI displays)
- `course.html` — open in a browser to preview
- `course.zip` — upload to [SCORM Cloud](https://cloud.scorm.com) to prove it tracks completion

## Configuration

Reads `ANTHROPIC_API_KEY` from the repo-root `.env` (gitignored).

| Agent | Model | Why |
|---|---|---|
| Extract | `claude-haiku-4-5` | Bulk text processing — fast and cheap |
| Design, Scenario, Quiz, Judge | `claude-sonnet-4-6` | Quality-critical generation |

## Files

| File | What it owns |
|------|--------------|
| `models.py` | Pydantic schemas for each stage (the typed hand-offs) |
| `agents.py` | The 4 Claude agents — **P2 tunes the `SYSTEM_*` prompts here** |
| `doc_loader.py` | PDF / DOCX / TXT / URL → plain text for the extract agent |
| `render.py` | course → self-contained HTML (+ SCORM runtime JS) |
| `scorm.py` | HTML → SCORM 1.2 zip (imsmanifest.xml + index.html) |
| `pipeline.py` | orchestration + artifact output |
| `sample-policy.txt` | the AML/KYC demo policy |
