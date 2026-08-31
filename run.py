"""uvicorn 启动入口。

用法::

    python run.py

以 127.0.0.1:8000 启动六爻占卜应用，并在启动时自动建表（lifespan）。
"""
from __future__ import annotations

import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host="127.0.0.1",
        port=8000,
        reload=False,
        log_level="info",
    )
