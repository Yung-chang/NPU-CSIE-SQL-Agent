-- ============================================================
-- NPU CSIE SQL Agent
-- Database Schema (SQLite)
--
-- 這個 Schema 只放「學生個人資料」
--
-- 公開資料（課程規劃 / 畢業門檻 / 證照規定）
-- 由 Retrieval Agent 負責
-- ============================================================


-- ============================================================
-- 1. 學生基本資料
-- ============================================================

DROP TABLE IF EXISTS students;

CREATE TABLE students (

    student_id      TEXT    PRIMARY KEY,          -- 學號

    name            TEXT    NOT NULL,             -- 姓名

    department      TEXT    NOT NULL,             -- 系所

    cohort          TEXT    NOT NULL,             -- 級別，例如 113

    grade_level     INTEGER NOT NULL,             -- 目前年級 1~4

    enrolled_year   TEXT    NOT NULL,             -- 入學學年度

    status          TEXT    NOT NULL              -- 在學 / 休學 / 畢業

);


-- ============================================================
-- 2. 課程資料
--
-- 對應 Retrieval Agent 的 timetable.txt / course_outline.txt
-- 讓 SQL Agent 可以做 JOIN
-- ============================================================

DROP TABLE IF EXISTS courses;

CREATE TABLE courses (

    course_code     TEXT    PRIMARY KEY,          -- 課程代碼

    course_name     TEXT    NOT NULL,             -- 課程名稱

    course_type     TEXT    NOT NULL,             -- 必修 / 選修

    credits         INTEGER NOT NULL,             -- 學分

    section         TEXT,                         -- 大一上 / 大二下 ...

    teacher         TEXT,                         -- 教師

    room            TEXT,                         -- 教室

    weekday         TEXT,                         -- 星期一 ...

    period          TEXT                          -- 節次，例如 1-2

);


-- ============================================================
-- 3. 選課紀錄
--
-- SQL Agent 的核心表
-- ============================================================

DROP TABLE IF EXISTS enrollments;

CREATE TABLE enrollments (

    enrollment_id   INTEGER PRIMARY KEY AUTOINCREMENT,

    student_id      TEXT    NOT NULL,

    course_code     TEXT    NOT NULL,

    semester        TEXT    NOT NULL,             -- 例如 114-1

    score           INTEGER,                      -- 成績，修習中為 NULL

    status          TEXT    NOT NULL,             -- 通過 / 不及格 / 修習中 / 退選

    FOREIGN KEY (student_id)  REFERENCES students (student_id),

    FOREIGN KEY (course_code) REFERENCES courses  (course_code)

);


-- ============================================================
-- 4. 畢業學分門檻
--
-- 這裡存「數字」，方便 SQL 計算畢業進度
--
-- 條文式的規定文字仍然由 Retrieval Agent 回答
-- ============================================================

DROP TABLE IF EXISTS graduation_requirements;

CREATE TABLE graduation_requirements (

    cohort              TEXT    NOT NULL,         -- 113

    category            TEXT    NOT NULL,         -- 專業必修 / 專業選修 / 通識 ...

    required_credits    INTEGER NOT NULL,

    PRIMARY KEY (cohort, category)

);


-- ============================================================
-- 5. 學生已取得證照
-- ============================================================

DROP TABLE IF EXISTS student_certificates;

CREATE TABLE student_certificates (

    cert_id         INTEGER PRIMARY KEY AUTOINCREMENT,

    student_id      TEXT    NOT NULL,

    cert_name       TEXT    NOT NULL,             -- CCNA / OCJP ...

    earned_date     TEXT,                         -- YYYY-MM-DD

    FOREIGN KEY (student_id) REFERENCES students (student_id)

);


-- ============================================================
-- 6. Index
-- ============================================================

CREATE INDEX idx_enrollments_student  ON enrollments (student_id);

CREATE INDEX idx_enrollments_semester ON enrollments (semester);

CREATE INDEX idx_enrollments_status   ON enrollments (status);

CREATE INDEX idx_courses_type         ON courses (course_type);
