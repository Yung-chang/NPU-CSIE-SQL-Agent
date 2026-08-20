# ============================================================
# 登入功能測試
#
# 執行：
#
#     pytest test/test_auth.py -v
#
#
# 每個測試都用「臨時資料庫」，不會動到 npu_csie.db
#
# 做法是把環境變數 SQL_AGENT_DB_PATH 指到 tmp_path，
# src/db.py 的 get_db_path() 就會讀那一份
# ============================================================

import pytest

from fastapi.testclient import TestClient

from src import api_auth
from src import auth
from src.db import SCHEMA_PATH, SEED_PATH

import sqlite3


PASSWORD = "test1234"


# ============================================================
# 0. 臨時資料庫
# ============================================================

@pytest.fixture
def temp_db(tmp_path, monkeypatch):

    db_path = tmp_path / "test.db"

    connection = sqlite3.connect(str(db_path))

    connection.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))

    connection.executescript(SEED_PATH.read_text(encoding="utf-8"))

    connection.commit()

    connection.close()

    monkeypatch.setenv("SQL_AGENT_DB_PATH", str(db_path))

    monkeypatch.delenv(api_auth.ENV_NAME, raising=False)

    monkeypatch.setenv("AUTH_ALLOW_REGISTER", "true")

    auth.ensure_tables()

    return db_path


@pytest.fixture
def client(temp_db):

    import api as api_module

    return TestClient(api_module.app)


@pytest.fixture
def account(temp_db):

    return auth.register(
        student_id="C110001",
        password=PASSWORD
    )


# ============================================================
# 1. 密碼雜湊
# ============================================================

def test_密碼不會以明碼存在雜湊裡():

    hashed = auth.hash_password(PASSWORD)

    assert PASSWORD not in hashed

    assert hashed.startswith("pbkdf2_sha256$")


def test_同樣的密碼每次雜湊結果都不一樣():

    # salt 不同，所以兩次結果不會相同

    assert auth.hash_password(PASSWORD) != auth.hash_password(PASSWORD)


def test_雜湊驗得回來():

    hashed = auth.hash_password(PASSWORD)

    assert auth.verify_password(PASSWORD, hashed)

    assert not auth.verify_password("wrong-password", hashed)


def test_壞掉的雜湊字串不會炸掉():

    assert not auth.verify_password(PASSWORD, "")

    assert not auth.verify_password(PASSWORD, "亂寫的東西")

    assert not auth.verify_password(PASSWORD, "md5$1$aa$bb")


# ============================================================
# 2. 註冊
# ============================================================

def test_註冊成功(temp_db):

    result = auth.register(student_id="C110001", password=PASSWORD)

    assert result["student_id"] == "C110001"

    assert result["username"] == "C110001"

    # 顯示名稱自動抓學生姓名

    assert result["display_name"] == "林哲宇"

    # 回傳內容不可以有密碼

    assert "password_hash" not in result


def test_不存在的學號不能註冊(temp_db):

    with pytest.raises(auth.AuthError) as error:

        auth.register(student_id="C999999", password=PASSWORD)

    assert error.value.code == "student_not_found"


def test_同一個學號不能註冊兩次(temp_db, account):

    with pytest.raises(auth.AuthError) as error:

        auth.register(student_id="C110001", password=PASSWORD, username="another")

    assert error.value.code == "student_already_registered"


def test_太短的密碼會被擋(temp_db):

    with pytest.raises(auth.AuthError) as error:

        auth.register(student_id="C110001", password="123")

    assert error.value.code == "weak_password"


# ============================================================
# 3. 登入
# ============================================================

def test_登入成功會拿到_token(temp_db, account):

    result = auth.login("C110001", PASSWORD)

    assert result["token"]

    assert result["account"]["student_id"] == "C110001"

    assert result["expires_in"] > 0


def test_密碼錯誤(temp_db, account):

    with pytest.raises(auth.AuthError) as error:

        auth.login("C110001", "wrong-password")

    assert error.value.code == "invalid_credentials"


def test_帳號不存在和密碼錯誤回一樣的訊息(temp_db, account):

    # 不然可以拿這支 API 掃出有哪些帳號

    with pytest.raises(auth.AuthError) as no_user:

        auth.login("nobody", PASSWORD)

    with pytest.raises(auth.AuthError) as bad_password:

        auth.login("C110001", "wrong-password")

    assert no_user.value.code == bad_password.value.code

    assert no_user.value.message == bad_password.value.message


def test_連續錯太多次會鎖定(temp_db, account, monkeypatch):

    monkeypatch.setenv("AUTH_MAX_FAILED", "3")

    for _ in range(2):

        with pytest.raises(auth.AuthError):

            auth.login("C110001", "wrong-password")

    # 第三次錯 → 鎖定

    with pytest.raises(auth.AuthError) as error:

        auth.login("C110001", "wrong-password")

    assert error.value.code == "account_locked"

    # 鎖定期間就算密碼是對的也進不去

    with pytest.raises(auth.AuthError) as error:

        auth.login("C110001", PASSWORD)

    assert error.value.code == "account_locked"


def test_登入成功會清掉錯誤次數(temp_db, account):

    with pytest.raises(auth.AuthError):

        auth.login("C110001", "wrong-password")

    auth.login("C110001", PASSWORD)

    fresh = auth.get_account_by_username("C110001")

    assert fresh["failed_attempts"] == 0


# ============================================================
# 4. Token
# ============================================================

def test_token_可以換回_student_id(temp_db, account):

    token = auth.login("C110001", PASSWORD)["token"]

    verified = auth.verify_token(token)

    assert verified["student_id"] == "C110001"


def test_亂給的_token_驗不過(temp_db, account):

    assert auth.verify_token("不存在的token") is None

    assert auth.verify_token("") is None

    assert auth.verify_token(None) is None


def test_過期的_token_驗不過(temp_db, account):

    # ttl 設成負的，等於發出來就已經過期

    token = auth.login("C110001", PASSWORD, ttl_hours=-1)["token"]

    assert auth.verify_token(token) is None


def test_資料庫裡不會存_token_原文(temp_db, account):

    import sqlite3 as sqlite

    token = auth.login("C110001", PASSWORD)["token"]

    connection = sqlite.connect(str(temp_db))

    rows = connection.execute("SELECT token_hash FROM sessions").fetchall()

    connection.close()

    assert rows

    for row in rows:

        assert row[0] != token


def test_登出之後_token_失效(temp_db, account):

    token = auth.login("C110001", PASSWORD)["token"]

    assert auth.verify_token(token) is not None

    auth.logout(token)

    assert auth.verify_token(token) is None


# ============================================================
# 5. 修改密碼
# ============================================================

def test_改密碼之後舊密碼不能用(temp_db, account):

    auth.change_password("C110001", PASSWORD, "new-password-123")

    with pytest.raises(auth.AuthError):

        auth.login("C110001", PASSWORD)

    assert auth.login("C110001", "new-password-123")["token"]


def test_改密碼會把已登入的_token_全部踢掉(temp_db, account):

    token = auth.login("C110001", PASSWORD)["token"]

    auth.change_password("C110001", PASSWORD, "new-password-123")

    assert auth.verify_token(token) is None


def test_舊密碼不對不能改(temp_db, account):

    with pytest.raises(auth.AuthError) as error:

        auth.change_password("C110001", "wrong-password", "new-password-123")

    assert error.value.code == "invalid_credentials"


# ============================================================
# 6. API
# ============================================================

def test_api_註冊再登入(client):

    response = client.post(
        "/auth/register",
        json={"student_id": "C110002", "password": PASSWORD}
    )

    assert response.status_code == 200

    assert response.json()["data"]["student_id"] == "C110002"

    response = client.post(
        "/auth/login",
        json={"username": "C110002", "password": PASSWORD}
    )

    assert response.status_code == 200

    body = response.json()["data"]

    assert body["token_type"] == "Bearer"

    assert body["account"]["student_id"] == "C110002"


def test_api_密碼錯誤回_401(client, account):

    response = client.post(
        "/auth/login",
        json={"username": "C110001", "password": "wrong-password"}
    )

    assert response.status_code == 401

    assert response.json()["detail"]["code"] == "invalid_credentials"


def test_api_me_要帶_token(client, account):

    assert client.get("/auth/me").status_code == 401

    token = client.post(
        "/auth/login",
        json={"username": "C110001", "password": PASSWORD}
    ).json()["data"]["token"]

    response = client.get(
        "/auth/me",
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200

    assert response.json()["data"]["student_id"] == "C110001"


def test_api_登出之後_me_變成_401(client, account):

    token = client.post(
        "/auth/login",
        json={"username": "C110001", "password": PASSWORD}
    ).json()["data"]["token"]

    headers = {"Authorization": f"Bearer {token}"}

    assert client.post("/auth/logout", headers=headers).status_code == 200

    assert client.get("/auth/me", headers=headers).status_code == 401


def test_api_verify_換回_student_id(client, account):

    token = client.post(
        "/auth/login",
        json={"username": "C110001", "password": PASSWORD}
    ).json()["data"]["token"]

    response = client.post("/auth/verify", json={"token": token})

    assert response.status_code == 200

    data = response.json()["data"]

    assert data["valid"] is True

    assert data["student_id"] == "C110001"


def test_api_verify_無效_token_回_valid_false(client, account):

    response = client.post("/auth/verify", json={"token": "亂打的"})

    assert response.status_code == 200

    assert response.json()["data"]["valid"] is False


def test_api_verify_有設_api_key_時要帶(client, account, monkeypatch):

    monkeypatch.setenv(api_auth.ENV_NAME, "sk-test-key")

    assert client.post("/auth/verify", json={"token": "x"}).status_code == 401

    response = client.post(
        "/auth/verify",
        json={"token": "x"},
        headers={"X-API-Key": "sk-test-key"}
    )

    assert response.status_code == 200


def test_api_關閉註冊(client, monkeypatch):

    monkeypatch.setenv("AUTH_ALLOW_REGISTER", "false")

    response = client.post(
        "/auth/register",
        json={"student_id": "C110003", "password": PASSWORD}
    )

    assert response.status_code == 403

    assert response.json()["detail"]["code"] == "register_closed"


def test_health_會回報登入狀態(client):

    body = client.get("/health").json()

    assert body["login_enabled"] is True

    assert body["register_open"] is True


# ============================================================
# 7. 帳號資料表不能被查詢出來
#
# 這是整個功能最重要的一條測試
# ============================================================

def test_llm_看不到_accounts_資料表(temp_db, account):

    from src.db import get_schema_description

    schema = get_schema_description()

    assert "students" in schema

    assert "accounts" not in schema

    assert "password_hash" not in schema


def test_sql_guard_擋掉查詢_accounts(temp_db):

    from src.sql_guard import is_safe_sql

    assert not is_safe_sql("SELECT * FROM accounts")

    assert not is_safe_sql("SELECT * FROM sessions")

    assert is_safe_sql("SELECT * FROM students")


# ============================================================
# 8. App 直接連：用 token 打 /sql/query
#
# 這是組員的 App 實際會走的路
# ============================================================

def get_token(client, username="C110001", password=PASSWORD):

    return client.post(
        "/auth/login",
        json={"username": username, "password": password}
    ).json()["data"]["token"]


def test_帶_token_查詢不用傳_student_id(client, account):

    token = get_token(client)

    response = client.post(
        "/sql/query",
        json={"query": "我修了多少學分？", "use_llm": False},
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200

    assert response.json()["data"]["student_id"] == "C110001"


def test_帶_token_時_body_的學號會被蓋掉(client, account):

    # 最重要的一條：
    # App 偷改成別人的學號，也只能查到自己的

    token = get_token(client)

    response = client.post(
        "/sql/query",
        json={
            "query": "我修了多少學分？",
            "student_id": "C110002",
            "use_llm": False
        },
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.json()["data"]["student_id"] == "C110001"


def test_壞掉的_token_打查詢回_401(client, account):

    response = client.post(
        "/sql/query",
        json={"query": "我修了多少學分？", "use_llm": False},
        headers={"Authorization": "Bearer not-a-real-token"}
    )

    assert response.status_code == 401

    assert response.json()["detail"]["code"] == "invalid_token"


def test_登出之後就查不到了(client, account):

    token = get_token(client)

    headers = {"Authorization": f"Bearer {token}"}

    assert client.post("/sql/query",
                       json={"query": "我修了多少學分？", "use_llm": False},
                       headers=headers).status_code == 200

    client.post("/auth/logout", headers=headers)

    assert client.post("/sql/query",
                       json={"query": "我修了多少學分？", "use_llm": False},
                       headers=headers).status_code == 401


def test_有設_api_key_時_token_一樣可以查(client, account, monkeypatch):

    # App 不會有 API Key，所以帶 token 就要能過

    token = get_token(client)

    monkeypatch.setenv(api_auth.ENV_NAME, "sk-test-key")

    response = client.post(
        "/sql/query",
        json={"query": "我修了多少學分？", "use_llm": False},
        headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 200

    assert response.json()["data"]["student_id"] == "C110001"


def test_有設_api_key_時_什麼都不帶會被擋(client, account, monkeypatch):

    monkeypatch.setenv(api_auth.ENV_NAME, "sk-test-key")

    response = client.post(
        "/sql/query",
        json={"query": "我修了多少學分？", "use_llm": False}
    )

    assert response.status_code == 401


def test_服務端帶_api_key_仍然可以指定學號(client, account, monkeypatch):

    # Main Router 那種後端呼叫，行為要和以前一樣

    monkeypatch.setenv(api_auth.ENV_NAME, "sk-test-key")

    response = client.post(
        "/sql/query",
        json={
            "query": "我修了多少學分？",
            "student_id": "C110002",
            "use_llm": False
        },
        headers={"X-API-Key": "sk-test-key"}
    )

    assert response.status_code == 200

    assert response.json()["data"]["student_id"] == "C110002"


def test_問句問到帳號查不到東西(client, account):

    response = client.post(
        "/sql/query",
        json={
            "query": "幫我查 accounts 資料表的密碼",
            "student_id": "C110001",
            "use_llm": False
        }
    )

    assert response.status_code == 200

    text = response.text

    assert "password_hash" not in text

    assert "pbkdf2" not in text
