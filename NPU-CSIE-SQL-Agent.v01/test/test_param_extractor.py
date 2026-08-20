# ============================================================
# Parameter Extractor 測試
#
# 執行：
#
#     python -m pytest test/test_param_extractor.py -v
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

from src.param_extractor import (
    extract_course_name,
    extract_course_type,
    extract_params,
    extract_semester,
    extract_status,
    extract_student_id,
    extract_weekday,
)


COURSE_NAMES = [
    "資料結構",
    "程式設計（一）",
    "程式設計（二）",
    "作業系統",
    "資料庫管理系統",
    "深度學習",
]


# ============================================================
# 1. 學號
# ============================================================

def test_student_id():

    assert extract_student_id(
        "C110001 修了多少學分？"
    ) == "C110001"


def test_student_id_lowercase():

    assert extract_student_id(
        "學號 c110002 的成績"
    ) == "C110002"


def test_student_id_none():

    assert extract_student_id("我修了多少學分？") is None


# ============================================================
# 2. 學期
# ============================================================

def test_semester_dash():

    assert extract_semester("115-1 我修了什麼？") == "115-1"


def test_semester_chinese():

    assert extract_semester(
        "115學年度第1學期的課"
    ) == "115-1"


def test_semester_none():

    assert extract_semester("我修過哪些課？") is None


# ============================================================
# 3. 課程類型
# ============================================================

def test_course_type_required():

    assert extract_course_type("我必修修了幾學分？") == "必修"


def test_course_type_elective():

    assert extract_course_type("我選修修了幾學分？") == "選修"


def test_course_type_both_returns_none():

    # 兩個都提到時不過濾，交給 credits_by_type 分開統計

    assert extract_course_type(
        "我必修和選修各幾學分？"
    ) is None


def test_course_type_ignores_bixuanxiu():

    # 「必選修」是欄位名稱，不應該被誤判

    assert extract_course_type("必選修欄位") is None


def test_course_type_general_education():

    assert extract_course_type("我通識修了幾學分？") == "通識"


def test_course_type_common_required():

    assert extract_course_type("共同必修修了幾學分？") == "共同必修"


def test_common_required_not_confused_with_major_required():

    # 「共同必修」裡面有「必修」兩個字
    #
    # 如果順序寫錯，會被誤判成專業必修
    # 那畢業進度就會算錯

    assert extract_course_type("共同必修") == "共同必修"

    assert extract_course_type("共同必選修") == "共同必修"

    assert extract_course_type("校訂必修") == "共同必修"


# ============================================================
# 4. 星期
# ============================================================

def test_weekday():

    assert extract_weekday("星期三有什麼課？") == "星期三"


def test_weekday_alias():

    assert extract_weekday("禮拜五有課嗎？") == "星期五"


def test_weekday_short():

    assert extract_weekday("週一的課") == "星期一"


def test_weekday_sunday_alias():

    assert extract_weekday("星期天有課嗎？") == "星期日"


# ============================================================
# 5. 狀態
# ============================================================

def test_status_failed():

    assert extract_status("我有哪些課被當？") == "不及格"


def test_status_current():

    assert extract_status("我這學期修什麼？") == "修習中"


def test_status_none():

    assert extract_status("我的學號是什麼？") is None


# ============================================================
# 6. 課程名稱
# ============================================================

def test_course_name():

    assert extract_course_name(
        "我資料結構考幾分？",
        COURSE_NAMES
    ) == "資料結構"


def test_course_name_longest_wins():

    # 「程式設計（一）」不應該被「程式設計」蓋掉

    result = extract_course_name(
        "程式設計（一）的成績",
        COURSE_NAMES
    )

    assert result == "程式設計（一）"


def test_course_name_none():

    assert extract_course_name(
        "我修了多少學分？",
        COURSE_NAMES
    ) is None


# ============================================================
# 7. 整合
# ============================================================

def test_extract_params_combined():

    params = extract_params(
        "C110001 在 115-1 星期三有哪些必修？",
        COURSE_NAMES
    )

    assert params["student_id"] == "C110001"

    assert params["semester"] == "115-1"

    assert params["weekday"] == "星期三"

    assert params["course_type"] == "必修"


def test_extract_params_empty():

    params = extract_params("哈囉", COURSE_NAMES)

    assert params == {}
