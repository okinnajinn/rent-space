import os
from datetime import datetime, date, timedelta
from decimal import Decimal
from flask import Flask, g, render_template
from flask_wtf.csrf import CSRFProtect, CSRFError
from sqlalchemy.exc import SQLAlchemyError
from app.routes import auth, ui, guard


def fmt(x):
    if isinstance(x, datetime):
        return x.strftime("%d.%m.%Y %H:%M")
    if isinstance(x, date):
        return x.strftime("%d.%m.%Y")
    if isinstance(x, Decimal):
        return f"{x:,.2f}".replace(",", " ").replace(".", ",")
    return "—" if x is None else x


def create_app():
    app = Flask(__name__)
    app.config.update(
        SECRET_KEY=os.environ["SECRET_KEY"],
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_HTTPONLY=True,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=4),
        MAX_CONTENT_LENGTH=65536,
        TRUSTED_HOSTS=["127.0.0.1", "localhost"],
    )
    app.jinja_env.filters["fmt"] = fmt
    app.register_blueprint(auth)
    app.register_blueprint(ui)
    app.before_request(guard)
    CSRFProtect(app)

    @app.after_request
    def headers(response):
        response.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Frame-Options": "DENY",
                "Content-Security-Policy": "default-src 'self'; form-action 'self'; base-uri 'none'",
            }
        )
        return response

    @app.teardown_request
    def close(error):
        if "db" in g:
            g.db.close()

    @app.errorhandler(SQLAlchemyError)
    @app.errorhandler(ValueError)
    @app.errorhandler(CSRFError)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(405)
    @app.errorhandler(413)
    @app.errorhandler(500)
    def error(e):
        code = 503 if isinstance(e, SQLAlchemyError) else getattr(e, "code", 400)
        msg = {
            403: "Недостаточно прав",
            404: "Страница не найдена",
            405: "Операция недоступна",
            503: "Ошибка базы данных. Проверьте подключение к PostgreSQL",
            500: "Ошибка обработки запроса",
        }.get(code, "Проверьте данные и обновите страницу")
        return render_template("error.html", msg=msg), code

    return app
