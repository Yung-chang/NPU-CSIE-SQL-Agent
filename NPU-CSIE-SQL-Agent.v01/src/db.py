# ============================================================
# Database
#
# 功能：
# 管理 SQLite 連線、建立資料庫、執行唯讀查詢
# ============================================================

import os
import sqlite3

from pathlib import Path


# ============================================================
# 1. 路徑設定
# ============================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent

DATA_DIR = PROJECT_ROOT / "data"

DEFAULT_DB_PATH = PROJECT_ROOT / "npu_csie.db"

SCHEMA_PATH = DATA_DIR / "schema.sql"

SEED_PATH = DATA_DIR / "seed.sql"


# ============================================================
# 2. 取得 DB 路徑
#
# 可以用環境變數覆寫：
#
#     SQL_AGENT_DB_PATH=/path/to/other.db
# ============================================================

def get_db_path():

    env_path = os.getenv("SQL_AGENT_DB_PATH")

    if env_path:

        return Path(env_path)

    return DEFAULT_DB_PATH


# ============================================================
# 3. 建立連線
#
# 說明：
# row_factory 設成 sqlite3.Row
# 這樣查詢結果可以用欄位名稱取值
# ============================================================

def get_connection(readonly=True):

    db_path = get_db_path()

    if not db_path.exists():

        raise FileNotFoundError(
            f"找不到資料庫：{db_path}\n"
            f"請先執行：python init_db.py"
        )

    # --------------------------------------------------------
    # 唯讀模式
    #
    # 用 URI 的 mode=ro
    # 從連線層再擋一次寫入，比只靠 SQL 檢查安全
    # --------------------------------------------------------

    if readonly:

        uri = f"file:{db_path.as_posix()}?mode=ro"

        connection = sqlite3.connect(
            uri,
            uri=True
        )

    else:

        connection = sqlite3.connect(
            str(db_path)
        )

    connection.row_factory = sqlite3.Row

    return connection


# ============================================================
# 4. 執行查詢
#
# 一律使用參數化查詢，避免 SQL Injection
# ============================================================

def run_query(sql, params=None, max_rows=200):

    if params is None:

        params = []

    connection = get_connection(
        readonly=True
    )

    try:

        cursor = connection.cursor()

        cursor.execute(sql, params)

        rows = cursor.fetchmany(max_rows)

        # ----------------------------------------------------
        # 欄位名稱
        # ----------------------------------------------------

        if cursor.description:

            columns = [
                item[0]
                for item in cursor.description
            ]

        else:

            columns = []

        # ----------------------------------------------------
        # 轉成 dict list
        # ----------------------------------------------------

        results = [
            dict(row)
            for row in rows
        ]

        return {
            "columns": columns,
            "rows": results,
            "row_count": len(results)
        }

    finally:

        connection.close()


# ============================================================
# 5. 初始化資料庫
#
# schema.sql → seed.sql
# ============================================================

def init_database(with_seed=True, force=False):

    db_path = get_db_path()

    if db_path.exists():

        if not force:

            raise FileExistsError(
                f"資料庫已存在：{db_path}\n"
                f"若要重建請使用 force=True，或手動刪除該檔案"
            )

        db_path.unlink()

    connection = sqlite3.connect(
        str(db_path)
    )

    try:

        schema_sql = SCHEMA_PATH.read_text(
            encoding="utf-8"
        )

        connection.executescript(schema_sql)

        if with_seed:

            seed_sql = SEED_PATH.read_text(
                encoding="utf-8"
            )

            connection.executescript(seed_sql)

        connection.commit()

    finally:

        connection.close()

    return db_path


# ============================================================
# 6. 取得 Schema 描述
#
# 給 LLM Fallback 使用
# 讓 LLM 知道有哪些表、哪些欄位
#
#
# 帳號相關的資料表要排除掉
#
# 原因：
#
# 這段文字會整段送進 LLM 的 Prompt，
# 如果讓 LLM 看到 accounts 表，它就可能生出
#
#     SELECT username, password_hash FROM accounts
#
# 雖然 sql_guard 的白名單也會擋下來（第二道防線），
# 但更好的做法是「一開始就不要讓它知道有這張表」
#
# 每一層都擋，不要只靠其中一層
# ============================================================

HIDDEN_TABLES = {

    "accounts",
    "sessions",

}


def get_schema_description():

    connection = get_connection(
        readonly=True
    )

    try:

        cursor = connection.cursor()

        cursor.execute(
            "SELECT name, sql FROM sqlite_master "
            "WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )

        tables = cursor.fetchall()

        lines = []

        for table in tables:

            if table["name"] in HIDDEN_TABLES:

                continue

            lines.append(table["sql"])

            lines.append("")

        return "\n".join(lines)

    finally:

        connection.close()


# ============================================================
# 7. 確認學生是否存在
# ============================================================

def student_exists(student_id):

    result = run_query(
        "SELECT student_id FROM students WHERE student_id = ?",
        [student_id]
    )

    return result["row_count"] > 0
