from pathlib import Path
from statistics import median
from time import perf_counter
from datetime import date, datetime
from uuid import uuid4
from sqlalchemy import text, create_engine, event
from sqlalchemy.orm import sessionmaker
from app.models import connect, rows, one
from app.services.reports import summary, balances

engine = connect("TEST_DATABASE_URL")
assert engine.url.database == engine.url.username == "rentspace_test"
schema = "bench_" + uuid4().hex
dbengine = create_engine(
    engine.url, connect_args={"options": "-csearch_path=" + schema}, pool_pre_ping=True
)
factory = sessionmaker(dbengine)
start, at = date(2026, 4, 1), date(2026, 4, 30)
plans = []
counts = []


@event.listens_for(dbengine, "before_cursor_execute")
def count(*args):
    counts.append(1)


def measure(fn):
    expected = fn()
    times = []
    for _ in range(10):
        t = perf_counter()
        actual = fn()
        times.append((perf_counter() - t) * 1000)
        assert actual == expected
    return round(median(times), 3), expected


with engine.begin() as conn:
    conn.execute(text("CREATE SCHEMA " + schema))
try:
    with factory.begin() as db:
        ddl = (
            Path("migrations/versions/initial.sql")
            .read_text(encoding="utf8")
            .split(";")
        )
        for stmt in ddl:
            if stmt.strip() and "CREATE INDEX" not in stmt:
                db.execute(text(stmt))
        db.execute(text("""INSERT INTO premises(number,floor,area,rate,state)
        SELECT i::text,i%25,40,1500,'Доступно' FROM generate_series(1,5000) i"""))
        db.execute(text("INSERT INTO tenants(name,inn) VALUES ('Тест','0123456789')"))
        db.execute(
            text(
                """INSERT INTO lease_contracts(number,premise_id,tenant_id,start_date,end_date,original_end_date,area_snapshot,rate)
        SELECT id::text,id,1,'2026-04-01','2026-05-01','2026-05-01',40,1500 FROM premises"""
            )
        )
        db.execute(
            text(
                """INSERT INTO accruals(contract_id,period,due_date,amount,area_snapshot,rate,days,month_days)
        SELECT id,'2026-04-01','2026-04-20',60000,40,1500,30,30 FROM lease_contracts WHERE id<=100"""
            )
        )
        db.execute(
            text(
                "INSERT INTO payments(accrual_id,paid_at,amount) SELECT id,'2026-04-09',20000 FROM accruals"
            )
        )
        for table in ("premises", "lease_contracts", "accruals", "payments"):
            db.execute(text("ANALYZE " + table))
    queries = [
        "SELECT id FROM lease_contracts WHERE premise_id=215 AND start_date<'2026-05-01' AND end_date>'2026-04-01'",
        "SELECT number FROM premises WHERE floor=3 AND state='Доступно'",
    ]

    def explain():
        with factory() as db:
            for q in queries:
                plans.append(q)
                plans.extend(
                    db.execute(text("EXPLAIN (ANALYZE, BUFFERS) " + q)).scalars()
                )
            return measure(lambda: rows(db, queries[0]))

    plans.append("До индексов")
    before, x = explain()
    with factory.begin() as db:
        for stmt in ddl:
            if "CREATE INDEX" in stmt:
                db.execute(text(stmt))
    plans.append("После индексов")
    after, y = explain()
    assert x == y
    with factory() as db:
        counts.clear()
        old = {
            r.id: r.amount
            - one(
                db,
                "SELECT coalesce(sum(amount),0) s FROM payments WHERE accrual_id=:i AND paid_at<=:at",
                i=r.id,
                at=at,
            ).s
            for r in rows(db, "SELECT id,amount FROM accruals WHERE period<=:at", at=at)
        }
        n = len(counts)
        counts.clear()
        new = {r.id: r.balance for r in balances(db, start, at)}
        m = len(counts)
        assert old == new
    seq, a = measure(lambda: summary(start, at, False, factory))
    par, b = measure(lambda: summary(start, at, True, factory))
    assert a == b
    result = f"""# Таблица 22. Измерения {datetime.now():%d.%m.%Y %H:%M}

Локальная тестовая БД, 5000 помещений и договоров, 100 начислений и платежей. Апрель 2026 года. Время в мс по perf_counter, медиана десяти повторов после прогрева, включая получение строк. Для каждого варианта проверено равенство данных.

|Сценарий|До|После|
|---|---:|---:|
|Поиск договора до и после индекса lease_period, мс|{before}|{after}|
|Остатки начислений, число запросов по событиям SQLAlchemy|{n}|{m}|
|Сводный отчёт последовательно и в трёх потоках, мс|{seq}|{par}|
|Выбор этажа до и после premise_floor|см. план 2|см. план 4|

Эти замеры относятся к одному стенду. Разница во времени включает накладные расходы клиента. Параллельное выполнение сохранено по заданию. Планы PostgreSQL приведены в порядке замеров.

~~~text
""" + "\n".join(plans) + "\n~~~\n"
    Path("docs/benchmark.md").write_text(result, encoding="utf8")
    print(before, after, n, m, seq, par)
    print([x for x in plans if "Scan" in x])
finally:
    dbengine.dispose()
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA " + schema + " CASCADE"))
