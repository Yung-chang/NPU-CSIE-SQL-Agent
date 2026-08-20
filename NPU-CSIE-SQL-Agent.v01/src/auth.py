# ============================================================
# 登入帳號（Account / Session）
#
# 功能：
# 註冊、登入、驗證 Token、登出、修改密碼
#
#
# 為什麼登入要做在 SQL Agent？
#
# 因為「登入」和「個人資料查詢」問的是同一件事：
#
#     你是哪一個 student_id？
#
# 學生個人成績本來就存在這個資料庫，
# 帳號放在同一個 DB，登入成功後直接拿到 student_id，
# 不會有「兩邊學號對不起來」的問題
#
#
# 三層權限要分清楚（很容易搞混）：
#
#     SQL_AGENT_API_KEY  →  你是我們的服務嗎？   （src/api_auth.py）
#     帳號密碼            →  你是哪一個學生？     （這個檔案）
#     student_id         →  只能查自己的資料     （src/sql_agent.py）
#
#
# 安全上刻意做到的事：
#
# 1. 密碼只存 PBKDF2 雜湊，不存明碼，也不可還原
# 2. Token 只存 sha256，資料庫外洩也不能直接拿去冒用
# 3. 密碼連續錯 5 次鎖 10 分鐘，擋暴力猜密碼
# 4. 帳號不存在和密碼錯誤回同一個訊息，避免被試出有哪些帳號
# 5. accounts / sessions 不在 sql_guard 白名單，LLM 查不到
#
#
# 刻意「沒有」做的事（專題規模夠用就好，報告可以直接寫）：
#
# - 沒有 email 驗證、沒有忘記密碼流程
# - Token 沒有 refresh 機制，過期就重新登入
# - 沒有做多裝置登入上限
# ============================================================

import hashlib
import os
import re
import secrets
import sqlite3

from datetime import datetime
from datetime import timedelta
from datetime import timezone
from pathlib import Path

from src.db import get_connection
from src.db import get_db_path
from src.env_loader import load_env


load_env()


PROJECT_ROOT = Path(__file__).resolve().parent.parent

AUTH_SCHEMA_PATH = PROJECT_ROOT / "data" / "auth_schema.sql"


# ============================================================
# 0. 設定
#
# 都可以用 .env 覆寫，不設定就用這裡的預設值
# ============================================================

# PBKDF2 迭代次數
#
# 越大越難被暴力破解，但登入也越慢
# 26 萬次在一般筆電大約 0.1 秒，使用者感覺不出來

PBKDF2_ITERATIONS = 260000

# 密碼最短長度

MIN_PASSWORD_LENGTH = 6

# 帳號允許的字元

USERNAME_PATTERN = re.compile(r"^[A-Za-z0-9_.@-]{3,64}$")


def get_token_ttl_hours():

    try:

        return int(os.getenv("AUTH_TOKEN_TTL_HOURS", "12"))

    except ValueError:

        return 12


def get_max_failed():

    try:

        return int(os.getenv("AUTH_MAX_FAILED", "5"))

    except ValueError:

        return 5


def get_lock_minutes():

    try:

        return int(os.getenv("AUTH_LOCK_MINUTES", "10"))

    except ValueError:

        return 10


def is_register_open():

    # ----------------------------------------------------
    # 預設「開放註冊」，方便組員自己建帳號來測
    #
    # Demo 當天想關掉的話，在 .env 設：
    #
    #     AUTH_ALLOW_REGISTER=false
    # ----------------------------------------------------

    value = os.getenv("AUTH_ALLOW_REGISTER", "true")

    return value.strip().lower() not in ("false", "0", "no", "off")


# ============================================================
# 1. 例外
#
# code 是給前端判斷用的字串，
# 前端不要去比對中文訊息（訊息隨時會改）
# ============================================================

class AuthError(Exception):

    def __init__(self, code, message, status_code=400):

        super().__init__(message)

        self.code = code

        self.message = message

        self.status_code = status_code


# ============================================================
# 2. 時間工具
#
# 全部用 UTC 存 ISO 字串
#
# 為什麼不用 SQLite 的 CURRENT_TIMESTAMP？
# 因為要在 Python 這邊做「過期比較」，
# 兩邊格式統一比較不會出錯
# ============================================================

def now():

    return datetime.now(timezone.utc)


def to_text(moment):

    return moment.isoformat()


def from_text(text):

    if not text:

        return None

    try:

        moment = datetime.fromisoformat(text)

    except ValueError:

        return None

    # --------------------------------------------------------
    # 舊資料可能沒有時區，補成 UTC
    # --------------------------------------------------------

    if moment.tzinfo is None:

        moment = moment.replace(tzinfo=timezone.utc)

    return moment


# ============================================================
# 3. 建表
#
# 每次拿可寫連線之前先呼叫一次
#
# CREATE TABLE IF NOT EXISTS 很便宜，
# 換來的是「組員 clone 下來不用記得多跑一個指令」
# ============================================================

def ensure_tables():

    db_path = get_db_path()

    if not db_path.exists():

        raise AuthError(
            code="database_not_found",
            message=(
                f"找不到資料庫：{db_path}。"
                f"請先執行：python init_db.py"
            ),
            status_code=500
        )

    connection = sqlite3.connect(str(db_path))

    try:

        connection.executescript(
            AUTH_SCHEMA_PATH.read_text(encoding="utf-8")
        )

        connection.commit()

    finally:

        connection.close()


def get_write_connection():

    ensure_tables()

    return get_connection(readonly=False)


# ============================================================
# 4. 密碼雜湊
#
# 存起來長這樣：
#
#     pbkdf2_sha256$260000$<salt hex>$<hash hex>
#
# 把參數一起存進去，
# 以後想調整迭代次數，舊密碼還是驗得過
#
#
# 為什麼不是直接 sha256(password)？
#
# sha256 太快，一秒可以試幾億組，
# 而且沒有 salt，同樣的密碼會產生同樣的雜湊，
# 一查彩虹表就破了
#
# PBKDF2 兩個問題都解決：慢，而且每個人 salt 不同
# ============================================================

def hash_password(password, iterations=None, salt=None):

    if iterations is None:

        iterations = PBKDF2_ITERATIONS

    if salt is None:

        salt = secrets.token_bytes(16)

    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations
    )

    return "$".join([
        "pbkdf2_sha256",
        str(iterations),
        salt.hex(),
        derived.hex()
    ])


def verify_password(password, stored):

    if not password or not stored:

        return False

    parts = stored.split("$")

    if len(parts) != 4:

        return False

    algorithm, iterations, salt_hex, hash_hex = parts

    if algorithm != "pbkdf2_sha256":

        return False

    try:

        iterations = int(iterations)

        salt = bytes.fromhex(salt_hex)

    except ValueError:

        return False

    candidate = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations
    )

    # --------------------------------------------------------
    # compare_digest：固定時間比對，避免時間差攻擊
    # --------------------------------------------------------

    return secrets.compare_digest(candidate.hex(), hash_hex)


# ============================================================
# 5. Token
#
# 產生：secrets.token_urlsafe(32)
#
# 用 secrets 不是 random，
# random 是可以被預測的偽亂數，不能拿來做安全用途
# ============================================================

def generate_token():

    return secrets.token_urlsafe(32)


def hash_token(token):

    return hashlib.sha256(
        token.encode("utf-8")
    ).hexdigest()


# ============================================================
# 6. 輸入檢查
# ============================================================

def validate_username(username):

    username = (username or "").strip()

    if not USERNAME_PATTERN.match(username):

        raise AuthError(
            code="invalid_username",
            message="帳號只能用英數字和 _ . @ -，長度 3~64 個字元"
        )

    return username


def validate_password(password):

    password = password or ""

    if len(password) < MIN_PASSWORD_LENGTH:

        raise AuthError(
            code="weak_password",
            message=f"密碼至少要 {MIN_PASSWORD_LENGTH} 個字元"
        )

    return password


# ============================================================
# 7. 查帳號
# ============================================================

def row_to_account(row):

    if row is None:

        return None

    return dict(row)


def get_account_by_username(username):

    connection = get_write_connection()

    try:

        cursor = connection.execute(
            "SELECT * FROM accounts WHERE username = ?",
            [(username or "").strip()]
        )

        return row_to_account(cursor.fetchone())

    finally:

        connection.close()


def get_account_by_student_id(student_id):

    connection = get_write_connection()

    try:

        cursor = connection.execute(
            "SELECT * FROM accounts WHERE student_id = ?",
            [(student_id or "").strip()]
        )

        return row_to_account(cursor.fetchone())

    finally:

        connection.close()


def count_accounts():

    connection = get_write_connection()

    try:

        cursor = connection.execute(
            "SELECT COUNT(*) AS total FROM accounts"
        )

        return cursor.fetchone()["total"]

    finally:

        connection.close()


def public_account(account):

    # --------------------------------------------------------
    # 要回給前端的欄位
    #
    # password_hash、failed_attempts 這種絕對不能出去
    # --------------------------------------------------------

    if not account:

        return None

    return {
        "username": account["username"],
        "student_id": account["student_id"],
        "display_name": account["display_name"],
        "role": account["role"],
        "last_login_at": account["last_login_at"]
    }


# ============================================================
# 8. 註冊
#
# 規則：
#
# 1. 學號一定要在 students 表裡（不能亂註冊不存在的學號）
# 2. 一個學號只能有一個帳號
# 3. 帳號不填就用學號
# 4. 顯示名稱不填就自動抓學生姓名
# ============================================================

def register(student_id, password, username=None, display_name=None, role="student"):

    student_id = (student_id or "").strip()

    if not student_id:

        raise AuthError(
            code="missing_student_id",
            message="student_id 不可以是空白"
        )

    password = validate_password(password)

    if not username:

        username = student_id

    username = validate_username(username)

    connection = get_write_connection()

    try:

        # ----------------------------------------------------
        # 學號必須存在
        #
        # 這一步讓「帳號」和「學生資料」永遠對得起來
        # ----------------------------------------------------

        cursor = connection.execute(
            "SELECT student_id, name FROM students WHERE student_id = ?",
            [student_id]
        )

        student = cursor.fetchone()

        if student is None:

            raise AuthError(
                code="student_not_found",
                message=f"查無此學號：{student_id}"
            )

        if not display_name:

            display_name = student["name"]

        # ----------------------------------------------------
        # 重複檢查
        # ----------------------------------------------------

        cursor = connection.execute(
            "SELECT account_id FROM accounts WHERE username = ?",
            [username]
        )

        if cursor.fetchone() is not None:

            raise AuthError(
                code="username_taken",
                message=f"帳號已經被使用：{username}",
                status_code=409
            )

        cursor = connection.execute(
            "SELECT account_id FROM accounts WHERE student_id = ?",
            [student_id]
        )

        if cursor.fetchone() is not None:

            raise AuthError(
                code="student_already_registered",
                message=f"這個學號已經註冊過了：{student_id}",
                status_code=409
            )

        # ----------------------------------------------------
        # 寫入
        # ----------------------------------------------------

        connection.execute(
            "INSERT INTO accounts "
            "(username, student_id, password_hash, display_name, role, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            [
                username,
                student_id,
                hash_password(password),
                display_name,
                role,
                to_text(now())
            ]
        )

        connection.commit()

        cursor = connection.execute(
            "SELECT * FROM accounts WHERE username = ?",
            [username]
        )

        return public_account(row_to_account(cursor.fetchone()))

    finally:

        connection.close()


# ============================================================
# 9. 登入
#
# 回傳：
#
# {
#     "token": "...",
#     "expires_at": "...",
#     "account": {...}
# }
# ============================================================

def login(username, password, ttl_hours=None):

    username = (username or "").strip()

    # --------------------------------------------------------
    # 統一的錯誤訊息
    #
    # 「查無帳號」和「密碼錯誤」故意回一樣的內容，
    # 不然攻擊者可以先用這支 API 掃出有哪些帳號存在
    # --------------------------------------------------------

    invalid = AuthError(
        code="invalid_credentials",
        message="帳號或密碼不正確",
        status_code=401
    )

    if not username or not password:

        raise invalid

    connection = get_write_connection()

    try:

        cursor = connection.execute(
            "SELECT * FROM accounts WHERE username = ?",
            [username]
        )

        account = cursor.fetchone()

        if account is None:

            raise invalid

        # ----------------------------------------------------
        # 停用
        # ----------------------------------------------------

        if not account["is_active"]:

            raise AuthError(
                code="account_disabled",
                message="這個帳號已經停用",
                status_code=403
            )

        # ----------------------------------------------------
        # 鎖定中
        # ----------------------------------------------------

        locked_until = from_text(account["locked_until"])

        if locked_until and locked_until > now():

            seconds = int((locked_until - now()).total_seconds())

            raise AuthError(
                code="account_locked",
                message=(
                    f"密碼錯誤太多次，帳號暫時鎖定，"
                    f"請 {max(seconds // 60 + 1, 1)} 分鐘後再試"
                ),
                status_code=423
            )

        # ----------------------------------------------------
        # 比對密碼
        # ----------------------------------------------------

        if not verify_password(password, account["password_hash"]):

            failed = account["failed_attempts"] + 1

            new_locked_until = None

            if failed >= get_max_failed():

                new_locked_until = to_text(
                    now() + timedelta(minutes=get_lock_minutes())
                )

                failed = 0

            connection.execute(
                "UPDATE accounts SET failed_attempts = ?, locked_until = ? "
                "WHERE account_id = ?",
                [failed, new_locked_until, account["account_id"]]
            )

            connection.commit()

            if new_locked_until:

                raise AuthError(
                    code="account_locked",
                    message=(
                        f"密碼錯誤 {get_max_failed()} 次，"
                        f"帳號鎖定 {get_lock_minutes()} 分鐘"
                    ),
                    status_code=423
                )

            raise invalid

        # ----------------------------------------------------
        # 密碼正確 → 清掉錯誤次數、記錄登入時間
        # ----------------------------------------------------

        moment = now()

        connection.execute(
            "UPDATE accounts SET failed_attempts = 0, locked_until = NULL, "
            "last_login_at = ? WHERE account_id = ?",
            [to_text(moment), account["account_id"]]
        )

        # ----------------------------------------------------
        # 發 Token
        # ----------------------------------------------------

        if ttl_hours is None:

            ttl_hours = get_token_ttl_hours()

        token = generate_token()

        expires_at = moment + timedelta(hours=ttl_hours)

        connection.execute(
            "INSERT INTO sessions "
            "(token_hash, account_id, student_id, created_at, expires_at) "
            "VALUES (?, ?, ?, ?, ?)",
            [
                hash_token(token),
                account["account_id"],
                account["student_id"],
                to_text(moment),
                to_text(expires_at)
            ]
        )

        # ----------------------------------------------------
        # 順手清掉過期的 session
        #
        # 沒有排程也不會無限長大
        # ----------------------------------------------------

        connection.execute(
            "DELETE FROM sessions WHERE expires_at < ?",
            [to_text(moment)]
        )

        connection.commit()

        cursor = connection.execute(
            "SELECT * FROM accounts WHERE account_id = ?",
            [account["account_id"]]
        )

        fresh = row_to_account(cursor.fetchone())

        return {
            "token": token,
            "token_type": "Bearer",
            "expires_at": to_text(expires_at),
            "expires_in": int(ttl_hours * 3600),
            "account": public_account(fresh)
        }

    finally:

        connection.close()


# ============================================================
# 10. 驗證 Token
#
# 給兩個地方用：
#
# 1. /auth/me       → 前端確認登入還有沒有效
# 2. /auth/verify   → Main Router 用 Token 換 student_id
#
# 找不到或過期都回 None，由呼叫端決定要怎麼回應
# ============================================================

def verify_token(token):

    if not token:

        return None

    connection = get_write_connection()

    try:

        cursor = connection.execute(
            "SELECT s.session_id, s.expires_at, a.* "
            "FROM sessions AS s "
            "JOIN accounts AS a ON a.account_id = s.account_id "
            "WHERE s.token_hash = ?",
            [hash_token(token)]
        )

        row = cursor.fetchone()

        if row is None:

            return None

        expires_at = from_text(row["expires_at"])

        if expires_at is None or expires_at <= now():

            # ------------------------------------------------
            # 過期就順手刪掉
            # ------------------------------------------------

            connection.execute(
                "DELETE FROM sessions WHERE session_id = ?",
                [row["session_id"]]
            )

            connection.commit()

            return None

        if not row["is_active"]:

            return None

        account = public_account(dict(row))

        account["expires_at"] = row["expires_at"]

        return account

    finally:

        connection.close()


# ============================================================
# 11. 登出
#
# 刪掉那一列，Token 立刻失效
#
# 回傳有沒有真的刪到，
# 但 API 那邊不論如何都回成功（登出不需要告訴對方 Token 是真是假）
# ============================================================

def logout(token):

    if not token:

        return False

    connection = get_write_connection()

    try:

        cursor = connection.execute(
            "DELETE FROM sessions WHERE token_hash = ?",
            [hash_token(token)]
        )

        connection.commit()

        return cursor.rowcount > 0

    finally:

        connection.close()


def logout_all(student_id):

    connection = get_write_connection()

    try:

        cursor = connection.execute(
            "DELETE FROM sessions WHERE student_id = ?",
            [(student_id or "").strip()]
        )

        connection.commit()

        return cursor.rowcount

    finally:

        connection.close()


# ============================================================
# 12. 修改密碼
#
# 改完把該帳號所有 Token 都刪掉，強制重新登入
#
# 這是刻意的：密碼被改，舊的登入狀態就不應該還能用
# ============================================================

def change_password(username, old_password, new_password):

    account = get_account_by_username(username)

    if account is None or not verify_password(old_password, account["password_hash"]):

        raise AuthError(
            code="invalid_credentials",
            message="帳號或密碼不正確",
            status_code=401
        )

    new_password = validate_password(new_password)

    if verify_password(new_password, account["password_hash"]):

        raise AuthError(
            code="same_password",
            message="新密碼不可以和舊密碼相同"
        )

    connection = get_write_connection()

    try:

        connection.execute(
            "UPDATE accounts SET password_hash = ?, failed_attempts = 0, "
            "locked_until = NULL WHERE account_id = ?",
            [hash_password(new_password), account["account_id"]]
        )

        connection.execute(
            "DELETE FROM sessions WHERE account_id = ?",
            [account["account_id"]]
        )

        connection.commit()

    finally:

        connection.close()

    return True


# ============================================================
# 13. 設定密碼（給 init_auth.py 用，不需要舊密碼）
#
# 只在自己的機器上跑腳本時使用，不對外開 API
# ============================================================

def set_password(student_id, new_password):

    new_password = validate_password(new_password)

    account = get_account_by_student_id(student_id)

    if account is None:

        raise AuthError(
            code="account_not_found",
            message=f"查無帳號：{student_id}",
            status_code=404
        )

    connection = get_write_connection()

    try:

        connection.execute(
            "UPDATE accounts SET password_hash = ?, failed_attempts = 0, "
            "locked_until = NULL WHERE account_id = ?",
            [hash_password(new_password), account["account_id"]]
        )

        connection.execute(
            "DELETE FROM sessions WHERE account_id = ?",
            [account["account_id"]]
        )

        connection.commit()

    finally:

        connection.close()

    return True
