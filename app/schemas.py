from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field


class SkillInput(BaseModel):
    skill_name: str
    level: str = "used"
    category: str = ""
    evidence: str = ""


class ProjectInput(BaseModel):
    name: str
    project_type: str = ""
    description: str = ""
    tech_stack: list[str] = Field(default_factory=list)
    responsibilities: list[str] = Field(default_factory=list)
    highlights: list[str] = Field(default_factory=list)


class ProfilePayload(BaseModel):
    name: str = ""
    education: str = ""
    major: str = ""
    work_years: str = ""
    target_role: str = "AI应用开发"
    expected_salary: str = ""
    current_status: str = ""
    summary: str = ""
    skills: list[SkillInput] = Field(default_factory=list)
    projects: list[ProjectInput] = Field(default_factory=list)


class JobPayload(BaseModel):
    raw_text: str
    title: str = ""
    company_name: str = ""
    source: str = "manual"
    url: str = ""


class BatchJobPayload(BaseModel):
    raw_text: str
    source: str = "manual_batch"


class CrawlTaskPayload(BaseModel):
    keyword: str = ""
    city: str = ""
    experience: str = ""
    salary: str = ""
    search_url: str = ""
    max_jobs: int = 30
    page_limit: int = 3
    note: str = ""


class BrowserBatchImportPayload(BaseModel):
    task: CrawlTaskPayload | None = None
    jobs: list[JobPayload] = Field(default_factory=list)


class MatchQueueRunPayload(BaseModel):
    limit: int = 20
    concurrency: int = 3
    mode: str = "llm"


class ApplicationPayload(BaseModel):
    status: str
    final_greeting: str = ""
    notes: str = ""
    reason: str = ""


class ApplicationTrackingPayload(BaseModel):
    status: str | None = None
    final_greeting: str | None = None
    notes: str | None = None
    follow_status: str | None = None
    next_action_at: str | None = None


class ApiResponse(BaseModel):
    ok: bool = True
    data: Any = None
    message: str = ""
