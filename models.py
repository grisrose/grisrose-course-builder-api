"""Structured output schemas for each pipeline stage.

Each Claude agent returns one of these Pydantic models via
`client.messages.parse(..., output_format=Model)`, so the pipeline gets
validated, typed data instead of hand-parsed JSON. Schemas are kept flat
(no recursion / numeric constraints) to stay within structured-output limits.
"""

from pydantic import BaseModel, Field, model_validator


# --- Extract agent -----------------------------------------------------------
class Obligation(BaseModel):
    rule: str            # what the policy requires, in plain language
    why_it_matters: str  # the real-world risk if ignored


class ExtractResult(BaseModel):
    policy_title: str
    obligations: list[Obligation]
    key_terms: list[str]


# --- Design agent ------------------------------------------------------------
class Module(BaseModel):
    title: str
    summary: str
    learning_objectives: list[str]
    key_points: list[str]


class DesignResult(BaseModel):
    course_title: str
    audience: str
    modules: list[Module]


# --- Scenario agent (the hero) ----------------------------------------------
class ScenarioOption(BaseModel):
    choice: str        # what the learner could do
    consequence: str   # what happens if they pick it
    is_correct: bool


class ScenarioDecision(BaseModel):
    situation: str
    options: list[ScenarioOption]


class Scenario(BaseModel):
    title: str
    setup: str                       # the opening situation
    decisions: list[ScenarioDecision]
    debrief: str                     # what the learner should take away


# --- Quiz agent --------------------------------------------------------------
class QuizQuestion(BaseModel):
    question: str
    options: list[str] = Field(min_length=2)  # LLM asked for 4; guard against < 2
    correct_index: int
    rationale: str
    bloom_level: str = ""  # Bloom's taxonomy level tagged by SYSTEM_QUIZ

    @model_validator(mode="after")
    def correct_index_in_range(self) -> "QuizQuestion":
        if self.correct_index < 0 or self.correct_index >= len(self.options):
            raise ValueError(
                f"correct_index {self.correct_index} is out of range "
                f"for {len(self.options)} options"
            )
        return self


class Quiz(BaseModel):
    questions: list[QuizQuestion]


# --- Judge agent -------------------------------------------------------------
class QuestionVerdict(BaseModel):
    question_index: int   # 0-based, matches Quiz.questions
    accept: bool
    bloom_level: str      # e.g. "Remember", "Understand", "Apply", "Analyse"
    score: float = Field(ge=0.0, le=1.0)  # enforced range; reject threshold is 0.65
    rationale: str        # why accepted or rejected


class JudgeResult(BaseModel):
    verdicts: list[QuestionVerdict]
    # accepted_count / rejected_count are derived from verdicts after parsing
    # so the LLM never needs to count correctly — we always recompute.
    accepted_count: int = 0
    rejected_count: int = 0

    @model_validator(mode="after")
    def compute_counts(self) -> "JudgeResult":
        self.accepted_count = sum(1 for v in self.verdicts if v.accept)
        self.rejected_count = sum(1 for v in self.verdicts if not v.accept)
        return self


# --- CVI Designer agent (Corporate Visual Identity / brand) ------------------
class BrandSpec(BaseModel):
    """The brand's visual identity, derived by the CVI agent from a brief.

    `logo_path` is supplied by the caller (e.g. a UI upload), not the model.
    Colours are hex; fonts are real Google Font family names.
    """
    company_name: str
    primary_color: str    # hex, e.g. "#0F5C5A"
    secondary_color: str  # hex
    heading_font: str     # Google Font family, e.g. "Playfair Display"
    body_font: str        # Google Font family, e.g. "Source Sans 3"
    tone: str             # voice descriptor, e.g. "calm, direct, reassuring"
    logo_path: str | None = None


class CVIOutput(BaseModel):
    """Everything the CVI agent produces for the packager / renderer."""
    spec: BrandSpec
    theme_css: str               # full branded stylesheet
    shell_html: str              # standalone branded frame (header/progress/footer)
    rewritten_summaries: list[str]  # module narration in brand voice (one per module)
    voice_locked: list[str]      # what was deliberately NOT rewritten (legal precision)
