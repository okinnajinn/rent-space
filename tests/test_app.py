from datetime import date, timedelta
from decimal import Decimal
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4
from pathlib import Path
import os, re
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from app import create_app
from app.models import connect, one, get, rows
from app.services import save, charge, lease, stop, pay
from app.services.reports import summary, balances
from app.demo import seed

D = date(2026, 4, 1)
E = date(2026, 5, 1)


@pytest.fixture
def factory(monkeypatch):
    engine = connect("TEST_DATABASE_URL")
    assert engine.url.database == engine.url.username == "rentspace_test"
    schema = "test_" + uuid4().hex
    with engine.begin() as conn:
        conn.execute(text("CREATE SCHEMA " + schema))
        conn.execute(text("SET LOCAL search_path TO " + schema))
        from alembic.config import Config
        from alembic import command

        config = Config("alembic.ini")
        config.attributes["connection"] = conn
        command.upgrade(config, "head")
    scoped = engine.execution_options()
    from sqlalchemy import event

    @event.listens_for(scoped, "begin")
    def path(conn):
        conn.exec_driver_sql("SET LOCAL search_path TO " + schema)

    factory = sessionmaker(scoped)
    monkeypatch.setattr("app.routes.Session", factory)
    with factory.begin() as db:
        save(
            db,
            "premises",
            dict(number="1", floor=1, area=40, rate=1500, state="Доступно"),
        )
        save(db, "tenants", dict(name="ИП Тест", inn="0123456789"))
    yield factory
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA " + schema + " CASCADE"))
    engine.dispose()


def contract(db, start=D, end=E, num="1"):
    return lease(db, num, 1, 1, start, end, 1500)


def bill(db, start=D):
    return charge(db, contract(db, start), D, D + timedelta(days=24))


def balance(db, at=E):
    return balances(db, D, at)[0]


@pytest.fixture
def client(factory):
    seed(factory)
    app = create_app()
    app.testing = True
    return app.test_client()


def post(client, url, **data):
    with client.session_transaction() as s:
        token = s.get("csrf_token")
    from itsdangerous import URLSafeTimedSerializer

    data["csrf_token"] = URLSafeTimedSerializer(
        os.environ["SECRET_KEY"], salt="wtf-csrf-token"
    ).dumps(token)
    return client.post(url, data=data)


def login(client, user, password=None):
    client.get("/login")
    return post(
        client,
        "/login",
        login=user,
        password=password or os.environ[user.upper() + "_PASSWORD"],
    )


def test_T01(client):
    assert login(client, "landlord", "incorrect").status_code == 200
    assert client.get("/").location == "/login"


def test_T02(factory):
    with pytest.raises(ValueError), factory.begin() as db:
        save(
            db, "premises", dict(number="2", floor=1, area=-1, rate=1, state="Доступно")
        )


def test_T03(factory):
    with pytest.raises(IntegrityError), factory.begin() as db:
        save(db, "tenants", dict(name="Другой", inn="0123456789"))


def test_T04(factory):
    with factory.begin() as db:
        contract(db)
        with pytest.raises(ValueError, match="пересекается"):
            contract(db, D, E, "2")
        assert one(db, "select count(*) n from lease_contracts").n == 1


def test_T05(factory):
    with factory.begin() as db:
        contract(db)
        contract(db, E, date(2026, 6, 1), "2")


def test_T06(factory):
    with factory.begin() as db:
        a = bill(db)
        with pytest.raises(ValueError):
            pay(db, a, D, 0)


def test_T07(factory):
    with factory.begin() as db:
        a = bill(db, date(2026, 4, 16))
        pay(db, a, date(2026, 4, 22), 20000)
        assert balance(db, date(2026, 4, 21)).balance == 30000
        assert balance(db, date(2026, 4, 25)).status == "Ожидает оплаты"
        x = balance(db, date(2026, 4, 26))
        assert x.balance == 10000 and x.status == "Просрочено"
        with pytest.raises(ValueError):
            pay(db, a, E, 10001)
        pay(db, a, E, 10000)
        assert balance(db).status == "Оплачено"


def test_T08(client):
    assert login(client, "landlord").status_code == 302
    assert client.get("/").status_code == 200
    for url in [
        "premises/new",
        "tenants/1/edit",
        "contracts/new",
        "contracts/1/stop",
        "contracts/1/extend",
        "accruals/new",
        "payments/new",
        "users/new",
        "users/2/edit",
    ]:
        assert post(client, "/" + url).status_code == 403
    for path in ["users", "audit"]:
        assert client.get("/" + path).status_code == 403


def test_T09(factory):
    with factory.begin() as db:
        bill(db)
        with pytest.raises(ValueError, match="уже"):
            charge(db, 1, D, D)
        with pytest.raises(ValueError, match="нет аренды"):
            charge(db, 1, E, E)


def test_T10(factory):
    with factory.begin() as db:
        bill(db)
        assert balance(db).amount == Decimal("60000.00")


def test_T11(factory):
    with factory.begin() as db:
        bill(db, date(2026, 4, 16))
        assert balance(db).amount == Decimal("30000.00")


def test_T12(factory):
    with factory.begin() as db:
        pay(db, bill(db), D, 20000)
        assert balance(db).balance == 40000


def race(factory, fn):
    sync = Barrier(2, timeout=10)

    def worker(n):
        try:
            with factory.begin() as db:
                db.execute(text("SELECT 1"))
                sync.wait()
                fn(db, n)
            return True
        except ValueError:
            return False

    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(worker, ["1", "2"])) == 1


def test_T13(factory):
    race(factory, lambda db, n: contract(db, num=n))
    with factory() as db:
        assert one(db, "SELECT count(*) n FROM lease_contracts").n == 1


def test_T14(factory):
    with factory.begin() as db:
        a = bill(db)
    race(factory, lambda db, n: pay(db, a, D, 40000))
    with factory() as db:
        assert balance(db).balance == 20000


def test_T15(factory):
    with factory.begin() as db:
        pay(db, bill(db), D, 10000)
    assert summary(D, E, True, factory) == summary(D, E, False, factory)


def test_F05(factory):
    with factory.begin() as db:
        c = contract(db)
        lease(db, "2", None, None, None, date(2026, 6, 1), 1700, c)
        with pytest.raises(ValueError):
            stop(db, c, date(2026, 4, 20))
        stop(db, 2, date(2026, 5, 17))
        x = get(db, "lease_contracts", 2)
        assert (
            x.previous_id == c
            and x.original_end_date == date(2026, 6, 1)
            and x.end_date.day == 17
            and x.rate == 1700
        )


def test_F10(client, factory):
    assert login(client, "admin").status_code == 302
    assert client.get("/users").status_code == 200
    assert client.post("/users/1/edit").status_code == 400
    assert (
        post(
            client,
            "/users/1/edit",
            login="landlord",
            password="",
            role_id="2",
            is_active="1",
        ).status_code
        == 302
    )
    with factory() as db:
        assert get(db, "users", 1).role_id == 2
    assert client.get("/audit").status_code == 200
    post(client, "/logout")
    login(client, "landlord")
    assert client.get("/contracts/new").status_code == 200
    assert client.get("/audit").status_code == 403


def test_catalog(client, factory):
    login(client, "manager")
    client.get("/")
    assert (
        post(
            client, "/tenants/1/edit", name="Тест", inn="0123456789", archived="1"
        ).status_code
        == 302
    )
    with factory.begin() as db:
        with pytest.raises(ValueError, match="архиве"):
            contract(db)
    for path in [
        "premises",
        "tenants?q=01234",
        "contracts",
        "contracts/1",
        "accruals",
        "payments",
        "reports",
        "premises/new",
        "tenants/new",
        "contracts/1/extend",
        "contracts/1/stop",
        "accruals/new",
        "payments/new",
    ]:
        assert client.get("/" + path).status_code == 200


def test_snapshot(factory):
    with factory.begin() as db:
        c = contract(db)
        save(
            db,
            "premises",
            dict(number="1", floor=2, area=50, rate=2, state="Доступно"),
            1,
        )
        charge(db, c, D, D)
        assert balance(db).amount == 60000
        with pytest.raises(ValueError):
            stop(db, c, date(2026, 4, 20))


def test_zero_record_id(client):
    login(client, "manager")
    client.get("/")
    for path in ("/premises/0/edit", "/contracts/0/extend", "/contracts/0/stop"):
        assert client.get(path).status_code == 404
        assert post(client, path).status_code == 404


def test_acceptance(client, factory):
    login(client, "manager")
    client.get("/")

    def create(section, **data):
        response = post(client, "/" + section + "/new", **data)
        assert response.status_code == 302

    create(
        "premises", number="П-23", floor="1", area="40", rate="1500", state="Доступно"
    )
    create("tenants", name="Проба", inn="1111111111", archived="0")
    create(
        "contracts",
        number="Контроль",
        premise_id="8",
        tenant_id="8",
        start_date="2026-04-16",
        end_date="2026-05-01",
        rate="1500",
    )
    assert "Контроль" in client.get("/premises?at=2026-04-20&status=В%20аренде").text
    create("accruals", contract_id="6", period="2026-04", due_date="2026-04-25")
    create("payments", accrual_id="2", paid_at="2026-04-22", amount="20000")
    assert "10 000,00" in client.get("/contracts/6").text
    report = client.get("/reports?start=2026-04-01&at=2026-04-26").text
    assert "Контроль" in report and "20 000,00" in report
    with factory() as db:
        assert all(
            "PASSWORD" not in str(x) and os.environ["MANAGER_PASSWORD"] not in str(x)
            for x in rows(db, "SELECT * FROM audit_logs")
        )


def test_leap_year(factory):
    with factory.begin() as db:
        c = contract(db, date(2024, 2, 29), date(2024, 3, 1))
        charge(db, c, date(2024, 2, 1), D)
        assert balance(db).amount == Decimal("2068.97")


def test_future_registry_dates(client, factory):
    start = date(date.today().year + 1, 4, 1)
    with factory.begin() as db:
        cid = contract(db, start, start + timedelta(days=30), "future")
    login(client, "manager")
    client.get("/")
    response = post(
        client,
        "/accruals/new",
        contract_id=str(cid),
        period=start.strftime("%Y-%m"),
        due_date=start.isoformat(),
    )
    assert response.location == f"/accruals?at={start}"
    with factory() as db:
        aid = one(db, "SELECT id FROM accruals WHERE contract_id=:i", i=cid).id
    paid = start + timedelta(days=3)
    response = post(
        client,
        "/payments/new",
        accrual_id=str(aid),
        paid_at=paid.isoformat(),
        amount="100",
    )
    assert response.location == f"/payments?at={paid}"
    assert "future" in client.get(response.location).text


def test_landlord_read_access(client):
    assert login(client, "landlord").status_code == 302
    for url in (
        "/",
        "/premises",
        "/tenants",
        "/contracts",
        "/contracts/1",
        "/accruals",
        "/payments",
        "/reports",
    ):
        page = client.get(url)
        assert page.status_code == 200 and "Арендодатель" in page.text
        for action in (
            "/new",
            "/edit",
            "/stop",
            "/extend",
            "/delete",
            "/audit",
            "/users",
        ):
            assert action not in page.text
    for url in ("/premises/1/edit", "/tenants/new", "/contracts/1/stop", "/users/new"):
        assert client.get(url).status_code == 403


@pytest.mark.parametrize("role,allowed", [("manager", False), ("admin", True)])
def test_staff_permissions(client, role, allowed):
    assert login(client, role).status_code == 302
    for url in (
        "/premises/new",
        "/tenants/new",
        "/contracts/new",
        "/contracts/1/extend",
        "/accruals/new",
        "/payments/new",
        "/reports",
    ):
        assert client.get(url).status_code == 200
    for url in ("/users", "/audit", "/users/new", "/users/1/edit"):
        assert client.get(url).status_code == (200 if allowed else 403)
    if not allowed:
        for url in ("/users/new", "/users/1/edit"):
            assert post(client, url, role_id="3").status_code == 403
