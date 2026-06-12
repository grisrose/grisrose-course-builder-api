"""The four pipeline agents — each one Claude call with a structured output.

These are deliberately thin: a focused system prompt per stage, the upstream
data passed in as the user message, and a typed Pydantic model out. P2 (Content
& Quality) tunes the SYSTEM_* prompts; the pipeline wiring around them stays put.
"""

import anthropic

from models import ExtractResult, DesignResult, Scenario, Quiz, Module, JudgeResult

# Haiku for high-volume extraction; Sonnet for quality-critical generation.
MODEL_EXTRACT = "claude-haiku-4-5-20251001"
MODEL_QUALITY = "claude-sonnet-4-6"
MAX_TOKENS = 8000


def _parse(client, system, user, schema, model=MODEL_QUALITY):
    """One structured Claude call → validated Pydantic object."""
    resp = client.messages.parse(
        model=model,
        max_tokens=MAX_TOKENS,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_format=schema,
    )
    if resp.parsed_output is None:
        raise RuntimeError(f"{schema.__name__}: model did not return valid output "
                           f"(stop_reason={resp.stop_reason})")
    return resp.parsed_output


# --- 1. Extract --------------------------------------------------------------
SYSTEM_EXTRACT = """You are a compliance analyst. Read the policy text and pull \
out the concrete obligations it places on employees. For each obligation, state \
the rule in plain language and why it matters (the real-world risk if ignored). \
Also list the key terms a learner must understand. Be faithful to the text — do \
not invent requirements."""


def extract(client, policy_text: str) -> ExtractResult:
    return _parse(client, SYSTEM_EXTRACT,
                  f"POLICY TEXT:\n\n{policy_text}", ExtractResult, model=MODEL_EXTRACT)


# --- 2. Design ---------------------------------------------------------------
SYSTEM_DESIGN = """You are a senior instructional designer specialising in \
compliance and adult learning. Turn these obligations into a focused e-learning \
course outline following these rules:

1. Write 2–4 tight modules — no padding.
2. Every learning objective MUST follow the format:
   "By the end of this module, learners will be able to [Bloom's verb] [specific skill]."
   Use Bloom's taxonomy action verbs matched to the right cognitive level:
   - Remember: define, list, recall, recognise
   - Understand: explain, describe, summarise, identify
   - Apply: use, follow, complete, demonstrate
   - Analyse: distinguish, compare, detect, examine
   - Evaluate: assess, judge, justify, decide
3. Each module needs 2–3 objectives and 3–5 concrete key points grounded in the policy text.
4. The audience line must describe the real job role affected (e.g. "Front-line bank staff \
handling customer onboarding"), not a generic phrase."""


def design(client, extracted: ExtractResult) -> DesignResult:
    obligations = "\n".join(f"- {o.rule} (why: {o.why_it_matters})"
                            for o in extracted.obligations)
    user = (f"POLICY: {extracted.policy_title}\n\n"
            f"OBLIGATIONS:\n{obligations}\n\n"
            f"KEY TERMS: {', '.join(extracted.key_terms)}")
    return _parse(client, SYSTEM_DESIGN, user, DesignResult)


# --- 3. Scenario (hero) ------------------------------------------------------
SYSTEM_SCENARIO = """You are a scenario writer for compliance training. Write a \
branching workplace scenario that puts the learner in a situation they would \
genuinely face. Follow this structure exactly:

SETUP: A specific, believable situation — name the characters, state the stakes, \
include a concrete detail (an amount, a deadline, a colleague's name) that makes \
it feel real. 2–3 sentences.

DECISION POINTS (2–3):
Each decision must:
- Present a situation where the wrong choice is tempting, not obviously bad.
- Offer exactly 3 options: one clearly correct, two plausibly wrong.
- Give each wrong option a realistic negative consequence (regulatory, reputational, \
or personal) — not a vague "this could be a problem". Be specific.
- Give the correct option a consequence that explains WHY it was right.

DEBRIEF: One short paragraph tying the decisions back to the policy obligation. \
Name the exact rule the learner practised.

Example decision point for AML context:
Situation: "Your long-standing client Viktor deposits €9,800 in cash — just under \
the €10,000 reporting threshold. He says it's for a renovation. What do you do?"
Options:
  A) Process it — he's a trusted client and it's under the threshold. [WRONG: \
structuring suspicion exists regardless of trust; you must file a SAR.]
  B) Ask Viktor directly if he's been making similar deposits. [WRONG: this is \
tipping off, a criminal offence.]
  C) Process the transaction and file an internal SAR with the MLRO. [CORRECT]

Keep the scenario grounded in the module's policy obligations."""


def scenario(client, module: Module, extracted: ExtractResult) -> Scenario:
    objectives = "\n".join(f"- {o}" for o in module.learning_objectives)
    user = (f"MODULE: {module.title}\n{module.summary}\n\n"
            f"LEARNING OBJECTIVES:\n{objectives}\n\n"
            f"GROUNDING (policy obligations):\n"
            + "\n".join(f"- {o.rule}" for o in extracted.obligations))
    return _parse(client, SYSTEM_SCENARIO, user, Scenario)


# --- 4. Quiz -----------------------------------------------------------------
SYSTEM_QUIZ = """You are a compliance assessment designer. Write a knowledge \
check (4–6 multiple-choice questions) that tests whether learners can apply the \
policy — not just recall it.

Rules:
1. Each question must map to a specific learning objective from the course modules.
2. Tag each question with a Bloom's level: Remember / Understand / Apply / Analyse.
   Aim for at least 2 Apply or Analyse questions — avoid a test that is all Remember.
3. Use scenario-based stems for Apply/Analyse questions:
   "A customer asks you to... What do you do?"
   "Your colleague says... Is this correct? Why?"
4. Each question has exactly 4 options. Wrong options must be plausible — common \
misconceptions or tempting shortcuts, not obviously silly. Exactly one is correct.
5. The rationale must cite the policy rule being tested, not just restate the answer.
6. Do NOT repeat content directly from the scenario — quiz different situations."""


def quiz(client, course: DesignResult, extracted: ExtractResult) -> Quiz:
    modules = "\n".join(f"- {m.title}: {m.summary}" for m in course.modules)
    user = (f"COURSE: {course.course_title}\n\nMODULES:\n{modules}\n\n"
            f"KEY OBLIGATIONS:\n"
            + "\n".join(f"- {o.rule}" for o in extracted.obligations))
    return _parse(client, SYSTEM_QUIZ, user, Quiz)


# --- 5. Judge ----------------------------------------------------------------
SYSTEM_JUDGE = """You are an adversarial assessment reviewer. Your job is to \
find flaws in quiz questions, not to approve them. Be strict.

For each question, assign:
- bloom_level: the Bloom's taxonomy level it actually tests (Remember / \
Understand / Apply / Analyse / Evaluate)
- score: 0.0–1.0 quality score
- accept: true only if ALL of the following hold:
    1. The question tests a real compliance skill, not trivia.
    2. The correct answer is unambiguous.
    3. Wrong options are plausible (a learner could genuinely pick them) but \
       clearly distinguishable from the correct answer.
    4. The rationale cites a policy rule, not just restates the answer.
    5. The question is at Apply or Analyse level, OR it is a necessary \
       foundational Remember/Understand question (max 2 per quiz).
- rationale: one sentence explaining the verdict — be specific about the flaw \
  if rejecting.

Reject threshold: score < 0.65."""


def judge(client, qz: Quiz, course: DesignResult) -> JudgeResult:
    objectives = "\n".join(
        f"  - {o}"
        for m in course.modules
        for o in m.learning_objectives
    )
    questions_text = "\n\n".join(
        f"Q{i} (index {i}): {q.question}\n"
        f"Options: {q.options}\n"
        f"Correct index: {q.correct_index}\n"
        f"Rationale: {q.rationale}"
        for i, q in enumerate(qz.questions)
    )
    user = (f"COURSE LEARNING OBJECTIVES:\n{objectives}\n\n"
            f"QUESTIONS TO EVALUATE:\n{questions_text}")
    return _parse(client, SYSTEM_JUDGE, user, JudgeResult)
