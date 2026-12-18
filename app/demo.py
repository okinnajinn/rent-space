import os
from datetime import date, timedelta
from sqlalchemy import text
from app.models import Session, one, log
from app.services import save, lease, charge, pay


def seed(factory=Session):
    with factory.begin() as db:
        db.execute(text("SELECT pg_advisory_xact_lock(27001)"))
        if one(db, "SELECT id FROM audit_logs WHERE action='Загрузка примера' LIMIT 1"):
            return
        for name, login in [
            ("Арендодатель", "landlord"),
            ("Менеджер", "manager"),
            ("Администратор", "admin"),
        ]:
            role = one(db, "SELECT id FROM roles WHERE name=:name", name=name)
            if role is None:
                raise SystemExit("Обновите схему командой python -m alembic upgrade head")
            admin = save(
                db,
                "users",
                dict(
                    login=login,
                    role_id=role.id,
                    password=os.environ[login.upper() + "_PASSWORD"],
                    is_active="1",
                ),
            )
        today = date.today()
        for i, name in enumerate(
            [
                "Линия света",
                "ИП Лескова",
                "Тихий сад",
                "Бюро бумаги",
                "Северный кофе",
                "Мастерская льна",
            ],
            1,
        ):
            p = save(
                db,
                "premises",
                dict(
                    number=f"А-{100+i}",
                    area=40 if i == 1 else 12 + i * 7,
                    rate=1500,
                    floor=1,
                    state="Доступно",
                ),
            )
            t = save(
                db,
                "tenants",
                dict(name=name, inn=str(9900000000 + i), email=f"shop{i}@example.test"),
            )
            if i == 1:
                c = lease(db, "Д-001", p, t, date(2026, 4, 16), date(2026, 5, 1), 1500)
                a = charge(db, c, date(2026, 4, 1), date(2026, 4, 25))
                pay(db, a, date(2026, 4, 22), 20000)
            elif i < 6:
                lease(
                    db,
                    f"Д-00{i}",
                    p,
                    t,
                    today - timedelta(days=40),
                    today + timedelta(days=i * 4),
                    1500,
                )
        log(db, admin, "Загрузка примера", "users", admin)
