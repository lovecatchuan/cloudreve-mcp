# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# app/session.py
# 会话管理器

from __future__ import annotations

import time
import threading
from typing import Optional, Dict, Any

from app.clients.cloudreve import Cloudreve


class TenantSession:
    """一个连接(client_id)的一次登录会话。"""
    def __init__(self, client_id: str, conn: Cloudreve, username: str) -> None:
        self.client_id = client_id
        self.conn = conn
        self.username = username
        self.last_used = time.time()

    def touch(self) -> None:
        self.last_used = time.time()


class SessionManager:
    """
    管理 client_id -> TenantSession。
    - login(): 为 client_id 建立/覆盖会话
    - get():   取出会话并更新 last_used
    - drop():  断连或登出清理
    - reap():  简单的超时清理（可被后台任务周期调用）
    """
    def __init__(self, default_cfg: Dict[str, Any]) -> None:
        cloudreve = default_cfg.get("cloudreve", {}) or {}
        self.default_base_url = cloudreve.get("base_url")
        self.default_verify_ssl = cloudreve.get("verify_ssl", True)
        self._by_client: Dict[str, TenantSession] = {}
        self._lock = threading.RLock()

    def login(
        self,
        client_id: str,
        username: str,
        password: str,
        base_url: Optional[str] = None,
        verify_ssl: Optional[bool] = None,
    ) -> TenantSession:
        base = base_url or self.default_base_url
        if not base:
            raise ValueError("Cloudreve base_url 未配置且登录未提供 base_url")
        verify = self.default_verify_ssl if verify_ssl is None else verify_ssl

        conn = Cloudreve(base_url=base, verify=verify)
        conn.login(username, password)

        with self._lock:
            ts = TenantSession(client_id, conn, username)
            self._by_client[client_id] = ts
            return ts

    def get(self, client_id: str) -> Optional[TenantSession]:
        with self._lock:
            ts = self._by_client.get(client_id)
            if ts:
                ts.touch()
            return ts

    def drop(self, client_id: str) -> None:
        with self._lock:
            self._by_client.pop(client_id, None)

    def reap(self, idle_seconds: int = 3600) -> int:
        """清理长时间未使用的会话，返回清理数量。"""
        now = time.time()
        dead = []
        with self._lock:
            for k, v in self._by_client.items():
                if now - v.last_used >= idle_seconds:
                    dead.append(k)
            for k in dead:
                self._by_client.pop(k, None)
        return len(dead)
