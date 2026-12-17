from alembic import op
from pathlib import Path

revision = "initial"
down_revision = None


def upgrade():
    for statement in (
        Path(__file__).with_suffix(".sql").read_text(encoding="utf8").split(";")
    ):
        if statement.strip():
            op.execute(statement)


def downgrade():
    raise RuntimeError("Удаление данных отключено")
