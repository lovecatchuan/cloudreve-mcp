# SPDX-FileCopyrightText: 2025 2025 Love Cat
#
# SPDX-License-Identifier: Apache-2.0

# server.py
import logging
import uvicorn
from app import create_app
from app.config import load_config, get_server_bind

logger = logging.getLogger("server")

app = create_app()

if __name__ == "__main__":
    cfg = load_config()
    host, port = get_server_bind(cfg)
    logger.info("Starting Uvicorn at %s:%d", host, port)
    uvicorn.run(
        "server:app",
        host=host,
        port=port,
        reload=False,
        access_log=True,
        log_level="debug",
        proxy_headers=True,
        forwarded_allow_ips="*",
        timeout_keep_alive=1,
        timeout_graceful_shutdown=2,
    )
