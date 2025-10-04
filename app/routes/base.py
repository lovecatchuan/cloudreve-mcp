# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# app/routes/base.py
"""
基础路由：
- GET /         ：探活信息（JSON）
- GET /healthz  ：就绪/降级状态
- GET /sse/debug：调试用 SSE（不与 MCP 的 /sse 冲突）
"""

import asyncio
from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.config import APP_TITLE, APP_VERSION, get_server_bind
from app.utils.http import sse_headers

router = APIRouter()


@router.get("/")
async def root(request: Request) -> JSONResponse:
    """普通探活（JSON）。不要在这里做 SSE，以免与 MCP 使用方式混淆。"""
    host, port = get_server_bind(getattr(request.app.state, "config", {}) or {})
    return JSONResponse({"ok": True, "service": APP_TITLE, "version": APP_VERSION, "bind": f"{host}:{port}"})


@router.get("/healthz")
async def healthz(request: Request) -> JSONResponse:
    """健康检查：ready / degraded"""
    status = "ready" if getattr(request.app.state, "conn", None) else "degraded"
    return JSONResponse({"status": status})


@router.get("/sse/debug")
async def sse_debug(request: Request) -> StreamingResponse:
    """
    最小可用的 SSE 调试端点：
    - 首包立即发送一帧 message
    - 每 2 秒发送一次 ping
    说明：此路由仅用于调试，正式的 MCP SSE 在 app/routes/mcp.py 的 /sse。
    """
    async def gen():
        # 首包（bytes，确保立刻刷出）
        yield b'event: message\ndata: {"debug":"ok"}\n\n'
        while not await request.is_disconnected():
            await asyncio.sleep(2)
            yield b"event: ping\ndata: {}\n\n"

    return StreamingResponse(gen(), media_type="text/event-stream", headers=sse_headers())
