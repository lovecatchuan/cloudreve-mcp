# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# app/config.py
import yaml
from typing import Any, Dict, Tuple

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8001

# 打印体积限制（与原逻辑一致）
REQUEST_LOG_LIMIT = 2048
RESPONSE_LOG_LIMIT = 2048

APP_TITLE = "Cloudreve MCP Bridge"
APP_VERSION = "1.0.3"

def load_config(path: str = "config.yaml") -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return yaml.safe_load(f) or {}
    except Exception:
        return {}

def get_server_bind(cfg: Dict[str, Any]) -> Tuple[str, int]:
    server = (cfg or {}).get("server", {}) or {}
    host = server.get("host", DEFAULT_HOST)
    port = int(server.get("port", DEFAULT_PORT))
    return host, port

# 新增默认下载根目录
DEFAULT_DOWNLOAD_ROOT = "/data/download"
def get_download_root(cfg: Dict[str, Any]) -> str:
    paths = (cfg or {}).get("paths", {}) or {}
    root = paths.get("download_root") or DEFAULT_DOWNLOAD_ROOT
    return str(root)