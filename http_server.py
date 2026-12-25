import os
import secrets
import asyncio

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

import server

app = FastAPI(title="Chaoxing MCP HTTP Gateway")

API_TOKEN = os.environ.get("MCP_API_TOKEN", "")

SUPPORTED_VERSIONS = {
    "2025-06-18",
    "2025-03-26",
    "2024-11-05",
}

ALLOWED_TOOLS = {
    "xt_login",
    "xt_courses",
    "xt_homework",
    "xt_homework_all",
    "xt_homework_detail",
    "xt_page_text",
}

ALLOWED_ORIGINS = {
    x.strip()
    for x in os.environ.get("MCP_ALLOWED_ORIGINS", "").split(",")
    if x.strip()
}


def rpc_error(request_id, code, message):
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": code, "message": message},
    }


@app.get("/health")
async def health():
    return {"status": "ok"}


GET@app.post("/mcp")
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
    content_type = request.headers.get("content-type", "")
    accept = request.headers.get("accept", "")

    if "application/json" not in content_type.lower():
        return JSONResponse(
            {"error": "Content-Type must be application/json"},
            status_code=415,
        )

    accepted = {
        item.split(";")[0].strip().lower()
        for item in accept.split(",")
    }

    if not {
        "application/json",
        "text/event-stream",
    }.issubset(accepted):
        return JSONResponse(
            {"error": "Accept must include application/json and text/event-stream"},
            status_code=406,
        )
    origin = request.headers.get("origin")
    if origin and origin not in ALLOWED_ORIGINS:
        return JSONResponse(
            {"error": "Origin not allowed"},
            status_code=403,
        )

    try:
        body = await request.json()
    except Exception:
        return JSONResponse(
            rpc_error(None, -32700, "Invalid JSON"),
            status_code=400,
        )

    if not isinstance(body, dict):
        return JSONResponse(
            rpc_error(None, -32600, "Invalid request"),
            status_code=400,
        )

    if body.get("jsonrpc") != "2.0":
        return JSONResponse(
            rpc_error(body.get("id"), -32600, "Invalid JSON-RPC version"),
            status_code=400,
        )

    method = body.get("method")
    request_id = body.get("id")
    params = body.get("params") or {}

    if not isinstance(method, str):
        return JSONResponse(
            rpc_error(request_id, -32600, "Missing method"),
            status_code=400,
        )

    if not isinstance(params, dict):
        return JSONResponse(
            rpc_error(request_id, -32602, "Invalid params"),
            status_code=400,
        )

    if method == "initialize":
        version = params.get("protocolVersion")
        if version not in SUPPORTED_VERSIONS:
            version = "2025-06-18"

        result = await run_in_threadpool(server.handle, body)
        return JSONResponse(result)

    if method.startswith("notifications/"):
        await run_in_threadpool(server.handle, body)
        return JSONResponse(status_code=202, content=None)

    version = request.headers.get("MCP-Protocol-Version")
    if version and version not in SUPPORTED_VERSIONS:
        return JSONResponse(
            rpc_error(request_id, -32600, "Unsupported protocol version"),
            status_code=400,
        )

    if method == "tools/list":
        result = await run_in_threadpool(server.handle, body)

        if result and "result" in result:
            result["result"]["tools"] = [
                tool for tool in result["result"]["tools"]
                if tool["name"] in ALLOWED_TOOLS
            ]

        return JSONResponse(result)

    if method == "tools/call":
        name = params.get("name")

        if name not in ALLOWED_TOOLS:
            return JSONResponse(
                rpc_error(request_id, -32601, "Tool not allowed")
            )

    result = await run_in_threadpool(server.handle, body)

    if result is None:
        return JSONResponse(status_code=202, content=None)

    return JSONResponse(result)
