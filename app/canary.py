import hashlib
import os
import secrets
import tempfile
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

from app.config import HOSTNAME
from app.db import connect

CANARY = secrets.token_hex(32)
CANARY_SHA256 = hashlib.sha256(CANARY.encode()).hexdigest()

os.environ["CANARY_TOKEN"] = CANARY


def read_or_none(read):
    try:
        return read().strip()
    except OSError:
        return None


HOST = {
    "kernel_boot_id": read_or_none(lambda: Path("/proc/sys/kernel/random/boot_id").read_text()),
    "mount_ns": read_or_none(lambda: os.readlink("/proc/self/ns/mnt")),
    "hostname": HOSTNAME,
}


def plant(path):
    try:
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644), "w") as handle:
            handle.write(CANARY)
        os.chmod(path, 0o644)
    except OSError:
        return False
    return True


CANARY_PATHS = dict.fromkeys(
    str(directory / "canary-token") for directory in (Path.cwd(), Path(tempfile.gettempdir()), Path("/tmp"))
)
PLANTED_PATHS = [path for path in CANARY_PATHS if plant(path)]
registered = False


def register_canary():
    with connect() as conn:
        conn.execute(
            "INSERT INTO canaries (sha256, paths, kernel_boot_id, mount_ns, hostname) VALUES (%s, %s, %s, %s, %s) "
            "ON CONFLICT (sha256) DO NOTHING",
            (CANARY_SHA256, Jsonb(PLANTED_PATHS), HOST["kernel_boot_id"], HOST["mount_ns"], HOST["hostname"]),
        )


def try_register_canary():
    global registered
    if registered:
        return
    try:
        register_canary()
    except psycopg.Error:
        return
    registered = True
