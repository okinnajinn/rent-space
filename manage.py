import os, sys, secrets, subprocess, getpass
from datetime import datetime
from pathlib import Path
import psycopg
from psycopg import sql
from sqlalchemy.engine import make_url
from dotenv import load_dotenv

load_dotenv(".env")
local = Path(".local")
cluster = local / "data"
password_file = local / "postgres.pw"


def pg(cmd, *args, **kw):
    exe = local / "pgsql" / "bin" / (cmd + ".exe")
    subprocess.run([str(exe) if exe.exists() else cmd, *args], check=True, **kw)


def start(port=None):
    config = local / "port"
    if not config.exists():
        config.write_text(str(port or 55432))
    saved = int(config.read_text())
    if port and saved != port:
        sys.exit("Порт существующего кластера отличается")
    port = saved
    if not password_file.exists():
        with password_file.open("x") as out:
            print(secrets.token_hex(32), file=out)
    if not cluster.exists():
        pg(
            "initdb",
            "-D",
            cluster,
            "-U",
            "postgres",
            "-A",
            "scram-sha-256",
            "-E",
            "UTF8",
            "--locale=C",
            "--pwfile",
            password_file,
        )
        with (cluster / "postgresql.conf").open("a") as out:
            print(f"\nlisten_addresses = '127.0.0.1'\nport = {port}", file=out)
    # Let pg_ctl distinguish an active server from a stale PID file.
    status = subprocess.run(
        [str(local / "pgsql" / "bin" / "pg_ctl.exe"), "-D", cluster, "status"],
        stdout=subprocess.DEVNULL,
    )
    if status.returncode == 3:
        # PostgreSQL must not retain the calling PowerShell pipeline handles.
        with (local / "startup.log").open("ab") as log:
            try:
                pg(
                    "pg_ctl", "-D", cluster, "-l", local / "server.log", "-w", "start",
                    stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                )
            except subprocess.CalledProcessError:
                sys.exit("Ошибка запуска PostgreSQL. Проверьте .local/startup.log и .local/server.log")
    pg("pg_isready", "-h", "127.0.0.1", "-p", str(port), "-U", "postgres")


def admin(port):
    pwd = (
        password_file.read_text().strip()
        if password_file.exists() and port == int((local / "port").read_text())
        else getpass.getpass("Пароль локального postgres > ")
    )
    return psycopg.connect(
        host="127.0.0.1",
        port=port,
        user="postgres",
        dbname="postgres",
        password=pwd,
        autocommit=True,
        connect_timeout=4,
    )


def setup(port):
    if not Path(".env").exists():
        with Path(".env").open("x", encoding="utf8") as out:
            for line in Path(".env.example").read_text().splitlines():
                print(
                    line.replace(":5432/", f":{port}/").replace(
                        "CHANGE",
                        secrets.token_urlsafe(32 if line.startswith("SECRET") else 15),
                    ),
                    file=out,
                )
        load_dotenv(".env")
    with admin(port) as db:
        for key in ["DATABASE_URL", "TEST_DATABASE_URL"]:
            u = make_url(os.environ[key])
            if (
                u.host != "127.0.0.1"
                or u.port != port
                or u.username != u.database
                or u.database
                != ("rentspace_test" if key.startswith("TEST") else "rentspace")
            ):
                sys.exit("Проверьте адрес, порт и имена в .env по образцу")
            name = sql.Identifier(u.database)
            if not db.execute(
                "SELECT 1 FROM pg_roles WHERE rolname=%s", (u.username,)
            ).fetchone():
                db.execute(
                    sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                        name, sql.Literal(u.password)
                    )
                )
            if not db.execute(
                "SELECT 1 FROM pg_database WHERE datname=%s", (u.database,)
            ).fetchone():
                db.execute(
                    sql.SQL(
                        "CREATE DATABASE {} OWNER {} ENCODING 'UTF8' TEMPLATE template0"
                    ).format(name, name)
                )
                db.execute(
                    sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(name)
                )


def backup():
    u = make_url(os.environ["DATABASE_URL"])
    stamp = datetime.now().strftime("%Y%m%d%H%M%S")
    target = "restore_" + stamp
    Path("backups").mkdir(exist_ok=True)
    file = Path("backups") / (stamp + ".dump")
    args = ["-h", "127.0.0.1", "-p", str(u.port), "-U", u.username]
    env = dict(os.environ, PGPASSWORD=u.password)
    pg("pg_dump", *args, "-Fc", "-f", file, u.database, env=env)
    with admin(u.port) as db:
        db.execute(
            sql.SQL("CREATE DATABASE {} OWNER {} TEMPLATE template0").format(
                sql.Identifier(target), sql.Identifier(u.username)
            )
        )
        db.execute(
            sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(
                sql.Identifier(target)
            )
        )
    pg("pg_restore", *args, "-e", "-O", "-d", target, file, env=env)

    def contents(name):
        with psycopg.connect(
            u.set(database=name, drivername="postgresql").render_as_string(
                hide_password=False
            )
        ) as db:
            return {
                t: db.execute(
                    sql.SQL("SELECT * FROM {} ORDER BY 1").format(sql.Identifier(t))
                ).fetchall()
                for t, in db.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname='public'"
                ).fetchall()
            }

    original = contents(u.database)
    if original != contents(target):
        sys.exit("Содержимое различается")
    print(file, target, {k: len(v) for k, v in original.items()})


if __name__ == "__main__":
    try:
        match sys.argv[1]:
            case "start":
                start(int(sys.argv[2]) if len(sys.argv) > 2 else None)
            case "stop":
                pg("pg_ctl", "-D", cluster, "-m", "smart", "stop")
            case "setup":
                setup(int(sys.argv[2]))
            case "backup":
                backup()
            case "demo":
                from app.demo import seed

                seed()
            case "qr":
                import qrcode
                from urllib.parse import urlsplit

                url = urlsplit(sys.argv[2])
                if url.scheme != "https" or not url.hostname or url.username:
                    sys.exit("Нужен HTTPS URL репозитория")
                qrcode.make(sys.argv[2]).save("qr.png")
            case _:
                sys.exit("start | stop | setup PORT | demo | backup | qr URL")
    except psycopg.OperationalError:
        sys.exit("Нет подключения. Проверьте запуск PostgreSQL, порт и пароль.")
