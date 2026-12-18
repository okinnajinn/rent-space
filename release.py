"""Сборка из проверяемого списка исходников локального Git."""

from hashlib import sha256
from pathlib import Path
import subprocess
from zipfile import ZipFile, ZIP_DEFLATED
from dotenv import dotenv_values

target = Path("dist/RentSpace-1.0.1.zip")
target.parent.mkdir(exist_ok=True)
names = (
    subprocess.check_output(["git", "ls-files", "-z"]).decode().strip("\0").split("\0")
)
allowed = {
    ".gitignore",
    ".env.example",
    "README.md",
    "requirements.txt",
    "setup.ps1",
    "alembic.ini",
    "run.py",
    "manage.py",
    "benchmark.py",
    "browser_check.py",
    "release.py",
}
secrets = [v.encode() for v in dotenv_values(".env").values() if v and len(v) > 8]
for name in names:
    p = Path(name)
    if name not in allowed and not (
        p.parts[0] in ("app", "migrations", "docs", "tests")
        and p.suffix in (".py", ".sql", ".html", ".css", ".js", ".png", ".md", ".txt")
        and not name.startswith("docs/input/")
    ):
        raise ValueError(name)
    if p.is_symlink() or any(v in p.read_bytes() for v in secrets):
        raise ValueError(name)
with ZipFile(target, "w", ZIP_DEFLATED) as z:
    for name in names:
        z.write(name, name)
with ZipFile(target) as z:
    assert z.testzip() is None and z.namelist() == names
    assert all(z.read(n) == Path(n).read_bytes() for n in names)
digest = sha256(target.read_bytes()).hexdigest()
target.with_suffix(".zip.sha256").write_text(
    f"{digest}  {target.name}\n", encoding="ascii"
)
print(target, len(names), digest)
