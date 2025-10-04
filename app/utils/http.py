# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# app/utils/http.py
import json
from typing import Any, Optional
from fastapi import Request
from fastapi.responses import JSONResponse

def absolute_base_url(request: Request) -> str:
    scheme = request.headers.get("x-forwarded-proto") or request.url.scheme
    host = request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.netloc
    return f"{scheme}://{host}"

def sse_headers() -> dict:
    return {
        "Cache-Control": "no-cache, no-transform",
        "Pragma": "no-cache",
        "Connection": "keep-alive",
    }

def jsonrpc_ok(id_: Any, result: Any) -> JSONResponse:
    return JSONResponse({"jsonrpc": "2.0", "id": id_, "result": result})

def jsonrpc_err(id_: Any, code: int, message: str, data: Optional[Any] = None) -> JSONResponse:
    err = {"code": code, "message": message}
    if data is not None:
        err["data"] = data
    return JSONResponse({"jsonrpc": "2.0", "id": id_, "error": err}, status_code=200)

def pretty_bytes_for_log(b: bytes, limit: int) -> str:
    try:
        text = b[:limit]
        try:
            return json.dumps(json.loads(text.decode("utf-8")), ensure_ascii=False)
        except Exception:
            return text.decode("utf-8", errors="replace")
    except Exception:
        return "<non-text response>"
