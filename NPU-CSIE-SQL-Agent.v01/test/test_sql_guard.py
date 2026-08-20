# ============================================================
# SQL Guard 測試
#
# 這是最重要的測試
#
# Guard 是擋在「LLM 生成的 SQL」和「資料庫」之間的最後一道防線
#
# 執行：
#
#     python -m pytest test/test_sql_guard.py -v
# ============================================================

import os
import sys

import pytest

sys.path.insert(
    0,
    os.path.dirname(
        os.path.dirname(
            os.path.abspath(__file__)
        )
    )
)

from src.sql_guard import (
    UnsafeSQLError,
    is_safe_sql,
    validate_sql,
)


# ============================================================
# 1. 合法的 SQL
# ============================================================

def test_simple_select():

    sql = validate_sql(
        "SELECT * FROM students LIMIT 10"
    )

    assert "SELECT" in sql


def test_join_select():

    sql = validate_sql(
        "SELECT c.course_name FROM enrollments e "
        "JOIN courses c ON e.course_code = c.course_code LIMIT 5"
    )

    assert "JOIN" in sql


def test_with_cte():

    sql = validate_sql(
        "WITH x AS (SELECT * FROM students) "
        "SELECT * FROM x LIMIT 5"
    )

    assert sql.upper().startswith("WITH")


def test_trailing_semicolon_is_stripped():

    sql = validate_sql(
        "SELECT * FROM students LIMIT 10;"
    )

    assert not sql.endswith(";")


# ============================================================
# 2. 自動補上 LIMIT
# ============================================================

def test_limit_is_added():

    sql = validate_sql(
        "SELECT * FROM students"
    )

    assert "LIMIT" in sql.upper()


def test_existing_limit_is_kept():

    sql = validate_sql(
        "SELECT * FROM students LIMIT 3"
    )

    assert sql.strip().upper().endswith("LIMIT 3")


# ============================================================
# 2-1. LIMIT offset, count
#
# 這是實測本地 LLM（qwen2.5:7b）時真的發生過的錯誤
#
# Prompt 寫「不要只用 LIMIT 1」，模型就寫成：
#
#     ORDER BY total_credits DESC
#     LIMIT 1, 200
#
# 但 SQLite 的 LIMIT a, b = LIMIT b OFFSET a
#
# 結果排序後的第一名被跳過，
# 語法合法、執行成功、資料默默少一筆
#
# 這種錯 Guard 一定要擋，光靠 Prompt 不夠
# ============================================================

@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM students ORDER BY name LIMIT 1, 200",
        "SELECT * FROM students LIMIT 0,10",
        "SELECT * FROM students LIMIT 5 , 20",
    ]
)
def test_limit_offset_comma_form_rejected(sql):

    with pytest.raises(UnsafeSQLError):

        validate_sql(sql)


def test_limit_offset_keyword_form_is_allowed():

    # 明確寫 OFFSET 是可以的，意圖清楚

    sql = validate_sql(
        "SELECT * FROM students ORDER BY name LIMIT 20 OFFSET 5"
    )

    assert "OFFSET" in sql.upper()


# ============================================================
# 3. 應該被擋下來的寫入操作
# ============================================================

@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM students",
        "DROP TABLE students",
        "UPDATE students SET name = 'x'",
        "INSERT INTO students VALUES ('a')",
        "ALTER TABLE students ADD COLUMN x TEXT",
        "CREATE TABLE hack (id INTEGER)",
        "PRAGMA table_info(students)",
        "ATTACH DATABASE 'other.db' AS other",
        "TRUNCATE TABLE students",
    ]
)
def test_write_operations_rejected(sql):

    with pytest.raises(UnsafeSQLError):

        validate_sql(sql)


# ============================================================
# 4. 多語句注入
# ============================================================

def test_multi_statement_rejected():

    with pytest.raises(UnsafeSQLError):

        validate_sql(
            "SELECT * FROM students; DROP TABLE students"
        )


def test_select_then_delete_rejected():

    with pytest.raises(UnsafeSQLError):

        validate_sql(
            "SELECT 1; DELETE FROM enrollments"
        )


# ============================================================
# 5. 註解
# ============================================================

def test_line_comment_rejected():

    with pytest.raises(UnsafeSQLError):

        validate_sql(
            "SELECT * FROM students -- comment"
        )


def test_block_comment_rejected():

    with pytest.raises(UnsafeSQLError):

        validate_sql(
            "SELECT /* hi */ * FROM students"
        )


# ============================================================
# 6. 資料表白名單
# ============================================================

def test_unknown_table_rejected():

    with pytest.raises(UnsafeSQLError):

        validate_sql(
            "SELECT * FROM sqlite_master"
        )


def test_random_table_rejected():

    with pytest.raises(UnsafeSQLError):

        validate_sql(
            "SELECT * FROM secret_table"
        )


# ============================================================
# 7. 非 SELECT 開頭
# ============================================================

def test_non_select_rejected():

    with pytest.raises(UnsafeSQLError):

        validate_sql("EXPLAIN SELECT * FROM students")


def test_empty_rejected():

    with pytest.raises(UnsafeSQLError):

        validate_sql("")


def test_whitespace_rejected():

    with pytest.raises(UnsafeSQLError):

        validate_sql("   ")


# ============================================================
# 8. 字串常值裡的關鍵字不應該被誤判
# ============================================================

def test_keyword_inside_string_literal_is_ok():

    # 課程名稱裡出現 update 這個字，不該被當成 SQL 關鍵字

    sql = validate_sql(
        "SELECT * FROM courses "
        "WHERE course_name = 'database update practice' LIMIT 5"
    )

    assert "SELECT" in sql


# ============================================================
# 9. is_safe_sql
# ============================================================

def test_is_safe_sql_true():

    assert is_safe_sql("SELECT * FROM students LIMIT 1") is True


def test_is_safe_sql_false():

    assert is_safe_sql("DROP TABLE students") is False
