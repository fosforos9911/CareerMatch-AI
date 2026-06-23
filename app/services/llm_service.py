from __future__ import annotations

import json
import re
from typing import Any

from app.config import settings
from app.services.match_service import rule_score


def analyze_with_deepseek(profile_bundle: dict[str, Any], job: dict[str, Any]) -> dict[str, Any]:
    fallback = rule_score(profile_bundle, job)
    if not settings.deepseek_api_key:
        fallback["llm_notice"] = "未配置 DEEPSEEK_API_KEY，当前结果来自本地规则评分。"
        return fallback

    try:
        from openai import OpenAI

        client = OpenAI(api_key=settings.deepseek_api_key, base_url=settings.deepseek_base_url, timeout=12)
        prompt = _build_prompt(profile_bundle, job, fallback)
        response = client.chat.completions.create(
            model=settings.deepseek_model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "你是 AI 应用开发求职匹配分析助手。"
                        "只能根据职位描述和任职要求中提到的技术栈、涉及领域，"
                        "对照用户自身技术栈和项目经历中能证明的能力评分。"
                        "历史投递记录只用于保存记录，不参与投递分数和投递决策。"
                        "请严格输出 JSON，不要输出 Markdown。"
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0.2,
            max_tokens=900,
        )
        content = response.choices[0].message.content or ""
        parsed = _parse_json(content)
        return _merge_with_fallback(parsed, fallback)
    except Exception as exc:
        fallback["llm_notice"] = f"DeepSeek 调用失败，已使用本地规则评分：{exc}"
        return fallback


def _build_prompt(profile_bundle: dict[str, Any], job: dict[str, Any], fallback: dict[str, Any]) -> str:
    profile = profile_bundle.get("profile") or {}
    skills = [item.get("skill_name", "") for item in profile_bundle.get("skills", []) if item.get("skill_name")]
    projects = []
    for project in profile_bundle.get("projects", [])[:4]:
        projects.append(
            {
                "name": project.get("name", ""),
                "tech_stack": project.get("tech_stack", []),
                "responsibilities": project.get("responsibilities", [])[:5],
                "highlights": project.get("highlights", [])[:5],
            }
        )
    structured = job.get("structured") or {}
    return json.dumps(
        {
            "task": "只围绕职位描述和任职要求，分析 AI 应用开发求职者与岗位技术栈/领域要求的硬匹配程度，并生成打招呼语。",
            "scoring_rule": {
                "total": 100,
                "skill_score": 45,
                "project_score": 20,
                "responsibility_score": 15,
                "ai_app_relevance_score": 10,
                "foundation_score": 5,
                "work_year_score": 3,
                "education_score": 2,
                "note": "职位描述和任职要求是岗位侧唯一重点；用户偏好、地区偏好、历史喜好不参与投递分数。",
            },
            "user": {
                "education": profile.get("education", ""),
                "work_years": profile.get("work_years", ""),
                "target_role": profile.get("target_role", ""),
                "summary": profile.get("summary", ""),
                "skills": skills,
                "projects": projects,
            },
            "job": {
                "title": job.get("title") or structured.get("title", ""),
                "company_name": job.get("company_name") or structured.get("company_name", ""),
                "duty_text": structured.get("duty_text", ""),
                "requirement_text": structured.get("requirement_text", ""),
                "required_skills": structured.get("required_skills", []),
                "duty_skills": structured.get("duty_skills", []),
                "ai_app_keywords": structured.get("ai_app_keywords", []),
                "years_required": structured.get("years_required"),
                "education_required": structured.get("education_required", ""),
            },
            "local_rule_reference": {
                "match_score": fallback.get("match_score"),
                "scores": fallback.get("scores", {}),
                "strengths": fallback.get("strengths", [])[:5],
                "gaps": fallback.get("gaps", [])[:5],
                "risks": fallback.get("risks", [])[:5],
                "recommendation": fallback.get("recommendation", ""),
            },
            "output_schema": {
                "match_score": "number",
                "scores": {
                    "skill_score": "number",
                    "project_score": "number",
                    "responsibility_score": "number",
                    "ai_app_relevance_score": "number",
                    "foundation_score": "number",
                    "work_year_score": "number",
                    "education_score": "number",
                },
                "level": "strong/recommended/watch/low",
                "strengths": ["string"],
                "gaps": ["string"],
                "risks": ["string"],
                "recommendation": "强烈建议投递/建议投递/可以观察/不建议投递",
                "greeting": "不超过 150 字的岗位定制打招呼语",
            },
        },
        ensure_ascii=False,
    )


def _parse_json(content: str) -> dict[str, Any]:
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", content, re.S)
        if not match:
            raise
        return json.loads(match.group(0))


def _merge_with_fallback(parsed: dict[str, Any], fallback: dict[str, Any]) -> dict[str, Any]:
    result = dict(fallback)
    result.update({key: value for key, value in parsed.items() if value not in (None, "")})
    result["scores"] = {**fallback.get("scores", {}), **(parsed.get("scores") or {})}
    result["source"] = "deepseek"
    return result
