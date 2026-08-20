# ============================================================
# SQL Guard
#
# 功能：
# 檢查一段 SQL 是否安全
#
# 主要用來擋 LLM 產生的 SQL
#
# 規則：
#
# 1. 只能是單一句 SELECT
# 2. 不能出現寫入 / 結構變更關鍵字
# 3. 不能使用註解符號
# 4. 不能查詢不在白名單的資料表
# 5. 一定要有 LIMIT（沒有就自動補上）
# ============================================================

import re


# ============================================================
# 1. 禁止的關鍵字
# ============================================================

FORBIDDEN_KEYWORDS = [

    "insert",
    "update",
    "delete",
    "drop",
    "alter",
    "create",
    "replace",
    "truncate",
    "attach",
    "detach",
    "pragma",
    "vacuum",
    "reindex",
    "grant",
    "revoke",

]


# ============================================================
# 2. 允許查詢的資料表
# ============================================================

ALLOWED_TABLES = {

    "students",
    "courses",
    "enrollments",
    "graduation_requirements",
    "student_certificates",

}


# ============================================================
# 3. 預設 LIMIT
# ============================================================

DEFAULT_LIMIT = 200


# ============================================================
# 4. 自訂例外
# ============================================================

class UnsafeSQLError(Exception):

    pass


# ============================================================
# 5. 移除字串常值
#
# 說明：
# 檢查關鍵字時，不應該把字串裡的字當成 SQL 關鍵字
#
# 例如：
#
#     WHERE course_name = '資料庫 update 實務'
#
# 這裡的 update 不是關鍵字
# ============================================================

def strip_string_literals(sql):

    return re.sub(
        r"'[^']*'",
        "''",
        sql
    )


# ============================================================
# 6. 檢查 SQL
# ============================================================

def validate_sql(sql):

    if not sql or not sql.strip():

        raise UnsafeSQLError("SQL 不可以是空白")

    cleaned = sql.strip()

    # --------------------------------------------------------
    # 去掉結尾分號
    # --------------------------------------------------------

    if cleaned.endswith(";"):

        cleaned = cleaned[:-1].strip()

    # --------------------------------------------------------
    # 檢查註解
    #
    # LLM 有時會加註解，也可能被用來夾帶語句
    # --------------------------------------------------------

    if "--" in cleaned or "/*" in cleaned:

        raise UnsafeSQLError("SQL 不允許包含註解")

    # --------------------------------------------------------
    # 檢查多語句
    # --------------------------------------------------------

    if ";" in cleaned:

        raise UnsafeSQLError("SQL 只允許單一語句")

    literal_free = strip_string_literals(cleaned)

    lowered = literal_free.lower()

    # --------------------------------------------------------
    # 一定要以 SELECT 或 WITH 開頭
    # --------------------------------------------------------

    if not (
        lowered.startswith("select")
        or lowered.startswith("with")
    ):

        raise UnsafeSQLError("只允許 SELECT 查詢")

    # --------------------------------------------------------
    # 禁止關鍵字
    # --------------------------------------------------------

    for keyword in FORBIDDEN_KEYWORDS:

        pattern = r"\b" + keyword + r"\b"

        if re.search(pattern, lowered):

            raise UnsafeSQLError(
                f"SQL 不允許使用 {keyword.upper()}"
            )

    # --------------------------------------------------------
    # CTE 名稱
    #
    # WITH x AS (...) SELECT * FROM x
    #
    # 這裡的 x 是暫時名稱，不是真的資料表
    # 要先收集起來，否則會被白名單誤擋
    # --------------------------------------------------------

    cte_names = set(
        re.findall(
            r"(?:\bwith\b|,)\s*([a-zA-Z_][a-zA-Z0-9_]*)\s+as\s*\(",
            lowered
        )
    )

    # --------------------------------------------------------
    # 資料表白名單
    #
    # 抓 FROM / JOIN 後面的識別字
    # --------------------------------------------------------

    table_names = re.findall(
        r"\b(?:from|join)\s+([a-zA-Z_][a-zA-Z0-9_]*)",
        lowered
    )

    for table in table_names:

        if table in cte_names:

            continue

        if table not in ALLOWED_TABLES:

            raise UnsafeSQLError(
                f"不允許查詢資料表：{table}"
            )

    # --------------------------------------------------------
    # 禁止 LIMIT offset, count 這種寫法
    #
    # 這是實測 LLM 時踩到的坑：
    #
    # Prompt 寫「不要只用 LIMIT 1」，
    # 模型就寫成 LIMIT 1, 200
    #
    # 但 SQLite 的 LIMIT a, b 意思是「跳過 a 筆，取 b 筆」
    # 等同 LIMIT b OFFSET a
    #
    # 結果是「排序後的第一名被跳過」，
    # 語法合法、執行成功、資料默默少一筆
    #
    # 這種錯最難發現，所以在 Guard 直接擋掉
    #
    # 真的需要分頁時應該明確寫 LIMIT n OFFSET m
    # --------------------------------------------------------

    if re.search(r"\blimit\s+\d+\s*,\s*\d+", lowered):

        raise UnsafeSQLError(
            "不允許 LIMIT offset, count 的寫法（會跳過前面的資料）。"
            "請使用 LIMIT n，需要分頁時明確寫 LIMIT n OFFSET m"
        )

    # --------------------------------------------------------
    # 補上 LIMIT
    # --------------------------------------------------------

    if not re.search(r"\blimit\b", lowered):

        cleaned = f"{cleaned} LIMIT {DEFAULT_LIMIT}"

    return cleaned


# ============================================================
# 7. 是否安全（不丟例外的版本）
# ============================================================

def is_safe_sql(sql):

    try:

        validate_sql(sql)

        return True

    except UnsafeSQLError:

        return False
