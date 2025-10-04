# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# app/mcp/runtime.py
from __future__ import annotations

import asyncio
import json
import time
import uuid
import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Request, Response, HTTPException
from fastapi.responses import StreamingResponse

from app.mcp.tools import tools              # 工具清单（list[dict]）
from app.services.handlers import dispatch_tool
from app.clients.cloudreve import Cloudreve

log = logging.getLogger("app.sse")
router = APIRouter()


# ===== 工具：把任意数据包装成 MCP content 数组 =====
def _as_mcp_content(value: Any) -> list[dict]:
    if isinstance(value, str):
        text = value
    else:
        text = json.dumps(value, ensure_ascii=False)
    return [{"type": "text", "text": text}]


# ===== Broker（每连接一个 asyncio.Queue[bytes]）=====
class SseBroker:
    def __init__(self) -> None:
        self._clients: Dict[str, asyncio.Queue[bytes]] = {}

    def new_client(self) -> tuple[str, asyncio.Queue[bytes]]:
        cid = uuid.uuid4().hex
        q: asyncio.Queue[bytes] = asyncio.Queue()
        self._clients[cid] = q
        return cid, q

    def get_queue(self, cid: str) -> Optional[asyncio.Queue[bytes]]:
        return self._clients.get(cid)

    def drop(self, cid: str) -> None:
        self._clients.pop(cid, None)

    @staticmethod
    def _pack(event: str, data: Any) -> bytes:
        payload = "event: " + event + "\n" + "data: " + json.dumps(data, ensure_ascii=False) + "\n\n"
        return payload.encode("utf-8")

    async def send_event(self, cid: str, event: str, data: Any) -> None:
        q = self.get_queue(cid)
        if q is None:
            log.warning("SSE client not found when send_event, cid=%s", cid)
            return
        await q.put(self._pack(event, data))


broker = SseBroker()


def _get_conn(request: Request) -> Cloudreve:
    conn = getattr(request.app.state, "conn", None)
    if conn is None:
        raise HTTPException(status_code=503, detail="Cloudreve not initialized")
    return conn


# ====== 路由：配置 / SSE / JSON-RPC ======
@router.get("/mcp/config")
async def mcp_config() -> Dict[str, Any]:
    return {"tools": tools}


@router.get("/sse")
async def sse(request: Request) -> StreamingResponse:
    client_id, queue = broker.new_client()
    log.info("SSE accepted, client_id=%s", client_id)

    async def event_gen():
        try:
            endpoint_path = f"/mcp/message?client_id={client_id}"
            first = f"event: endpoint\ndata: {endpoint_path}\n\n".encode("utf-8")
            log.info("SSE first packet write (endpoint=%s), client_id=%s", endpoint_path, client_id)
            yield first

            last_ping = 0.0
            while True:
                if await request.is_disconnected():
                    log.info("SSE disconnected, client_id=%s", client_id)
                    break

                now = time.time()
                if now - last_ping >= 15:
                    last_ping = now
                    yield b"event: ping\ndata: {}\n\n"

                try:
                    msg = queue.get_nowait()
                    yield msg  # bytes
                except asyncio.QueueEmpty:
                    await asyncio.sleep(0.2)
                    continue
        finally:
            broker.drop(client_id)
            log.info("SSE dropped client_id=%s", client_id)

    headers = {
        "Cache-Control": "no-cache",
        "Connection": "keep-alive",
        "X-Accel-Buffering": "no",
    }
    return StreamingResponse(event_gen(), media_type="text/event-stream", headers=headers)


@router.post("/mcp/message")
async def mcp_message(request: Request, conn: Cloudreve = Depends(_get_conn)):
    client_id = request.query_params.get("client_id")
    if not client_id:
        raise HTTPException(status_code=400, detail="missing client_id")

    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="invalid json body")

    messages = payload if isinstance(payload, list) else [payload]

    for msg in messages:
        jsonrpc = msg.get("jsonrpc")
        _id = msg.get("id", None)   # 可能不存在（notification）
        method = msg.get("method")
        params = msg.get("params") or {}
        is_notification = _id is None

        if jsonrpc != "2.0":
            if not is_notification:
                await broker.send_event(
                    client_id, "message",
                    {"jsonrpc": "2.0", "id": _id, "error": {"code": -32600, "message": "Invalid Request"}}
                )
            continue

        if method == "initialize":
            if not is_notification:
                await broker.send_event(
                    client_id, "message",
                    {
                        "jsonrpc": "2.0",
                        "id": _id,
                        "result": {
                            "protocolVersion": "2024-11-05",
                            "capabilities": {"tools": {"listChanged": True}},
                            "serverInfo": {"name": "cloudreve-mcp", "version": "0.1.0"},
                        },
                    },
                )
            continue

        if method in ("tools/list", "tools.list"):
            if not is_notification:
                await broker.send_event(
                    client_id, "message",
                    {"jsonrpc": "2.0", "id": _id, "result": {"tools": tools}}
                )
            continue

        if method in ("tools/call", "tools.call"):
            name = params.get("name")
            arguments = params.get("arguments") or {}
            try:
                data = dispatch_tool(conn, name, arguments)
                if not is_notification:
                    await broker.send_event(
                        client_id, "message",
                        {"jsonrpc": "2.0", "id": _id, "result": {"content": _as_mcp_content(data)}}
                    )
            except Exception as e:
                if not is_notification:
                    await broker.send_event(
                        client_id, "message",
                        {"jsonrpc": "2.0", "id": _id, "error": {"code": -32001, "message": str(e)}}
                    )
            continue

        # 未知方法：仅对 request 回错误；notification 忽略
        if not is_notification:
            await broker.send_event(
                client_id, "message",
                {"jsonrpc": "2.0", "id": _id, "error": {"code": -32601, "message": f"Method not found: {method}"}}
            )

    return Response(status_code=204)


# ==== 可选：极简自测 /sse/test ====
@router.get("/sse/test")
async def sse_test(request: Request) -> StreamingResponse:
    async def gen():
        yield b'event: message\ndata: {"hello":"world"}\n\n'
        while not await request.is_disconnected():
            await asyncio.sleep(2)
            yield b"event: ping\ndata: {}\n\n"

    return StreamingResponse(
        gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
