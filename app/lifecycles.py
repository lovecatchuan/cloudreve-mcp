# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# app/lifecycles.py
import logging
import asyncio
from fastapi import FastAPI
from app.config import load_config
from app.session import SessionManager
from app.services.cache import CacheManager
from pathlib import Path
from app.config import load_config, get_download_root


logger = logging.getLogger("app.lifecycle")

async def on_startup(app: FastAPI):
    # 1) 读配置
    app.state.config = load_config()
    logger.info("config.yaml loaded (server=%s).", app.state.config.get("server", {}))

    # 2 新增：确保下载根目录存在
    try:
        droot = get_download_root(app.state.config)
        Path(droot).mkdir(parents=True, exist_ok=True)
        app.state.download_root = droot
        logger.info("download_root=%s is ready.", droot)
    except Exception:
        logger.exception("prepare download_root failed")
        app.state.download_root = None


    # 3) 初始化多租户会话与缓存
    app.state.session_mgr = SessionManager(app.state.config)
    app.state.cache_mgr = CacheManager(app.state.config)

    # 4) 启动定时清理任务（每 10 分钟扫一次）
    async def _sweeper():
        while True:
            try:
                n = app.state.cache_mgr.sweep()
                if n:
                    logger.info("[cache] swept %d expired files", n)
                app.state.session_mgr.reap(idle_seconds=3600)
            except Exception as e:
                logger.warning("[cache] sweep error: %s", e)
            await asyncio.sleep(600)

    app.state._sweep_task = asyncio.create_task(_sweeper())
