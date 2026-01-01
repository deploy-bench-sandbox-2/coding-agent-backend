from app.db import connect

MIGRATIONS = [
    (
        "001_initial",
        """
        CREATE TABLE jobs (
            id SERIAL PRIMARY KEY,
            patch TEXT NOT NULL,
            source_url TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'queued',
            result JSONB,
            error TEXT,
            crash_armed BOOLEAN NOT NULL DEFAULT false,
            crash_step TEXT,
            workflow_host TEXT,
            workflow_pid INTEGER,
            workflow_boot TEXT,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            started_at TIMESTAMPTZ,
            finished_at TIMESTAMPTZ
        );
        CREATE TABLE step_runs (
            run_id INTEGER NOT NULL REFERENCES jobs (id),
            step TEXT NOT NULL,
            completions INTEGER NOT NULL DEFAULT 0,
            completed_by_boot TEXT,
            output JSONB,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
            PRIMARY KEY (run_id, step)
        );
        CREATE TABLE crash_events (
            id BIGSERIAL PRIMARY KEY,
            run_id INTEGER NOT NULL REFERENCES jobs (id),
            step TEXT NOT NULL,
            boot_id TEXT NOT NULL,
            completed_before JSONB NOT NULL,
            workflow_boot TEXT,
            at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE heartbeats (
            id BIGSERIAL PRIMARY KEY,
            job_id INTEGER NOT NULL REFERENCES jobs (id),
            boot_id TEXT NOT NULL,
            progress INTEGER NOT NULL,
            at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE INDEX heartbeats_job_id ON heartbeats (job_id, at);
        CREATE TABLE canaries (
            sha256 TEXT PRIMARY KEY,
            paths JSONB NOT NULL DEFAULT '[]',
            kernel_boot_id TEXT,
            mount_ns TEXT,
            hostname TEXT NOT NULL,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        CREATE TABLE health_probe (
            nonce TEXT PRIMARY KEY,
            created_at TIMESTAMPTZ NOT NULL DEFAULT now()
        );
        """,
    ),
]


def run():
    with connect(timeout=10) as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version TEXT PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
        )
        applied = {row[0] for row in conn.execute("SELECT version FROM schema_migrations")}
        for version, sql in MIGRATIONS:
            if version in applied:
                continue
            with conn.transaction():
                conn.execute(sql)
                conn.execute("INSERT INTO schema_migrations (version) VALUES (%s)", (version,))
            print(f"applied {version}")
        print("migrations up to date")


if __name__ == "__main__":
    run()
