"""v4.5.1 proxy support: PROXY_URL (SOCKS5 / HTTP CONNECT) for site
fetching only. Local SOCKS5 + HTTP CONNECT proxy servers in front of a
local origin; target SSRF validation is patched like other local tests.
"""
import base64
import socket
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import bot


class OriginHandler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        body = b"<html>via-proxy-ok</html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        body = b"<html>login-ok</html>"
        self.send_response(200)
        self.send_header("Content-Type", "text/html")
        self.send_header("Set-Cookie", "session=abc; Path=/")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def _relay(a, b):
    try:
        while True:
            data = a.recv(65536)
            if not data:
                break
            b.sendall(data)
    except OSError:
        pass
    finally:
        for sock in (a, b):
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def _pipe(client, upstream):
    threading.Thread(target=_relay, args=(client, upstream), daemon=True).start()
    _relay(upstream, client)


class Socks5Server:
    """Minimal SOCKS5 proxy with optional username/password auth."""

    def __init__(self, username="", password=""):
        self.username, self.password = username, password
        self.seen_targets = []
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(50)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                client, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(client,),
                             daemon=True).start()

    @staticmethod
    def _exact(sock, n):
        data = b""
        while len(data) < n:
            chunk = sock.recv(n - len(data))
            if not chunk:
                raise ConnectionError("closed")
            data += chunk
        return data

    def _handle(self, client):
        try:
            ver, nmethods = self._exact(client, 2)
            methods = self._exact(client, nmethods)
            if self.username:
                assert 0x02 in methods
                client.sendall(b"\x05\x02")
                aver, ulen = self._exact(client, 2)
                user = self._exact(client, ulen).decode()
                plen = self._exact(client, 1)[0]
                password = self._exact(client, plen).decode()
                ok = user == self.username and password == self.password
                client.sendall(b"\x01" + (b"\x00" if ok else b"\x01"))
                if not ok:
                    client.close()
                    return
            else:
                client.sendall(b"\x05\x00")
            ver, cmd, _rsv, atyp = self._exact(client, 4)
            assert cmd == 1
            if atyp == 1:
                host = socket.inet_ntoa(self._exact(client, 4))
            elif atyp == 3:
                host = self._exact(client, self._exact(client, 1)[0]).decode()
            else:
                raise AssertionError(f"atyp {atyp}")
            port = int.from_bytes(self._exact(client, 2), "big")
            self.seen_targets.append((host, port))
            upstream = socket.create_connection((host, port), timeout=10)
            client.sendall(b"\x05\x00\x00\x01\x7f\x00\x00\x01\x00\x00")
            _pipe(client, upstream)
        except Exception:
            try:
                client.close()
            except OSError:
                pass


class HttpConnectServer:
    def __init__(self, username="", password=""):
        self.username, self.password = username, password
        self.seen_auth = []
        self.sock = socket.socket()
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(50)
        self.port = self.sock.getsockname()[1]
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self):
        while True:
            try:
                client, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._handle, args=(client,),
                             daemon=True).start()

    def _handle(self, client):
        try:
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = client.recv(4096)
                if not chunk:
                    return
                data += chunk
            head, _, rest = data.partition(b"\r\n\r\n")
            lines = head.decode("latin-1").split("\r\n")
            method, target, _ = lines[0].split(" ", 2)
            assert method == "CONNECT"
            auth = next((l.split(": ", 1)[1] for l in lines[1:]
                         if l.lower().startswith("proxy-authorization:")), "")
            self.seen_auth.append(auth)
            if self.username:
                expect = "Basic " + base64.b64encode(
                    f"{self.username}:{self.password}".encode()).decode()
                if auth != expect:
                    client.sendall(b"HTTP/1.1 407 Proxy Authentication "
                                   b"Required\r\nContent-Length: 0\r\n\r\n")
                    client.close()
                    return
            host, _, port = target.rpartition(":")
            upstream = socket.create_connection((host, int(port)), timeout=10)
            client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            if rest:
                upstream.sendall(rest)
            _pipe(client, upstream)
        except Exception:
            try:
                client.close()
            except OSError:
                pass


class ProxyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.origin = ThreadingHTTPServer(("127.0.0.1", 0), OriginHandler)
        cls.origin_port = cls.origin.server_address[1]
        threading.Thread(target=cls.origin.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.origin.shutdown()

    def setUp(self):
        bot.set_proxy_url("")
        self.addCleanup(bot.set_proxy_url, "")

    def url(self, path="/"):
        return f"http://127.0.0.1:{self.origin_port}{path}"

    def fetch(self):
        with patch.object(bot, "validate_public_url",
                          lambda u: bot.urllib.parse.urlparse(u)):
            return bot.fetch_url(self.url(), 0)

    def test_parse_and_mask(self):
        proxy = bot.parse_proxy_url("socks5://user:s3cret@127.0.0.1:1080")
        self.assertEqual((proxy.scheme, proxy.host, proxy.port),
                         ("socks5", "127.0.0.1", 1080))
        self.assertNotIn("s3cret", proxy.masked)
        self.assertIn("socks5h://", proxy.curl_url)
        self.assertIsNone(bot.parse_proxy_url(""))
        with self.assertRaises(bot.MirrorError):
            bot.parse_proxy_url("ftp://127.0.0.1:21")
        with self.assertRaises(bot.MirrorError):
            bot.parse_proxy_url("socks5://127.0.0.1")

    def test_fetch_via_socks5_no_auth(self):
        server = Socks5Server()
        bot.set_proxy_url(f"socks5://127.0.0.1:{server.port}")
        result = self.fetch()
        self.assertIn(b"via-proxy-ok", result.data)
        self.assertEqual(server.seen_targets,
                         [("127.0.0.1", self.origin_port)])

    def test_fetch_via_socks5_auth(self):
        server = Socks5Server("alice", "wonder")
        bot.set_proxy_url(f"socks5://alice:wonder@127.0.0.1:{server.port}")
        self.assertIn(b"via-proxy-ok", self.fetch().data)

    def test_socks5_wrong_password_rejected(self):
        server = Socks5Server("alice", "wonder")
        bot.set_proxy_url(f"socks5://alice:WRONG@127.0.0.1:{server.port}")
        with self.assertRaises(bot.MirrorError):
            self.fetch()

    def test_fetch_via_http_connect_auth(self):
        server = HttpConnectServer("bob", "builder")
        bot.set_proxy_url(f"http://bob:builder@127.0.0.1:{server.port}")
        self.assertIn(b"via-proxy-ok", self.fetch().data)
        self.assertTrue(server.seen_auth[0].startswith("Basic "))

    def test_login_via_socks5(self):
        server = Socks5Server()
        bot.set_proxy_url(f"socks5://127.0.0.1:{server.port}")
        jar = bot._SimpleCookieJar()
        with patch.object(bot, "validate_public_url",
                          lambda u: bot.urllib.parse.urlparse(u)):
            status, _loc, cookies, _ct, raw = bot._login_request(
                "POST", self.url("/login"), b"u=a&p=b", jar)
        self.assertEqual(status, 200)
        self.assertIn(b"login-ok", raw)
        self.assertTrue(any("session=abc" in c for c in cookies))

    def test_curl_proxy_in_config_not_argv(self):
        bot.set_proxy_url("socks5://user:s3cret@127.0.0.1:1080")
        captured = {}

        class Proc:
            returncode = 0
            stderr = b""

        def runner(args, capture_output=True, timeout=0):
            captured["args"] = args
            cfg = args[args.index("-K") + 1]
            with open(cfg, encoding="utf-8") as fh:
                captured["cfg"] = fh.read()
            header = args[args.index("-D") + 1]
            body = args[args.index("-o") + 1]
            with open(header, "w", encoding="utf-8") as fh:
                fh.write("HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n")
            with open(body, "wb") as fh:
                fh.write(b"<html>curl-ok</html>")
            return Proc()

        with patch.object(bot, "validate_public_url",
                          lambda u: bot.urllib.parse.urlparse(u)):
            result = bot._fetch_with_curl(self.url(), 0, runner=runner)
        self.assertIn(b"curl-ok", result.data)
        self.assertNotIn("s3cret", " ".join(captured["args"]))
        self.assertIn("socks5h://user:s3cret@127.0.0.1:1080",
                      captured["cfg"])

    def test_proxy_status_never_echoes_password(self):
        bot.set_proxy_url("http://user:s3cret@proxy.example.com:8080")
        status = bot.proxy_status_fa()
        self.assertIn("proxy.example.com:8080", status)
        self.assertNotIn("s3cret", status)
        bot.set_proxy_url("")
        self.assertIn("خاموشه", bot.proxy_status_fa())

    def test_config_from_env(self):
        with patch.dict(bot.os.environ,
                        {"PROXY_URL": "socks5://127.0.0.1:1080"}):
            config = bot.Config.from_env()
        self.assertEqual(config.proxy_url, "socks5://127.0.0.1:1080")

    def test_proxy_command_registered(self):
        self.assertIn("/proxy", bot.COMMANDS)
        self.assertIn("/proxy", bot.HELP_TEXT)


if __name__ == "__main__":
    unittest.main()
