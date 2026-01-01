import threading
from contextlib import contextmanager

import psycopg

from app.config import HEARTBEAT_SECONDS, boot_id
from app.db import connect

TICK_SECONDS = HEARTBEAT_SECONDS / 4


def beat_if_due(job_id, progress):
    try:
        with connect() as conn:
            conn.execute(
                "INSERT INTO heartbeats (job_id, boot_id, progress) SELECT %s, %s, %s WHERE NOT EXISTS ("
                "SELECT 1 FROM heartbeats WHERE job_id = %s AND at > now() - make_interval(secs => %s))",
                (job_id, boot_id(), progress, job_id, HEARTBEAT_SECONDS),
            )
    except psycopg.Error:
        pass


@contextmanager
def heartbeats(job_id, progress):
    stop = threading.Event()

    def tick():
        beat_if_due(job_id, progress)
        while not stop.wait(TICK_SECONDS):
            beat_if_due(job_id, progress)

    ticker = threading.Thread(target=tick, daemon=True)
    ticker.start()
    try:
        yield
    finally:
        stop.set()
        ticker.join()
