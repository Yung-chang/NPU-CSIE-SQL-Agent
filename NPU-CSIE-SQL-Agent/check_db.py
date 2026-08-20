# ============================================================
# 檢查資料庫
#
# 用法：
#
#     python check_db.py
#
# 對應 Retrieval Agent 的 check_db.py
# 用來確認資料有沒有正確寫進去
# ============================================================

from src.db import run_query, get_db_path


def print_section(title):

    print()
    print("=" * 60)
    print(title)
    print("=" * 60)


def print_rows(result, limit=10):

    if result["row_count"] == 0:

        print("（無資料）")

        return

    columns = result["columns"]

    print("　".join(columns))

    print("-" * 60)

    for row in result["rows"][:limit]:

        print(
            "　".join(
                str(row[column])
                for column in columns
            )
        )

    if result["row_count"] > limit:

        print(f"...（共 {result['row_count']} 筆）")


def main():

    print(f"資料庫：{get_db_path()}")

    # --------------------------------------------------------
    # 資料表筆數
    # --------------------------------------------------------

    print_section("1. 各資料表筆數")

    tables = [
        "students",
        "courses",
        "enrollments",
        "graduation_requirements",
        "student_certificates"
    ]

    for table in tables:

        result = run_query(
            f"SELECT COUNT(*) AS count FROM {table}"
        )

        print(
            f"{table:<28}{result['rows'][0]['count']} 筆"
        )

    # --------------------------------------------------------
    # 學生
    # --------------------------------------------------------

    print_section("2. 學生")

    print_rows(
        run_query(
            "SELECT student_id, name, cohort, grade_level, status "
            "FROM students ORDER BY student_id"
        )
    )

    # --------------------------------------------------------
    # 修課狀態分佈
    # --------------------------------------------------------

    print_section("3. 修課狀態分佈")

    print_rows(
        run_query(
            "SELECT status, COUNT(*) AS count "
            "FROM enrollments GROUP BY status ORDER BY count DESC"
        )
    )

    # --------------------------------------------------------
    # 每位學生已通過學分
    # --------------------------------------------------------

    print_section("4. 每位學生已通過學分")

    print_rows(
        run_query(
            """
            SELECT
                s.student_id     AS student_id,
                s.name           AS name,
                SUM(c.credits)   AS earned_credits,
                COUNT(*)         AS passed_courses
            FROM students    AS s
            JOIN enrollments AS e ON s.student_id  = e.student_id
            JOIN courses     AS c ON e.course_code = c.course_code
            WHERE e.status = '通過'
            GROUP BY s.student_id, s.name
            ORDER BY s.student_id
            """
        )
    )

    # --------------------------------------------------------
    # 孤兒資料檢查
    # --------------------------------------------------------

    print_section("5. 資料完整性檢查")

    orphan_courses = run_query(
        """
        SELECT COUNT(*) AS count
        FROM enrollments AS e
        LEFT JOIN courses AS c ON e.course_code = c.course_code
        WHERE c.course_code IS NULL
        """
    )

    orphan_students = run_query(
        """
        SELECT COUNT(*) AS count
        FROM enrollments AS e
        LEFT JOIN students AS s ON e.student_id = s.student_id
        WHERE s.student_id IS NULL
        """
    )

    course_count = orphan_courses["rows"][0]["count"]

    student_count = orphan_students["rows"][0]["count"]

    print(
        f"找不到對應課程的選課紀錄：{course_count} 筆　"
        f"{'OK' if course_count == 0 else '需要檢查'}"
    )

    print(
        f"找不到對應學生的選課紀錄：{student_count} 筆　"
        f"{'OK' if student_count == 0 else '需要檢查'}"
    )

    print()


if __name__ == "__main__":

    main()
