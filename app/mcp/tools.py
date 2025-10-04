# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# app/mcp/tools.py
"""
MCP 工具清单与 JSON Schema 定义。
原来在根目录的 tools.py，现在放在 app/mcp/tools.py 下。

改动：
1. 工具列表统一命名为 TOOLS（大写常量）。
2. 对外导出 __all__ = ["TOOLS"]。
3. 采用“无状态调用”：每次调用必须携带 username/password。
4. 不允许传 base_url/verify_ssl（走后端配置）。
5. 移除 auth/login 与 auth/logout 工具，避免与无状态方案混淆。
"""

from typing import Dict, Any, Optional, List
from pydantic import BaseModel, Field

# ===== 提供给 /mcp 的工具清单（MCP 风格） =====
# 先定义不含认证字段的原始清单，后面统一注入 username/password
TOOLS: List[Dict[str, Any]] = [
    {
        "name": "list_files",
        "description": "列出指定目录下的文件与文件夹。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "远程目录路径，如 / 或 /docs"},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_file_id",
        "description": "根据路径获取文件/目录的唯一 ID。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "远程文件/目录路径"},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_file_properties",
        "description": "获取文件属性（大小、时间、类型等）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_id": {"type": "string", "description": "文件 ID"},
            },
            "required": ["file_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_download_url",
        "description": "获取文件的直链下载地址。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_id": {"type": "string", "description": "文件 ID"},
            },
            "required": ["file_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "download_file",
        "description": "把云端文件下载到本地服务器（路径强制落在配置的 download_root 下，默认 /data/download）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_id": {"type": "string", "description": "文件 ID"},
                "local_path": {
                    "type": "string",
                    "description": "保存路径（相对 download_root）。传 'tmp/' 或 '/tmp' 代表目录；不带扩展名也视为目录；为空表示根目录。示例：'tmp/1.md' -> /data/download/tmp/1.md，'/tmp' -> /data/download/tmp/<远端文件名>"
                },
            },
            "required": ["file_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "create_directory",
        "description": "在指定路径创建目录。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "要创建的目录路径"},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "copy_file",
        "description": "复制文件或目录到目标路径。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_path": {"type": "string", "description": "源路径"},
                "destination_path": {"type": "string", "description": "目标路径"},
            },
            "required": ["source_path", "destination_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "rename_file",
        "description": "重命名指定文件或目录。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_id": {"type": "string", "description": "文件/目录 ID"},
                "new_name": {"type": "string", "description": "新名称"},
            },
            "required": ["file_id", "new_name"],
            "additionalProperties": False,
        },
    },
    {
        "name": "move_file",
        "description": "移动文件或目录到目标路径。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "source_path": {"type": "string", "description": "源路径"},
                "destination_path": {"type": "string", "description": "目标路径"},
            },
            "required": ["source_path", "destination_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "upload_file",
        "description": "把本地文件上传到云端指定目录。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "remote_path": {"type": "string", "description": "远程目录路径"},
                "local_path": {"type": "string", "description": "本地文件路径"},
            },
            "required": ["remote_path", "local_path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_source_url",
        "description": "获取文件的源地址（可选仅返回 URL 字符串）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_id": {"type": "string", "description": "文件 ID"},
                "url_only": {"type": "boolean", "description": "是否只返回 URL（默认 true）"},
            },
            "required": ["file_id"],
            "additionalProperties": False,
        },
    },
    {
        "name": "get_share_url",
        "description": "生成分享链接，可设置是否目录、预览、下载次数、过期时间、密码等。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_id": {"type": "string", "description": "文件或目录 ID"},
                "is_dir": {"type": "boolean", "description": "是否为目录（默认 false）"},
                "preview": {"type": "boolean", "description": "是否允许在线预览（默认 true）"},
                "downloads": {"type": ["integer", "null"], "description": "允许下载次数限制"},
                "expire": {"type": ["integer", "null"], "description": "过期秒数"},
                "password": {"type": ["string", "null"], "description": "分享密码"},
            },
            "required": ["file_id"],
            "additionalProperties": False,
        },
    },

    # ===== 缓存相关（用于上下游中转）=====
    {
        "name": "cache/list",
        "description": "列出当前租户缓存目录中的文件（可选指定子目录）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "dir": {"type": "string", "description": "相对目录，如 tmp 或空"},
            },
            "required": [],
            "additionalProperties": False,
        },
    },
    {
        "name": "cache/write_text",
        "description": "向当前租户缓存写入一个文本文件。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "相对路径，如 tmp/note.txt"},
                "text": {"type": "string", "description": "文本内容"},
            },
            "required": ["path", "text"],
            "additionalProperties": False,
        },
    },
    {
        "name": "cache/presign_url",
        "description": "为缓存内文件生成短时签名下载路径（服务相对路径）。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "相对路径，如 tmp/report.pdf"},
            },
            "required": ["path"],
            "additionalProperties": False,
        },
    },

    # ===== 云 ↔ 缓存 复合能力 =====
    {
        "name": "cloudreve/download_to_cache",
        "description": "把 Cloudreve 的文件下载到当前租户缓存，相对路径可自定义；可返回签名 URL。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "file_id": {"type": "string"},
                "path": {"type": "string", "description": "缓存相对路径，如 tmp/report.pdf"},
                "presign": {"type": "boolean", "description": "是否返回签名 URL（默认 true）"},
            },
            "required": ["file_id", "path"],
            "additionalProperties": False,
        },
    },
    {
        "name": "cloudreve/upload_from_cache",
        "description": "把缓存中的本地文件上传到 Cloudreve 指定远程目录。",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "缓存相对路径，如 tmp/report.pdf"},
                "remote_path": {"type": "string", "description": "Cloudreve 目标路径，如 /docs/report.pdf"},
            },
            "required": ["path", "remote_path"],
            "additionalProperties": False,
        },
    },
]

# ===== 统一为所有工具注入认证字段（无状态调用：每次都要带） =====
AUTH_PROPS: Dict[str, Dict[str, Any]] = {
    "username": {"type": "string", "description": "Cloudreve 用户名或邮箱（每次调用必填）"},
    "password": {"type": "string", "description": "Cloudreve 密码（每次调用必填）"},
}
AUTH_REQ: List[str] = ["username", "password"]

def _add_auth(t: Dict[str, Any]) -> None:
    schema = t.get("inputSchema") or {}
    props = schema.setdefault("properties", {})
    req = schema.setdefault("required", [])
    props.update(AUTH_PROPS)
    for r in AUTH_REQ:
        if r not in req:
            req.append(r)
    t["inputSchema"] = schema

for _tool in TOOLS:
    _add_auth(_tool)

# 对外显式导出
__all__ = ["TOOLS"]


# ===== 旧格式直调时用到的请求模型（如保留直调接口可继续使用） =====
class CloudStorageRequest(BaseModel):
    name: str = Field(..., description="工具名称，对应 handlers.REGISTRY 的键")
    arguments: Dict[str, Any] = Field(default_factory=dict, description="工具入参")
