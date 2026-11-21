"""Schemas for the three AI calls. Every model response is validated against these."""

from typing import Literal

from pydantic import BaseModel, Field

# ---------- 1. JD -> scoring profile (once per job) ----------


class Skill(BaseModel):
    name: str
    synonyms: list[str] = Field(default_factory=list)


class EducationReq(BaseModel):
    level: str | None = None  # e.g. "bachelor", "master", "diploma"
    fields: list[str] = Field(default_factory=list)
    required: bool = False


class Location(BaseModel):
    city: str | None = None
    mode: str | None = None  # onsite | hybrid | remote


class ScoringProfile(BaseModel):
    title: str
    seniority: str | None = None  # intern | junior | mid | senior | lead | manager
    must_have_skills: list[Skill] = Field(default_factory=list)
    nice_to_have_skills: list[Skill] = Field(default_factory=list)
    min_years: float = 0
    preferred_years: float | None = None
    education: EducationReq = Field(default_factory=EducationReq)
    certifications: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    location: Location = Field(default_factory=Location)
    languages: list[str] = Field(default_factory=list)


# ---------- 2. CV -> candidate profile (once per CV) ----------


class WorkRole(BaseModel):
    title: str | None = None
    company: str | None = None
    start: str | None = None  # YYYY-MM
    end: str | None = None  # YYYY-MM or "present"
    bullets: list[str] = Field(default_factory=list)


class EducationItem(BaseModel):
    degree: str | None = None
    field: str | None = None
    institution: str | None = None
    year: int | None = None


class Project(BaseModel):
    name: str | None = None
    description: str | None = None
    skills: list[str] = Field(default_factory=list)


class CandidateProfile(BaseModel):
    # Contact details are used only for the candidate record, never for scoring.
    name: str | None = None
    email: str | None = None
    phone: str | None = None
    work_history: list[WorkRole] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    education: list[EducationItem] = Field(default_factory=list)
    certifications: list[str] = Field(default_factory=list)
    projects: list[Project] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)


# ---------- 3. Evaluation (once per CV, all questions in one call) ----------

SkillStatus = Literal["used_in_work", "listed_only", "not_shown"]
# Weighted criteria answer meets/partial/not_shown; knockouts answer pass/fail/unknown.
CriterionAnswer = Literal["meets", "partial", "not_shown", "pass", "fail", "unknown"]


class SkillEval(BaseModel):
    skill: str
    status: SkillStatus
    evidence: str | None = None


class CriterionEval(BaseModel):
    criterion_id: str
    result: CriterionAnswer
    evidence: str | None = None


class ResponsibilityEval(BaseModel):
    index: int  # position in the scoring profile's responsibilities list
    rating: int = Field(ge=0, le=4)
    evidence: str | None = None


class QualityRubric(BaseModel):
    quantified: int = Field(ge=0, le=4)
    progression: int = Field(ge=0, le=4)
    clarity: int = Field(ge=0, le=4)
    relevance: int = Field(ge=0, le=4)
    completeness: int = Field(ge=0, le=4)


class Evaluation(BaseModel):
    skills: list[SkillEval] = Field(default_factory=list)
    criteria: list[CriterionEval] = Field(default_factory=list)
    responsibilities: list[ResponsibilityEval] = Field(default_factory=list)
    responsibility_reason: str | None = None
    # Indexes into the candidate profile's work_history that are relevant to this JD.
    relevant_role_indexes: list[int] = Field(default_factory=list)
    education_match: Literal["meets", "related", "not_shown"] = "not_shown"
    education_evidence: str | None = None
    seniority_match: Literal["match", "one_level_off", "further"] = "further"
    quality: QualityRubric
    summary: str = ""
    red_flags: list[str] = Field(default_factory=list)
    interview_focus: list[str] = Field(default_factory=list)
