# ============================================================
# SQL Templates
#
# 功能：
# 每一個 Intent 對應一組「事先寫好的安全 SQL」
#
# 設計原則：
#
# 1. SQL 是寫死的，LLM 不能改
# 2. 使用者的輸入只會變成「參數」，永遠不會拼進 SQL 字串
# 3. 所有查詢都是 SELECT
#
# 這樣做的好處：
#
# 不需要 API Key
# 不會有 SQL Injection
# Demo 時結果穩定
# ============================================================


# ============================================================
# 1. 通用 SELECT 欄位
# ============================================================

ENROLLMENT_SELECT = """
    SELECT
        e.semester       AS semester,
        c.course_code    AS course_code,
        c.course_name    AS course_name,
        c.course_type    AS course_type,
        c.credits        AS credits,
        c.teacher        AS teacher,
        c.room           AS room,
        c.weekday        AS weekday,
        c.period         AS period,
        e.score          AS score,
        e.status         AS status
    FROM enrollments AS e
    JOIN courses     AS c
      ON e.course_code = c.course_code
"""


# ============================================================
# 2. 個人基本資料
# ============================================================

def build_student_profile(params):

    sql = """
        SELECT
            student_id,
            name,
            department,
            cohort,
            grade_level,
            enrolled_year,
            status
        FROM students
        WHERE student_id = ?
        LIMIT 1
    """

    return sql, [params["student_id"]]


# ============================================================
# 3. 修過哪些課
#
# 可選條件：
#
# semester
# course_type
# status
# ============================================================

def build_taken_courses(params):

    sql = ENROLLMENT_SELECT + """
        WHERE e.student_id = ?
    """

    values = [params["student_id"]]

    if params.get("semester"):

        sql += " AND e.semester = ?"

        values.append(params["semester"])

    if params.get("course_type"):

        sql += " AND c.course_type = ?"

        values.append(params["course_type"])

    if params.get("status"):

        sql += " AND e.status = ?"

        values.append(params["status"])

    else:

        # ----------------------------------------------------
        # 沒有指定狀態時，退選的課不算「修過」
        # ----------------------------------------------------

        sql += " AND e.status != '退選'"

    sql += """
        ORDER BY e.semester, c.course_code
        LIMIT 200
    """

    return sql, values


# ============================================================
# 4. 這學期修什麼
# ============================================================

def build_current_courses(params):

    sql = ENROLLMENT_SELECT + """
        WHERE e.student_id = ?
          AND e.status = '修習中'
    """

    values = [params["student_id"]]

    if params.get("course_type"):

        sql += " AND c.course_type = ?"

        values.append(params["course_type"])

    sql += """
        ORDER BY c.course_code
        LIMIT 100
    """

    return sql, values


# ============================================================
# 5. 個人課表
#
# 只看「修習中」的課
# 可選條件：weekday
# ============================================================

def build_personal_timetable(params):

    sql = """
        SELECT
            c.course_name    AS course_name,
            c.course_type    AS course_type,
            c.credits        AS credits,
            c.weekday        AS weekday,
            c.period         AS period,
            c.teacher        AS teacher,
            c.room           AS room,
            e.semester       AS semester
        FROM enrollments AS e
        JOIN courses     AS c
          ON e.course_code = c.course_code
        WHERE e.student_id = ?
          AND e.status = '修習中'
    """

    values = [params["student_id"]]

    if params.get("weekday"):

        sql += " AND c.weekday = ?"

        values.append(params["weekday"])

    sql += """
        ORDER BY
            CASE c.weekday
                WHEN '星期一' THEN 1
                WHEN '星期二' THEN 2
                WHEN '星期三' THEN 3
                WHEN '星期四' THEN 4
                WHEN '星期五' THEN 5
                WHEN '星期六' THEN 6
                WHEN '星期日' THEN 7
                ELSE 8
            END,
            c.period
        LIMIT 100
    """

    return sql, values


# ============================================================
# 6. 總學分
#
# 只計算「通過」的課
# ============================================================

def build_credits_summary(params):

    sql = """
        SELECT
            SUM(c.credits)   AS earned_credits,
            COUNT(*)         AS passed_course_count
        FROM enrollments AS e
        JOIN courses     AS c
          ON e.course_code = c.course_code
        WHERE e.student_id = ?
          AND e.status = '通過'
        LIMIT 1
    """

    return sql, [params["student_id"]]


# ============================================================
# 7. 必修 / 選修學分
# ============================================================

def build_credits_by_type(params):

    sql = """
        SELECT
            c.course_type    AS course_type,
            SUM(c.credits)   AS earned_credits,
            COUNT(*)         AS course_count
        FROM enrollments AS e
        JOIN courses     AS c
          ON e.course_code = c.course_code
        WHERE e.student_id = ?
          AND e.status = '通過'
        GROUP BY c.course_type
        ORDER BY c.course_type
        LIMIT 10
    """

    return sql, [params["student_id"]]


# ============================================================
# 8. 成績
#
# 可選條件：course_name / semester
# ============================================================

def build_scores(params):

    sql = """
        SELECT
            e.semester       AS semester,
            c.course_name    AS course_name,
            c.course_type    AS course_type,
            c.credits        AS credits,
            e.score          AS score,
            e.status         AS status
        FROM enrollments AS e
        JOIN courses     AS c
          ON e.course_code = c.course_code
        WHERE e.student_id = ?
          AND e.score IS NOT NULL
    """

    values = [params["student_id"]]

    if params.get("course_name"):

        sql += " AND c.course_name = ?"

        values.append(params["course_name"])

    if params.get("semester"):

        sql += " AND e.semester = ?"

        values.append(params["semester"])

    sql += """
        ORDER BY e.semester, c.course_code
        LIMIT 200
    """

    return sql, values


# ============================================================
# 9. 平均成績
#
# 使用「學分加權平均」
# ============================================================

def build_gpa(params):

    sql = """
        SELECT
            ROUND(
                SUM(e.score * c.credits) * 1.0 / SUM(c.credits),
                2
            )                AS weighted_average,
            ROUND(AVG(e.score), 2) AS simple_average,
            COUNT(*)         AS graded_course_count
        FROM enrollments AS e
        JOIN courses     AS c
          ON e.course_code = c.course_code
        WHERE e.student_id = ?
          AND e.score IS NOT NULL
    """

    values = [params["student_id"]]

    if params.get("semester"):

        sql += " AND e.semester = ?"

        values.append(params["semester"])

    sql += " LIMIT 1"

    return sql, values


# ============================================================
# 10. 不及格科目
# ============================================================

def build_failed_courses(params):

    sql = """
        SELECT
            e.semester       AS semester,
            c.course_code    AS course_code,
            c.course_name    AS course_name,
            c.course_type    AS course_type,
            c.credits        AS credits,
            e.score          AS score
        FROM enrollments AS e
        JOIN courses     AS c
          ON e.course_code = c.course_code
        WHERE e.student_id = ?
          AND e.status = '不及格'
        ORDER BY e.semester
        LIMIT 100
    """

    return sql, [params["student_id"]]


# ============================================================
# 11. 畢業進度
#
# 說明：
#
# 這個查詢比較複雜
#
# 把「學生已修學分」和「該級畢業門檻」放在同一張結果表
# 讓後面的 formatter 可以算出還差幾學分
# ============================================================

def build_graduation_progress(params):

    sql = """
        WITH earned AS (
            SELECT
                c.course_type    AS course_type,
                SUM(c.credits)   AS credits
            FROM enrollments AS e
            JOIN courses     AS c
              ON e.course_code = c.course_code
            WHERE e.student_id = ?
              AND e.status = '通過'
            GROUP BY c.course_type
        ),
        student_cohort AS (
            SELECT cohort
            FROM students
            WHERE student_id = ?
        )
        SELECT
            g.category           AS category,
            g.required_credits   AS required_credits,
            COALESCE(
                (
                    SELECT credits
                    FROM earned
                    WHERE
                        -- 畢業門檻的名稱和課程的 course_type 不一樣
                        -- 這裡負責把兩邊對起來
                        (g.category = '專業必修'   AND earned.course_type = '必修')
                     OR (g.category = '專業選修'   AND earned.course_type = '選修')
                     OR (g.category = '通識必選'   AND earned.course_type = '通識')
                     OR (g.category = '共同必選修' AND earned.course_type = '共同必修')
                ),
                0
            )                    AS earned_credits
        FROM graduation_requirements AS g
        WHERE g.cohort = (SELECT cohort FROM student_cohort)
        ORDER BY
            CASE g.category
                WHEN '專業必修'     THEN 1
                WHEN '專業選修'     THEN 2
                WHEN '通識必選'     THEN 3
                WHEN '共同必選修'   THEN 4
                WHEN '最低畢業學分' THEN 5
                ELSE 6
            END
        LIMIT 20
    """

    return sql, [
        params["student_id"],
        params["student_id"]
    ]


# ============================================================
# 12. 證照
# ============================================================

def build_certificates(params):

    sql = """
        SELECT
            cert_name        AS cert_name,
            earned_date      AS earned_date
        FROM student_certificates
        WHERE student_id = ?
        ORDER BY earned_date
        LIMIT 50
    """

    return sql, [params["student_id"]]


# ============================================================
# 13. Intent → Builder 對照表
# ============================================================

TEMPLATE_BUILDERS = {

    "student_profile":     build_student_profile,
    "taken_courses":       build_taken_courses,
    "current_courses":     build_current_courses,
    "personal_timetable":  build_personal_timetable,
    "credits_summary":     build_credits_summary,
    "credits_by_type":     build_credits_by_type,
    "scores":              build_scores,
    "gpa":                 build_gpa,
    "failed_courses":      build_failed_courses,
    "graduation_progress": build_graduation_progress,
    "certificates":        build_certificates,

}


# ============================================================
# 14. 每個 Intent 需要哪些必填參數
# ============================================================

REQUIRED_PARAMS = {

    intent: ["student_id"]
    for intent in TEMPLATE_BUILDERS

}


# ============================================================
# 15. 對外入口
#
# 回傳：
#
#     (sql, values)
#
# 找不到對應模板時回傳 (None, None)
# ============================================================

def build_sql(intent, params):

    builder = TEMPLATE_BUILDERS.get(intent)

    if builder is None:

        return None, None

    # --------------------------------------------------------
    # 檢查必填參數
    # --------------------------------------------------------

    for key in REQUIRED_PARAMS.get(intent, []):

        if not params.get(key):

            return None, None

    return builder(params)
