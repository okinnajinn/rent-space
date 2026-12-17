from calendar import monthrange
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import re
from werkzeug.security import generate_password_hash, check_password_hash
from app.models import get, one, write


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def money(value):
    s = str(value).strip().replace(",", ".")
    require(
        re.fullmatch(r"[0-9]{1,12}(\.[0-9]{1,2})?", s) and Decimal(s) > 0,
        "Введите положительное число с точностью до сотых",
    )
    return Decimal(s)


def day(s):
    try:
        return date.fromisoformat(s)
    except (TypeError, ValueError):
        raise ValueError("Укажите правильную дату") from None


def authenticate(db, login, password):
    u = one(db, "SELECT * FROM users WHERE login=:login", login=login)
    if u and u.is_active and check_password_hash(u.password_hash, password):
        return u


def save(db, table, f, id=None, actor=None):
    if id:
        old = get(db, table, id, True)
    if table == "premises":
        require(
            f["state"] in ("Доступно", "Ремонт", "Архив"),
            "Проверьте состояние помещения",
        )
        if id and f["state"] != "Доступно":
            require(
                not one(
                    db,
                    "SELECT 1 FROM lease_contracts WHERE premise_id=:i AND end_date>current_date AND state='Оформлен' LIMIT 1",
                    i=id,
                ),
                "Сначала завершите действующие и будущие договоры",
            )
        data = dict(
            number=f["number"],
            floor=int(f["floor"]),
            area=money(f["area"]),
            rate=money(f["rate"]),
            state=f["state"],
        )
    elif table == "tenants":
        require(
            re.fullmatch("[0-9]{10}([0-9]{2})?", f["inn"]),
            "ИНН должен состоять из 10 или 12 цифр",
        )
        require(
            not f.get("email") or re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", f["email"]),
            "Проверьте электронную почту",
        )
        require(
            not f.get("phone")
            or re.fullmatch(r"(?=.*[0-9])[+0-9 ()-]{5,30}", f["phone"]),
            "Проверьте телефон",
        )
        data = dict(
            name=f["name"],
            inn=f["inn"],
            phone=f.get("phone") or None,
            email=f.get("email") or None,
            archived=f.get("archived") == "1",
        )
    elif table == "users":
        require(
            not id or actor != id, "Измените учётную запись из другого администратора"
        )
        data = dict(
            login=f["login"],
            role_id=get(db, "roles", int(f["role_id"])).id,
            is_active=f.get("is_active") == "1",
        )
        if id:
            data["version"] = old.version + 1
        if not id or f.get("password"):
            require(10 <= len(f["password"]) <= 128, "Для пароля нужно 10–128 символов")
            data["password_hash"] = generate_password_hash(f["password"])
    else:
        raise ValueError("Раздел недоступен")
    return write(db, table, data, id)


def lease(db, number, premise_id, tenant_id, start, end, rate, previous=None):
    if previous:
        old = get(db, "lease_contracts", previous, True)
        start, premise_id, tenant_id = old.end_date, old.premise_id, old.tenant_id
        require(
            old.original_end_date == start and old.state == "Оформлен",
            "Договор прекращён",
        )
        require(
            not one(
                db, "SELECT id FROM lease_contracts WHERE previous_id=:p", p=previous
            ),
            "Продление уже оформлено",
        )
    require(end > start, "Окончание должно быть позже начала")
    p = get(db, "premises", premise_id, True)
    require(p.state == "Доступно", "Помещение недоступно")
    require(not get(db, "tenants", tenant_id, True).archived, "Арендатор в архиве")
    check_period(db, p.id, start, end)
    return write(
        db,
        "lease_contracts",
        dict(
            number=number,
            premise_id=p.id,
            tenant_id=tenant_id,
            start_date=start,
            end_date=end,
            original_end_date=end,
            rate=money(rate),
            area_snapshot=p.area,
            previous_id=previous,
        ),
    )


def check_period(db, p, start, end, exclude=0):
    require(
        not one(
            db,
            "SELECT id FROM lease_contracts WHERE premise_id=:p AND state='Оформлен' AND id<>:i AND start_date<:end AND end_date>:start LIMIT 1",
            p=p,
            i=exclude,
            start=start,
            end=end,
        ),
        "Срок пересекается с другим договором",
    )


def stop(db, id, end):
    c = get(db, "lease_contracts", id, True)
    get(db, "premises", c.premise_id, True)
    require(
        c.start_date < end < c.end_date and c.original_end_date == c.end_date,
        "Выберите дату внутри первоначального срока",
    )
    require(
        not one(db, "SELECT id FROM lease_contracts WHERE previous_id=:i", i=id),
        "Уже есть продление",
    )
    require(
        not one(
            db,
            "SELECT id FROM accruals WHERE contract_id=:i AND period+days + (greatest(period,:start)-period)>:end LIMIT 1",
            i=id,
            start=c.start_date,
            end=end,
        ),
        "Нельзя изменить уже начисленные дни",
    )
    check_period(db, c.premise_id, c.start_date, end, id)
    return write(db, "lease_contracts", dict(end_date=end), id)


def calculate(c, period):
    total = monthrange(period.year, period.month)[1]
    days = min((c.end_date - period).days, total) - max((c.start_date - period).days, 0)
    require(period.day == 1 and days > 0, "В этом месяце нет аренды")
    amount = (c.area_snapshot * c.rate * days / total).quantize(
        Decimal(".01"), ROUND_HALF_UP
    )
    require(0 < amount < 10**12, "Расчётная сумма вне допустимых границ")
    return dict(
        amount=amount,
        days=days,
        month_days=total,
        rate=c.rate,
        area_snapshot=c.area_snapshot,
    )


def charge(db, id, period, due):
    c = get(db, "lease_contracts", id, True)
    require(c.state == "Оформлен", "Договор не оформлен")
    require(
        not one(
            db,
            "SELECT id FROM accruals WHERE contract_id=:i AND period=:p",
            i=id,
            p=period,
        ),
        "Месяц уже начислен",
    )
    return write(
        db,
        "accruals",
        dict(contract_id=id, period=period, due_date=due, **calculate(c, period)),
    )


def pay(db, id, paid_at, amount):
    a = get(db, "accruals", id, True)
    amount = money(amount)
    paid = one(
        db,
        "SELECT coalesce(sum(amount),0) AS total FROM payments WHERE accrual_id=:i",
        i=id,
    ).total
    require(amount <= a.amount - paid, "Платёж превышает остаток")
    return write(db, "payments", dict(accrual_id=id, paid_at=paid_at, amount=amount))
