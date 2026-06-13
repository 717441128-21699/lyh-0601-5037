import logging
from sqlalchemy import inspect, text
from app.database import engine

logger = logging.getLogger(__name__)


def _get_sqlite_table_columns(conn, table_name: str):
    result = conn.execute(text(f"PRAGMA table_info('{table_name}')")).fetchall()
    return {row[1]: {"notnull": bool(row[3]), "default": row[4], "type": row[2]} for row in result}


def _get_sqlite_table_ddl(conn, table_name: str) -> str:
    row = conn.execute(text(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=:name"
    ), {"name": table_name}).fetchone()
    return row[0] if row else ""


def migrate_sqlite_tables():
    """迁移SQLite表列约束（不删库保留数据）。SQLite不支持ALTER COLUMN，走重建表路径。"""
    if not engine.url.drivername.startswith("sqlite"):
        return

    insp = inspect(engine)
    if "health_alerts" not in insp.get_table_names():
        return

    with engine.begin() as conn:
        cols = _get_sqlite_table_columns(conn, "health_alerts")

        # 迁移点1: health_record_id 改为可空
        if "health_record_id" in cols and cols["health_record_id"]["notnull"]:
            logger.info("[migration] health_alerts.health_record_id NOT NULL -> NULLABLE...")
            original_ddl = _get_sqlite_table_ddl(conn, "health_alerts")

            # 建临时表: 仅把 health_record_id 列去掉 NOT NULL
            new_ddl = original_ddl.replace(
                "health_record_id INTEGER NOT NULL",
                "health_record_id INTEGER",
            )
            if new_ddl == original_ddl:
                new_ddl = new_ddl.replace(
                    "health_record_id INTEGER NOT NULL,",
                    "health_record_id INTEGER,",
                )

            tmp_name = "health_alerts__mig_tmp"
            conn.execute(text(f"DROP TABLE IF EXISTS {tmp_name}"))

            create_tmp = new_ddl.replace('"health_alerts"', f'"{tmp_name}"').replace(
                "'health_alerts'", f"'{tmp_name}'"
            )
            conn.execute(text(create_tmp))

            # 复制数据(健康记录id保留原数据，不需要转换)
            col_names = list(cols.keys())
            col_csv = ", ".join(col_names)
            conn.execute(text(
                f"INSERT INTO {tmp_name} ({col_csv}) SELECT {col_csv} FROM health_alerts"
            ))

            # 删旧表、重命名
            conn.execute(text("DROP TABLE health_alerts"))
            conn.execute(text(f"ALTER TABLE {tmp_name} RENAME TO health_alerts"))

            # 恢复索引
            for idx_row in conn.execute(text(
                "SELECT name, sql FROM sqlite_master WHERE type='index' AND tbl_name='health_alerts'"
            )).fetchall():
                if idx_row[1]:
                    try:
                        conn.execute(text(idx_row[1]))
                    except Exception:
                        pass

            logger.info("[migration] health_alerts.health_record_id 迁移完成")
