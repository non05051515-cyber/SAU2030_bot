"""Railway entry point for the storefront and notification modes."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import os
from threading import Thread


class _HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.partition("?")[0] != "/health":
            self.send_error(404)
            return
        body = b"ok\n"
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, _format, *_args):
        return


def _start_health_server():
    port = int(os.getenv("PORT", "8080"))
    server = ThreadingHTTPServer(("0.0.0.0", port), _HealthHandler)
    server.daemon_threads = True
    Thread(target=server.serve_forever, name="railway-health", daemon=True).start()
    return server


if __name__ == "__main__":
    _start_health_server()
    if os.getenv("STOREFRONT_MODE") == "notifications":
        from notification_bot import main
        main()
    else:
        import bot
        bot.main()
