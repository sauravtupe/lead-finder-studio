"""
app.py — FastAPI backend for the Email Scraper web app.

Serves the frontend and exposes a small JSON API:
    POST /api/upload                 -> start a scraping job, returns {job_id, total}
    GET  /api/status/{job_id}        -> live progress
    GET  /api/results/{job_id}       -> summary + preview rows once complete
    GET  /api/download/{job_id}/{kind}  kind = success | failed

Jobs run in a background thread and live in memory (lost on restart) — which is
fine for a single-user local tool. Run with:  uvicorn app:app --reload
"""

import io
import os
import tempfile
import threading
import uuid

import pandas as pd
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles

import scraper

app = FastAPI(title="Email Scraper")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")
# Per-job working files (the two generated downloads) live here.
WORK_DIR = os.path.join(tempfile.gettempdir(), "email_scraper_jobs")
os.makedirs(WORK_DIR, exist_ok=True)

ALLOWED_EXTENSIONS = (".csv", ".xlsx", ".xls")
PREVIEW_ROWS = 50  # rows sent to the UI for the on-screen preview tables

# In-memory job registry: job_id -> dict
JOBS = {}
JOBS_LOCK = threading.Lock()


# --------------------------------------------------------------------------- #
# Background worker
# --------------------------------------------------------------------------- #
def run_job(job_id, df, website_col, ext, original_stem):
    """Scrape the whole dataframe, split results, and write the two files."""
    job = JOBS[job_id]

    def on_progress(done, total, result):
        # Cheap, lock-free updates — only ints are written.
        job["done"] = done
        if scraper.is_success(result):
            job["found"] = job.get("found", 0) + 1
        else:
            job["missing"] = job.get("missing", 0) + 1

    try:
        results = scraper.scrape_dataframe(df, website_col, progress=on_progress)

        # Attach Email + Status columns, preserving all original columns.
        email_col = scraper.find_column(df, scraper.EMAIL_COLUMN) or "Email"
        df[email_col] = results
        df[_unique_status_name(df)] = [scraper.status_label(r) for r in results]

        success_mask = [scraper.is_success(r) for r in results]
        success_df = df[success_mask].copy()
        failed_df = df[[not s for s in success_mask]].copy()

        success_path = os.path.join(WORK_DIR, f"{job_id}_successful{ext}")
        failed_path = os.path.join(WORK_DIR, f"{job_id}_unsuccessful{ext}")
        scraper.write_table(success_df, success_path)
        scraper.write_table(failed_df, failed_path)

        job.update(
            status="done",
            success_count=int(sum(success_mask)),
            failed_count=int(len(results) - sum(success_mask)),
            success_path=success_path,
            failed_path=failed_path,
            success_name=f"{original_stem}_successful{ext}",
            failed_name=f"{original_stem}_unsuccessful{ext}",
            success_preview=_preview(success_df),
            failed_preview=_preview(failed_df),
            columns=[str(c) for c in df.columns],
        )
    except Exception as exc:  # pragma: no cover - defensive
        job.update(status="error", error=str(exc))


def _unique_status_name(df):
    """Pick a Status column name that doesn't collide with existing columns."""
    existing = {str(c).strip().lower() for c in df.columns}
    name = "Status"
    if name.lower() not in existing:
        return name
    i = 2
    while f"Status {i}".lower() in existing:
        i += 1
    return f"Status {i}"


def _preview(df):
    """Return up to PREVIEW_ROWS rows as JSON-safe records for the UI tables."""
    head = df.head(PREVIEW_ROWS).where(pd.notna(df.head(PREVIEW_ROWS)), None)
    return head.astype(object).where(pd.notna(head), None).to_dict(orient="records")


# --------------------------------------------------------------------------- #
# API
# --------------------------------------------------------------------------- #
@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    filename = file.filename or "upload"
    stem, ext = os.path.splitext(filename)
    ext = ext.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(400, f"Unsupported file type '{ext}'. Use CSV or Excel.")

    raw = await file.read()
    try:
        if ext in (".xlsx", ".xls"):
            df = pd.read_excel(io.BytesIO(raw))
        else:
            df = pd.read_csv(io.BytesIO(raw))
    except Exception as exc:
        raise HTTPException(400, f"Could not read the file: {exc}")

    if df.empty:
        raise HTTPException(400, "The file has no rows.")

    website_col = scraper.find_column(df, scraper.WEBSITE_COLUMN)
    if website_col is None:
        raise HTTPException(
            400,
            "No 'website' column found. Columns present: "
            + ", ".join(str(c) for c in df.columns),
        )

    job_id = uuid.uuid4().hex
    with JOBS_LOCK:
        JOBS[job_id] = {
            "status": "running",
            "done": 0,
            "found": 0,
            "missing": 0,
            "total": int(len(df)),
        }

    thread = threading.Thread(
        target=run_job,
        args=(job_id, df, website_col, ext, stem),
        daemon=True,
    )
    thread.start()

    return {"job_id": job_id, "total": int(len(df))}


@app.get("/api/status/{job_id}")
def status(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job.")
    total = job["total"]
    done = job.get("done", 0)
    return {
        "status": job["status"],
        "done": done,
        "total": total,
        "percent": round(done / total * 100) if total else 100,
        "found": job.get("found", 0),
        "missing": job.get("missing", 0),
        "success_count": job.get("success_count"),
        "failed_count": job.get("failed_count"),
        "error": job.get("error"),
    }


@app.get("/api/results/{job_id}")
def results(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job.")
    if job["status"] != "done":
        raise HTTPException(409, "Job not finished yet.")
    return {
        "total": job["total"],
        "success_count": job["success_count"],
        "failed_count": job["failed_count"],
        "columns": job["columns"],
        "success_preview": job["success_preview"],
        "failed_preview": job["failed_preview"],
        "success_name": job["success_name"],
        "failed_name": job["failed_name"],
    }


@app.get("/api/download/{job_id}/{kind}")
def download(job_id: str, kind: str):
    job = JOBS.get(job_id)
    if not job or job["status"] != "done":
        raise HTTPException(404, "Result not available.")
    if kind == "success":
        path, name = job["success_path"], job["success_name"]
    elif kind == "failed":
        path, name = job["failed_path"], job["failed_name"]
    else:
        raise HTTPException(400, "kind must be 'success' or 'failed'.")
    return FileResponse(path, filename=name)


# --------------------------------------------------------------------------- #
# Frontend
# --------------------------------------------------------------------------- #
@app.get("/", response_class=HTMLResponse)
def index():
    with open(os.path.join(STATIC_DIR, "index.html"), encoding="utf-8") as f:
        return f.read()


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
