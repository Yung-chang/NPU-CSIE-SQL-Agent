# ============================================================
# API Key 驗證測試
#
# 執行：
#
#     pytest test/test_api_auth.py -v
#
# 需要 httpx（fastapi.testclient 會用到）
# ============================================================

import pytest

from fastapi.testclient import TestClient

from src import api_auth

import api as api_module


TEST_KEY = "sk-test-1234567890"

OTHER_KEY = "sk-test-router-abcdefg"


@pytest.fixture
def client():

    return TestClient(api_module.app)


@pytest.fixture
def with_key(monkeypatch):

    monkeypatch.setenv(api_auth.ENV_NAME, TEST_KEY)


@pytest.fixture
def without_key(monkeypatch):

    monkeypatch.delenv(api_auth.ENV_NAME, raising=False)


# ============================================================
# 1. 純函式
# ============================================================

def test_parse_bearer_正常():

    assert api_auth.parse_bearer("Bearer abc123") == "abc123"


def test_parse_bearer_大小寫不拘():

    assert api_auth.parse_bearer("bearer abc123") == "abc123"


def test_parse_bearer_不是_bearer():

    assert api_auth.parse_bearer("Basic abc123") is None


def test_parse_bearer_空值():

    assert api_auth.parse_bearer("") is None

    assert api_auth.parse_bearer(None) is None

    assert api_auth.parse_bearer("Bearer") is None


def test_mask_key_不會露出完整內容():

    masked = api_auth.mask_key("abcd12345678efgh")

    assert masked == "abcd...efgh"

    assert "12345678" not in masked


def test_多把_key_用逗號分隔(monkeypatch):

    monkeypatch.setenv(
        api_auth.ENV_NAME,
        f"{TEST_KEY} , {OTHER_KEY}"
    )

    assert api_auth.get_api_keys() == [TEST_KEY, OTHER_KEY]

    assert api_auth.is_valid_key(TEST_KEY)

    assert api_auth.is_valid_key(OTHER_KEY)

    assert not api_auth.is_valid_key("sk-test-9999")


def test_沒設定就不啟用(without_key):

    assert api_auth.is_enabled() is False

    assert api_auth.get_api_keys() == []


# ============================================================
# 2. 公開的 Endpoint
#
# / 和 /health 不論有沒有設 Key 都要能打
# ============================================================

def test_health_不需要_key(client, with_key):

    response = client.get("/health")

    assert response.status_code == 200

    assert response.json()["auth_required"] is True


def test_health_沒設_key_時回報_false(client, without_key):

    response = client.get("/health")

    assert response.status_code == 200

    assert response.json()["auth_required"] is False


def test_首頁不需要_key(client, with_key):

    assert client.get("/").status_code == 200


# ============================================================
# 3. 沒設定 Key → 完全不驗證
#
# 這是為了讓組員 clone 下來直接能跑
# ============================================================

def test_沒設定_key_時直接放行(client, without_key):

    assert client.get("/intents").status_code == 200


# ============================================================
# 4. 有設定 Key → 一定要帶對
# ============================================================

def test_沒帶_key_擋下來(client, with_key):

    response = client.get("/intents")

    assert response.status_code == 401

    assert "API Key" in response.json()["detail"]


def test_帶錯_key_擋下來(client, with_key):

    response = client.get(
        "/intents",
        headers={"X-API-Key": "wrong-key"}
    )

    assert response.status_code == 401


def test_x_api_key_可以過(client, with_key):

    response = client.get(
        "/intents",
        headers={"X-API-Key": TEST_KEY}
    )

    assert response.status_code == 200


def test_bearer_也可以過(client, with_key):

    response = client.get(
        "/intents",
        headers={"Authorization": f"Bearer {TEST_KEY}"}
    )

    assert response.status_code == 200


# ============================================================
# 5. 主要 API
# ============================================================

BODY = {
    "query": "我修了多少學分？",
    "student_id": "C110001",
    "use_llm": False
}


def test_sql_query_沒帶_key_是_401(client, with_key):

    response = client.post("/sql/query", json=BODY)

    assert response.status_code == 401


def test_sql_query_帶對_key_可以查(client, with_key):

    response = client.post(
        "/sql/query",
        json=BODY,
        headers={"X-API-Key": TEST_KEY}
    )

    assert response.status_code == 200

    body = response.json()

    assert body["success"] is True

    assert body["data"]["student_id"] == "C110001"


def test_驗證擋在最前面_空_query_也是先回_401(client, with_key):

    # 沒帶 Key 的話，連參數錯誤都不該告訴他

    response = client.post(
        "/sql/query",
        json={"query": "   "}
    )

    assert response.status_code == 401
