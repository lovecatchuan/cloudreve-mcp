# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# app/services/handlers.py
"""
工具名 -> 处理函数（依赖 Cloudreve 客户端）。
原来在根目录的 handlers.py，现在放在 app/services/handlers.py 下。

改动：
1. 导入路径改为 from app.clients.cloudreve import Cloudreve。
2. 对外暴露 dispatch_tool() 和 TOOL_HANDLERS。
"""

from typing import Any, Dict, Callable
from app.clients.cloudreve import Cloudreve
from pathlib import Path
import os
from app.config import load_config, get_download_root


# 读取配置里的下载根目录（模块加载时读一次即可）
_CFG = load_config()
DOWNLOAD_ROOT = Path(get_download_root(_CFG))

def _safe_norm_rel(p: str) -> str:
    """
    把用户传入的 local_path 变成“相对 download_root 的安全路径”：
    - 去掉开头的 '/'
    - 规范化 '..' 等
    - 禁止跳出根目录（以 '..' 开头的都拒绝）
    """
    rel = (p or "").strip().lstrip("/")
    norm = os.path.normpath(rel or ".")
    if norm.startswith(".."):
        raise ValueError("local_path 不允许越出下载根目录")
    return norm

def _looks_like_dir(raw: str) -> bool:
    """
    目录判定规则：
    - 为空、以 '/' 结尾
    - 或最后一段不包含 '.'（即不带扩展名），如 'tmp' 也视为目录
    """
    if not raw:
        return True
    if raw.endswith("/"):
        return True
    name = Path(raw).name
    return "." not in name  # 'tmp' -> 目录；'1.md' -> 文件

def _resolve_download_path(conn: Cloudreve, file_id: str, local_path: str) -> Path:
    """
    把用户给的 local_path 解析成**绝对保存路径**（一定在 DOWNLOAD_ROOT 下）。
    - 如果看起来是目录，就追加远端文件名。
    - 自动创建父目录。
    """
    # 规范化为 download_root 相对路径
    norm = _safe_norm_rel(local_path)
    base = DOWNLOAD_ROOT
    # '.' 表示根自身
    target = base if norm == "." else base / norm

    if _looks_like_dir(local_path):
        # 目录：需要远端文件名
        try:
            prop = conn.get_property(file_id, is_dir=False, trace_root=True)
            remote_path = (prop or {}).get("path") or ""
            fname = remote_path.rstrip("/").split("/")[-1] or file_id
        except Exception:
            # 兜底：用 file_id 当文件名
            fname = file_id
        # 如果 target 是 '.'（根），则保存到根；否则保存到子目录
        target = (base if target == base else target) / fname

    # 创建父目录
    target.parent.mkdir(parents=True, exist_ok=True)
    return target


# 每个工具处理器：签名统一 (conn, args) -> Any
def list_files(conn: Cloudreve, args: Dict[str, Any]) -> Any:
    path = args.get("path", "/")
    return conn.list(path)

def get_file_id(conn: Cloudreve, args: Dict[str, Any]) -> Any:
    path = args.get("path")
    return conn.get_id(path)

def get_file_properties(conn: Cloudreve, args: Dict[str, Any]) -> Any:
    file_id = args.get("file_id")
    return conn.get_property(file_id)

def get_download_url(conn: Cloudreve, args: Dict[str, Any]) -> Any:
    file_id = args.get("file_id")
    return conn.get_download_url(file_id)

def download_file(conn: Cloudreve, args: Dict[str, Any]) -> Any:
    file_id = args.get("file_id")
    local_path = args.get("local_path", "")

    # 解析真实落盘路径（强制 /data/download 下）
    dest = _resolve_download_path(conn, file_id, local_path)

    conn.download(file_id, str(dest))
    return {"File downloaded successfully.saved_to": str(dest)}

def create_directory(conn: Cloudreve, args: Dict[str, Any]) -> Any:
    path = args.get("path")
    conn.create_dir(path)
    return "Directory created successfully"

def copy_file(conn: Cloudreve, args: Dict[str, Any]) -> Any:
    source_path = args.get("source_path")
    destination_path = args.get("destination_path")
    conn.copy(source_path, destination_path)
    return "File copied successfully"

def rename_file(conn: Cloudreve, args: Dict[str, Any]) -> Any:
    file_id = args.get("file_id")
    new_name = args.get("new_name")
    conn.rename(file_id, new_name)
    return "File renamed successfully"

def move_file(conn: Cloudreve, args: Dict[str, Any]) -> Any:
    source_path = args.get("source_path")
    destination_path = args.get("destination_path")
    conn.move(source_path, destination_path)
    return "File moved successfully"

def upload_file(conn: Cloudreve, args: Dict[str, Any]) -> Any:
    remote_path = args.get("remote_path")
    local_path = args.get("local_path")
    conn.upload(remote_path, local_path)
    return "File uploaded successfully"

def get_source_url(conn: Cloudreve, args: Dict[str, Any]) -> Any:
    file_id = args.get("file_id")
    url_only = args.get("url_only", True)
    return conn.get_source_url(file_id, url_only=url_only)

def get_share_url(conn: Cloudreve, args: Dict[str, Any]) -> Any:
    file_id = args.get("file_id")
    is_dir = args.get("is_dir", False)
    preview = args.get("preview", True)
    downloads = args.get("downloads")
    expire = args.get("expire")
    password = args.get("password")
    return conn.get_share_url(
        file_id,
        is_dir=is_dir,
        preview=preview,
        downloads=downloads,
        expire=expire,
        password=password,
    )

# 工具名 -> 处理函数 的注册表
REGISTRY: Dict[str, Callable[[Cloudreve, Dict[str, Any]], Any]] = {
    "list_files": list_files,
    "get_file_id": get_file_id,
    "get_file_properties": get_file_properties,
    "get_download_url": get_download_url,
    "download_file": download_file,
    "create_directory": create_directory,
    "copy_file": copy_file,
    "rename_file": rename_file,
    "move_file": move_file,
    "upload_file": upload_file,
    "get_source_url": get_source_url,
    "get_share_url": get_share_url,
}

def dispatch_tool(conn: Cloudreve, name: str, args: Dict[str, Any]) -> Any:
    handler = REGISTRY.get(name)
    if not handler:
        return f"Unknown tool: {name}"
    return handler(conn, args or {})
