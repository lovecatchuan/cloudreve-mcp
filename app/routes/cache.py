# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# app/routes/cache.py
# 对外下载路由
from __future__ import annotations

from pathlib import Path
from fastapi import APIRouter, Request, HTTPException
from fastapi.responses import FileResponse

router = APIRouter()


@router.get("/cache/file/{client_id}/{relpath:path}")
async def get_cached_file(client_id: str, relpath: str, request: Request):
    cache = getattr(request.app.state, "cache_mgr", None)
    session_mgr = getattr(request.app.state, "session_mgr", None)
    if cache is None:
        raise HTTPException(503, "cache manager not initialized")

    exp = request.query_params.get("exp")
    sig = request.query_params.get("sig")
    if not (exp and sig) or not cache.verify(client_id, relpath, int(exp), sig):
        raise HTTPException(403, "invalid or expired token")

    # 允许在未登录状态下下载（只要签名正确）
    username = None
    try:
        # 尝试优先用 username 目录；如果用户已退出，也能回退到 client 目录
        ts = session_mgr.get(client_id) if session_mgr else None
        username = ts.username if ts else None
    except Exception:
        pass

    root = cache.tenant_dir(client_id, username)
    f = cache.safe_join(root, relpath)
    if not f.is_file():
        raise HTTPException(404, "file not found")
    return FileResponse(Path(f))
