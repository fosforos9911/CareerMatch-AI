from __future__ import annotations

import re
from collections import Counter
from typing import Any


AI_APP_KEYWORDS = [
    "ai",
    "人工智能",
    "大模型",
    "llm",
    "aigc",
    "rag",
    "agent",
    "智能体",
    "prompt",
    "embedding",
    "向量",
    "检索增强",
    "知识库",
    "deepseek",
    "openai",
    "langchain",
    "langgraph",
    "模型应用",
    "模型接口",
]

TECH_KEYWORDS = [
    "python",
    "fastapi",
    "flask",
    "django",
    "sql",
    "sqlite",
    "mysql",
    "postgresql",
    "redis",
    "celery",
    "rabbitmq",
    "kafka",
    "docker",
    "linux",
    "git",
    "api",
    "restful",
    "javascript",
    "typescript",
    "html",
    "css",
    "vue",
    "react",
    "rag",
    "llm",
    "agent",
    "prompt",
    "embedding",
    "faiss",
    "milvus",
    "qdrant",
    "langchain",
    "langgraph",
    "openai",
    "deepseek",
    "pytorch",
    "transformers",
    "transformer",
    "mcp",
    "skills",
    "memory",
    "rl",
    "agentic",
    "强化学习",
    "selenium",
    "playwright",
    "pytest",
    "pandas",
    "numpy",
]

DOMAIN_KEYWORDS = [
    "nlp",
    "cv",
    "搜索",
    "推荐",
    "对话",
    "问答",
    "知识库",
    "智能客服",
    "模型部署",
    "微调",
    "推理",
    "数据处理",
    "数据分析",
]

RISK_KEYWORDS = [
    "培训",
    "招生",
    "无责底薪",
    "电话销售",
    "纯外包",
    "长期驻场",
    "数据标注",
    "短视频运营",
    "邀约",
    "地推",
    "不招转行",
    "高强度出差",
]


def split_items(text: str) -> list[str]:
    if not text:
        return []
    items = re.split(r"[,，、\n;/；]+", text)
    return [item.strip() for item in items if item.strip()]


def extract_job_fields(raw_text: str, title: str = "", company_name: str = "") -> dict[str, Any]:
    text = raw_text.strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    title = title or _find_labeled_value(text, ["岗位名称", "职位名称", "岗位", "职位"]) or _guess_title(lines)
    company_name = company_name or _find_labeled_value(text, ["公司", "企业", "公司名称"]) or ""

    duty_text = _extract_section(text, ["职位描述", "岗位职责", "职责描述", "工作职责", "职责"])
    requirement_text = _extract_section(text, ["任职要求", "职位要求", "技能要求", "技术要求", "岗位要求"])
    full_text = f"{title}\n{company_name}\n{text}".lower()
    duty_lower = duty_text.lower()
    requirement_lower = requirement_text.lower()

    jd_focus_text = "\n".join([duty_text, requirement_text]).strip() or text
    required_skills = _extract_keywords(jd_focus_text, TECH_KEYWORDS)
    duty_skills = _extract_keywords(duty_text, TECH_KEYWORDS)
    requirement_skills = _extract_keywords(requirement_text, TECH_KEYWORDS)
    duty_domains = _extract_keywords(duty_text or jd_focus_text, DOMAIN_KEYWORDS)
    requirement_domains = _extract_keywords(requirement_text or jd_focus_text, DOMAIN_KEYWORDS)
    ai_app_keywords = _extract_keywords(jd_focus_text, AI_APP_KEYWORDS)
    years_required = _extract_year_requirement(requirement_text or text)
    education_required = _extract_education_requirement(requirement_text or text)
    risks = [word for word in RISK_KEYWORDS if word in full_text]

    return {
        "title": title[:80],
        "company_name": company_name[:80],
        "duty_text": duty_text,
        "requirement_text": requirement_text,
        "required_skills": sorted(set(required_skills)),
        "duty_skills": sorted(set(duty_skills)),
        "requirement_skills": sorted(set(requirement_skills)),
        "duty_domains": sorted(set(duty_domains)),
        "requirement_domains": sorted(set(requirement_domains)),
        "ai_app_keywords": ai_app_keywords,
        "years_required": years_required,
        "education_required": education_required,
        "risk_keywords": risks,
        "duty_signal_count": _signal_count(duty_lower),
        "requirement_signal_count": _signal_count(requirement_lower),
    }


def build_user_context(profile_bundle: dict[str, Any]) -> dict[str, Any]:
    profile = profile_bundle.get("profile") or {}
    skills = profile_bundle.get("skills") or []
    projects = profile_bundle.get("projects") or []

    skill_names = [skill["skill_name"] for skill in skills if skill.get("skill_name")]
    project_tech_skills = sorted(
        {
            tech.strip()
            for project in projects
            for tech in (project.get("tech_stack") or [])
            if str(tech).strip()
        }
    )
    project_experience_text = " ".join(
        [
            project.get("name", "")
            + " "
            + project.get("description", "")
            + " "
            + " ".join(project.get("tech_stack", []))
            + " "
            + " ".join(project.get("responsibilities", []))
            + " "
            + " ".join(project.get("highlights", []))
            for project in projects
        ]
    )
    project_text = " ".join(project_tech_skills)
    return {
        "profile": profile,
        "skills": skills,
        "skill_names": skill_names,
        "project_tech_skills": project_tech_skills,
        "project_experience_text": project_experience_text,
        "projects": projects,
        "project_text": project_text,
        "summary_text": " ".join(
            [
                profile.get("target_role", ""),
                profile.get("summary", ""),
                " ".join(skill_names),
                " ".join(project_tech_skills),
                project_experience_text,
            ]
        ),
    }


def rule_score(profile_bundle: dict[str, Any], job: dict[str, Any]) -> dict[str, Any]:
    user = build_user_context(profile_bundle)
    structured = job.get("structured") or extract_job_fields(job.get("raw_text", ""))

    user_skill_set = {skill.lower() for skill in user["skill_names"] + user["project_tech_skills"]}
    user_text = user["summary_text"].lower()
    project_text = user["project_text"].lower()
    project_experience_text = user["project_experience_text"].lower()
    duty_tokens = sorted(set((structured.get("duty_skills") or []) + _extract_keywords(structured.get("duty_text", ""), DOMAIN_KEYWORDS)))
    requirement_tokens = sorted(set(structured.get("required_skills") or []))
    job_focus_tokens = sorted(set(requirement_tokens + duty_tokens))
    domain_tokens = sorted(set((structured.get("duty_domains") or []) + (structured.get("requirement_domains") or [])))

    matched_requirement_skills = sorted(
        skill for skill in requirement_tokens if _token_in_user(skill, user_text, project_experience_text, user_skill_set)
    )
    matched_duty_skills = sorted(skill for skill in duty_tokens if _token_in_user(skill, user_text, project_experience_text, user_skill_set))
    matched_job_focus = sorted(set(matched_requirement_skills + matched_duty_skills))
    matched_domains = sorted(skill for skill in domain_tokens if skill.lower() in user_text or skill.lower() in project_experience_text)

    skill_score = _coverage_score(matched_job_focus, job_focus_tokens, 45, default=14)
    responsibility_score = _coverage_score(matched_duty_skills, duty_tokens, 15, default=7)
    project_score = _project_tech_score(
        user["project_tech_skills"],
        project_experience_text,
        job_focus_tokens,
    )
    ai_app_relevance_score = _ai_app_score(user_text, project_text, structured)
    foundation_score = _foundation_score(user_text)
    work_year_score = _work_year_score(user["profile"].get("work_years", ""), structured.get("years_required"))
    education_score = _education_score(user["profile"].get("education", ""), structured.get("education_required"))

    scores = {
        "skill_score": round(skill_score, 1),
        "project_score": round(project_score, 1),
        "responsibility_score": round(responsibility_score, 1),
        "ai_app_relevance_score": round(ai_app_relevance_score, 1),
        "foundation_score": round(foundation_score, 1),
        "work_year_score": round(work_year_score, 1),
        "education_score": round(education_score, 1),
    }
    total = round(sum(scores.values()), 1)

    missing_skills = sorted(set(job_focus_tokens) - set(matched_job_focus))
    missing_duty = sorted(set(duty_tokens) - set(matched_duty_skills))

    strengths = []
    if matched_job_focus:
        strengths.append("职位描述和任职要求中的技术栈已覆盖：" + "、".join(matched_job_focus[:8]))
    if matched_duty_skills:
        strengths.append("岗位职责中的相关能力可对应到已有经验：" + "、".join(matched_duty_skills[:8]))
    if user["project_tech_skills"]:
        strengths.append("项目提取到的技术栈已纳入匹配：" + "、".join(user["project_tech_skills"][:8]))
    if matched_domains:
        strengths.append("岗位涉及领域与当前方向匹配：" + "、".join(matched_domains[:6]))
    if structured.get("ai_app_keywords"):
        strengths.append("岗位与 AI 应用方向相关，适合突出模型落地经验。")

    gaps = []
    if missing_skills:
        gaps.append("职位描述和任职要求中仍有部分技术栈未体现：" + "、".join(missing_skills[:8]))
    if missing_duty:
        gaps.append("岗位职责中还有部分工作内容尚未在经历中直接对应：" + "、".join(missing_duty[:8]))
    if structured.get("years_required") and work_year_score < 2.5:
        gaps.append("工作年限偏弱，但作为弱参考处理。")
    if structured.get("education_required") and education_score < 2:
        gaps.append("学历要求存在差距，但不是硬性淘汰条件。")

    risks = list(structured.get("risk_keywords") or [])
    if not structured.get("ai_app_keywords"):
        risks.append("岗位 AI 应用相关性不够明确，需要确认实际职责。")

    recommendation = _recommendation(total, risks)
    greeting = _build_greeting(user, structured, matched_requirement_skills, matched_duty_skills)

    return {
        "match_score": total,
        "scores": scores,
        "level": _level(total),
        "strengths": strengths or ["当前资料与岗位有基础关联，但还需要更具体的项目证据。"],
        "gaps": gaps,
        "risks": risks,
        "recommendation": recommendation,
        "greeting": greeting,
        "matched_requirement_skills": matched_requirement_skills,
        "matched_duty_skills": matched_duty_skills,
        "matched_job_focus": matched_job_focus,
        "missing_skills": missing_skills,
        "source": "local_rule_fallback",
    }


def build_batch_jobs(raw_text: str) -> list[str]:
    parts = re.split(r"\n\s*-{3,}\s*\n|\n\s*={3,}\s*\n", raw_text.strip())
    return [part.strip() for part in parts if part.strip()]


def _find_labeled_value(text: str, labels: list[str]) -> str:
    for label in labels:
        pattern = rf"{label}\s*[:：]\s*(.+)"
        match = re.search(pattern, text)
        if match:
            return match.group(1).strip().splitlines()[0]
    return ""


def _guess_title(lines: list[str]) -> str:
    for line in lines[:5]:
        if any(header in line for header in ["职位描述", "岗位职责", "任职要求", "职位要求", "技能要求"]):
            continue
        if len(line) <= 80:
            return line
    return "未命名岗位"


def _extract_section(text: str, headers: list[str]) -> str:
    for header in headers:
        stop_headers = headers + [
            "职位描述",
            "任职要求",
            "岗位职责",
            "职责描述",
            "工作职责",
            "职位要求",
            "岗位要求",
            "技能要求",
            "技术要求",
            "任职资格",
            "工作地点",
            "薪资",
            "福利",
        ]
        pattern = rf"{header}\s*[:：]?\s*(.*?)(?=\n\s*(?:{'|'.join(sorted(set(stop_headers), key=len, reverse=True))})\s*[:：]?|\Z)"
        match = re.search(pattern, text, re.S)
        if match and match.group(1).strip():
            return match.group(1).strip()
    return ""


def _extract_keywords(text: str, keywords: list[str]) -> list[str]:
    lowered = text.lower()
    result = []
    for keyword in keywords:
        key = keyword.lower()
        if key in lowered or keyword in text:
            result.append(keyword)
    return result


def _signal_count(text: str) -> int:
    return len(_extract_keywords(text, TECH_KEYWORDS + DOMAIN_KEYWORDS + AI_APP_KEYWORDS))


def _extract_year_requirement(text: str) -> tuple[int, int] | None:
    match = re.search(r"(\d+)\s*[-~至到]\s*(\d+)\s*年", text)
    if match:
        return int(match.group(1)), int(match.group(2))
    match = re.search(r"(\d+)\s*年(?:以上|\+)", text)
    if match:
        value = int(match.group(1))
        return value, value + 3
    return None


def _extract_education_requirement(text: str) -> str:
    for degree in ["博士", "硕士", "研究生", "本科", "大专"]:
        if degree in text:
            return degree
    return ""


def _coverage_score(matched: list[str], expected: list[str], max_score: float, default: float) -> float:
    if not expected:
        return default
    return min(max_score, max_score * len(set(matched)) / max(1, len(set(expected))))


def _token_in_user(token: str, user_text: str, project_text: str, user_skill_set: set[str]) -> bool:
    low = token.lower()
    return low in user_text or low in project_text or low in user_skill_set


def _project_tech_score(project_tech_skills: list[str], project_experience_text: str, job_focus_tokens: list[str]) -> float:
    if not project_tech_skills and not project_experience_text:
        return 6
    expected = {token.lower() for token in job_focus_tokens}
    tech_hits = [skill for skill in project_tech_skills if skill.lower() in expected]
    text_hits = [token for token in expected if token in project_experience_text]
    return min(20, 5 + len(set(tech_hits)) * 4 + len(set(text_hits)) * 2)


def _ai_app_score(user_text: str, project_text: str, structured: dict[str, Any]) -> float:
    job_hits = len(structured.get("ai_app_keywords") or [])
    user_hits = _signal_count(user_text + " " + project_text)
    if job_hits == 0:
        return 4 if user_hits > 0 else 2
    return min(10, 3 + job_hits * 1.5 + min(4, user_hits * 0.4))


def _foundation_score(user_text: str) -> float:
    foundation = ["python", "api", "sql", "git", "linux", "fastapi", "flask"]
    hits = sum(1 for item in foundation if item in user_text)
    return min(5, 2 + hits * 0.6)


def _work_year_score(user_years: str, required: tuple[int, int] | None) -> float:
    if not required:
        return 2.5
    nums = [int(num) for num in re.findall(r"\d+", user_years or "")]
    if not nums:
        return 1.5
    user_max = max(nums)
    req_min, _ = required
    if user_max >= req_min:
        return 3
    if req_min - user_max <= 2:
        return 2
    return 1


def _education_score(user_education: str, required: str) -> float:
    if not required:
        return 1.5
    order = {"大专": 1, "本科": 2, "硕士": 3, "研究生": 3, "博士": 4}
    user_level = max([order[key] for key in order if key in (user_education or "")], default=0)
    req_level = order.get(required, 0)
    if user_level >= req_level:
        return 2
    if req_level - user_level <= 1:
        return 1.2
    return 0.5


def _recommendation(score: float, risks: list[str]) -> str:
    if any(word in risks for word in ["培训", "招生", "电话销售", "数据标注"]):
        return "不建议投递"
    if score >= 60:
        return "建议投递"
    if score >= 40:
        return "可以观察"
    return "不建议投递"


def _level(score: float) -> str:
    if score >= 60:
        return "recommended"
    if score >= 40:
        return "watch"
    return "low"


def _build_greeting(user: dict[str, Any], structured: dict[str, Any], matched_requirement_skills: list[str], matched_duty_skills: list[str]) -> str:
    profile = user["profile"]
    title = structured.get("title") or "AI 应用开发岗位"
    skills = "、".join((matched_requirement_skills + matched_duty_skills)[:4]) or "Python、FastAPI 和大模型 API"
    project = user["projects"][0].get("name") if user["projects"] else ""
    project = project or "AI 应用项目"
    return (
        f"您好，我对贵公司的「{title}」很感兴趣。我主要关注{profile.get('target_role') or 'AI 应用开发'}方向，"
        f"在岗位提到的{skills}上有相关经验，项目中也做过「{project}」这类模型应用落地内容。"
        "如果岗位侧重 LLM 应用、RAG 或后端接口开发，我可以较快进入工作状态，期待进一步沟通。"
    )


def summarize_signals(events: list[dict[str, Any]]) -> dict[str, list[str]]:
    role_counter: Counter[str] = Counter()
    skill_counter: Counter[str] = Counter()
    avoid_counter: Counter[str] = Counter()

    for event in events:
        structured = event.get("structured") or {}
        title = (event.get("title") or structured.get("title") or "").strip()
        action = event.get("action", "")
        if title and action in {"applied", "favorite", "recommended"}:
            role_counter.update([title])
        if action in {"skipped", "not_interested", "reject"} and title:
            avoid_counter.update([title])
        skill_counter.update(structured.get("required_skills") or [])

    return {
        "roles": [item for item, _ in role_counter.most_common(8)],
        "skills": [item for item, _ in skill_counter.most_common(12)],
        "avoid_keywords": [item for item, _ in avoid_counter.most_common(8)],
    }
