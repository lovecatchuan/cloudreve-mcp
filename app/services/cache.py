# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# app/services/cache.py
# 缓存管理

from __future__ import annotations

import os
import hmac
import time
import base64
import hashlib
from pathlib import Path
from typing import Dict, Optional, Tuple


class CacheManager:
    """
    多租户文件缓存：
    - 根目录 base_dir
    - 租户目录：优先 username，否则用 client_id
    - TTL 清理（由后台定时器调用 sweep()）
    - 短时签名 URL：/cache/file/{client_id}/{relpath}?exp=...&sig=...
    """
    def __init__(self, cfg: Dict) -> None:
        cache = (cfg or {}).get("cache", {}) or {}
        self.base_dir = Path(cache.get("base_dir") or "/var/tmp/mcp-cache")
        self.base_dir.mkdir(parents=True, exist_ok=True)

        public = cache.get("public_download", {}) or {}
        self.public_enabled = bool(public.get("enabled", True))
        self.token_secret = (public.get("token_secret") or "change-me").encode("utf-8")
        self.token_expire = int(public.get("expire_seconds", 600))

        self.ttl_seconds = int(cache.get("ttl_seconds", 3600))
        self.max_bytes_per_user = int(cache.get("max_bytes_per_user", 0))  # 0 不限

    def _tenant_key(self, client_id: str, username: Optional[str]) -> str:
        return username or f"client-{client_id}"

    def tenant_dir(self, client_id: str, username: Optional[str]) -> Path:
        d = self.base_dir / self._tenant_key(client_id, username)
        d.mkdir(parents=True, exist_ok=True)
        return d

    def safe_join(self, root: Path, relpath: str) -> Path:
        p = (root / relpath).resolve()
        if not str(p).startswith(str(root.resolve()) + os.sep):
            raise ValueError("非法路径")
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def write_text(self, client_id: str, username: Optional[str], relpath: str, content: str) -> Path:
        root = self.tenant_dir(client_id, username)
        p = self.safe_join(root, relpath)
        p.write_text(content, encoding="utf-8")
        return p

    def list_files(self, client_id: str, username: Optional[str], rel_dir: str = "") -> Dict:
        root = self.tenant_dir(client_id, username)
        base = self.safe_join(root, rel_dir or ".")
        out = []
        for r, ds, fs in os.walk(base):
            for name in fs:
                f = Path(r) / name
                out.append(str(f.relative_to(root)))
        return {"base": str(root), "files": sorted(out)}

    # ========== 签名 URL ==========
    def _sign(self, s: bytes) -> str:
        return hmac.new(self.token_secret, s, hashlib.sha256).hexdigest()

    def presign(self, client_id: str, username: Optional[str], relpath: str) -> str:
        if not self.public_enabled:
            raise ValueError("public_download 未开启")
        exp = int(time.time()) + self.token_expire
        plain = f"{client_id}:{relpath}:{exp}".encode("utf-8")
        sig = self._sign(plain)
        # 不返回完整绝对 URL，只返回路径，前端可拼服务基址（与 /sse 首包风格一致）
        return f"/cache/file/{client_id}/{relpath}?exp={exp}&sig={sig}"

    def verify(self, client_id: str, relpath: str, exp: int, sig: str) -> bool:
        if int(exp) < int(time.time()):
            return False
        plain = f"{client_id}:{relpath}:{exp}".encode("utf-8")
        expect = self._sign(plain)
        return hmac.compare_digest(expect, sig)

    # ========== 清理 ==========
    def sweep(self) -> int:
        """按 TTL 清理，返回删除的文件数。"""
        n = 0
        now = time.time()
        for tenant in self.base_dir.glob("*"):
            if not tenant.is_dir():
                continue
            for f in tenant.rglob("*"):
                if f.is_file():
                    try:
                        if now - f.stat().st_mtime >= self.ttl_seconds:
                            f.unlink(missing_ok=True)
                            n += 1
                    except Exception:
                        pass
        return n
