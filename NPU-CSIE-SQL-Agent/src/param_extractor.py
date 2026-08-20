# ============================================================
# Parameter Extractor
#
# 功能：
# 從自然語言問題中抽出精確的查詢條件
#
# 對應 Retrieval Agent 的 filter_extractor.py
#
# 目前可以抽出：
#
# student_id     學號，例如 C110001
# semester       學期，例如 115-1
# course_name    課程名稱，例如 資料結構
# course_type    必修 / 選修
# weekday        星期一 ~ 星期日
# status         通過 / 不及格 / 修習中 / 退選
# ============================================================

import re


# ============================================================
# 1. 學號
#
# 格式：一個英文字母 + 6 個數字
#
# 例如：C110001
# ============================================================

STUDENT_ID_PATTERN = re.compile(
    r"\b([A-Za-z]\d{6})\b"
)


def extract_student_id(query):

    match = STUDENT_ID_PATTERN.search(query)

    if match:

        return match.group(1).upper()

    return None


# ============================================================
# 2. 學期
#
# 支援：
#
# 115-1
# 115學年度第1學期
# 115-1學期
# ============================================================

SEMESTER_PATTERNS = [

    re.compile(r"\b(\d{3})\s*[-–]\s*([12])\b"),

    re.compile(r"(\d{3})\s*學年度?\s*第?\s*([12])\s*學期"),

]


def extract_semester(query):

    for pattern in SEMESTER_PATTERNS:

        match = pattern.search(query)

        if match:

            return f"{match.group(1)}-{match.group(2)}"

    return None


# ============================================================
# 3. 課程類型
# ============================================================

def extract_course_type(query):

    # --------------------------------------------------------
    # 順序很重要
    #
    # 「共同必修」裡面有「必修」兩個字
    #
    # 如果先檢查「必修」，共同必修會被誤判成專業必修
    #
    # 所以長的、具體的先檢查
    # --------------------------------------------------------

    if "共同必修" in query or "校訂必修" in query or "共同必選修" in query:

        return "共同必修"

    if "通識" in query:

        return "通識"

    # --------------------------------------------------------
    # 「必選修」是欄位名稱，不是課程類型，先排除
    # --------------------------------------------------------

    cleaned = query.replace("必選修", "")

    has_required = "必修" in cleaned

    has_elective = "選修" in cleaned

    # --------------------------------------------------------
    # 兩個都提到 → 不做過濾，交給 credits_by_type 分開統計
    # --------------------------------------------------------

    if has_required and has_elective:

        return None

    if has_required:

        return "必修"

    if has_elective:

        return "選修"

    return None


# ============================================================
# 4. 星期
# ============================================================

WEEKDAY_MAP = {

    "星期一": "星期一",
    "星期二": "星期二",
    "星期三": "星期三",
    "星期四": "星期四",
    "星期五": "星期五",
    "星期六": "星期六",
    "星期日": "星期日",
    "星期天": "星期日",

    "禮拜一": "星期一",
    "禮拜二": "星期二",
    "禮拜三": "星期三",
    "禮拜四": "星期四",
    "禮拜五": "星期五",
    "禮拜六": "星期六",
    "禮拜日": "星期日",

    "週一": "星期一",
    "週二": "星期二",
    "週三": "星期三",
    "週四": "星期四",
    "週五": "星期五",
    "週六": "星期六",
    "週日": "星期日",

}


def extract_weekday(query):

    for keyword, weekday in WEEKDAY_MAP.items():

        if keyword in query:

            return weekday

    return None


# ============================================================
# 5. 修課狀態
# ============================================================

STATUS_KEYWORDS = {

    "通過": [
        "通過",
        "及格",
        "修完",
        "過了"
    ],

    "不及格": [
        "不及格",
        "被當",
        "當掉",
        "沒過",
        "沒通過"
    ],

    "修習中": [
        "修習中",
        "這學期",
        "本學期",
        "正在修",
        "目前修"
    ],

    "退選": [
        "退選",
        "停修"
    ],

}


def extract_status(query):

    for status, keywords in STATUS_KEYWORDS.items():

        for keyword in keywords:

            if keyword in query:

                return status

    return None


# ============================================================
# 6. 課程名稱
#
# 做法：
# 用課程清單去比對，而不是硬猜
#
# 呼叫端會把 courses 表的課程名稱傳進來
# ============================================================

def extract_course_name(query, known_course_names):

    matched = []

    for name in known_course_names:

        if name in query:

            matched.append(name)

    if not matched:

        # ----------------------------------------------------
        # 沒有完全比對到
        #
        # 試著去掉全形括號再比對一次
        #
        # 例如：
        # 「程式設計1」 vs 「程式設計（一）」
        # ----------------------------------------------------

        simplified_query = (
            query
            .replace("（", "")
            .replace("）", "")
            .replace("(", "")
            .replace(")", "")
        )

        for name in known_course_names:

            simplified_name = (
                name
                .replace("（", "")
                .replace("）", "")
                .replace("(", "")
                .replace(")", "")
            )

            if simplified_name in simplified_query:

                matched.append(name)

    if not matched:

        return None

    # --------------------------------------------------------
    # 取最長的那個
    #
    # 避免「程式設計（一）」被「程式設計」蓋掉
    # --------------------------------------------------------

    return max(matched, key=len)


# ============================================================
# 7. 一次抽出全部
# ============================================================

def extract_params(query, known_course_names=None):

    if known_course_names is None:

        known_course_names = []

    params = {}

    student_id = extract_student_id(query)

    if student_id:

        params["student_id"] = student_id

    semester = extract_semester(query)

    if semester:

        params["semester"] = semester

    course_type = extract_course_type(query)

    if course_type:

        params["course_type"] = course_type

    weekday = extract_weekday(query)

    if weekday:

        params["weekday"] = weekday

    status = extract_status(query)

    if status:

        params["status"] = status

    course_name = extract_course_name(
        query,
        known_course_names
    )

    if course_name:

        params["course_name"] = course_name

    return params
