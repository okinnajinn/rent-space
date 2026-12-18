from datetime import date
from flask import (
    Blueprint,
    render_template,
    request,
    session,
    g,
    abort,
    redirect,
    flash,
)
from sqlalchemy.exc import IntegrityError, DataError
from app.models import Session, get, rows, one, log
from app.services import save, authenticate, day, lease, stop, charge, pay, require
from app.services.reports import summary, occupancy, balances, movements, contracts

auth = Blueprint("auth", __name__)
ui = Blueprint("ui", __name__)
nav = dict(
    premises="Площади",
    tenants="Арендаторы",
    contracts="Договоры",
    accruals="Начисления",
    payments="Платежи",
    reports="Отчёты",
    users="Пользователи",
    audit="Журнал действий",
)
tables = dict(
    premises="premises",
    tenants="tenants",
    contracts="lease_contracts",
    accruals="accruals",
    payments="payments",
    users="users",
)
columns = {
    "premises": "number Номер|floor Этаж|area Площадь, м²|rate Ставка, ₽/м²|state Состояние|status Занятость|contract Договор|name Арендатор",
    "tenants": "name Наименование|inn ИНН|phone Телефон|email Почта|status Состояние",
    "contracts": "number Номер|room Помещение|name Арендатор|start_date Начало|end_date Окончание|rate Ставка, ₽|status Статус",
    "accruals": "contract Договор|name Арендатор|period Месяц|due_date Срок оплаты|amount Начислено, ₽|paid Оплачено, ₽|balance Остаток, ₽|status Статус",
    "payments": "paid_at Дата|name Арендатор|contract Договор|period Месяц|amount Сумма, ₽",
    "users": "login Логин|name Роль|status Состояние",
    "audit": "created_at Время|login Сотрудник|action Действие|entity Объект|entity_id Код",
    "near": "number Номер|room Помещение|name Арендатор|end_date Окончание",
}
fields = {
    "premises": "number Номер помещения|floor Этаж|area Площадь, м²|rate Ставка, ₽/м² в месяц|state Состояние",
    "tenants": "name Наименование|inn ИНН|phone Телефон|email Электронная почта|archived Состояние",
    "contracts": "number Номер договора|premise_id Помещение|tenant_id Арендатор|start_date Начало|end_date Окончание (не включается)|rate Ставка, ₽/м² в месяц",
    "extend": "number Новый номер|end_date Окончание (не включается)|rate Ставка, ₽/м² в месяц",
    "stop": "end_date Первый день без аренды",
    "accruals": "contract_id Договор|period Расчётный месяц|due_date Срок оплаты",
    "payments": "accrual_id Начисление|paid_at Дата платежа|amount Сумма, ₽",
    "users": "login Логин|role_id Роль|password Пароль (10–128 символов)|is_active Доступ",
}
actions = dict(
    premises="Добавить помещение",
    tenants="Добавить арендатора",
    contracts="Оформить договор",
    extend="Продлить договор",
    stop="Прекратить договор",
    accruals="Создать начисление",
    payments="Внести платёж",
    users="Создать пользователя",
)


def parse(spec):
    return dict(x.split(" ", 1) for x in spec.split("|"))


columns = {k: parse(v) for k, v in columns.items()}
fields = {k: parse(v) for k, v in fields.items()}


def page(**kw):
    return render_template(
        "page.html", nav=nav, columns=columns, actions=actions, today=date.today(), **kw
    )


def guard():
    if request.endpoint == "static":
        return
    g.db = Session()
    g.user = one(
        g.db,
        "SELECT u.id,u.login,r.name FROM users u JOIN roles r ON r.id=u.role_id WHERE u.id=:i AND u.version=:v AND u.is_active",
        i=session.get("id", 0),
        v=session.get("v", 0),
    )
    if request.endpoint == "auth.login":
        return
    if not g.user:
        return redirect("/login")
    if g.user.name not in {"Арендодатель", "Менеджер", "Администратор"}:
        abort(403)
    g.admin = g.user.name == "Администратор"
    g.edit = g.admin or g.user.name == "Менеджер"
    if (request.view_args or {}).get("section") in ("users", "audit") and not g.admin:
        abort(403)
    if request.endpoint == "ui.form" and not g.edit:
        abort(403)


@auth.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = authenticate(
            g.db,
            request.form.get("login", "").strip(),
            request.form.get("password", ""),
        )
        log(
            g.db,
            u.id if u else None,
            "Вход" if u else "Отказ во входе",
            "users",
            u.id if u else None,
        )
        g.db.commit()
        if u:
            session.clear()
            session.update(id=u.id, v=u.version)
            session.permanent = True
            return redirect("/")
        flash("Неверные данные или доступ отключён")
    return page(section="login", title="Вход в систему")


@auth.post("/logout")
def logout():
    log(g.db, g.user.id, "Выход", "users", g.user.id)
    g.db.commit()
    session.clear()
    return redirect("/login")


@ui.get("/")
@ui.get("/<section>")
def index(section="home"):
    db = g.db
    at = day(request.args.get("at", date.today().isoformat()))
    start = day(
        request.args.get(
            "start",
            at.replace(day=1).isoformat() if section == "reports" else "0001-01-01",
        )
    )
    require(start <= at, "Проверьте границы периода")
    if section in ("home", "reports"):
        db.close()
        rooms, payments, charges = summary(start, at, factory=Session)
        counts = [
            len(rooms),
            sum(r.status == "Свободно" for r in rooms),
            sum(r.status == "В аренде" for r in rooms),
            sum(a.balance for a in charges),
        ]
        near = rows(
            db,
            contracts
            + " WHERE c.start_date<=:at AND c.end_date>:at AND c.state='Оформлен' ORDER BY c.end_date,c.id LIMIT 10",
            at=at,
        )
        return page(
            section=section,
            title="Обзор аренды" if section == "home" else nav[section],
            at=at,
            start=start,
            counts=counts,
            rooms=rooms,
            payments=payments,
            charges=charges,
            near=near,
        )
    if section == "premises":
        data = occupancy(db, start, at)
    elif section == "tenants":
        data = rows(
            db,
            "SELECT *, CASE WHEN archived THEN 'Архив' ELSE 'Активен' END status FROM tenants ORDER BY name",
        )
    elif section == "contracts":
        data = rows(db, contracts + " ORDER BY c.id DESC", at=at)
    elif section == "accruals":
        data = balances(db, start, at)
    elif section == "payments":
        data = movements(db, start, at)
    elif section == "users":
        data = rows(
            db,
            "SELECT u.id,u.login,r.name,CASE WHEN is_active THEN 'Активен' ELSE 'Заблокирован' END status FROM users u JOIN roles r ON r.id=u.role_id ORDER BY login",
        )
    elif section == "audit":
        data = rows(
            db,
            "SELECT a.*,u.login FROM audit_logs a LEFT JOIN users u ON a.user_id=u.id ORDER BY a.id DESC",
        )
        data = [
            dict(
                a,
                entity=nav.get(
                    "contracts" if a.entity == "lease_contracts" else a.entity, a.entity
                ),
            )
            for a in data
        ]
    else:
        abort(404)
    states = sorted({x["status"] for x in data if "status" in x})
    q = request.args.get("q", "").strip().casefold()
    state = request.args.get("status")
    data = [
        x
        for x in data
        if (not state or x.get("status") == state)
        and any(q in str(x[k]).casefold() for k in columns[section])
    ]
    return page(section=section, title=nav[section], at=at, data=data, states=states)


@ui.get("/contracts/<int:id>")
def detail(id):
    at = day(request.args.get("at", date.today().isoformat()))
    c = one(g.db, contracts + " WHERE c.id=:i", i=id, at=at)
    if not c:
        abort(404)
    return page(
        section="contracts",
        title="Договор " + c.number,
        c=c,
        at=at,
        charges=balances(g.db, None, at, id),
        related=rows(
            g.db,
            contracts + " WHERE c.previous_id=:i OR c.id=:prev",
            i=id,
            prev=c.previous_id or 0,
            at=at,
        ),
    )


def choices(db, kind):
    if kind == "contracts":
        return dict(
            premise_id=[
                (p.id, f"{p.number} · {p.area} м² · {p.rate} ₽/м²")
                for p in rows(
                    db, "SELECT * FROM premises WHERE state='Доступно' ORDER BY number"
                )
            ],
            tenant_id=[
                (t.id, t.name + " · " + t.inn)
                for t in rows(
                    db, "SELECT * FROM tenants WHERE NOT archived ORDER BY name"
                )
            ],
        )
    if kind == "accruals":
        return dict(
            contract_id=[
                (c.id, f"{c.number} · {c.name}")
                for c in rows(db, contracts + " ORDER BY c.id DESC", at=date.today())
            ]
        )
    if kind == "payments":
        return dict(
            accrual_id=[
                (a.id, f"{a.contract} · {a.name} · {a.period:%m.%Y} · {a.balance} ₽")
                for a in balances(db, None, date.max)
                if a.balance
            ]
        )
    return dict(
        state=[(v, v) for v in ["Доступно", "Ремонт", "Архив"]],
        archived=[(0, "Активен"), (1, "Архив")],
        role_id=[(r.id, r.name) for r in rows(db, "SELECT * FROM roles ORDER BY id")],
        is_active=[(1, "Активен"), (0, "Заблокирован")],
    )


def submit(db, kind, f, id):
    if kind == "contracts":
        return lease(
            db,
            f["number"],
            int(f["premise_id"]),
            int(f["tenant_id"]),
            day(f["start_date"]),
            day(f["end_date"]),
            f["rate"],
        )
    if kind == "extend":
        return lease(
            db, f["number"], None, None, None, day(f["end_date"]), f["rate"], id
        )
    if kind == "stop":
        return stop(db, id, day(f["end_date"]))
    if kind == "accruals":
        return charge(
            db, int(f["contract_id"]), day(f["period"] + "-01"), day(f["due_date"])
        )
    if kind == "payments":
        return pay(db, int(f["accrual_id"]), day(f["paid_at"]), f["amount"])
    return save(db, kind, f, id, g.user.id)


@ui.route("/<section>/new", methods=["GET", "POST"])
@ui.route("/<section>/<int:id>/<op>", methods=["GET", "POST"])
def form(section, id=None, op=None):
    if id == 0:
        abort(404)
    if section not in tables or (
        op
        and not (
            (op == "edit" and section in ("premises", "tenants", "users"))
            or (section == "contracts" and op in ("extend", "stop"))
        )
    ):
        abort(404)
    db = g.db
    kind = op if op in ("extend", "stop") else section
    table = tables[section]
    old = get(db, table, id) if id else None
    values = (
        dict(old)
        if op == "edit"
        else dict(
            paid_at=date.today(),
            contract_id=request.args.get("contract_id"),
            rate=old.rate if old else "",
        )
    )
    for k in ("archived", "is_active"):
        if k in values:
            values[k] = int(values[k])
    optional = {"phone", "email"}
    if id:
        optional.add("password")
    title = "Изменить запись" if op == "edit" else actions[kind]
    if request.method == "POST":
        values = {
            k: (
                request.form.get(k, "").strip()
                if k != "password"
                else request.form.get(k, "")
            )
            for k in fields[kind]
        }
        try:
            require(
                all(v or k in optional for k, v in values.items()),
                "Заполните обязательные поля",
            )
            result = submit(db, kind, values, id)
            log(db, g.user.id, title, table, result)
            db.commit()
            flash("Сохранено")
            if section == "contracts":
                return redirect(f"/contracts/{result}")
            if section in ("payments", "accruals"):
                at = (
                    day(values["period"] + "-01")
                    if section == "accruals"
                    else day(values["paid_at"])
                )
                if at > date.today():
                    return redirect(f"/{section}?at={at.isoformat()}")
            return redirect(f"/{section}")
        except (ValueError, IntegrityError, DataError) as e:
            db.rollback()
            msg = "Проверьте формат и длину полей"
            if isinstance(e, IntegrityError):
                msg = "Повтор номера, логина, ИНН или периода. Проверьте данные"
            if (
                isinstance(e, ValueError)
                and str(e)
                and str(e)[0].isupper()
                and not str(e)[0].isascii()
            ):
                msg = str(e)
            log(db, g.user.id, "Отказ — " + msg, table, id)
            db.commit()
            flash(msg)
    return page(
        section=section,
        title=title,
        fields=fields[kind],
        values=values,
        options=choices(db, kind),
        optional=optional,
        old=old,
        kind=kind,
    )
