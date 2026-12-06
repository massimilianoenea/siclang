"""A Postgres for the tests: SIC_DATABASE_URL if set, otherwise a Docker container
(sic-postgres, image postgres:17, port 55432) started on first use and left running.
"""
import os
import shutil
import subprocess
import time

CONTAINER = "sic-postgres"
URL = "postgres://postgres:sic@localhost:55432/postgres"


def database_url() -> str | None:
    """The URL, or None when there is neither SIC_DATABASE_URL nor Docker."""
    if os.environ.get("SIC_DATABASE_URL"):
        return os.environ["SIC_DATABASE_URL"]
    if not shutil.which("docker"):
        return None
    state = subprocess.run(["docker", "inspect", "-f", "{{.State.Running}}", CONTAINER],
                           capture_output=True, text=True)
    if state.returncode != 0:
        subprocess.run(["docker", "run", "-d", "--name", CONTAINER, "-e", "POSTGRES_PASSWORD=sic",
                        "-p", "55432:5432", "postgres:17"], check=True, capture_output=True)
    elif state.stdout.strip() != "true":
        subprocess.run(["docker", "start", CONTAINER], check=True, capture_output=True)
    for _ in range(60):
        ready = subprocess.run(["docker", "exec", CONTAINER, "pg_isready", "-U", "postgres"],
                               capture_output=True)
        if ready.returncode == 0:
            return URL
        time.sleep(0.5)
    return None
