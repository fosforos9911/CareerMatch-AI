from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import database as db
from app.config import BASE_DIR, settings
from app.schemas import (
    ApplicationPayload,
    ApplicationTrackingPayload,
    BatchJobPayload,
    BrowserBatchImportPayload,
    CrawlTaskPayload,
    JobPayload,
    MatchQueueRunPayload,
    ProfilePayload,
)
from app.services.llm_service import analyze_with_deepseek
from app.services.match_service import build_batch_jobs, extract_job_fields, rule_score


app = FastAPI(title=settings.app_name)
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
SESSION_STARTED_AT = datetime.now().isoformat(timespec="seconds")

static_dir = BASE_DIR / "static"
static_dir.mkdir(exist_ok=True)
app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")


@app.on_event("startup")
def startup() -> None:
    db.init_db()
    db.clear_transient_workspace()


@app.middleware("http")
async def add_utf8_headers(request: Request, call_next):
    response = await call_next(request)
    content_type = response.headers.get("content-type", "")
    if content_type.startswith("text/html"):
        response.headers["content-type"] = "text/html; charset=utf-8"
    elif content_type.startswith("text/css"):
        response.headers["content-type"] = "text/css; charset=utf-8"
    elif "javascript" in content_type:
        response.headers["content-type"] = "application/javascript; charset=utf-8"
    elif content_type.startswith("application/json"):
        response.headers["content-type"] = "application/json; charset=utf-8"
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        response.headers["cache-control"] = "no-store, max-age=0"
    return response


@app.get("/", response_class=HTMLResponse)
def index(request: Request) -> HTMLResponse:
    asset_version = str(
        max(
            (BASE_DIR / "static" / "app.css").stat().st_mtime,
            (BASE_DIR / "static" / "app.js").stat().st_mtime,
        )
    )
    return templates.TemplateResponse(
        request,
        "index.html",
        {"app_name": settings.app_name, "asset_version": asset_version},
    )


@app.get("/favicon.ico")
def favicon() -> Response:
    return Response(status_code=204)


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "app": settings.app_name, "service": "job-match-agent"}


@app.get("/api/state")
def get_state() -> dict:
    return {
        "profile_bundle": db.get_profile_bundle(),
        "jobs": db.list_jobs(),
        "matches": db.list_match_results(),
        "applications": db.list_applications(),
        "crawl_tasks": db.list_crawl_tasks(),
        "match_queue": db.list_match_queue(),
        "model_ready": bool(settings.deepseek_api_key),
        "session_started_at": SESSION_STARTED_AT,
    }


@app.post("/api/session/clear")
def clear_workspace_session() -> dict:
    return {"ok": True, "data": db.clear_transient_workspace(), "message": "岗位队列已清空"}


@app.post("/api/profile")
def save_profile(payload: ProfilePayload) -> dict:
    return {"ok": True, "data": db.save_profile(payload.model_dump())}


@app.delete("/api/profile")
def clear_profile() -> dict:
    db.clear_profile()
    return {"ok": True, "data": db.get_profile_bundle(), "message": "简历信息已清空"}


@app.post("/api/jobs")
def create_job(payload: JobPayload) -> dict:
    if not payload.raw_text.strip():
        raise HTTPException(status_code=400, detail="岗位 JD 不能为空")
    structured = extract_job_fields(payload.raw_text, payload.title, payload.company_name)
    saved = db.add_job(payload.model_dump(), structured)
    db.enqueue_job(saved["id"])
    return {"ok": True, "data": saved}


@app.post("/api/jobs/batch")
def create_jobs_batch(payload: BatchJobPayload) -> dict:
    parts = build_batch_jobs(payload.raw_text)
    created = []
    for part in parts:
        structured = extract_job_fields(part)
        saved = db.add_job({"raw_text": part, "source": payload.source}, structured)
        db.enqueue_job(saved["id"])
        created.append(saved)
    return {"ok": True, "data": created, "message": f"已添加 {len(created)} 个岗位"}


@app.post("/api/browser/ingest")
def ingest_browser_job(payload: JobPayload) -> dict:
    if not payload.raw_text.strip():
        raise HTTPException(status_code=400, detail="浏览器未读取到岗位内容")
    structured = extract_job_fields(payload.raw_text, payload.title, payload.company_name)
    saved = db.add_job({**payload.model_dump(), "source": "boss_browser_extension"}, structured)
    db.enqueue_job(saved["id"])
    return {"ok": True, "data": saved}


@app.post("/api/browser/ingest-batch")
def ingest_browser_jobs(payload: BrowserBatchImportPayload) -> dict:
    if not payload.jobs:
        raise HTTPException(status_code=400, detail="没有可导入的岗位")
    result = db.import_jobs_to_queue(
        [job.model_dump() for job in payload.jobs],
        payload.task.model_dump() if payload.task else {"note": "浏览器批量导入"},
    )
    return {"ok": True, "data": result, "message": f"已导入 {len(result['jobs'])} 个岗位"}


@app.post("/api/crawl-tasks")
def create_crawl_task(payload: CrawlTaskPayload) -> dict:
    return {"ok": True, "data": db.create_crawl_task(payload.model_dump())}


@app.get("/api/crawl-tasks")
def list_crawl_tasks() -> dict:
    return {"ok": True, "data": db.list_crawl_tasks()}


@app.get("/api/match-queue")
def list_match_queue() -> dict:
    return {"ok": True, "data": db.list_match_queue()}


@app.post("/api/match-queue/run")
def run_match_queue(payload: MatchQueueRunPayload) -> dict:
    profile_bundle = db.get_profile_bundle()
    if not profile_bundle.get("profile"):
        raise HTTPException(status_code=400, detail="请先保存简历信息")

    items = db.next_match_queue_items(payload.limit)
    matched = []
    failed = []
    for item in items:
        db.update_queue_status(item["id"], "matching")

    def analyze_item(item: dict) -> tuple[dict, dict]:
        job = {
            "id": item["job_id"],
            "raw_text": item["raw_text"],
            "title": item.get("title", ""),
            "company_name": item.get("company_name", ""),
            "url": item.get("url", ""),
            "structured": item.get("structured", {}),
        }
        result = rule_score(profile_bundle, job) if payload.mode == "local" else analyze_with_deepseek(profile_bundle, job)
        return item, result

    concurrency = max(1, min(payload.concurrency, 6))
    with ThreadPoolExecutor(max_workers=concurrency) as executor:
        future_map = {executor.submit(analyze_item, item): item for item in items}
        for future in as_completed(future_map):
            item = future_map[future]
            try:
                _, result = future.result()
                saved = db.save_match_result(item["job_id"], result)
                db.update_queue_status(item["id"], "matched")
                matched.append(saved)
            except Exception as exc:
                db.update_queue_status(item["id"], "failed", str(exc))
                failed.append({"queue_id": item["id"], "error": str(exc)})

    return {"ok": True, "data": {"matched": matched, "failed": failed}}


@app.post("/api/matches/{job_id}")
def analyze_job(job_id: int) -> dict:
    profile_bundle = db.get_profile_bundle()
    if not profile_bundle.get("profile"):
        raise HTTPException(status_code=400, detail="请先保存简历信息")
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="岗位不存在")

    result = analyze_with_deepseek(profile_bundle, job)
    saved = db.save_match_result(job_id, result)
    return {"ok": True, "data": saved}


@app.post("/api/matches/{job_id}/local")
def analyze_job_local(job_id: int) -> dict:
    profile_bundle = db.get_profile_bundle()
    if not profile_bundle.get("profile"):
        raise HTTPException(status_code=400, detail="请先保存简历信息")
    job = db.get_job(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="岗位不存在")

    result = rule_score(profile_bundle, job)
    saved = db.save_match_result(job_id, result)
    db.update_queue_status_for_job(job_id, "matched")
    return {"ok": True, "data": saved}


@app.delete("/api/jobs/{job_id}")
def delete_job(job_id: int) -> dict:
    try:
        saved = db.delete_job(job_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, "data": saved, "message": "岗位已删除"}


@app.delete("/api/jobs")
def clear_jobs() -> dict:
    count = db.clear_active_jobs()
    return {"ok": True, "data": {"deleted": count}, "message": f"已删除 {count} 个待处理岗位"}


@app.post("/api/applications/{match_id}")
def create_application(match_id: int, payload: ApplicationPayload) -> dict:
    try:
        saved = db.save_application(match_id, payload.model_dump())
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, "data": saved}


@app.patch("/api/applications/{application_id}")
def update_application_tracking(application_id: int, payload: ApplicationTrackingPayload) -> dict:
    try:
        saved = db.update_application_tracking(application_id, payload.model_dump(exclude_unset=True))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, "data": saved}


@app.post("/api/applications/{application_id}/restore")
def restore_application(application_id: int) -> dict:
    try:
        saved = db.restore_application(application_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, "data": saved}
