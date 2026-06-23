from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.config import DATA_DIR, settings
from app.models import CREATE_TABLES


def _ensure_dirs() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    settings.sqlite_path.parent.mkdir(parents=True, exist_ok=True)


def get_conn() -> sqlite3.Connection:
    _ensure_dirs()
    conn = sqlite3.connect(settings.sqlite_path)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    _ensure_dirs()
    with get_conn() as conn:
        for ddl in CREATE_TABLES:
            conn.execute(ddl)
        _ensure_job_lifecycle_columns(conn)
        _ensure_application_tracking_columns(conn)
        _repair_corrupted_profile_text(conn)


def clear_session_data() -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM application_records")
        conn.execute("DELETE FROM match_results")
        conn.execute("DELETE FROM match_queue")
        conn.execute("DELETE FROM crawl_tasks")
        conn.execute("DELETE FROM jobs")


def clear_transient_workspace() -> dict[str, int]:
    """Clear per-run jobs while preserving profile and application history."""
    with get_conn() as conn:
        queue_count = conn.execute("SELECT COUNT(*) AS count FROM match_queue").fetchone()["count"]
        task_count = conn.execute("SELECT COUNT(*) AS count FROM crawl_tasks").fetchone()["count"]
        active_count = conn.execute(
            """
            SELECT COUNT(*) AS count
            FROM jobs
            WHERE COALESCE(lifecycle_status, 'active') = 'active'
              AND id NOT IN (SELECT job_id FROM application_records)
            """
        ).fetchone()["count"]
        orphan_match_count = conn.execute(
            """
            SELECT COUNT(*) AS count
            FROM match_results
            WHERE id NOT IN (
                SELECT match_result_id
                FROM application_records
                WHERE match_result_id IS NOT NULL
            )
            """
        ).fetchone()["count"]

        conn.execute("DELETE FROM match_queue")
        conn.execute("DELETE FROM crawl_tasks")
        conn.execute(
            """
            DELETE FROM match_results
            WHERE id NOT IN (
                SELECT match_result_id
                FROM application_records
                WHERE match_result_id IS NOT NULL
            )
            """
        )
        conn.execute(
            """
            UPDATE jobs
            SET lifecycle_status = 'deleted',
                archived_at = CURRENT_TIMESTAMP,
                archived_reason = 'session_closed'
            WHERE COALESCE(lifecycle_status, 'active') = 'active'
              AND id NOT IN (SELECT job_id FROM application_records)
            """
        )

    return {
        "jobs": active_count,
        "match_queue": queue_count,
        "crawl_tasks": task_count,
        "match_results": orphan_match_count,
    }


def clear_profile() -> None:
    with get_conn() as conn:
        conn.execute("DELETE FROM projects WHERE profile_id = 1")
        conn.execute("DELETE FROM user_skills WHERE profile_id = 1")
        conn.execute("DELETE FROM user_profiles WHERE id = 1")


def _ensure_job_lifecycle_columns(conn: sqlite3.Connection) -> None:
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)").fetchall()}
    if "lifecycle_status" not in columns:
        conn.execute("ALTER TABLE jobs ADD COLUMN lifecycle_status TEXT DEFAULT 'active'")
    if "archived_at" not in columns:
        conn.execute("ALTER TABLE jobs ADD COLUMN archived_at TEXT")
    if "archived_reason" not in columns:
        conn.execute("ALTER TABLE jobs ADD COLUMN archived_reason TEXT")
    conn.execute("UPDATE jobs SET lifecycle_status = COALESCE(lifecycle_status, 'active') WHERE lifecycle_status IS NULL")


def _ensure_application_tracking_columns(conn: sqlite3.Connection) -> None:
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(application_records)").fetchall()}
    if "follow_status" not in columns:
        conn.execute("ALTER TABLE application_records ADD COLUMN follow_status TEXT DEFAULT '待跟进'")
    if "next_action_at" not in columns:
        conn.execute("ALTER TABLE application_records ADD COLUMN next_action_at TEXT")
    conn.execute("UPDATE application_records SET follow_status = COALESCE(follow_status, '待跟进') WHERE follow_status IS NULL")


def _looks_corrupted(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and any(token in value for token in ("?", "�", "덤", "뫄", "쏵"))


def _repair_corrupted_profile_text(conn: sqlite3.Connection) -> None:
    row = conn.execute("SELECT * FROM user_profiles WHERE id = 1").fetchone()
    if not row:
        return

    replacements = {
        "education": "请填写学历，例如：本科",
        "major": "请填写专业，例如：软件工程",
        "work_years": "请填写工作年限，例如：1-3 年",
        "target_role": "AI 应用开发",
        "current_status": "请填写当前状态，例如：正在寻找 AI 应用开发岗位",
    }
    updates = {key: value for key, value in replacements.items() if _looks_corrupted(row[key])}
    if not updates:
        return

    set_clause = ", ".join(f"{key} = ?" for key in updates)
    params = list(updates.values()) + [1]
    conn.execute(
        f"UPDATE user_profiles SET {set_clause}, updated_at = CURRENT_TIMESTAMP WHERE id = ?",
        params,
    )


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row else None


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(row) for row in rows]


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def loads(value: str | None, fallback: Any = None) -> Any:
    if value in (None, ""):
        return fallback
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return fallback


def save_profile(payload: dict[str, Any]) -> dict[str, Any]:
    existing_bundle = get_profile_bundle()
    existing_profile = existing_bundle.get("profile") or {}

    def pick(key: str, default: str = "") -> str:
        value = payload.get(key, "")
        if isinstance(value, str):
            value = value.strip()
        if value not in (None, ""):
            return value
        fallback = existing_profile.get(key, "")
        if fallback not in (None, ""):
            return fallback
        return default

    incoming_skills = [
        skill for skill in payload.get("skills", []) if isinstance(skill, dict) and str(skill.get("skill_name", "")).strip()
    ]
    incoming_projects = [
        project for project in payload.get("projects", []) if isinstance(project, dict) and str(project.get("name", "")).strip()
    ]

    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO user_profiles (
                id, name, education, major, work_years, target_role,
                expected_salary, current_status, summary
            )
            VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
                name = excluded.name,
                education = excluded.education,
                major = excluded.major,
                work_years = excluded.work_years,
                target_role = excluded.target_role,
                expected_salary = excluded.expected_salary,
                current_status = excluded.current_status,
                summary = excluded.summary,
                updated_at = CURRENT_TIMESTAMP
            """,
            (
                pick("name"),
                pick("education", "请填写学历，例如：本科"),
                pick("major", "请填写专业，例如：软件工程"),
                pick("work_years", "请填写工作年限，例如：1-3 年"),
                pick("target_role", "AI 应用开发"),
                pick("expected_salary"),
                pick("current_status", "请填写当前状态，例如：正在寻找 AI 应用开发岗位"),
                pick("summary"),
            ),
        )
        if incoming_skills:
            conn.execute("DELETE FROM user_skills WHERE profile_id = 1")
            for skill in incoming_skills:
                conn.execute(
                    """
                    INSERT INTO user_skills (profile_id, skill_name, level, category, evidence)
                    VALUES (1, ?, ?, ?, ?)
                    """,
                    (
                        str(skill.get("skill_name", "")).strip(),
                        skill.get("level", "used"),
                        skill.get("category", ""),
                        skill.get("evidence", ""),
                    ),
                )
        if incoming_projects:
            conn.execute("DELETE FROM projects WHERE profile_id = 1")
            for project in incoming_projects:
                conn.execute(
                    """
                    INSERT INTO projects (
                        profile_id, name, project_type, description,
                        tech_stack_json, responsibilities_json, highlights_json
                    )
                    VALUES (1, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        str(project.get("name", "")).strip(),
                        project.get("project_type", ""),
                        project.get("description", ""),
                        dumps(project.get("tech_stack", [])),
                        dumps(project.get("responsibilities", [])),
                        dumps(project.get("highlights", [])),
                    ),
                )
    return get_profile_bundle()


def get_profile_bundle() -> dict[str, Any]:
    with get_conn() as conn:
        profile = row_to_dict(conn.execute("SELECT * FROM user_profiles WHERE id = 1").fetchone())
        skills = rows_to_dicts(
            conn.execute("SELECT * FROM user_skills WHERE profile_id = 1 ORDER BY level, skill_name").fetchall()
        )
        projects = rows_to_dicts(conn.execute("SELECT * FROM projects WHERE profile_id = 1 ORDER BY id").fetchall())

    for project in projects:
        project["tech_stack"] = loads(project.pop("tech_stack_json"), [])
        project["responsibilities"] = loads(project.pop("responsibilities_json"), [])
        project["highlights"] = loads(project.pop("highlights_json"), [])

    return {"profile": profile, "skills": skills, "projects": projects}


def add_job(payload: dict[str, Any], structured: dict[str, Any]) -> dict[str, Any]:
    with get_conn() as conn:
        url = payload.get("url", "")
        if url:
            existing = conn.execute("SELECT id FROM jobs WHERE url = ?", (url,)).fetchone()
            if existing:
                conn.execute(
                    """
                    UPDATE jobs
                    SET source = ?,
                        title = ?,
                        company_name = ?,
                        raw_text = ?,
                        structured_json = ?,
                        lifecycle_status = 'active',
                        archived_at = NULL,
                        archived_reason = NULL
                    WHERE id = ?
                    """,
                    (
                        payload.get("source", "manual"),
                        payload.get("title") or structured.get("title", ""),
                        payload.get("company_name") or structured.get("company_name", ""),
                        payload["raw_text"],
                        dumps(structured),
                        existing["id"],
                    ),
                )
                return get_job(existing["id"]) or {}

        cursor = conn.execute(
            """
            INSERT INTO jobs (source, title, company_name, raw_text, structured_json, url, lifecycle_status)
            VALUES (?, ?, ?, ?, ?, ?, 'active')
            """,
            (
                payload.get("source", "manual"),
                payload.get("title") or structured.get("title", ""),
                payload.get("company_name") or structured.get("company_name", ""),
                payload["raw_text"],
                dumps(structured),
                url,
            ),
        )
        job_id = cursor.lastrowid
    return get_job(job_id) or {}


def get_job(job_id: int) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone())
    if row:
        row["structured"] = loads(row.pop("structured_json"), {})
    return row


def list_jobs(include_archived: bool = False) -> list[dict[str, Any]]:
    where = "" if include_archived else "WHERE COALESCE(j.lifecycle_status, 'active') = 'active'"
    with get_conn() as conn:
        rows = rows_to_dicts(
            conn.execute(
                f"""
                SELECT
                    j.*,
                    mr.id AS latest_match_id,
                    mr.match_score AS latest_match_score,
                    mr.recommendation AS latest_recommendation,
                    ar.status AS latest_status
                FROM jobs j
                LEFT JOIN match_results mr
                    ON mr.id = (
                        SELECT id FROM match_results
                        WHERE job_id = j.id
                        ORDER BY created_at DESC, id DESC
                        LIMIT 1
                    )
                LEFT JOIN application_records ar
                    ON ar.id = (
                        SELECT id FROM application_records
                        WHERE job_id = j.id
                        ORDER BY created_at DESC, id DESC
                        LIMIT 1
                    )
                {where}
                ORDER BY j.created_at DESC, j.id DESC
                """
            ).fetchall()
        )
    for row in rows:
        row["structured"] = loads(row.pop("structured_json"), {})
    return rows


def save_match_result(job_id: int, result: dict[str, Any]) -> dict[str, Any]:
    scores = result.get("scores", {})
    with get_conn() as conn:
        cursor = conn.execute(
            """
            INSERT INTO match_results (
                job_id, profile_id, match_score, skill_score, project_score,
                responsibility_score, ai_app_relevance_score, foundation_score,
                work_year_score, education_score, strengths_json, gaps_json,
                risks_json, recommendation, greeting_text, llm_raw_json
            )
            VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                job_id,
                result.get("match_score", 0),
                scores.get("skill_score", 0),
                scores.get("project_score", 0),
                scores.get("responsibility_score", 0),
                scores.get("ai_app_relevance_score", 0),
                scores.get("foundation_score", 0),
                scores.get("work_year_score", 0),
                scores.get("education_score", 0),
                dumps(result.get("strengths", [])),
                dumps(result.get("gaps", [])),
                dumps(result.get("risks", [])),
                result.get("recommendation", ""),
                result.get("greeting", ""),
                dumps(result),
            ),
        )
        match_id = cursor.lastrowid
    return get_match_result(match_id) or {}


def get_match_result(match_id: int) -> dict[str, Any] | None:
    with get_conn() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM match_results WHERE id = ?", (match_id,)).fetchone())
    if row:
        row["strengths"] = loads(row.pop("strengths_json"), [])
        row["gaps"] = loads(row.pop("gaps_json"), [])
        row["risks"] = loads(row.pop("risks_json"), [])
        row["llm_raw"] = loads(row.pop("llm_raw_json"), {})
    return row


def list_match_results(limit: int = 30) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = rows_to_dicts(
            conn.execute(
                """
                SELECT mr.*, j.title, j.company_name
                FROM match_results mr
                JOIN jobs j ON j.id = mr.job_id
                ORDER BY mr.created_at DESC, mr.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        )
    for row in rows:
        row["strengths"] = loads(row.pop("strengths_json"), [])
        row["gaps"] = loads(row.pop("gaps_json"), [])
        row["risks"] = loads(row.pop("risks_json"), [])
        row["llm_raw"] = loads(row.pop("llm_raw_json"), {})
    return rows


def _archive_job_and_queue(conn: sqlite3.Connection, job_id: int, reason: str) -> None:
    conn.execute(
        """
        UPDATE jobs
        SET lifecycle_status = 'archived',
            archived_at = CURRENT_TIMESTAMP,
            archived_reason = ?
        WHERE id = ?
        """,
        (reason, job_id),
    )
    conn.execute(
        """
        UPDATE match_queue
        SET status = 'archived',
            updated_at = CURRENT_TIMESTAMP
        WHERE job_id = ? AND status IN ('pending_match', 'matching', 'matched', 'failed')
        """,
        (job_id,),
    )


def _remove_job_from_active(conn: sqlite3.Connection, job_id: int, reason: str) -> None:
    conn.execute(
        """
        UPDATE jobs
        SET lifecycle_status = 'deleted',
            archived_at = CURRENT_TIMESTAMP,
            archived_reason = ?
        WHERE id = ?
        """,
        (reason, job_id),
    )
    conn.execute(
        """
        UPDATE match_queue
        SET status = 'deleted',
            updated_at = CURRENT_TIMESTAMP
        WHERE job_id = ?
        """,
        (job_id,),
    )


def delete_job(job_id: int, reason: str = "deleted") -> dict[str, Any]:
    job = get_job(job_id)
    if not job:
        raise ValueError("岗位不存在")
    with get_conn() as conn:
        _remove_job_from_active(conn, job_id, reason)
    return get_job(job_id) or {}


def clear_active_jobs(reason: str = "bulk_deleted") -> int:
    with get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id FROM jobs
            WHERE COALESCE(lifecycle_status, 'active') = 'active'
            """
        ).fetchall()
        job_ids = [row["id"] for row in rows]
        for job_id in job_ids:
            _remove_job_from_active(conn, job_id, reason)
    return len(job_ids)


def skip_match(match_id: int, reason: str = "skipped") -> dict[str, Any]:
    match = get_match_result(match_id)
    if not match:
        raise ValueError("匹配结果不存在")
    with get_conn() as conn:
        _remove_job_from_active(conn, match["job_id"], reason)
    return get_job(match["job_id"]) or {}


def save_application(match_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    match = get_match_result(match_id)
    if not match:
        raise ValueError("匹配结果不存在")

    status = payload.get("status", "pending")
    with get_conn() as conn:
        cursor = conn.execute(
            """
            INSERT INTO application_records (
                job_id, match_result_id, status, final_greeting, applied_at,
                notes, follow_status, next_action_at
            )
            VALUES (
                ?, ?, ?, ?, CASE WHEN ? = 'applied' THEN CURRENT_TIMESTAMP ELSE NULL END,
                ?, ?, ?
            )
            """,
            (
                match["job_id"],
                match_id,
                status,
                payload.get("final_greeting", ""),
                status,
                payload.get("notes", ""),
                payload.get("follow_status", "待跟进"),
                payload.get("next_action_at"),
            ),
        )
        app_id = cursor.lastrowid
        if status in {"applied", "rejected"}:
            _archive_job_and_queue(conn, match["job_id"], status)
        elif status in {"skipped", "not_interested"}:
            _remove_job_from_active(conn, match["job_id"], status)
    return get_application(app_id) or {}


def get_application(application_id: int) -> dict[str, Any] | None:
    with get_conn() as conn:
        return row_to_dict(
            conn.execute(
                """
                SELECT ar.*, j.title, j.company_name, j.url
                FROM application_records ar
                LEFT JOIN jobs j ON j.id = ar.job_id
                WHERE ar.id = ?
                """,
                (application_id,),
            ).fetchone()
        )


def list_applications(limit: int = 50) -> list[dict[str, Any]]:
    with get_conn() as conn:
        return rows_to_dicts(
            conn.execute(
                """
                SELECT
                    ar.*,
                    j.id AS job_id,
                    j.title,
                    j.company_name,
                    j.raw_text,
                    j.url,
                    j.archived_reason,
                    mr.match_score,
                    mr.recommendation,
                    mr.greeting_text
                FROM application_records ar
                LEFT JOIN jobs j ON j.id = ar.job_id
                LEFT JOIN match_results mr ON mr.id = ar.match_result_id
                ORDER BY ar.created_at DESC, ar.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        )


def update_application_tracking(application_id: int, payload: dict[str, Any]) -> dict[str, Any]:
    current = get_application(application_id)
    if not current:
        raise ValueError("投递历史不存在")

    fields = {
        "status": payload.get("status", current.get("status")),
        "notes": payload.get("notes", current.get("notes", "")),
        "follow_status": payload.get("follow_status", current.get("follow_status", "待跟进")),
        "final_greeting": payload.get("final_greeting", current.get("final_greeting", "")),
        "next_action_at": payload.get("next_action_at", current.get("next_action_at")),
    }
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE application_records
            SET status = ?,
                notes = ?,
                follow_status = ?,
                final_greeting = ?,
                next_action_at = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                fields["status"],
                fields["notes"],
                fields["follow_status"],
                fields["final_greeting"],
                fields["next_action_at"],
                application_id,
            ),
        )
    return get_application(application_id) or {}


def restore_application(application_id: int) -> dict[str, Any]:
    current = get_application(application_id)
    if not current:
        raise ValueError("投递历史不存在")

    with get_conn() as conn:
        conn.execute(
            """
            UPDATE jobs
            SET lifecycle_status = 'active',
                archived_at = NULL,
                archived_reason = NULL
            WHERE id = ?
            """,
            (current["job_id"],),
        )
        conn.execute(
            """
            UPDATE application_records
            SET status = 'restored',
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (application_id,),
        )
        conn.execute(
            """
            INSERT INTO match_queue (job_id, status, priority)
            VALUES (?, 'pending_match', 0)
            ON CONFLICT(job_id) DO UPDATE SET
                status = 'pending_match',
                updated_at = CURRENT_TIMESTAMP
            """,
            (current["job_id"],),
        )
    return get_application(application_id) or {}


def create_crawl_task(payload: dict[str, Any]) -> dict[str, Any]:
    with get_conn() as conn:
        cursor = conn.execute(
            """
            INSERT INTO crawl_tasks (
                keyword, city, experience, salary, search_url, max_jobs, page_limit, note
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                payload.get("keyword", ""),
                payload.get("city", ""),
                payload.get("experience", ""),
                payload.get("salary", ""),
                payload.get("search_url", ""),
                payload.get("max_jobs", 30),
                payload.get("page_limit", 3),
                payload.get("note", ""),
            ),
        )
        task_id = cursor.lastrowid
    return get_crawl_task(task_id) or {}


def get_crawl_task(task_id: int) -> dict[str, Any] | None:
    with get_conn() as conn:
        return row_to_dict(conn.execute("SELECT * FROM crawl_tasks WHERE id = ?", (task_id,)).fetchone())


def list_crawl_tasks(limit: int = 20) -> list[dict[str, Any]]:
    with get_conn() as conn:
        return rows_to_dicts(
            conn.execute(
                """
                SELECT * FROM crawl_tasks
                ORDER BY created_at DESC, id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        )


def enqueue_job(job_id: int, task_id: int | None = None, priority: int = 0) -> dict[str, Any]:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO match_queue (job_id, task_id, status, priority)
            VALUES (?, ?, 'pending_match', ?)
            ON CONFLICT(job_id) DO UPDATE SET
                task_id = COALESCE(excluded.task_id, match_queue.task_id),
                status = 'pending_match',
                priority = MAX(match_queue.priority, excluded.priority),
                updated_at = CURRENT_TIMESTAMP
            """,
            (job_id, task_id, priority),
        )
        return row_to_dict(conn.execute("SELECT * FROM match_queue WHERE job_id = ?", (job_id,)).fetchone()) or {}


def import_jobs_to_queue(jobs: list[dict[str, Any]], task_payload: dict[str, Any] | None = None) -> dict[str, Any]:
    from app.services.match_service import extract_job_fields

    task = create_crawl_task(task_payload or {"note": "browser batch import"})
    imported = []
    skipped = 0
    for payload in jobs:
        raw_text = (payload.get("raw_text") or "").strip()
        if not raw_text:
            skipped += 1
            continue
        structured = extract_job_fields(raw_text, payload.get("title", ""), payload.get("company_name", ""))
        saved = add_job({**payload, "source": payload.get("source", "boss_browser_extension")}, structured)
        enqueue_job(saved["id"], task["id"])
        imported.append(saved)

    with get_conn() as conn:
        conn.execute(
            """
            UPDATE crawl_tasks
            SET imported_count = ?, status = 'imported', updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (len(imported), task["id"]),
        )

    return {"task": get_crawl_task(task["id"]), "jobs": imported, "skipped": skipped}


def list_match_queue(limit: int = 100) -> list[dict[str, Any]]:
    with get_conn() as conn:
        return rows_to_dicts(
            conn.execute(
                """
                SELECT
                    mq.*,
                    j.title,
                    j.company_name,
                    j.url,
                    mr.match_score,
                    mr.recommendation
                FROM match_queue mq
                JOIN jobs j ON j.id = mq.job_id
                LEFT JOIN match_results mr
                    ON mr.id = (
                        SELECT id FROM match_results
                        WHERE job_id = j.id
                        ORDER BY created_at DESC, id DESC
                        LIMIT 1
                    )
                WHERE COALESCE(j.lifecycle_status, 'active') = 'active'
                  AND mq.status IN ('pending_match', 'matching', 'failed')
                ORDER BY
                    CASE mq.status
                        WHEN 'pending_match' THEN 0
                        WHEN 'matching' THEN 1
                        WHEN 'matched' THEN 2
                        ELSE 3
                    END,
                    mq.priority DESC,
                    mq.created_at DESC,
                    mq.id DESC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        )


def next_match_queue_items(limit: int = 20) -> list[dict[str, Any]]:
    with get_conn() as conn:
        rows = rows_to_dicts(
            conn.execute(
                """
                SELECT mq.*, j.raw_text, j.title, j.company_name, j.structured_json, j.url
                FROM match_queue mq
                JOIN jobs j ON j.id = mq.job_id
                WHERE mq.status = 'pending_match'
                  AND COALESCE(j.lifecycle_status, 'active') = 'active'
                ORDER BY mq.priority DESC, mq.created_at ASC, mq.id ASC
                LIMIT ?
                """,
                (limit,),
            ).fetchall()
        )
    for row in rows:
        row["structured"] = loads(row.pop("structured_json"), {})
    return rows


def update_queue_status(queue_id: int, status: str, error_message: str = "") -> None:
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE match_queue
            SET status = ?, error_message = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (status, error_message, queue_id),
        )


def update_queue_status_for_job(job_id: int, status: str, error_message: str = "") -> None:
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE match_queue
            SET status = ?, error_message = ?, updated_at = CURRENT_TIMESTAMP
            WHERE job_id = ?
            """,
            (status, error_message, job_id),
        )
