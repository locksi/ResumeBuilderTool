from pydantic import BaseModel, ConfigDict, Field


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RewrittenBullets(_Out):
    bullets: list[str] = Field(description="Same length and order as the input bullets")


class CoverLetterDraft(_Out):
    paragraphs: list[str]


class SummaryDraft(_Out):
    summary: str


class InterviewQuestions(_Out):
    technical: list[str]
    behavioural: list[str]


class JobSkills(_Out):
    skills: list[str] = Field(description="Phrases copied word for word from the advertisement")


class ConnectionReply(_Out):
    reply: str
