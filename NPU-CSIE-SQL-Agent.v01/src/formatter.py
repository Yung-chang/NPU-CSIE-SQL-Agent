# ============================================================
# Formatter
#
# 功能：
# 把 SQL 查出來的原始 rows，轉成一句人看得懂的中文 summary
#
# 為什麼要有這個？
#
# APP 直接顯示 rows 沒問題
# 但 Main Agent 要把多個 Agent 的結果合起來時
# 有一句自然語言摘要會方便很多
#
# 例如：
#
# Retrieval Agent：畢業要求 130 學分
# SQL Agent      ：你已經修了 105 學分
# Main Agent     ：你還差 25 學分
# ============================================================


# ============================================================
# 1. 個人基本資料
# ============================================================

def format_student_profile(rows):

    if not rows:

        return "查無此學生資料。"

    row = rows[0]

    return (
        f"{row['name']}（{row['student_id']}），"
        f"{row['department']} {row['cohort']} 級，"
        f"目前 {row['grade_level']} 年級，"
        f"學籍狀態：{row['status']}。"
    )


# ============================================================
# 2. 修課清單
#
# 這裡踩過一個坑，值得說明：
#
# 「我修了哪些課？」的查詢會包含三種狀態的課：
#
#     通過      學分已經拿到
#     修習中    還沒拿到
#     不及格    沒拿到
#
# 原本的寫法是把全部學分加起來：
#
#     「共修過 42 門課，合計 103 學分」
#
# 但使用者會把「103 學分」讀成「我有 103 學分」，
# 而同一個系統問「我修了多少學分？」卻回答 83。
#
# 兩個數字都沒算錯，但擺在一起就是矛盾的。
#
# 所以改成按狀態分開講，並且明確標示哪個才是「已取得」。
# ============================================================

# 狀態顯示順序（固定，方便閱讀）

STATUS_ORDER = ["通過", "修習中", "不及格", "退選"]


def summarize_by_status(rows):

    stats = {}

    for row in rows:

        status = row.get("status") or "未知"

        entry = stats.setdefault(
            status,
            {"count": 0, "credits": 0}
        )

        entry["count"] += 1

        entry["credits"] += row.get("credits") or 0

    return stats


def format_course_list(rows, prefix="修過"):

    if not rows:

        return f"查無{prefix}的課程紀錄。"

    stats = summarize_by_status(rows)

    names = [
        row["course_name"]
        for row in rows
    ]

    preview = "、".join(names[:8])

    if len(names) > 8:

        preview += f"⋯等 {len(names)} 門"

    # --------------------------------------------------------
    # 只有一種狀態時，講法可以簡單一點
    # --------------------------------------------------------

    if len(stats) == 1:

        status = next(iter(stats))

        entry = stats[status]

        return (
            f"共{prefix} {entry['count']} 門課"
            f"（{status}），"
            f"合計 {entry['credits']} 學分：{preview}。"
        )

    # --------------------------------------------------------
    # 多種狀態：拆開講，避免把「修習中」算成已取得
    # --------------------------------------------------------

    parts = []

    for status in STATUS_ORDER:

        if status not in stats:

            continue

        entry = stats[status]

        parts.append(
            f"{status} {entry['count']} 門（{entry['credits']} 學分）"
        )

    # --------------------------------------------------------
    # 沒列在 STATUS_ORDER 裡的狀態也要顯示
    # --------------------------------------------------------

    for status, entry in stats.items():

        if status in STATUS_ORDER:

            continue

        parts.append(
            f"{status} {entry['count']} 門（{entry['credits']} 學分）"
        )

    earned = stats.get("通過", {}).get("credits", 0)

    return (
        f"共{prefix} {len(rows)} 門課："
        + "、".join(parts)
        + f"。已取得的學分為 {earned} 學分"
        f"（修習中和不及格的不列入計算）。\n"
        f"課程：{preview}"
    )


# ============================================================
# 3. 個人課表
# ============================================================

def format_timetable(rows):

    if not rows:

        return "這學期查無課表資料。"

    lines = []

    for row in rows:

        lines.append(
            f"{row['weekday']} 第 {row['period']} 節　"
            f"{row['course_name']}（{row['course_type']}／"
            f"{row['credits']} 學分）　"
            f"{row['teacher']}　{row['room']}"
        )

    return (
        f"本學期共 {len(rows)} 筆課表資料：\n"
        + "\n".join(lines)
    )


# ============================================================
# 4. 總學分
# ============================================================

def format_credits_summary(rows):

    if not rows or rows[0].get("earned_credits") is None:

        return "目前尚無已通過的課程學分。"

    row = rows[0]

    return (
        f"目前已通過 {row['passed_course_count']} 門課，"
        f"累計取得 {row['earned_credits']} 學分。"
    )


# ============================================================
# 5. 必修 / 選修學分
# ============================================================

def format_credits_by_type(rows):

    if not rows:

        return "目前尚無已通過的課程學分。"

    parts = []

    total = 0

    for row in rows:

        credits = row.get("earned_credits") or 0

        total += credits

        parts.append(
            f"{row['course_type']} {credits} 學分"
            f"（{row['course_count']} 門）"
        )

    return (
        "、".join(parts)
        + f"，合計 {total} 學分。"
    )


# ============================================================
# 6. 成績
# ============================================================

def format_scores(rows):

    if not rows:

        return "查無成績紀錄。"

    if len(rows) == 1:

        row = rows[0]

        return (
            f"{row['semester']} {row['course_name']}："
            f"{row['score']} 分（{row['status']}）。"
        )

    lines = [
        f"{row['semester']}　{row['course_name']}　"
        f"{row['score']} 分（{row['status']}）"
        for row in rows
    ]

    return (
        f"共 {len(rows)} 筆成績紀錄：\n"
        + "\n".join(lines)
    )


# ============================================================
# 7. 平均成績
# ============================================================

def format_gpa(rows):

    if not rows or rows[0].get("weighted_average") is None:

        return "目前尚無可計算平均的成績紀錄。"

    row = rows[0]

    return (
        f"已評分課程共 {row['graded_course_count']} 門，"
        f"學分加權平均 {row['weighted_average']} 分，"
        f"單純算術平均 {row['simple_average']} 分。"
    )


# ============================================================
# 8. 不及格
# ============================================================

def format_failed_courses(rows):

    if not rows:

        return "目前沒有不及格的科目。"

    lines = [
        f"{row['semester']}　{row['course_name']}"
        f"（{row['course_type']}／{row['credits']} 學分）　"
        f"{row['score']} 分"
        for row in rows
    ]

    return (
        f"共有 {len(rows)} 門不及格科目：\n"
        + "\n".join(lines)
    )


# ============================================================
# 9. 畢業進度
#
# 這裡會算出「還差幾學分」
# ============================================================

def format_graduation_progress(rows):

    if not rows:

        return "查無該級的畢業學分規定。"

    lines = []

    total_required = None

    total_earned = 0

    for row in rows:

        category = row["category"]

        required = row["required_credits"]

        earned = row["earned_credits"] or 0

        if category == "最低畢業學分":

            total_required = required

            continue

        total_earned += earned

        gap = required - earned

        if gap > 0:

            lines.append(
                f"{category}：已修 {earned} / 需要 {required} 學分，"
                f"還差 {gap} 學分"
            )

        else:

            lines.append(
                f"{category}：已修 {earned} / 需要 {required} 學分，已達成"
            )

    summary_lines = list(lines)

    if total_required is not None:

        total_gap = total_required - total_earned

        if total_gap > 0:

            summary_lines.append(
                f"整體：已修 {total_earned} / 最低畢業學分 "
                f"{total_required}，還差 {total_gap} 學分。"
            )

        else:

            summary_lines.append(
                f"整體：已修 {total_earned} 學分，"
                f"已達最低畢業學分 {total_required}。"
            )

    return "\n".join(summary_lines)


# ============================================================
# 10. 證照
# ============================================================

def format_certificates(rows):

    if not rows:

        return "目前尚未取得任何證照紀錄。"

    lines = [
        f"{row['cert_name']}（取得日期：{row['earned_date']}）"
        for row in rows
    ]

    return (
        f"目前已取得 {len(rows)} 張證照：\n"
        + "\n".join(lines)
    )


# ============================================================
# 11. 通用（LLM Fallback 用）
# ============================================================

# 通用摘要最多列出幾筆
#
# LLM 產生的 SQL 已經有 LIMIT 200，
# 但摘要是給人看的，列太多反而看不到重點

GENERIC_MAX_ROWS = 10


def format_value(value):

    if value is None:

        return "（無資料）"

    if isinstance(value, float):

        # 21.0 顯示成 21，21.5 維持 21.5

        if value == int(value):

            return str(int(value))

        return f"{value:g}"

    return str(value)


def format_row(row):

    return "　".join(
        f"{column}：{format_value(value)}"
        for column, value in row.items()
    )


def format_generic(rows):

    # ------------------------------------------------------------
    # 這是 LLM Fallback 走的路
    #
    # 規則模板那條路，每個 intent 都有專屬的摘要函式，
    # 知道欄位是什麼意思、該怎麼講成人話。
    #
    # 但 LLM 的 SQL 是臨時生成的，欄位名稱事先不知道，
    # 所以只能照著欄位名稱把值列出來。
    #
    # 原本這裡只回報筆數，變成「查得到答案卻不顯示答案」——
    # 使用者看到「共 1 筆結果」，卻不知道那一筆是 16。
    # ------------------------------------------------------------

    if not rows:

        return "查詢完成，但沒有符合條件的資料。"

    # 單筆單欄：最常見的情況（COUNT、SUM、MAX 之類的聚合查詢）
    #
    # 直接把值講出來，不要包一層「共 1 筆結果」

    if len(rows) == 1 and len(rows[0]) == 1:

        column, value = next(iter(rows[0].items()))

        return f"{column}：{format_value(value)}"

    # 單筆多欄

    if len(rows) == 1:

        return format_row(rows[0])

    # 多筆：逐筆列出，超過上限就截斷

    lines = [f"共 {len(rows)} 筆結果："]

    for row in rows[:GENERIC_MAX_ROWS]:

        lines.append("　- " + format_row(row))

    if len(rows) > GENERIC_MAX_ROWS:

        lines.append(
            f"　（僅顯示前 {GENERIC_MAX_ROWS} 筆，"
            f"完整結果共 {len(rows)} 筆）"
        )

    return "\n".join(lines)


# ============================================================
# 12. Intent → Formatter 對照表
# ============================================================

FORMATTERS = {

    "student_profile":     format_student_profile,

    "taken_courses":       lambda rows: format_course_list(rows, "修過"),

    "current_courses":     lambda rows: format_course_list(rows, "本學期修習"),

    "personal_timetable":  format_timetable,

    "credits_summary":     format_credits_summary,

    "credits_by_type":     format_credits_by_type,

    "scores":              format_scores,

    "gpa":                 format_gpa,

    "failed_courses":      format_failed_courses,

    "graduation_progress": format_graduation_progress,

    "certificates":        format_certificates,

}


# ============================================================
# 13. 對外入口
# ============================================================

def format_summary(intent, rows):

    formatter = FORMATTERS.get(intent, format_generic)

    try:

        return formatter(rows)

    except Exception:

        # ----------------------------------------------------
        # Formatter 不應該讓整個 API 掛掉
        # ----------------------------------------------------

        return format_generic(rows)
