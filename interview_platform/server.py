"""Server construction and process life-cycle only."""

from __future__ import annotations

import threading
import webbrowser
from http.server import ThreadingHTTPServer

from .config import DATA_DIR, HOST, PORT
from .diagnostics import runtime_log
from .http_handler import AppHandler


def create_server(host=HOST, port=PORT, handler=AppHandler, server_class=ThreadingHTTPServer):
    """Create, but do not start, the local threaded HTTP server."""
    server = server_class((host, port), handler)
    server.daemon_threads = True
    return server


def run(
    host=HOST,
    port=PORT,
    handler=AppHandler,
    server_class=ThreadingHTTPServer,
    open_browser=True,
):
    """Run the local web process until interrupted."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    address = f"http://{host}:{port}"
    server = create_server(host, port, handler, server_class)
    runtime_log("SERVER_START", detail=address)
    print(f"AI语音研究访谈平台已启动：{address}")
    print("关闭此窗口可停止网页服务。")
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(address)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        runtime_log("SERVER_STOP")
