from pydantic import BaseModel, ConfigDict, Field


class _Out(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RewrittenBullets(_Out):
    bullets: list[str] = Field(description="Same length and order as the input bullets")


class CoverLetterDraft(_Out):
    paragraphs: list[str]
