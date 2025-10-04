# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# app/__init__.py
"""FastAPI app factory for Cloudreve MCP Bridge."""
__author__ = "Love Cat"
__version__ = "0.1.0"

import logging
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from starlette.middleware.cors import CORSMiddleware

from app.routes import mcp as mcp_routes
from app.routes import base as base_routes
from app.routes import cache as cache_routes

from app.config import APP_TITLE, APP_VERSION
from app.logging_conf import configure_logging
from app.exceptions import (
    not_found_handler,
    method_not_allowed_handler,
    validation_exception_handler,
)
from app.lifecycles import on_startup
from app.routes import mcp as mcp_routes
from app.routes import base as base_routes

logger = logging.getLogger("app")


def create_app() -> FastAPI:
    """Create and configure FastAPI application."""
    # Logging
    configure_logging()

    app = FastAPI(
        title=APP_TITLE,
        version=APP_VERSION,
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
    )

    # CORS（如需收紧可改 allow_origins）
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["*"],
        max_age=600,
    )

    # Request logging middleware
    try:
        from app.middleware.request_logger import RequestLoggerMiddleware
        app.add_middleware(RequestLoggerMiddleware)
    except Exception as e:  # pragma: no cover
        logger.warning("request_logger middleware not enabled: %s", e)

    # Exception handlers
    app.add_exception_handler(404, not_found_handler)
    app.add_exception_handler(405, method_not_allowed_handler)
    app.add_exception_handler(RequestValidationError, validation_exception_handler)

    # Lifecycle
    @app.on_event("startup")
    async def _startup() -> None:
        await on_startup(app)

    # Routes —— 重要：先注册 MCP，再注册基础路由，确保 /sse 命中 MCP 实现
    app.include_router(mcp_routes.router)    # /sse /mcp/message /mcp/config
    app.include_router(cache_routes.router)  # /cache/file/...
    app.include_router(base_routes.router)   # / /healthz /sse/debug

    # 调试：打印所有路由并检测是否存在多个 GET /sse
    try:
        sse_count = 0
        for r in app.router.routes:
            path = getattr(r, "path", None)
            methods = getattr(r, "methods", None)
            logger.info("route -> methods=%s path=%s", methods, path)
            if path == "/sse" and methods and "GET" in methods:
                sse_count += 1
        if sse_count > 1:
            logger.warning("Detected %d GET /sse routes. Make sure ONLY MCP's /sse remains.", sse_count)
    except Exception:
        pass

    return app
