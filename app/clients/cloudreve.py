# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# app/clients/cloudreve.py
from __future__ import annotations

"""
Cloudreve API v3 客户端（整合官方实现 + 出站 HTTP 日志 + /api/v3 重复修复）
----------------------------------------------------------------------
- 自动把 base_url 规范为 API 根（不足则补 /api/v3）
- 同时维护：
  * self.api_base  = https://host/api/v3
  * self.site_base = https://host
- _abs_url(): 统一把后端返回的路径转成绝对 URL，避免拼出 .../api/v3/api/v3/...
- _request(): 任何出站 HTTP 都打印日志（方法/URL/重定向/状态/耗时/CT/CL）
- _api(): 调用 Cloudreve JSON API（code==0 才通过），失败抛出详细错误
- download(): 严格校验 HTTP 200，避免把错误页写成文件
- 方法保持与官方一致：login / list / get_id / get_property / get_download_url /
  download / get_source_url / get_share_url / delete / rename / copy / move /
  create_dir / upload (+ upload_to_local/onedrive/oss)
- 额外别名：list_dir = list；mkdir = create_dir
"""

import time
import logging
from pathlib import Path
from typing import Any, Dict, Optional, List, Tuple, Union

import requests
from requests import Session
from urllib.parse import quote_plus

__all__ = ["Cloudreve"]

log = logging.getLogger("app.http")
_REDACT_HEADERS = {"authorization", "cookie", "set-cookie"}


def _generate_src(file_id: Union[str, List[str]], is_dir: bool) -> dict:
    """组装 Cloudreve object 操作所需的 src 结构。"""
    ids = file_id if isinstance(file_id, list) else [file_id]
    return {"items": [] if is_dir else ids, "dirs": ids if is_dir else []}


def _revise_file_path(file_path: str) -> str:
    """把路径统一成以 / 开头、无尾随 /（除根 /）。"""
    if not file_path:
        return "/"
    if file_path[0] != "/":
        file_path = "/" + file_path
    while file_path.endswith("/") and file_path != "/":
        file_path = file_path[:-1]
    return file_path


class Cloudreve:
    """
    Cloudreve API v3 客户端
    """

    session: Session
    user: Dict[str, Any]

    def __init__(
        self,
        base_url: str = "http://127.0.0.1:5212",
        proxy: Optional[Union[str, Dict[str, str]]] = None,
        verify: bool = True,
        headers: Optional[Dict[str, str]] = None,
        cloudreve_session: Optional[str] = None,
        timeout: int = 30,
    ):
        # 规范为 API 根
        base_url = (base_url or "").rstrip("/")
        if not base_url.endswith("/api/v3"):
            base_url += "/api/v3"
        self.api_base = base_url
        # 站点根（去掉 /api/v3）
        self.site_base = (
            self.api_base[: -len("/api/v3")] if self.api_base.endswith("/api/v3") else self.api_base
        )

        self.session = Session()
        self.session.verify = verify
        self.timeout = timeout

        if proxy is not None:
            if isinstance(proxy, str):
                self.session.proxies = {"http": proxy, "https": proxy}
            elif isinstance(proxy, dict):
                self.session.proxies = proxy

        if cloudreve_session:
            self.session.cookies.update({"cloudreve-session": cloudreve_session})

        if isinstance(headers, dict):
            self.session.headers.update(headers)

    # -----------------------------
    # 基础 HTTP
    # -----------------------------
    def _request(
        self,
        method: str,
        url: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json: Optional[Dict[str, Any]] = None,
        data: Any = None,
        files: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        stream: bool = False,
        allow_redirects: bool = True,
        timeout: Optional[int] = None,
        verify: Optional[bool] = None,
    ) -> requests.Response:
        """原生 HTTP 请求 + 详细日志（方法/URL/重定向/状态/耗时/CT/CL）。"""
        t0 = time.perf_counter()
        timeout = timeout if timeout is not None else self.timeout
        verify = self.session.verify if verify is None else verify

        safe_headers = {}
        if headers:
            for k, v in headers.items():
                safe_headers[k] = v if k.lower() not in _REDACT_HEADERS else "***"

        log.info(">> %s %s headers=%s params=%s", method, url, safe_headers, params or {})

        resp = self.session.request(
            method,
            url,
            params=params,
            json=json,
            data=data,
            files=files,
            headers=headers,
            stream=stream,
            allow_redirects=allow_redirects,
            timeout=timeout,
            verify=verify,
        )

        ms = (time.perf_counter() - t0) * 1000.0
        for h in resp.history or []:
            log.info("↪ %s %s %d", h.request.method, h.url, h.status_code)

        ct = resp.headers.get("Content-Type")
        cl = resp.headers.get("Content-Length")
        log.info("<< %s %s %d %.1fms ct=%s cl=%s", method, resp.url, resp.status_code, ms, ct, cl)
        return resp

    def _u(self, path: str) -> str:
        """把相对 API 路径拼成完整 URL（基于 api_base）。"""
        if not path:
            return self.api_base
        return f"{self.api_base}/{path.lstrip('/')}"

    def _abs_url(self, maybe_url: str) -> str:
        """
        归一化 Cloudreve 返回的 URL/路径，避免 /api/v3 重复。
        规则：
        - 以 http(s) 开头：直接返回；
        - 以 /api/ 开头：用 site_base 拼接（避免再加 /api/v3）；
        - 其他相对路径：用 api_base 拼接。
        """
        if not isinstance(maybe_url, str):
            raise Exception(f"unexpected url type: {type(maybe_url)} {maybe_url!r}")

        u = maybe_url.strip()
        if u.startswith("http://") or u.startswith("https://"):
            return u

        u = "/" + u.lstrip("/")
        if u.startswith("/api/"):
            return self.site_base.rstrip("/") + u
        return self.api_base.rstrip("/") + u

    def _api(
        self,
        method: str,
        path: str,
        *,
        params: Optional[Dict[str, Any]] = None,
        json: Optional[Dict[str, Any]] = None,
        data: Any = None,
        headers: Optional[Dict[str, str]] = None,
        allow_redirects: bool = False,
    ) -> Any:
        """
        调用 Cloudreve JSON API，自动解析 {code,msg,data} 包装，code!=0 抛错。
        返回 data 字段（可能是对象、字符串或 None）。
        """
        url = self._u(path)
        resp = self._request(
            method,
            url,
            params=params,
            json=json,
            data=data,
            headers=headers,
            stream=False,
            allow_redirects=allow_redirects,
        )

        if resp.status_code < 200 or resp.status_code >= 300:
            body = ""
            try:
                body = resp.text[:200]
            except Exception:
                pass
            raise Exception(f"HTTP {resp.status_code} {body!r} @ {url}")

        try:
            obj = resp.json()
        except Exception:
            raise Exception(f"invalid json response @ {url}: {resp.text[:200]!r}")

        code = obj.get("code")
        if code != 0:
            raise Exception(f"{code}: {obj.get('msg', 'unknown error')}")

        return obj.get("data")

    # -----------------------------
    # 认证
    # -----------------------------
    def login(self, email: str, password: str) -> None:
        """登录并保存用户信息（会话由 Cookie 维持）。"""
        log.info("login as %s base=%s", email, self.api_base)
        data = {"userName": email, "Password": password, "captchaCode": ""}
        self.user = self._api("POST", "/user/session", json=data) or {}

    # -----------------------------
    # 目录 / 文件查询
    # -----------------------------
    def list(self, path: str = "/") -> Dict[str, Any]:
        """
        列目录（官方：GET /directory<urlencoded-path>）
        返回：{ parent, objects, policy, ... }
        """
        return self._api("GET", "/directory" + quote_plus(path or "/", safe=[]))

    # 兼容老命名
    list_dir = list

    def get_id(self, file_path: str, return_type: bool = False) -> Union[str, Tuple[str, str]]:
        """
        根据“路径”查文件/目录 ID。
        return_type=True 时返回 (id, type) 其中 type 为 'file'/'dir'
        """
        fp = _revise_file_path(file_path)
        dir_path = fp[: fp.rfind("/")] or "/"
        name = fp[fp.rfind("/") + 1 :]

        meta = self.list(dir_path)
        for obj in meta.get("objects", []):
            if obj.get("name") == name:
                if return_type:
                    return obj["id"], obj.get("type")
                return obj["id"]
        raise Exception("File not found")

    def get_property(self, file_id: str, is_dir: bool = False, trace_root: bool = False) -> Dict[str, Any]:
        """
        GET /object/property/{file_id}?is_folder=...&trace_root=...
        """
        params = {"is_folder": is_dir, "trace_root": trace_root}
        return self._api("GET", f"/object/property/{file_id}", params=params)

    # -----------------------------
    # 下载 / 直链 / 分享
    # -----------------------------
    def get_download_url(self, file_id: str) -> str:
        """
        PUT /file/download/{file_id} -> 临时下载链接（可能是相对路径）
        """
        u = self._api("PUT", f"/file/download/{file_id}")
        if not isinstance(u, str):
            raise Exception(f"unexpected download url payload: {u!r}")
        return self._abs_url(u)

    def download(self, file_id: str, save_path: str) -> None:
        """
        下载文件到本地；严格校验 HTTP 200，避免把错误页写成文件。
        """
        dl = self.get_download_url(file_id)
        p = Path(save_path)
        p.parent.mkdir(parents=True, exist_ok=True)

        resp = self._request("GET", dl, stream=True, allow_redirects=True)
        if resp.status_code != 200:
            snippet = ""
            try:
                snippet = resp.text[:200]
            except Exception:
                pass
            raise Exception(f"download failed: HTTP {resp.status_code}; url={resp.url}; body={snippet!r}")

        with open(p, "wb") as f:
            for chunk in resp.iter_content(chunk_size=64 * 1024):
                if chunk:
                    f.write(chunk)

    def get_source_url(self, file_id: Union[str, List[str]], url_only: bool = True):
        """
        POST /file/source {items:[id...]} -> 直链
        - url_only=True 且传入单个 id，返回字符串（绝对 URL）
        - url_only=False 或传入列表，返回列表（元素为 {url,name} 或纯 url；url 已转绝对）
        """
        is_list = isinstance(file_id, list)
        items = file_id if is_list else [file_id]
        res = self._api("POST", "/file/source", json={"items": items}) or []

        if url_only:
            assert len(res) == 1, "传入的文件ID为列表时无法启用 url_only。"
            return self._abs_url(res[0]["url"])
        else:
            out = [{"url": self._abs_url(i["url"]), "name": i.get("name")} for i in res]
            return out if is_list else out[0]

    def get_share_url(
        self,
        id: str,
        *,
        is_dir: bool = False,
        preview: bool = True,
        downloads: int = -1,
        expire: int = 0,
        password: str = "",
    ) -> Dict[str, Any]:
        """
        POST /share 生成分享；注意当限制下载次数时必须设置过期时间。
        """
        assert downloads <= 0 or expire > 0, "设置下载次数限制需同时设置过期时间。"
        payload = {
            "id": id,
            "is_dir": is_dir,
            "preview": preview,
            "downloads": downloads,
            "expire": expire,
            "password": password,
        }
        return self._api("POST", "/share", json=payload)

    # -----------------------------
    # 删除 / 重命名 / 复制 / 移动 / 新建目录
    # -----------------------------
    def delete(
        self,
        file_id: Union[str, List[str]],
        is_dir: bool = False,
        *,
        force: bool = False,
        unlink: bool = False,
    ) -> None:
        """
        DELETE /object  删除文件或目录
        """
        body = {"force": force, "unlink": unlink}
        body.update(_generate_src(file_id, is_dir))
        self._api("DELETE", "/object", json=body)

    def rename(self, file_id: str, new_name: str, is_dir: bool = False) -> None:
        """
        POST /object/rename  重命名
        """
        body = {"action": "rename", "src": _generate_src(file_id, is_dir), "new_name": new_name}
        self._api("POST", "/object/rename", json=body)

    def _copy(self, src_dir: str, file_id: str, dst_dir: str, is_dir: bool = False) -> None:
        """
        POST /object/copy  复制
        """
        body = {"src_dir": src_dir, "src": _generate_src(file_id, is_dir), "dst": dst_dir}
        self._api("POST", "/object/copy", json=body)

    def copy(self, file_path: str, dst_dir: str) -> None:
        """
        通过路径复制（内部先 get_id 拿 id 与类型）
        """
        fp = _revise_file_path(file_path)
        src_dir = fp[: fp.rfind("/")] or "/"
        src_id, ftype = self.get_id(fp, return_type=True)
        self._copy(src_dir, src_id, dst_dir, ftype == "dir")

    def _move(self, src_dir: str, file_id: str, dst_dir: str, is_dir: bool = False) -> None:
        """
        PATCH /object  移动
        """
        body = {"action": "move", "src_dir": src_dir, "src": _generate_src(file_id, is_dir), "dst": dst_dir}
        self._api("PATCH", "/object", json=body)

    def move(self, file_path: str, dst_dir: str) -> None:
        """
        通过路径移动（内部先 get_id 拿 id 与类型）
        """
        fp = _revise_file_path(file_path)
        src_dir = fp[: fp.rfind("/")] or "/"
        src_id, ftype = self.get_id(fp, return_type=True)
        self._move(src_dir, src_id, dst_dir, ftype == "dir")

    def create_dir(self, dir_path: str) -> None:
        """
        PUT /directory  新建目录
        """
        dp = _revise_file_path(dir_path)
        self._api("PUT", "/directory", json={"path": dp})

    # 兼容老命名
    mkdir = create_dir

    # -----------------------------
    # 上传（兼容官方多策略）
    # -----------------------------
    def upload_to_local(self, local_file: Path, sessionID: str, chunkSize: int, expires: int) -> None:
        with open(local_file, "rb") as f:
            block_id = 0
            while True:
                chunk = f.read(chunkSize)
                if not chunk:
                    break
                self._api(
                    "POST",
                    f"/file/upload/{sessionID}/{block_id}",
                    headers={
                        "Content-Length": str(len(chunk)),
                        "Content-Type": "application/octet-stream",
                    },
                    data=chunk,
                )
                block_id += 1

    def upload_to_onedrive(self, local_file: Path, sessionID: str, chunkSize: int, expires: int, uploadURLs: List[str]) -> None:
        upload_url = uploadURLs[0]
        size = local_file.stat().st_size
        with open(local_file, "rb") as f:
            for i in range(0, size, chunkSize):
                start, end = i, min(i + chunkSize, size) - 1
                requests.request(
                    "PUT",
                    upload_url,
                    headers={
                        "Content-Type": "application/octet-stream",
                        "Content-Range": f"bytes {start}-{end}/{size}",
                    },
                    data=f.read(chunkSize),
                )
        self._api("POST", f"/callback/onedrive/finish/{sessionID}", json={})

    def upload_to_oss(
        self,
        local_file: Path,
        sessionID: str,
        chunkSize: int,
        expires: int,
        uploadURLs: List[str],
        completeURL: str,
        **kwargs,
    ) -> None:
        upload_url = uploadURLs[0]
        size = local_file.stat().st_size
        with open(local_file, "rb") as f:
            for i in range(0, size, chunkSize):
                start, end = i, min(i + chunkSize, size) - 1
                requests.request(
                    "PUT",
                    upload_url,
                    headers={
                        "Content-Type": "application/octet-stream",
                        "Content-Range": f"bytes {start}-{end}/{size}",
                    },
                    data=f.read(chunkSize),
                )
        requests.request("POST", completeURL)

    def upload(
        self,
        file_path: str,
        local_file_path: str,
        policy_id: Optional[str] = None,
        policy_type: Optional[str] = None,
    ) -> None:
        """
        通用上传入口：
        - 先 PUT /file/upload 拿到 {sessionID, chunkSize, expires, policy_type, ...}
        - 再按策略分发到 upload_to_local / upload_to_onedrive / upload_to_oss
        """
        local_file = Path(local_file_path)
        if not local_file.is_file():
            raise FileNotFoundError(f"{local_file_path} is not a file")

        fp = _revise_file_path(file_path)
        dir_path = fp[: fp.rfind("/")] or "/"
        name = fp[fp.rfind("/") + 1 :]

        # 自动获取策略
        if not (policy_id and policy_type):
            policy = self.list(dir_path).get("policy", {})  # {id, type}
            policy_id, policy_type = policy.get("id"), policy.get("type")

        body = {
            "path": dir_path,
            "name": name,
            "size": local_file.stat().st_size,
            "last_modified": int(local_file.stat().st_mtime * 1000),
            "policy_id": policy_id,
            "mime_type": "",
        }

        init = self._api("PUT", "/file/upload", json=body) or {}
        ptype = policy_type or init.get("policy_type")

        if ptype == "local":
            self.upload_to_local(local_file=local_file, **init)
        elif ptype == "onedrive":
            self.upload_to_onedrive(local_file=local_file, **init)
        elif ptype == "oss":
            self.upload_to_oss(local_file=local_file, **init)
        else:
            raise ValueError(f"存储策略 {ptype!r} 暂不支持，请按需要实现。")
