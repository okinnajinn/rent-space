from sqlalchemy.exc import SQLAlchemyError

try:
    from app import create_app
    from app.models import Session, one

    app = create_app()
    with Session() as db:
        one(db, "SELECT count(*) FROM users")
except (SQLAlchemyError, KeyError, ValueError):
    raise SystemExit(
        "Проверьте .env, запуск PostgreSQL и миграции Alembic. См. README.md"
    )

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
