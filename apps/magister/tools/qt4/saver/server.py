import http.server
import socketserver
import time
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get("Authorization") != "Bearer tok":
            return self.send_error(401)
        name = self.path.strip("/")
        if name == "stall":             # some bytes, then silence
            self.send_response(200)
            self.send_header("Content-Length", "5000")
            self.end_headers()
            self.wfile.write(b"x" * 1000)
            self.wfile.flush()
            time.sleep(8)
            self.close_connection = True
            return
        if name == "cutchunk":          # chunked, and the connection ends before the last chunk
            self.protocol_version = "HTTP/1.1"
            self.send_response(200)
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            self.wfile.write(b"3e8\r\n" + b"x" * 1000 + b"\r\n")
            self.close_connection = True
            return
        if name in ("401", "413"):
            return self.send_error(int(name))
        body = {"big": b"x" * 3000000, "empty": b"", "cut": b"x" * 1000}[name]
        self.send_response(200)
        self.send_header("Content-Length", str(5000 if name == "cut" else len(body)))
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True
    def log_message(self, *a):
        pass
class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


Server(("127.0.0.1", 8099), H).serve_forever()
