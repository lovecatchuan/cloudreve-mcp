# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# app/routes/mcp.py
from __future__ import annotations

import asyncio
import json
import time
import uuid
import logging
from typing import Any, Dict, Optional

from fastapi import APIRouter, Request, Response, HTTPException
from fastapi.responses import StreamingResponse

from app.mcp.tools import TOOLS as tools  # MCP 工具清单
from app.services.handlers import dispatch_tool
from app.clients.cloudreve import Cloudreve

router = APIRouter()
log = logging.getLogger("app.sse")


def _as_mcp_content(value: Any) -> list[dict]:
    if isinstance(value, str):
        text = value
    else:
        text = json.dumps(value, ensure_ascii=False)
    return [{"type": "text", "text": text}]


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


@router.get("/mcp/config")
async def mcp_config() -> Dict[str, Any]:
    return {"tools": tools}


@router.get("/sse")
async def sse(request: Request) -> StreamingResponse:
    client_id, queue = broker.new_client()
    log.info("SSE accepted, client_id=%s", client_id)

    # 为该 client_id 预创建一个“空会话槽位”（可选）
    try:
        session_mgr = getattr(request.app.state, "session_mgr", None)
        if session_mgr:
            session_mgr.drop(client_id)  # 确保干净
    except Exception:
        pass

    async def event_gen():
        try:
            endpoint_path = f"/mcp/message?client_id={client_id}"
            yield f"event: endpoint\ndata: {endpoint_path}\n\n".encode("utf-8")

            last_ping = 0.0
            while True:
                if await request.is_disconnected():
                    break
                now = time.time()
                if now - last_ping >= 15:
                    last_ping = now
                    yield b"event: ping\ndata: {}\n\n"
                try:
                    msg = queue.get_nowait()
                    yield msg
                except asyncio.QueueEmpty:
                    await asyncio.sleep(0.2)
                    continue
        finally:
            # 连接断开，清理会话
            try:
                session_mgr = getattr(request.app.state, "session_mgr", None)
                if session_mgr:
                    session_mgr.drop(client_id)
            except Exception:
                pass
            broker.drop(client_id)
            log.info("SSE dropped client_id=%s", client_id)

    headers = {"Cache-Control": "no-cache", "Connection": "keep-alive", "X-Accel-Buffering": "no"}
    return StreamingResponse(event_gen(), media_type="text/event-stream", headers=headers)


@router.post("/mcp/message")
async def mcp_message(request: Request):
    client_id = request.query_params.get("client_id")
    if not client_id:
        raise HTTPException(status_code=400, detail="missing client_id")

    session_mgr = getattr(request.app.state, "session_mgr", None)
    cache_mgr = getattr(request.app.state, "cache_mgr", None)
    if not session_mgr:
        raise HTTPException(503, "session manager not initialized")

    try:
        payload = await request.json()
    except Exception:
        raise HTTPException(status_code=400, detail="invalid json body")

    messages = payload if isinstance(payload, list) else [payload]

    for msg in messages:
        jsonrpc = msg.get("jsonrpc")
        _id = msg.get("id")
        method = msg.get("method")
        params = msg.get("params") or {}
        is_notification = (_id is None)

        def _reply_ok(result: Dict[str, Any]):
            return {"jsonrpc": "2.0", "id": _id, "result": result}

        def _reply_err(code: int, message: str):
            return {"jsonrpc": "2.0", "id": _id, "error": {"code": code, "message": message}}

        if jsonrpc != "2.0":
            if not is_notification:
                await broker.send_event(client_id, "message", _reply_err(-32600, "Invalid Request"))
            continue

        # ===== 1) initialize =====
        if method == "initialize":
            if not is_notification:
                await broker.send_event(
                    client_id,
                    "message",
                    _reply_ok({
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {"listChanged": True}},
                        "serverInfo": {"name": "cloudreve-mcp", "version": "0.2.0"},
                    }),
                )
            continue

        # ===== 2) tools/list =====
        if method in ("tools/list", "tools.list"):
            if not is_notification:
                await broker.send_event(client_id, "message", _reply_ok({"tools": tools}))
            continue

        # ===== 3) auth/login =====
        if method in ("auth/login", "auth.login"):
            username = params.get("username")
            password = params.get("password")
            base_url = params.get("base_url")
            verify_ssl = params.get("verify_ssl")
            try:
                ts = session_mgr.login(client_id, username, password, base_url, verify_ssl)
                out = {"username": ts.username, "base_url": ts.conn.base_url}
                await broker.send_event(client_id, "message", _reply_ok(out))
            except Exception as e:
                await broker.send_event(client_id, "message", _reply_err(401, f"login failed: {e}"))
            continue

        # ===== 4) auth/logout =====
        if method in ("auth/logout", "auth.logout"):
            session_mgr.drop(client_id)
            if not is_notification:
                await broker.send_event(client_id, "message", _reply_ok({"ok": True}))
            continue

        # ===== 5) tools/call（含 auth/*、cache/* 与 cloudreve* 辅助）=====
        if method in ("tools/call", "tools.call"):
            name = params.get("name")
            arguments = params.get("arguments") or {}

            # 从调用参数里取出认证信息（不要向下游 handlers 传这两项）
            username = arguments.pop("username", None)
            password = arguments.pop("password", None)

            # cache/* 不需要连 Cloudreve，可选使用 username 作为租户目录名
            if name == "cache/list":
                rel = arguments.get("dir", "")
                data = cache_mgr.list_files(client_id, username, rel) if cache_mgr else {"files": []}
                if not is_notification:
                    await broker.send_event(client_id, "message", _reply_ok({"content": _as_mcp_content(data)}))
                continue

            if name == "cache/write_text":
                rel = arguments.get("path")
                text = arguments.get("text", "")
                p = cache_mgr.write_text(client_id, username, rel, text)
                if not is_notification:
                    await broker.send_event(client_id, "message", _reply_ok({"content": _as_mcp_content({"path": str(p)})}))
                continue

            if name == "cache/presign_url":
                rel = arguments.get("path")
                url = cache_mgr.presign(client_id, username, rel)
                if not is_notification:
                    await broker.send_event(client_id, "message", _reply_ok({"content": _as_mcp_content({"url": url})}))
                continue

            # 其余（Cloudreve 相关）工具：强制需要账号/密码
            if not username or not password:
                if not is_notification:
                    await broker.send_event(client_id, "message", _reply_err(400, "username/password required"))
                continue

            # 用配置文件里的 base_url / verify_ssl 构造连接，并“临时登录一次”
            cfg = getattr(request.app.state, "config", {}) or {}
            cfg_cr = (cfg.get("cloudreve") or {})
            base_url = cfg_cr.get("base_url")
            verify_ssl = cfg_cr.get("verify_ssl", True)
            if not base_url:
                if not is_notification:
                    await broker.send_event(client_id, "message", _reply_err(500, "cloudreve.base_url not configured"))
                continue

            conn = Cloudreve(base_url=base_url, verify=verify_ssl)
            try:
                conn.login(username, password)
            except Exception as e:
                if not is_notification:
                    await broker.send_event(client_id, "message", _reply_err(401, f"login failed: {e}"))
                continue

            # ---------- Cloudreve + 缓存的复合工具 ----------
            if name == "cloudreve/download_to_cache":
                file_id = arguments.get("file_id")
                rel = arguments.get("path")  # 缓存相对路径（如 tmp/report.pdf）
                root = cache_mgr.tenant_dir(client_id, username)
                local = cache_mgr.safe_join(root, rel)
                local.parent.mkdir(parents=True, exist_ok=True)
                conn.download(file_id, str(local))
                payload = {"local_path": str(local)}
                if arguments.get("presign", True):
                    payload["url"] = cache_mgr.presign(client_id, username, rel)
                if not is_notification:
                    await broker.send_event(client_id, "message", _reply_ok({"content": _as_mcp_content(payload)}))
                continue

            if name == "cloudreve/upload_from_cache":
                rel = arguments.get("path")        # 缓存相对路径
                remote = arguments.get("remote_path")
                root = cache_mgr.tenant_dir(client_id, username)
                local = cache_mgr.safe_join(root, rel)
                conn.upload(remote, str(local))
                if not is_notification:
                    await broker.send_event(client_id, "message", _reply_ok({"content": _as_mcp_content("uploaded")}))
                continue

            # ---------- 其余 Cloudreve 直连工具：走原有 handlers 分发 ----------
            try:
                data = dispatch_tool(conn, name, arguments)
                if not is_notification:
                    await broker.send_event(client_id, "message", _reply_ok({"content": _as_mcp_content(data)}))
            except Exception as e:
                if not is_notification:
                    await broker.send_event(client_id, "message", _reply_err(-32001, str(e)))
            continue


        # 未知方法
        if not is_notification:
            await broker.send_event(client_id, "message", _reply_err(-32601, f"Method not found: {method}"))

    return Response(status_code=204)
