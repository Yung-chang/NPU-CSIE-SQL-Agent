# ============================================================
# SQL Agent 端到端測試
#
# 這組測試會真的建立一個暫時的 SQLite 資料庫並查詢
#
# 執行：
#
#     python -m pytest test/test_sql_agent.py -v
# ============================================================

import os
import sys
import tempfile

import pytest

PROJECT_ROOT = os.path.dirname(
    os.path.dirname(
        os.path.abspath(__file__)
    )
)

sys.path.insert(0, PROJECT_ROOT)


# ============================================================
# 1. Fixture：建立暫時資料庫
#
# 用 SQL_AGENT_DB_PATH 環境變數指到暫存檔
# 測試不會動到組員自己的 npu_csie.db
# ============================================================

@pytest.fixture(scope="module", autouse=True)
def temp_database():

    handle, path = tempfile.mkstemp(suffix=".db")

    os.close(handle)

    os.unlink(path)

    os.environ["SQL_AGENT_DB_PATH"] = path

    # --------------------------------------------------------
    # 環境變數要在 import 之前設好
    # 所以這裡才 import
    # --------------------------------------------------------

    from src.db import init_database

    init_database(with_seed=True, force=True)

    yield path

    if os.path.exists(path):

        os.unlink(path)

    os.environ.pop("SQL_AGENT_DB_PATH", None)


@pytest.fixture
def agent():

    from src import sql_agent

    # --------------------------------------------------------
    # 清掉課程名稱快取，避免測試之間互相影響
    # --------------------------------------------------------

    sql_agent.get_course_names(refresh=True)

    return sql_agent


STUDENT = "C110001"


# ============================================================
# 2. 基本查詢
# ============================================================

def test_student_profile(agent):

    result = agent.query("我的基本資料", student_id=STUDENT)

    assert result["intent"] == "student_profile"

    assert result["mode"] == "template"

    assert result["row_count"] == 1

    assert result["results"][0]["name"] == "林哲宇"


def test_credits_summary(agent):

    result = agent.query("我修了多少學分？", student_id=STUDENT)

    assert result["intent"] == "credits_summary"

    assert result["row_count"] == 1

    credits = result["results"][0]["earned_credits"]

    assert credits is not None

    assert credits > 0

    assert "學分" in result["summary"]


def test_credits_by_type(agent):

    result = agent.query(
        "我必修和選修各修了幾學分？",
        student_id=STUDENT
    )

    assert result["intent"] == "credits_by_type"

    types = {
        row["course_type"]
        for row in result["results"]
    }

    assert "必修" in types


def test_taken_courses_summary_is_not_misleading(agent):

    # 這是實際串接 Main Router 時發現的問題：
    #
    #     「我修了多少學分？」→ 83 學分
    #     「我修了哪些課程？」→ 合計 103 學分
    #
    # 兩個數字都沒算錯（103 = 通過 83 + 修習中 17 + 不及格 3），
    # 但擺在一起使用者會以為系統壞了
    #
    # 現在必須把狀態拆開講，並明確標示「已取得」是哪個數字

    taken = agent.query("我修過哪些課？", student_id=STUDENT)

    credits = agent.query("我修了多少學分？", student_id=STUDENT)

    earned = credits["results"][0]["earned_credits"]

    # 兩邊都要出現同一個「已取得學分」

    assert f"{earned} 學分" in taken["summary"]

    assert "已取得" in taken["summary"]

    # 而且要看得到狀態拆解

    assert "通過" in taken["summary"]

    assert "修習中" in taken["summary"]


def test_summarize_by_status():

    from src.formatter import summarize_by_status

    rows = [
        {"course_name": "A", "credits": 3, "status": "通過"},
        {"course_name": "B", "credits": 3, "status": "通過"},
        {"course_name": "C", "credits": 2, "status": "修習中"},
    ]

    stats = summarize_by_status(rows)

    assert stats["通過"]["count"] == 2

    assert stats["通過"]["credits"] == 6

    assert stats["修習中"]["credits"] == 2


def test_single_status_uses_simple_wording(agent):

    # 只有一種狀態時不需要拆解，講法可以簡單一點

    result = agent.query("我這學期修什麼？", student_id=STUDENT)

    assert "修習中" in result["summary"]

    # 不該出現「已取得」，因為修習中的課還沒拿到學分

    assert "已取得" not in result["summary"]


def test_current_courses(agent):

    result = agent.query("我這學期修什麼？", student_id=STUDENT)

    assert result["intent"] == "current_courses"

    assert result["row_count"] > 0

    for row in result["results"]:

        assert row["status"] == "修習中"


def test_personal_timetable(agent):

    result = agent.query("我的課表", student_id=STUDENT)

    assert result["intent"] == "personal_timetable"

    assert result["row_count"] > 0

    assert "weekday" in result["columns"]


def test_personal_timetable_with_weekday(agent):

    # 注意：這裡刻意關掉 LLM
    #
    # 這個測試要驗證的是「規則模板」的行為。
    # 如果讓它走 LLM Fallback，測到的就是 LLM 當下的心情，
    # 結果會不穩定，而且測不到模板有沒有寫對。

    result = agent.query(
        "我星期一有什麼課？",
        student_id=STUDENT,
        use_llm=False
    )

    assert result["intent"] == "personal_timetable"

    assert result["mode"] == "template"

    assert result["extracted_params"].get("weekday") == "星期一"

    # ------------------------------------------------------------
    # 一定要先確認有資料
    #
    # 這是實際串接時踩到的坑：
    #
    # 原本這個測試只有下面那個 for 迴圈。
    # 當 results 是空的時候，迴圈根本不會執行，
    # assert 從來沒被檢查過，測試卻是綠燈。
    #
    # 這種「空過」的測試比沒有測試更危險，
    # 因為它會給人一種「這裡測過了」的錯覺。
    # ------------------------------------------------------------

    assert result["row_count"] > 0, "查無資料，下面的檢查會空過"

    for row in result["results"]:

        assert row["weekday"] == "星期一"


def test_weekday_variants_all_route_to_timetable(agent):

    # 使用者不會打「星期幾」，他們會打「星期一」「禮拜三」「週五」

    for query in (
        "我星期一有什麼課？",
        "我禮拜一有課嗎？",
        "我週一上什麼？",
    ):

        result = agent.query(query, student_id=STUDENT, use_llm=False)

        assert result["intent"] == "personal_timetable", query

        assert result["extracted_params"].get("weekday") == "星期一", query


def test_failed_courses(agent):

    result = agent.query(
        "我有哪些科目不及格？",
        student_id=STUDENT
    )

    assert result["intent"] == "failed_courses"

    # seed 裡 C110001 微積分（二）第一次是不及格

    assert result["row_count"] >= 1


def test_gpa(agent):

    result = agent.query("我的平均成績？", student_id=STUDENT)

    assert result["intent"] == "gpa"

    average = result["results"][0]["weighted_average"]

    assert average is not None

    assert 0 < average <= 100


def test_certificates(agent):

    result = agent.query("我考到哪些證照？", student_id=STUDENT)

    assert result["intent"] == "certificates"

    names = {
        row["cert_name"]
        for row in result["results"]
    }

    assert "CCNA" in names


def test_graduation_progress(agent):

    result = agent.query(
        "我還差多少學分才能畢業？",
        student_id=STUDENT
    )

    assert result["intent"] == "graduation_progress"

    assert result["row_count"] > 0

    assert "畢業學分" in result["summary"]


def test_graduation_progress_counts_all_categories(agent):

    # 四個類別都要有數字
    #
    # 曾經因為 course_type 沒對應到，
    # 通識和共同必選修一直顯示 0，
    # 導致「還差幾學分」算出來偏高

    result = agent.query(
        "我還差多少學分才能畢業？",
        student_id=STUDENT
    )

    earned = {
        row["category"]: row["earned_credits"]
        for row in result["results"]
    }

    for category in ("專業必修", "專業選修", "通識必選", "共同必選修"):

        assert category in earned

        assert earned[category] > 0, f"{category} 沒有算到學分"


def test_common_required_not_counted_as_major_required(agent):

    # 共同必修（國文、英文、體育⋯）不可以被算進專業必修
    #
    # 兩者的 course_type 必須分開

    result = agent.query(
        "我必修和選修各修了幾學分？",
        student_id=STUDENT
    )

    by_type = {
        row["course_type"]: row["earned_credits"]
        for row in result["results"]
    }

    assert "必修" in by_type

    assert "共同必修" in by_type

    # 專業必修應該是 47（不含共同必修的 16）

    assert by_type["必修"] == 47

    assert by_type["共同必修"] == 16


def test_scores_with_course_name(agent):

    result = agent.query(
        "我資料結構考幾分？",
        student_id=STUDENT
    )

    assert result["intent"] == "scores"

    assert result["extracted_params"].get("course_name") == "資料結構"

    assert result["row_count"] == 1

    assert result["results"][0]["score"] == 95


# ============================================================
# 3. 學號處理
# ============================================================

def test_student_id_from_query_text(agent):

    result = agent.query("C110002 修了多少學分？")

    assert result["student_id"] == "C110002"

    assert result["row_count"] == 1


def test_login_student_id_overrides_query_text(agent):

    # 安全性：APP 傳進來的登入身分優先
    # 學生不能靠在問題裡打別人的學號去查別人的資料

    result = agent.query(
        "C110002 修了多少學分？",
        student_id="C110001",
        use_llm=False
    )

    assert result["student_id"] == "C110001"


def test_cross_student_query_is_reported(agent):

    # 這是 Demo 時發現的問題：
    #
    #     登入 C110001，問「C110004 修了多少學分？」
    #     → 系統正確擋下來，回傳 C110001 的資料
    #     → 但畫面上沒有任何提示
    #
    # 使用者會以為看到的是 C110004 的資料
    #
    # 「默默換掉資料」比「拒絕查詢」更危險，
    # 因為使用者不知道自己被騙了

    result = agent.query(
        "C110004 修了多少學分？",
        student_id="C110001",
        use_llm=False
    )

    assert result["warning"] == "cannot_query_other_student"

    # 摘要要明確講出來，而且要提到兩個學號

    assert "C110004" in result["summary"]

    assert "C110001" in result["summary"]

    assert "只能查詢自己" in result["summary"]

    # 資料仍然是自己的

    assert result["student_id"] == "C110001"


def test_same_student_id_no_warning(agent):

    # 問題裡的學號和登入身分一樣，不該有警告

    result = agent.query(
        "C110001 修了多少學分？",
        student_id="C110001",
        use_llm=False
    )

    assert result["warning"] is None

    assert "只能查詢自己" not in result["summary"]


def test_no_login_identity_uses_query_student_id(agent):

    # 沒有登入身分時（例如 Demo 模式），
    # 用問題文字裡的學號

    result = agent.query(
        "C110003 有哪些科目不及格？",
        use_llm=False
    )

    assert result["student_id"] == "C110003"

    assert result["warning"] is None

    # C110003 在 seed 裡有 4 科不及格

    assert result["row_count"] == 4


def test_missing_student_id(agent):

    result = agent.query("我修了多少學分？")

    assert result["warning"] == "missing_student_id"

    assert result["row_count"] == 0


def test_student_not_found(agent):

    result = agent.query(
        "我修了多少學分？",
        student_id="Z999999"
    )

    assert result["warning"] == "student_not_found"


# ============================================================
# 4. 例外情境
# ============================================================

def test_empty_query(agent):

    result = agent.query("", student_id=STUDENT)

    assert result["row_count"] == 0

    assert result["summary"]


def test_unknown_intent_without_llm(agent):

    result = agent.query(
        "今天天氣怎麼樣？",
        student_id=STUDENT,
        use_llm=False
    )

    assert result["intent"] == "unknown"

    assert result["warning"] == "no_template_matched"


# ============================================================
# 5. Response 格式固定
#
# 不論成功失敗，欄位都要一樣
# APP 才不用寫一堆 if
# ============================================================

REQUIRED_KEYS = {
    "query",
    "intent",
    "mode",
    "student_id",
    "extracted_params",
    "sql",
    "sql_params",
    "columns",
    "row_count",
    "results",
    "summary",
    "warning",
}


@pytest.mark.parametrize(
    "user_query,student",
    [
        ("我修了多少學分？", STUDENT),
        ("我修了多少學分？", None),
        ("", STUDENT),
        ("今天天氣？", STUDENT),
        ("我的課表", "Z999999"),
    ]
)
def test_response_schema_is_stable(agent, user_query, student):

    result = agent.query(
        user_query,
        student_id=student,
        use_llm=False
    )

    assert set(result.keys()) == REQUIRED_KEYS


# ============================================================
# 6. 隔離性
#
# 查 A 的資料絕對不能出現 B 的資料
# ============================================================

def test_no_data_leak_between_students(agent):

    result = agent.query(
        "我修過哪些課？",
        student_id="C110005",
        use_llm=False
    )

    # 先確認真的有查到東西
    #
    # 否則「沒有洩漏」這個結論是空的 ——
    # 什麼都沒查到當然不會洩漏

    assert result["row_count"] > 0, "查無資料，下面的檢查會空過"

    names = {
        row["course_name"]
        for row in result["results"]
    }

    # C110005 是大二生，不可能修到大四的實務專題（二）

    assert "實務專題（二）" not in names

    # 更嚴格：直接比對這門課只屬於 C110004

    other = agent.query(
        "我修過哪些課？",
        student_id="C110004",
        use_llm=False
    )

    other_names = {
        row["course_name"]
        for row in other["results"]
    }

    assert "實務專題（二）" in other_names, "測試前提改變了，請更新這個測試"
