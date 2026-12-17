import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import sessionmaker

load_dotenv(".env")


def connect(key):
    url = make_url(os.environ[key])
    if url.drivername != "postgresql+psycopg" or url.host != "127.0.0.1" or url.query:
        raise ValueError("Укажите локальный PostgreSQL в .env")
    return create_engine(url, pool_pre_ping=True, connect_args={"connect_timeout": 4})


engine = connect("DATABASE_URL")
Session = sessionmaker(engine)


def rows(db, sql, **params):
    return db.execute(text(sql), params).mappings().all()


def one(db, sql, **params):
    return db.execute(text(sql), params).mappings().one_or_none()


def get(db, table, id, lock=False):
    item = one(
        db,
        f"SELECT * FROM {table} WHERE id=:id" + (" FOR UPDATE" if lock else ""),
        id=id,
    )
    if not item:
        raise ValueError("Запись не найдена")
    return item


def write(db, table, data, id=None):
    if id:
        sets = ", ".join(f"{key}=:{key}" for key in data)
        sql = f"UPDATE {table} SET {sets} WHERE id=:id"
    else:
        sql = f"INSERT INTO {table} ({','.join(data)}) VALUES (:{',:'.join(data)})"
    return one(db, sql + " RETURNING id", **data, id=id).id


def log(db, user, action, entity, id=None):
    write(
        db, "audit_logs", dict(user_id=user, action=action, entity=entity, entity_id=id)
    )
