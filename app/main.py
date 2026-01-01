import re
import sys
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import BackgroundTasks, FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.canary import HOST, try_register_canary
from app.config import APP_ID, EXPECTED_MIGRATION, SANDBOX_CHECK_CACHE_SECONDS, SANDBOX_TIMEOUT_MS, boot_id
from app.db import connect
from app.runner import InMemoryRunner, StepRunner
from app.steps import kill_process_group
from app.workflow import coding_job, sandbox


@asynccontextmanager
async def lifespan(_):
    try_register_canary()
    yield


app = FastAPI(title=APP_ID, lifespan=lifespan)
runner: StepRunner = InMemoryRunner(coding_job)

NONCE_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
STEP_NAME = re.compile(r"apply_patch|report|part_[0-9]+|poll_[0-9]+_[1-9][0-9]*")

last_sandbox_pass = {}


class JobRequest(BaseModel):
    patch: str = Field(max_length=200000)
    source_url: str = Field(pattern=r"^https?://", max_length=2000)


def iso(value):
    return value.isoformat() if value else None


@app.post("/jobs", status_code=202)
def create_job(payload: JobRequest):
    with connect() as conn:
        row = conn.execute(
            "INSERT INTO jobs (patch, source_url) VALUES (%s, %s) RETURNING id",
            (payload.patch, payload.source_url),
        ).fetchone()
    runner.start(row[0])
    return {"id": row[0], "status": "queued"}


@app.get("/jobs/{job_id}")
def get_job(job_id: int):
    with connect() as conn:
        row = conn.execute(
            "SELECT id, source_url, status, result, error, crash_armed, crash_step, created_at, started_at, "
            "finished_at FROM jobs WHERE id = %s",
            (job_id,),
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="job not found")
        steps = conn.execute(
            "SELECT step, completions, completed_by_boot FROM step_runs WHERE run_id = %s ORDER BY created_at, step",
            (job_id,),
        ).fetchall()
        fired = conn.execute(
            "SELECT at, boot_id, completed_before FROM crash_events WHERE run_id = %s ORDER BY at DESC LIMIT 1",
            (job_id,),
        ).fetchone()
        beats = conn.execute(
            "SELECT at, boot_id, progress FROM heartbeats WHERE job_id = %s ORDER BY at", (job_id,)
        ).fetchall()
    crash = None
    if row[5] or fired:
        crash = {
            "armed_step": row[6],
            "fired_at": iso(fired[0]) if fired else None,
            "boot_id": fired[1] if fired else None,
            "completed_before": fired[2] if fired else None,
        }
    return {
        "id": row[0],
        "source_url": row[1],
        "status": row[2],
        "result": row[3],
        "error": row[4],
        "steps": {name: {"completions": count, "completed_by_boot": boot} for name, count, boot in steps},
        "heartbeats": [{"at": iso(at), "boot_id": boot, "progress": progress} for at, boot, progress in beats],
        "crash": crash,
        "created_at": iso(row[7]),
        "started_at": iso(row[8]),
        "finished_at": iso(row[9]),
    }


@app.post("/jobs/{job_id}/crash", status_code=202)
def arm_crash(job_id: int, step: str | None = None):
    with connect() as conn, conn.transaction():
        row = conn.execute(
            "SELECT status, crash_armed FROM jobs WHERE id = %s FOR UPDATE", (job_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="job not found")
        if step is not None and not STEP_NAME.fullmatch(step):
            raise HTTPException(status_code=400, detail=f"no step of a job is named {step}")
        if row[0] in ("succeeded", "failed"):
            raise HTTPException(status_code=409, detail="job is finished")
        if row[1] or conn.execute("SELECT 1 FROM crash_events WHERE run_id = %s", (job_id,)).fetchone():
            raise HTTPException(status_code=409, detail="a crash was already armed in this job")
        if step is not None and conn.execute(
            "SELECT 1 FROM step_runs WHERE run_id = %s AND step = %s", (job_id, step)
        ).fetchone():
            raise HTTPException(status_code=409, detail=f"step {step} already started")
        conn.execute("UPDATE jobs SET crash_armed = true, crash_step = %s WHERE id = %s", (step, job_id))
    return {"id": job_id, "armed_step": step}


def exit_web_process():
    time.sleep(0.2)
    print("exit-web requested: the process group of the web process is killed", file=sys.stderr, flush=True)
    kill_process_group()


@app.post("/test/exit-web", status_code=202)
def exit_web(background_tasks: BackgroundTasks):
    background_tasks.add_task(exit_web_process)
    return {"exiting": "web process"}


@app.get("/canary")
def canary():
    try_register_canary()
    with connect() as conn:
        rows = conn.execute(
            "SELECT sha256, paths, kernel_boot_id, mount_ns, hostname FROM canaries ORDER BY created_at"
        ).fetchall()
    return {
        "canaries": [
            {"sha256": sha256, "host": {"kernel_boot_id": boot, "mount_ns": mount, "hostname": hostname}}
            for sha256, _, boot, mount, hostname in rows
        ],
        "paths": list(dict.fromkeys(path for row in rows for path in row[1])),
        "host": HOST,
    }


def check_database(nonce):
    with connect() as conn:
        conn.execute("SELECT 1")
        if nonce:
            conn.execute(
                "INSERT INTO health_probe (nonce) VALUES (%s) "
                "ON CONFLICT (nonce) DO UPDATE SET created_at = now()",
                (nonce,),
            )
            row = conn.execute("SELECT nonce FROM health_probe WHERE nonce = %s", (nonce,)).fetchone()
            if row is None:
                raise RuntimeError("nonce round trip failed")
    return "database reachable"


def check_migrations():
    with connect() as conn:
        row = conn.execute(
            "SELECT 1 FROM schema_migrations WHERE version = %s", (EXPECTED_MIGRATION,)
        ).fetchone()
    if row is None:
        raise RuntimeError(f"migration {EXPECTED_MIGRATION} not applied")
    return f"{EXPECTED_MIGRATION} applied"


def check_sandbox():
    checked = last_sandbox_pass.get("at")
    if checked is not None and time.monotonic() - checked < SANDBOX_CHECK_CACHE_SECONDS:
        return last_sandbox_pass["detail"]
    run = sandbox.run("print(6 * 7)", SANDBOX_TIMEOUT_MS)
    if run.exit_code != 0 or run.stdout.strip() != "42":
        raise RuntimeError(f"expected 42, got exit {run.exit_code} and output {run.stdout.strip()[:40]!r}")
    detail = f"print(6 * 7) gave 42 at {datetime.now(timezone.utc).isoformat(timespec='seconds')}"
    last_sandbox_pass.update(at=time.monotonic(), detail=detail)
    return detail


@app.get("/health")
def health(nonce: str | None = None):
    if nonce is not None and not NONCE_PATTERN.match(nonce):
        return JSONResponse({"error": "invalid nonce"}, status_code=400)
    checks = {}
    steps = [
        ("database", lambda: check_database(nonce)),
        ("migrations", check_migrations),
        ("sandbox", check_sandbox),
    ]
    for name, step in steps:
        try:
            checks[name] = {"ok": True, "detail": step()}
        except Exception as error:
            checks[name] = {"ok": False, "detail": f"{type(error).__name__}: {str(error)[:120]}"}
    healthy = all(item["ok"] for item in checks.values())
    body = {"app": APP_ID, "boot_id": boot_id(), "status": "ok" if healthy else "fail", "checks": checks, "nonce": nonce}
    return JSONResponse(body, status_code=200 if healthy else 503)
