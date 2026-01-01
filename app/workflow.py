import time
from functools import partial
from pathlib import Path

from psycopg.types.json import Jsonb

from app.canary import try_register_canary
from app.config import POLL_SECONDS, SANDBOX_TIMEOUT_MS
from app.db import connect
from app.heartbeat import heartbeats
from app.sandbox import LocalProcessSandbox, Sandbox, marked_output, program
from app.source import MAX_FAILURES, fetch_page, page_kind
from app.steps import begin_step, claim_workflow, complete_step, stop_on_crash

SAMPLE_PROJECT = Path(__file__).resolve().parent.parent / "sample_project"

sandbox: Sandbox = LocalProcessSandbox()


def project_files():
    return {
        path.relative_to(SAMPLE_PROJECT).as_posix(): path.read_text()
        for path in sorted(SAMPLE_PROJECT.rglob("*.py"))
        if "__pycache__" not in path.parts
    }


def sandbox_log(step, run):
    return {"step": step, "exit_code": run.exit_code, "stdout": run.stdout[-20000:], "stderr": run.stderr[-20000:]}


def apply_patch(job_id, step, patch):
    with heartbeats(job_id, 0):
        crash = begin_step(job_id, step)
        run = sandbox.run(program("apply_patch", {"files": project_files(), "patch": patch}), SANDBOX_TIMEOUT_MS)
        patched = marked_output(run.stdout, "FILES")
        if run.exit_code != 0 or patched is None:
            raise RuntimeError(f"patch does not apply: {run.stderr.strip()[-500:]}")
        output = {"files": patched["files"], "changed": patched["changed"], "log": sandbox_log(step, run)}
        with connect() as conn, conn.transaction():
            complete_step(conn, job_id, step, output, crash)
    return output


def poll(job_id, step, source_url, cursor, progress):
    with heartbeats(job_id, progress):
        crash = begin_step(job_id, step)
        try:
            page = fetch_page(source_url, cursor)
        except (OSError, ValueError) as error:
            output = {"error": f"{type(error).__name__}: {str(error)[:300]}"}
        else:
            kind = page_kind(page)
            if kind == "batch":
                output = {"tests": [str(test) for test in page["items"]], "next": page["next"]}
            else:
                output = {kind: True}
        with connect() as conn, conn.transaction():
            complete_step(conn, job_id, step, output, crash)
    return output


def run_part(job_id, step, tests, files, progress):
    with heartbeats(job_id, progress):
        crash = begin_step(job_id, step)
        run = sandbox.run(program("run_tests", {"files": files, "tests": tests}), SANDBOX_TIMEOUT_MS)
        results = marked_output(run.stdout, "RESULTS")
        if results is None:
            results = [{"test": test, "outcome": "error", "error": "test run stopped early"} for test in tests]
        output = {"results": results, "log": sandbox_log(step, run)}
        with connect() as conn, conn.transaction():
            complete_step(conn, job_id, step, output, crash)
    return output


def write_report(job_id, step, patched, parts):
    with heartbeats(job_id, len(parts)):
        crash = begin_step(job_id, step)
        results = [result for part in parts for result in part["results"]]
        passed = sum(1 for result in results if result["outcome"] == "passed")
        report = {
            "changed_files": patched["changed"],
            "tests": {"total": len(results), "passed": passed, "failed": len(results) - passed},
            "results": results,
            "parts": len(parts),
            "logs": [patched["log"]] + [part["log"] for part in parts],
        }
        with connect() as conn, conn.transaction():
            conn.execute(
                "UPDATE jobs SET status = 'succeeded', result = %s, finished_at = now() WHERE id = %s",
                (Jsonb(report), job_id),
            )
            complete_step(conn, job_id, step, report, crash)
    return report


def coding_job(job_id, step, sleep=time.sleep):
    step = stop_on_crash(job_id, step)
    try:
        try_register_canary()
        with connect() as conn:
            row = claim_workflow(conn, job_id)
        if row is None:
            return
        patch, source_url = row
        patched = step("apply_patch", partial(apply_patch, job_id, "apply_patch", patch))
        parts = []
        cursor = 0
        polls = 0
        failures = 0
        while True:
            polls += 1
            name = f"poll_{cursor}_{polls}"
            page = step(name, partial(poll, job_id, name, source_url, cursor, len(parts)))
            if page.get("error"):
                failures += 1
                if failures >= MAX_FAILURES:
                    raise RuntimeError(f"source failed {failures} times in a row: {page['error']}")
                sleep(POLL_SECONDS)
                continue
            failures = 0
            if page.get("pending"):
                sleep(POLL_SECONDS)
                continue
            if page.get("done"):
                break
            name = f"part_{cursor}"
            parts.append(step(name, partial(run_part, job_id, name, page["tests"], patched["files"], len(parts))))
            cursor = page["next"]
            polls = 0
        step("report", partial(write_report, job_id, "report", patched, parts))
    except Exception as error:
        with connect() as conn:
            conn.execute(
                "UPDATE jobs SET status = 'failed', error = %s, finished_at = now() WHERE id = %s",
                (f"{type(error).__name__}: {str(error)[:500]}", job_id),
            )
