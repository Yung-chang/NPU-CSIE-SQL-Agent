from typing import Any

from fastapi import Depends
from fastapi import FastAPI
from fastapi import HTTPException

from pydantic import BaseModel, Field

from src import api_auth
from src.sql_agent import query as run_sql_agent


# ============================================================
# 1. FastAPI
#
# 認證：
#
# .env 有設定 SQL_AGENT_API_KEY 時，
# /sql/query 與 /intents 必須帶 API Key
#
#     X-API-Key: <key>
#     Authorization: Bearer <key>
#
# / 與 /health 永遠公開，
# 這樣 Main Router 不用拿到 Key 也能做健康檢查
#
# 沒設定 SQL_AGENT_API_KEY → 驗證整個關閉（本機開發用）
# ============================================================

app = FastAPI(
    title="NPU CSIE SQL Agent API",
    description=(
        "澎科大資訊工程系 RAG Multi-Agent　SQL Agent API\n\n"
        "服務端有設 API Key 時，請點右上角 **Authorize** 填入 Key，"
        "或自行在 Header 帶 `X-API-Key`。"
    ),
    version="1.1.0"
)


# ============================================================
# 2. Request Model
# ============================================================

class SQLQueryRequest(BaseModel):

    query: str = Field(
        ...,
        description="使用者問題，例如：我修了多少學分？"
    )

    student_id: str | None = Field(
        default=None,
        description="登入學生的學號，例如 C110001。建議由 APP 傳入。"
    )

    use_llm: bool = Field(
        default=True,
        description="規則模板沒命中時，是否允許 LLM 生成 SQL"
    )

    max_rows: int = Field(
        default=100,
        ge=1,
        le=200,
        description="最多回傳幾筆資料"
    )


# ============================================================
# 3. Data Model
# ============================================================

class SQLQueryData(BaseModel):

    query: str

    intent: str

    mode: str

    student_id: str | None

    extracted_params: dict[str, Any]

    sql: str | None

    sql_params: list[Any]

    columns: list[str]

    row_count: int

    results: list[dict[str, Any]]

    summary: str

    warning: str | None


# ============================================================
# 4. Response Model
#
# 與 Retrieval Agent 一致：
#
# {
#     "success": true,
#     "data": {...}
# }
# ============================================================

class SQLQueryResponse(BaseModel):

    success: bool

    data: SQLQueryData


# ============================================================
# 5. 首頁
# ============================================================

@app.get("/")
def home():

    return {
        "service": "NPU CSIE SQL Agent",
        "version": "1.1.0",
        "status": "running",
        "auth_required": api_auth.is_enabled()
    }


# ============================================================
# 6. Health Check
#
# 這支不需要 API Key
#
# 順便回傳 auth_required，
# 組員的 APP 啟動時打這支就知道要不要準備 Key
# ============================================================

@app.get("/health")
def health():

    return {
        "status": "ok",
        "service": "sql-agent",
        "auth_required": api_auth.is_enabled()
    }


# ============================================================
# 7. 支援的 Intent 清單
#
# 方便 Main Router 知道這個 Agent 能做什麼
# ============================================================

@app.get(
    "/intents",
    dependencies=[Depends(api_auth.require_api_key)]
)
def intents():

    from src.sql_templates import TEMPLATE_BUILDERS

    return {
        "service": "sql-agent",
        "intents": sorted(TEMPLATE_BUILDERS.keys())
    }


# ============================================================
# 8. SQL Query API
# ============================================================

@app.post(
    "/sql/query",
    response_model=SQLQueryResponse,
    dependencies=[Depends(api_auth.require_api_key)]
)
def sql_query_api(
    request: SQLQueryRequest
):

    # --------------------------------------------------------
    # 清理 Query
    # --------------------------------------------------------

    user_query = request.query.strip()

    # --------------------------------------------------------
    # 空 Query
    # --------------------------------------------------------

    if not user_query:

        raise HTTPException(
            status_code=400,
            detail="query 不可以是空白"
        )

    # --------------------------------------------------------
    # 執行
    # --------------------------------------------------------

    try:

        result = run_sql_agent(
            query=user_query,
            student_id=request.student_id,
            use_llm=request.use_llm,
            max_rows=request.max_rows
        )

    except Exception as error:

        raise HTTPException(
            status_code=500,
            detail=f"SQL Agent 發生錯誤：{str(error)}"
        )

    # --------------------------------------------------------
    # 固定 Response
    # --------------------------------------------------------

    return {
        "success": True,
        "data": result
    }
