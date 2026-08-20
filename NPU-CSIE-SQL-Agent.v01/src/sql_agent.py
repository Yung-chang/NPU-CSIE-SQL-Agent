# ============================================================
# SQL Agent
#
# 這是整個 SQL Agent 的核心
#
# Pipeline：
#
# Query
#   ↓
# Intent Router
#   ↓
# Parameter Extraction
#   ↓
# ┌──────────────────────────────┐
# │ 規則模板（template）          │  ← 優先
# └──────────────────────────────┘
#   ↓ 沒命中
# ┌──────────────────────────────┐
# │ LLM 生成 SQL（llm）           │  ← Fallback
# └──────────────────────────────┘
#   ↓
# SQL Guard
#   ↓
# 執行 SQL（唯讀）
#   ↓
# Formatter（中文摘要）
#   ↓
# 固定格式 Response
# ============================================================

from src import db
from src import formatter
from src import intent_router
from src import llm_sql
from src import param_extractor
from src import sql_guard
from src import sql_templates


# ============================================================
# 1. 快取課程名稱
#
# param_extractor 需要一份課程名稱清單才能比對
# 每次查詢都讀 DB 太浪費，這裡放記憶體快取
# ============================================================

_COURSE_NAME_CACHE = None


def get_course_names(refresh=False):

    global _COURSE_NAME_CACHE

    if _COURSE_NAME_CACHE is not None and not refresh:

        return _COURSE_NAME_CACHE

    try:

        result = db.run_query(
            "SELECT DISTINCT course_name FROM courses",
            max_rows=1000
        )

        _COURSE_NAME_CACHE = [
            row["course_name"]
            for row in result["rows"]
        ]

    except Exception:

        _COURSE_NAME_CACHE = []

    return _COURSE_NAME_CACHE


# ============================================================
# 2. 固定 Response 骨架
#
# 不論成功或失敗，欄位都一樣
# 這樣 APP / Main Agent 才不用寫一堆 if
# ============================================================

def build_empty_result(query):

    return {

        "query": query,

        "intent": "unknown",

        "mode": "none",

        "student_id": None,

        "extracted_params": {},

        "sql": None,

        "sql_params": [],

        "columns": [],

        "row_count": 0,

        "results": [],

        "summary": "",

        "warning": None

    }


# ============================================================
# 3. 主要查詢函式
#
# 參數：
#
# query        使用者問題
# student_id   由 APP 傳入的登入學號（建議）
# use_llm      是否允許 LLM Fallback
# max_rows     最多回傳幾筆
# ============================================================

def query(
    query,
    student_id=None,
    use_llm=True,
    max_rows=200
):

    query = (query or "").strip()

    result = build_empty_result(query)

    # --------------------------------------------------------
    # 空問題
    # --------------------------------------------------------

    if not query:

        result["summary"] = "問題不可以是空白。"

        return result

    # --------------------------------------------------------
    # Step 1：Intent
    # --------------------------------------------------------

    intent = intent_router.detect_intent(query)

    result["intent"] = intent

    # --------------------------------------------------------
    # Step 2：抽取參數
    # --------------------------------------------------------

    course_names = get_course_names()

    params = param_extractor.extract_params(
        query,
        course_names
    )

    # --------------------------------------------------------
    # 學號優先序：
    #
    # 1. 呼叫端傳入（APP 登入身分，最可信）
    # 2. 問題文字中出現的學號
    #
    # 這樣可以避免學生用問題字串去查別人的資料
    # --------------------------------------------------------

    query_student_id = params.get("student_id")

    if student_id:

        params["student_id"] = student_id.strip().upper()

    result["student_id"] = params.get("student_id")

    result["extracted_params"] = dict(params)

    # --------------------------------------------------------
    # 問題裡的學號和登入身分不一樣
    #
    # 這是實際 Demo 時發現的問題：
    #
    #     登入身分 C110001
    #     問題：「C110004 修了多少學分？」
    #
    # 安全機制正確地擋下來了（回傳 C110001 的資料），
    # 但畫面上沒有任何提示 ——
    # 使用者以為看到的是 C110004 的資料
    #
    # 「默默換掉資料」比「拒絕查詢」更危險，
    # 因為使用者不會知道自己被騙了
    #
    # 所以要明確告知
    # --------------------------------------------------------

    blocked_student_id = None

    if query_student_id and student_id:

        if query_student_id != student_id.strip().upper():

            blocked_student_id = query_student_id

            result["warning"] = "cannot_query_other_student"

    # --------------------------------------------------------
    # 沒有學號就沒辦法查個人資料
    # --------------------------------------------------------

    if not params.get("student_id"):

        result["summary"] = (
            "查詢個人資料需要學號。"
            "請在問題中附上學號，或由 APP 傳入 student_id。"
        )

        result["warning"] = "missing_student_id"

        return result

    # --------------------------------------------------------
    # 學生不存在
    # --------------------------------------------------------

    try:

        if not db.student_exists(params["student_id"]):

            result["summary"] = (
                f"查無學號 {params['student_id']} 的資料。"
            )

            result["warning"] = "student_not_found"

            return result

    except FileNotFoundError as error:

        result["summary"] = str(error)

        result["warning"] = "database_not_found"

        return result

    # --------------------------------------------------------
    # Step 3：規則模板
    # --------------------------------------------------------

    sql, values = sql_templates.build_sql(
        intent,
        params
    )

    mode = "template"

    # --------------------------------------------------------
    # Step 4：LLM Fallback
    # --------------------------------------------------------

    if sql is None:

        if not (use_llm and llm_sql.is_enabled()):

            result["summary"] = (
                "目前的規則模板無法處理這個問題。"
                "可以換一種問法，或設定 LLM_API_KEY 啟用 LLM 生成 SQL。"
            )

            result["warning"] = "no_template_matched"

            return result

        schema = db.get_schema_description()

        generated = llm_sql.generate_sql(
            query,
            schema,
            params.get("student_id")
        )

        if not generated:

            result["summary"] = (
                "規則模板與 LLM 都無法產生可用的 SQL。"
            )

            result["warning"] = "llm_no_sql"

            return result

        # ----------------------------------------------------
        # LLM 產生的 SQL 一定要過 Guard
        # ----------------------------------------------------

        try:

            sql = sql_guard.validate_sql(generated)

        except sql_guard.UnsafeSQLError as error:

            result["summary"] = (
                f"LLM 產生的 SQL 未通過安全檢查：{error}"
            )

            result["warning"] = "unsafe_sql_rejected"

            result["sql"] = generated

            return result

        values = []

        mode = "llm"

    result["mode"] = mode

    result["sql"] = " ".join(sql.split())

    result["sql_params"] = list(values or [])

    # --------------------------------------------------------
    # Step 5：執行
    # --------------------------------------------------------

    try:

        executed = db.run_query(
            sql,
            values,
            max_rows=max_rows
        )

    except Exception as error:

        result["summary"] = f"SQL 執行失敗：{error}"

        result["warning"] = "sql_execution_error"

        return result

    result["columns"] = executed["columns"]

    result["results"] = executed["rows"]

    result["row_count"] = executed["row_count"]

    # --------------------------------------------------------
    # Step 6：中文摘要
    # --------------------------------------------------------

    if mode == "template":

        result["summary"] = formatter.format_summary(
            intent,
            executed["rows"]
        )

    else:

        result["summary"] = formatter.format_generic(
            executed["rows"]
        )

    # --------------------------------------------------------
    # 被擋下來的跨學生查詢，要在摘要最前面講清楚
    #
    # 放最前面是因為使用者可能只看第一行
    # --------------------------------------------------------

    if blocked_student_id:

        result["summary"] = (
            f"你只能查詢自己（{result['student_id']}）的資料，"
            f"無法查詢 {blocked_student_id} 的資料。\n"
            f"以下是你自己的查詢結果：\n\n"
            + result["summary"]
        )

    return result
