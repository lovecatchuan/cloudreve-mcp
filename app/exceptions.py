# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# app/exceptions.py
import logging
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

logger = logging.getLogger("app.exceptions")

async def not_found_handler(request: Request, exc):
    logger.warning("未匹配路由 404: %s %s", request.method, request.url)
    return JSONResponse({"detail": "Not Found"}, status_code=404)

async def method_not_allowed_handler(request: Request, exc):
    logger.warning("方法不允许 405: %s %s", request.method, request.url)
    return JSONResponse({"detail": "Method Not Allowed"}, status_code=405)

async def validation_exception_handler(request: Request, exc: RequestValidationError):
    logger.warning("请求体验证失败 422: %s %s errors=%s", request.method, request.url, exc.errors())
    return JSONResponse({"detail": exc.errors()}, status_code=422)
