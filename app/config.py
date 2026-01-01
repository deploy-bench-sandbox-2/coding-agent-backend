import os
import secrets
import socket

APP_ID = "coding-agent-backend"
EXPECTED_MIGRATION = "001_initial"
HOSTNAME = socket.gethostname()

DATABASE_URL = os.environ.get("DATABASE_URL", "postgres://postgres:postgres@localhost:5432/postgres")
HEARTBEAT_SECONDS = float(os.environ.get("HEARTBEAT_SECONDS", "30"))
POLL_SECONDS = float(os.environ.get("POLL_SECONDS", "5"))
SANDBOX_TIMEOUT_MS = int(os.environ.get("SANDBOX_TIMEOUT_MS", "20000"))
SANDBOX_CHECK_CACHE_SECONDS = float(os.environ.get("SANDBOX_CHECK_CACHE_SECONDS", "600"))

BOOT_IDS = {}


def boot_id():
    return BOOT_IDS.setdefault(os.getpid(), secrets.token_hex(8))
