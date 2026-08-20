# ============================================================
# Intent Router 測試
#
# 執行：
#
#     python -m pytest test/test_intent_router.py -v
# ============================================================

import os
import sys

sys.path.insert(
    0,
    os.path.dirname(
        os.path.dirname(
            os.path.abspath(__file__)
        )
    )
)

from src.intent_router import detect_intent, route_query


# ============================================================
# 1. 基本分類
# ============================================================

def test_credits_summary():

    assert detect_intent("我修了多少學分？") == "credits_summary"


def test_taken_courses():

    assert detect_intent("我修過哪些課？") == "taken_courses"


def test_current_courses():

    assert detect_intent("我這學期修什麼？") == "current_courses"


def test_personal_timetable():

    assert detect_intent("我的課表長怎樣？") == "personal_timetable"


def test_scores():

    assert detect_intent("我的成績如何？") == "scores"


def test_certificates():

    assert detect_intent("我考到哪些證照？") == "certificates"


def test_student_profile():

    assert detect_intent("我的基本資料是什麼？") == "student_profile"


# ============================================================
# 2. 優先規則
#
# 這幾題會同時命中多個 Intent
# 測的是「有沒有選對」
# ============================================================

def test_graduation_beats_credits():

    # 同時有「學分」和「畢業」，應該選 graduation_progress

    assert detect_intent(
        "我還差多少學分才能畢業？"
    ) == "graduation_progress"


def test_failed_beats_scores():

    # 同時有「成績」概念和「不及格」，應該選 failed_courses

    assert detect_intent(
        "我有哪些科目不及格？"
    ) == "failed_courses"


def test_gpa_beats_scores():

    assert detect_intent(
        "我的平均成績是多少？"
    ) == "gpa"


def test_credits_by_type():

    assert detect_intent(
        "我必修學分修了幾學分？"
    ) == "credits_by_type"


# ============================================================
# 3. 無法判斷
# ============================================================

def test_unknown():

    assert detect_intent("今天天氣如何？") == "unknown"


def test_empty():

    assert detect_intent("") == "unknown"


def test_whitespace():

    assert detect_intent("　　") == "unknown"


# ============================================================
# 4. route_query 回傳格式
# ============================================================

def test_route_query_structure():

    result = route_query("我修了多少學分？")

    assert "query" in result

    assert "intent" in result

    assert "scores" in result

    assert isinstance(result["scores"], dict)
