"""Preview server for a project folder: http.server plus no-store, so Safari never shows stale CSS."""
import functools
import http.server
import os
import re
import socketserver
import sys
import urllib.parse

LAN = False


class Handler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def send_head(self):
        # Only answer to addresses, not names: a website can point its own name at this phone.
        host = re.sub(r":\d+$", "", self.headers.get("Host") or "").lower().strip("[]")
        ok = host in ("127.0.0.1", "localhost") or (LAN and (re.match(r"^[0-9.]+$|^[0-9a-f:]+$", host) or host.endswith(".local")))
        path = urllib.parse.unquote(self.path.split("?", 1)[0].split("#", 1)[0])
        if not ok:
            self.send_error(403, "Use the address shown in POCKET OS")
            return None
        if any(part.startswith(".") and part != ".well-known" for part in path.split("/")):
            self.send_error(404, "Hidden files are not served")
            return None
        return super().send_head()

    def log_message(self, fmt, *args):
        sys.stderr.write("%s  %s\n" % (self.log_date_time_string()[12:], fmt % args))
        sys.stderr.flush()


class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True


if __name__ == "__main__":
    folder, port, bind = sys.argv[1], int(sys.argv[2]), sys.argv[3]
    LAN = bind != "127.0.0.1"
    with Server((bind, port), functools.partial(Handler, directory=os.path.abspath(folder))) as s:
        print("Serving %s on %s port %d" % (folder, bind, port), flush=True)
        try:
            s.serve_forever()
        except KeyboardInterrupt:
            pass
