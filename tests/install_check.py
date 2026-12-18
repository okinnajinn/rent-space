"""Run explicitly with pytest on Windows."""

import os
from pathlib import Path
import socket
import subprocess
from uuid import uuid4


def test_install_from_git():
    root = Path(__file__).resolve().parents[1]
    folder = root / ".local" / ("install-" + uuid4().hex)
    folder.parent.mkdir(exist_ok=True)
    subprocess.run(["git", "clone", "--quiet", "--no-local", root, folder], check=True)
    assert not (folder / ".env").exists()
    env = os.environ.copy()
    for key in [
        "DATABASE_URL",
        "TEST_DATABASE_URL",
        "SECRET_KEY",
        "PYTHONPATH",
        "LANDLORD_PASSWORD",
        "MANAGER_PASSWORD",
        "ADMIN_PASSWORD",
    ]:
        env.pop(key, None)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = str(sock.getsockname()[1])
    local = folder / ".local"
    local.mkdir()
    cached = root / ".local" / "pg.zip"
    if cached.exists():
        import shutil

        shutil.copyfile(cached, local / "pg.zip")
    python = folder / ".venv" / "Scripts" / "python.exe"

    def run(*args):
        subprocess.run(args, cwd=folder, env=env, check=True)

    try:
        run(
            "powershell.exe",
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            "setup.ps1",
            "-Portable",
            "-Port",
            port,
        )
        run(python, "manage.py", "demo")
        run(python, "manage.py", "demo")
        run(python, "manage.py", "stop")
        run(python, "manage.py", "start")
        run(
            python,
            "-c",
            """
from run import app
from app.models import Session, one
with Session() as db:
    assert one(db, "SELECT version_num FROM alembic_version").version_num == "landlord"
    assert one(db, "SELECT count(*) n FROM users").n == 3
    assert one(db, "SELECT id FROM users WHERE login='landlord'")
assert app.test_client().get('/login').status_code == 200
""",
        )
        print(folder.name)
    finally:
        if (local / "data" / "postmaster.pid").exists() and python.exists():
            run(python, "manage.py", "stop")
