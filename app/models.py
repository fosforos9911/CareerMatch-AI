CREATE_TABLES = [
    """
    CREATE TABLE IF NOT EXISTS user_profiles (
        id INTEGER PRIMARY KEY CHECK (id = 1),
        name TEXT,
        education TEXT,
        major TEXT,
        work_years TEXT,
        target_role TEXT,
        expected_salary TEXT,
        current_status TEXT,
        summary TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS user_skills (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        profile_id INTEGER NOT NULL DEFAULT 1,
        skill_name TEXT NOT NULL,
        level TEXT NOT NULL,
        category TEXT,
        evidence TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS projects (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        profile_id INTEGER NOT NULL DEFAULT 1,
        name TEXT NOT NULL,
        project_type TEXT,
        description TEXT,
        tech_stack_json TEXT,
        responsibilities_json TEXT,
        highlights_json TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        source TEXT DEFAULT 'manual',
        title TEXT,
        company_name TEXT,
        raw_text TEXT NOT NULL,
        structured_json TEXT,
        url TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_jobs_url_unique
    ON jobs(url)
    WHERE url IS NOT NULL AND url != ''
    """,
    """
    CREATE TABLE IF NOT EXISTS crawl_tasks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        keyword TEXT,
        city TEXT,
        experience TEXT,
        salary TEXT,
        search_url TEXT,
        max_jobs INTEGER DEFAULT 30,
        page_limit INTEGER DEFAULT 3,
        note TEXT,
        status TEXT DEFAULT 'pending_import',
        imported_count INTEGER DEFAULT 0,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS match_queue (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER NOT NULL,
        task_id INTEGER,
        status TEXT DEFAULT 'pending_match',
        priority INTEGER DEFAULT 0,
        error_message TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE UNIQUE INDEX IF NOT EXISTS idx_match_queue_job_unique
    ON match_queue(job_id)
    """,
    """
    CREATE TABLE IF NOT EXISTS match_results (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER NOT NULL,
        profile_id INTEGER NOT NULL DEFAULT 1,
        match_score REAL NOT NULL,
        skill_score REAL,
        project_score REAL,
        responsibility_score REAL,
        ai_app_relevance_score REAL,
        foundation_score REAL,
        work_year_score REAL,
        education_score REAL,
        strengths_json TEXT,
        gaps_json TEXT,
        risks_json TEXT,
        recommendation TEXT,
        greeting_text TEXT,
        llm_raw_json TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS application_records (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER NOT NULL,
        match_result_id INTEGER,
        status TEXT NOT NULL,
        final_greeting TEXT,
        applied_at TEXT,
        notes TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP,
        updated_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS preference_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        job_id INTEGER,
        match_result_id INTEGER,
        action TEXT NOT NULL,
        reason TEXT,
        extracted_signals_json TEXT,
        created_at TEXT DEFAULT CURRENT_TIMESTAMP
    )
    """,
]
