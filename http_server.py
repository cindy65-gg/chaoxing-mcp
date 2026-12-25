
import os
import secrets

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

import server

app = FastAPI(title="Chaoxing MCP HTTP Gateway")

API_TOKEN = os.environ.get("MCP_API_TOKEN", "")

# 只开放读取功能
ALLOWED_TOOLS = {
    "xt_courses",
    "xt_homework",
    "xt_homework_all",
    "xt_homework_detail",
    "xt_page_text",
}


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/mcp")
async def mcp(request: Request):
    if not API_TOKEN:
        return JSONResponse(
            {"error": "Server authentication is not configured"},
            status_code=503,
        )

    auth = request.headers.get("authorization", "")
    supplied = auth.removeprefix("Bearer ").strip()

    if not secrets.compare_digest(supplied, API_TOKEN):
        return JSONResponse(
            {"error": "Unauthorized"},
            status_code=401,
        )

    try:
        body = await request.json()
    except Exception:
        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Invalid JSON"},
            },
            status_code=400,
        )

    if not isinstance(body, dict):
        return JSONResponse(
            {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32600, "message": "Invalid request"},
            },
            status_code=400,
        )

    method = body.get("method")
    params = body.get("params") or {}

    if method == "tools/list":
        result = server.handle(body)
        if result and "result" in result:
            result["result"]["tools"] = [
                tool for tool in result["result"]["tools"]
                if tool["name"] in ALLOWED_TOOLS
            ]
        return JSONResponse(result)

    if method == "tools/call":
        name = params.get("name") if isinstance(params, dict) else None
        if name not in ALLOWED_TOOLS:
            return JSONResponse({
                "jsonrpc": "2.0",
                "id": body.get("id"),
                "error": {
                    "code": -32601,
                    "message": "Tool not allowed",
                },
            })

    result = server.handle(body)
    if result is None:
        return JSONResponse(status_code=202, content={})

    return JSONResponse(result)
