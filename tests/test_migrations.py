from uuid import uuid4

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from app.models import connect


@pytest.fixture
def schema():
    engine = connect("TEST_DATABASE_URL")
    assert engine.url.database == engine.url.username == "rentspace_test"
    name = "upgrade_" + uuid4().hex
    with engine.begin() as conn:
        conn.execute(text("CREATE SCHEMA " + name))
        conn.execute(text("SET LOCAL search_path TO " + name))
        cfg = Config("alembic.ini")
        cfg.attributes["connection"] = conn
        yield cfg, conn
        conn.execute(text("DROP SCHEMA " + name + " CASCADE"))
    engine.dispose()


def test_clean_install(schema):
    cfg, db = schema
    command.upgrade(cfg, "head")
    assert db.execute(text("SELECT name FROM roles ORDER BY id")).scalars().all() == [
        "Арендодатель",
        "Менеджер",
        "Администратор",
    ]
    assert db.scalar(text("SELECT count(*) FROM users")) == 0


@pytest.mark.parametrize("conflict", [False, True])
def test_upgrade_accounts(schema, conflict):
    cfg, db = schema
    command.upgrade(cfg, "initial")
    db.execute(
        text(
            """INSERT INTO users (role_id,login,password_hash)
        VALUES (1,'viewer','test-hash'), (1,'second','other-hash'), (3,'admin','admin-hash')"""
        )
    )
    db.execute(
        text(
            "INSERT INTO audit_logs(user_id,action,entity) VALUES(3,'Загрузка примера','users'),(1,'Вход','users')"
        )
    )
    if conflict:
        db.execute(
            text(
                "INSERT INTO users(role_id,login,password_hash) VALUES(2,'landlord','test-hash')"
            )
        )

    def users():
        return db.execute(
            text(
                "SELECT id,role_id,password_hash,is_active,version FROM users ORDER BY id"
            )
        ).all()

    before = users()
    if conflict:
        with pytest.raises(RuntimeError, match="занят"):
            command.upgrade(cfg, "head")
    else:
        command.upgrade(cfg, "head")
    assert users() == before
    assert db.scalar(text("SELECT name FROM roles WHERE id=1")) == (
        "Пользователь" if conflict else "Арендодатель"
    )
    assert db.scalar(text("SELECT login FROM users WHERE id=1")) == (
        "viewer" if conflict else "landlord"
    )
    assert db.scalar(text("SELECT login FROM users WHERE id=2")) == "second"
    assert db.scalar(text("SELECT user_id FROM audit_logs WHERE action='Вход'")) == 1
