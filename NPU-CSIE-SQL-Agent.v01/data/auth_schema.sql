-- ============================================================
-- NPU CSIE SQL Agent
-- 登入帳號 Schema（SQLite）
--
-- 為什麼要和 schema.sql 分開？
--
-- schema.sql 每一張表都是 DROP TABLE IF EXISTS 開頭，
-- 目的是「重跑就回到乾淨的假資料」
--
-- 但帳號不一樣，帳號是使用者自己註冊的，
-- 不應該因為重建課程資料就被清掉
--
-- 所以這裡全部用 CREATE TABLE IF NOT EXISTS，
-- 而且由 src/auth.py 在需要時自動執行，
-- 不會跟著 init_db.py 一起被 DROP
--
--
-- 重要：
--
-- 這兩張表「沒有」寫進 sql_guard.py 的 ALLOWED_TABLES，
-- 也會被 db.get_schema_description() 過濾掉
--
-- 也就是說：
--
--     使用者問「幫我查 accounts 資料表」→ 查不到
--     LLM 產生 SELECT * FROM accounts   → 被 Guard 擋掉
--
-- 密碼雜湊不會經過任何 LLM，也不會出現在查詢結果裡
-- ============================================================


-- ============================================================
-- 1. 帳號
--
-- 一個帳號對應一個學生（student_id 唯一）
--
-- 密碼「不存明碼」，只存 PBKDF2 雜湊值，
-- 格式見 src/auth.py 的 hash_password()
-- ============================================================

CREATE TABLE IF NOT EXISTS accounts (

    account_id      INTEGER PRIMARY KEY AUTOINCREMENT,

    username        TEXT    NOT NULL UNIQUE,        -- 登入帳號，預設用學號

    student_id      TEXT    NOT NULL UNIQUE,        -- 對應 students.student_id

    password_hash   TEXT    NOT NULL,               -- pbkdf2_sha256$迭代次數$salt$hash

    display_name    TEXT,                           -- 顯示名稱，通常等於學生姓名

    role            TEXT    NOT NULL DEFAULT 'student',

    is_active       INTEGER NOT NULL DEFAULT 1,     -- 0 = 停用

    failed_attempts INTEGER NOT NULL DEFAULT 0,     -- 連續密碼錯誤次數

    locked_until    TEXT,                           -- 鎖到什麼時候（ISO 時間字串）

    created_at      TEXT    NOT NULL,

    last_login_at   TEXT,

    FOREIGN KEY (student_id) REFERENCES students (student_id)

);


-- ============================================================
-- 2. 登入狀態（Session）
--
-- 登入成功發一組隨機 Token，前端存起來，
-- 之後每次呼叫帶 Authorization: Bearer <token>
--
-- 為什麼不用 JWT？
--
-- JWT 發出去就收不回來，要做「登出」還得另外維護黑名單
--
-- 這裡的做法是把 Token 存在資料庫，
-- 登出就是刪掉那一列，邏輯簡單而且真的能失效
--
-- 代價是每次驗證要查一次 DB，
-- 但本專案的規模完全不是問題
--
--
-- 只存 Token 的雜湊值，不存 Token 本身：
--
-- 萬一 npu_csie.db 被別人拿到，
-- 他也沒辦法直接拿裡面的字串去冒充已登入的使用者
-- ============================================================

CREATE TABLE IF NOT EXISTS sessions (

    session_id      INTEGER PRIMARY KEY AUTOINCREMENT,

    token_hash      TEXT    NOT NULL UNIQUE,        -- sha256(token)

    account_id      INTEGER NOT NULL,

    student_id      TEXT    NOT NULL,               -- 冗餘欄位，驗證時少 JOIN 一次

    created_at      TEXT    NOT NULL,

    expires_at      TEXT    NOT NULL,               -- 過期時間（ISO 時間字串）

    FOREIGN KEY (account_id) REFERENCES accounts (account_id)

);


-- ============================================================
-- 3. Index
-- ============================================================

CREATE INDEX IF NOT EXISTS idx_accounts_student ON accounts (student_id);

CREATE INDEX IF NOT EXISTS idx_sessions_token   ON sessions (token_hash);

CREATE INDEX IF NOT EXISTS idx_sessions_expires ON sessions (expires_at);
