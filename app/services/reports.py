from concurrent.futures import ThreadPoolExecutor
from app.models import rows, Session

contracts = """SELECT c.*, p.number room,t.name, CASE WHEN c.end_date<=:at THEN
 CASE WHEN c.original_end_date>c.end_date THEN 'Прекращён' ELSE 'Завершён' END
 WHEN c.start_date>:at THEN 'Предстоит' ELSE 'Действует' END status
 FROM lease_contracts c JOIN premises p ON p.id=c.premise_id JOIN tenants t ON t.id=c.tenant_id"""


def occupancy(db, start, at):
    return rows(
        db,
        """SELECT p.*,c.number contract,t.name,
    CASE WHEN c.id IS NOT NULL THEN 'В аренде' WHEN p.state='Доступно' THEN 'Свободно' ELSE p.state END status
    FROM premises p LEFT JOIN lease_contracts c ON p.id=c.premise_id AND c.state='Оформлен'
    AND c.start_date<=:at AND c.end_date>:at LEFT JOIN tenants t ON t.id=c.tenant_id ORDER BY p.number""",
        at=at,
    )


def movements(db, start, at):
    return rows(
        db,
        """SELECT x.*,a.period,c.number contract,t.name FROM payments x JOIN accruals a ON x.accrual_id=a.id
    JOIN lease_contracts c ON a.contract_id=c.id JOIN tenants t ON c.tenant_id=t.id
    WHERE x.paid_at BETWEEN :start AND :at ORDER BY paid_at DESC,x.id DESC""",
        start=start,
        at=at,
    )


def balances(db, start, at, contract=None):
    return rows(
        db,
        """WITH paid AS (SELECT accrual_id,sum(amount) total FROM payments WHERE paid_at<=:at GROUP BY accrual_id)
    SELECT a.*,c.number contract,t.name,coalesce(total,0) paid,a.amount-coalesce(total,0) balance,
    CASE WHEN total=a.amount THEN 'Оплачено' WHEN a.due_date<:at THEN 'Просрочено' ELSE 'Ожидает оплаты' END status
    FROM accruals a JOIN lease_contracts c ON c.id=a.contract_id JOIN tenants t ON c.tenant_id=t.id
    LEFT JOIN paid ON a.id=paid.accrual_id WHERE a.period<=:at AND (:i=0 OR c.id=:i)
    ORDER BY a.period DESC,a.id DESC""",
        at=at,
        i=contract or 0,
    )


def summary(start, at, parallel=True, factory=Session):
    if start > at:
        raise ValueError("Начало периода позже окончания")

    def run(fn):
        with factory() as db:
            return fn(db, start, at)

    tasks = (occupancy, movements, balances)
    if parallel:
        with ThreadPoolExecutor(max_workers=3) as pool:
            return tuple(pool.map(run, tasks))
    return tuple(map(run, tasks))
