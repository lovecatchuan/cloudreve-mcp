# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# app/middleware/request_logger.py
import json
import time
import logging
from urllib.parse import parse_qsl
from typing import Callable, Awaitable

from starlette.types import Scope, Receive, Send, Message

logger = logging.getLogger("app.request")

SENSITIVE_HEADERS = {"authorization", "cookie", "set-cookie"}
REQUEST_LOG_LIMIT = 2048
RESPONSE_LOG_LIMIT = 2048


def _decode_headers(raw):
    out = {}
    for k, v in raw or []:
        kk = k.decode("latin1").lower()
        vv = v.decode("latin1")
        out[kk] = "***" if kk in SENSITIVE_HEADERS else vv
    return out


class RequestLoggerMiddleware:
    """
    纯 ASGI 中间件：
    - 不使用函数式 call_next，不会缓冲响应体；
    - 仅在响应头发出时记录状态码与头部；
    - 不读取 Streaming/SSE 的 body，天然支持流式。
    """

    def __init__(self, app: Callable[[Scope, Receive, Send], Awaitable[None]]) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        t0 = time.time()
        method = scope.get("method", "-")
        path = scope.get("path", "-")
        query_string = scope.get("query_string", b"")
        query = dict(parse_qsl(query_string.decode("latin1")))
        client = "-"
        if scope.get("client"):
            client = f"{scope['client'][0]}:{scope['client'][1]}"

        # 读取并回放请求体：为了简单与稳健，这里不读取 body，只记头和查询参数
        headers = _decode_headers(scope.get("headers"))

        logger.info(
            ">> %s %s from %s\nHeaders: %s\nQuery: %s",
            method, path, client, headers, query,
        )

        # 包装 send：在响应头发出时记录状态码与响应头
        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status = message.get("status")
                hdrs = _decode_headers(message.get("headers"))
                # 标注是否为 SSE
                ct = (hdrs.get("content-type") or "").lower()
                sse = " text/event-stream" if "text/event-stream" in ct else ""
                logger.info(
                    "<< %s %s %s%s (%.0f ms)\nRespHeaders: %s",
                    method, path, status, sse, (time.time() - t0) * 1000, hdrs
                )
            await send(message)

        # 直接透传，不做 body 缓冲
        await self.app(scope, receive, send_wrapper)
