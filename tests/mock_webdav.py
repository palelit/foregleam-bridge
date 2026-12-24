"""本地假 WebDAV（坚果云的最小子集）：Basic 认证、PROPFIND、MKCOL、PUT、GET。父目录不存在时 PUT 返回 409。
limited 不是 None 时模拟限流：所有请求回 429，limited 非空就作为 Retry-After 头。"""
import base64
import threading
from http.server import BaseHTTPRequestHandler

from weiming_bridge.transport import LanServer


class MockDav:
    def __init__(self, user="u@example.com", password="app-password"):
        self.user, self.password = user, password
        self.files, self.dirs, self.log = {}, {"/dav/"}, []
        self.limited = None
        dav = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def _auth(self):
                if dav.limited is not None:
                    self.send_response(429)
                    if dav.limited:
                        self.send_header("Retry-After", dav.limited)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return False
                want = "Basic " + base64.b64encode(f"{dav.user}:{dav.password}".encode()).decode()
                if self.headers.get("Authorization") != want:
                    self._reply(401)
                    return False
                return True

            def _reply(self, code, body=b""):
                self.send_response(code)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_PROPFIND(self):  # noqa: N802
                dav.log.append(("PROPFIND", self.path))
                if self._auth():
                    self._reply(207, b"<multistatus/>")

            def do_MKCOL(self):  # noqa: N802
                dav.log.append(("MKCOL", self.path))
                if self._auth():
                    dav.dirs.add(self.path if self.path.endswith("/") else self.path + "/")
                    self._reply(201)

            def do_PUT(self):  # noqa: N802
                dav.log.append(("PUT", self.path))
                body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if not self._auth():
                    return
                parent = self.path.rsplit("/", 1)[0] + "/"
                if parent not in dav.dirs:
                    self._reply(409)
                    return
                dav.files[self.path] = body
                self._reply(201)

            def do_GET(self):  # noqa: N802
                if self._auth():
                    if self.path in dav.files:
                        self._reply(200, dav.files[self.path])
                    else:
                        self._reply(404)

        self.server = LanServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.base = f"http://127.0.0.1:{self.port}/dav/"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def puts(self):
        return [x for x in self.log if x[0] == "PUT"]

    def close(self):
        self.server.shutdown()
        self.server.server_close()
