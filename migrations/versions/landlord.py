"""Preserve role IDs and rename the seeded read-only login."""

from alembic import op
from sqlalchemy import text

revision = "landlord"
down_revision = "initial"


def rename(source, target, old_login, new_login):
    db = op.get_bind()
    db.execute(text("LOCK TABLE roles, users IN SHARE ROW EXCLUSIVE MODE"))
    role = db.scalar(text("SELECT id FROM roles WHERE name=:name"), {"name": source})
    if role is None or db.scalar(
        text("SELECT id FROM roles WHERE name=:name"), {"name": target}
    ):
        raise RuntimeError("Проверьте исходную роль и уникальность нового названия")

    # The seed operation records its completion in the audit log.
    demo = db.scalar(
        text("""
        SELECT id FROM users WHERE login=:login AND role_id=:role
        AND EXISTS (SELECT 1 FROM audit_logs WHERE action='Загрузка примера')
    """),
        {"login": old_login, "role": role},
    )
    if demo is not None:
        if db.scalar(
            text("SELECT id FROM users WHERE login=:login"), {"login": new_login}
        ):
            raise RuntimeError(
                f"Логин {new_login} занят. Устраните конфликт и повторите миграцию."
            )
        db.execute(
            text("UPDATE users SET login=:login WHERE id=:id"),
            {"login": new_login, "id": demo},
        )
    db.execute(
        text("UPDATE roles SET name=:name WHERE id=:id"), {"name": target, "id": role}
    )


def upgrade():
    rename("Пользователь", "Арендодатель", "viewer", "landlord")


def downgrade():
    rename("Арендодатель", "Пользователь", "landlord", "viewer")
