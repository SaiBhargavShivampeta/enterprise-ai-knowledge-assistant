"""Run tests inside a disposable PostgreSQL database without using application credentials."""

import os
import secrets
import subprocess
import sys
import time

import psycopg


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


if __name__ == "__main__":
    password = secrets.token_hex(32)
    os.environ["POSTGRES_PASSWORD"] = password
    container = docker(
        "run",
        "-d",
        "--rm",
        "--tmpfs",
        "/var/lib/postgresql/data",
        "-e",
        "POSTGRES_PASSWORD",
        "-p",
        "127.0.0.1::5432",
        "pgvector/pgvector:pg17",
    )
    try:
        port = docker("port", container, "5432/tcp").split(":")[-1]
        url = f"postgresql://postgres:{password}@127.0.0.1:{port}/postgres"
        for _ in range(60):
            try:
                with psycopg.connect(url, connect_timeout=2) as conn:
                    conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
                    conn.execute("CREATE ROLE workspace LOGIN")
                    conn.execute("GRANT CREATE ON SCHEMA public TO workspace")
                    from psycopg import sql

                    conn.execute(
                        sql.SQL("ALTER ROLE workspace PASSWORD {}").format(
                            sql.Literal(password)
                        )
                    )
                break
            except psycopg.OperationalError:
                time.sleep(1)
        else:
            sys.exit("Database unavailable")
        os.environ["TEMP_TEST_POSTGRES"] = url.replace("//postgres:", "//workspace:")
        subprocess.run([sys.executable, "-m", "pytest", "-q", "--tb=short"], check=True)
        docker(
            "exec",
            container,
            "pg_dump",
            "-U",
            "postgres",
            "-Fc",
            "--exclude-table-data=sessions",
            "-f",
            "/tmp/fixture.dump",
            "postgres",
        )
        docker("exec", container, "createdb", "-U", "postgres", "restored")
        docker(
            "exec",
            container,
            "pg_restore",
            "-U",
            "postgres",
            "--exit-on-error",
            "-d",
            "restored",
            "/tmp/fixture.dump",
        )
        query = "SELECT doc,ordinal,page,passage,embedding::text FROM chunks ORDER BY doc,ordinal"
        with (
            psycopg.connect(url) as original,
            psycopg.connect(url.rsplit("/", 1)[0] + "/restored") as other,
        ):
            restored = other.execute(query).fetchall()
            assert restored and restored == original.execute(query).fetchall()
            assert other.execute("SELECT count(*) FROM sessions").fetchone()[0] == 0
            print("PostgreSQL restore verified", len(restored), "passages and vectors")
    finally:
        docker("stop", container)
