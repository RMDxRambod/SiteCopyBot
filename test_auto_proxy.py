"""v4.5.2 auto free-proxy pool: seeds first, list parse, parallel test,
rotation, socks4, login-credential guard. Mocked lists/testers + local
SOCKS4 server."""
import socket
import threading
import unittest
from unittest.mock import patch

import bot


class AutoProxyBase(unittest.TestCase):
    def setUp(self):
        bot.set_proxy_url("")
        bot.set_auto_proxy_mode("on-block")
        bot.clear_auto_proxy()
        bot._AUTO_PROXY_CACHE.clear()

    def tearDown(self):
        bot.set_proxy_url("")
        bot.set_auto_proxy_mode("on-block")
        bot.clear_auto_proxy()
        bot._AUTO_PROXY_CACHE.clear()


class TestParseAndSeeds(AutoProxyBase):
    def test_parse_candidates(self):
        text = "1.2.3.4:1080\n# comment\nbad\n5.6.7.8:99999\n1.2.3.4:1080\n"
        out = bot._parse_proxy_candidates(text)
        self.assertEqual([(c.host, c.port) for c in out], [("1.2.3.4", 1080)])

    def test_seeds_tested_first(self):
        seen = []
        def tester(cfg, host, port):
            seen.append(cfg.host)
            return 0.01 if cfg.host == "176.36.238.210" else None
        found = bot.find_auto_proxies(
            "example.com", 443,
            list_fetcher=lambda url: "9.9.9.9:1080\n", tester=tester)
        self.assertEqual(found[0].host, "176.36.238.210")
        self.assertIn("9.9.9.9", seen)

    def test_mode_parse(self):
        self.assertEqual(bot.parse_auto_proxy_mode("1"), "always")
        self.assertEqual(bot.parse_auto_proxy_mode("0"), "off")
        self.assertEqual(bot.parse_auto_proxy_mode(""), "on-block")


class TestActivationRotation(AutoProxyBase):
    def _finder(self, *a, **k):
        return [bot.parse_proxy_url("socks5://1.1.1.1:1080"),
                bot.parse_proxy_url("socks5://2.2.2.2:1080")]

    def test_activate_and_rotate(self):
        cfg = bot.activate_auto_proxy("example.com", finder=self._finder)
        self.assertEqual(cfg.host, "1.1.1.1")
        self.assertEqual(bot.get_proxy().host, "1.1.1.1")
        nxt = bot.rotate_auto_proxy()
        self.assertEqual(nxt.host, "2.2.2.2")
        self.assertIn("2.2.2.2", bot.proxy_status_fa())

    def test_manual_wins_and_off(self):
        bot.set_proxy_url("socks5://127.0.0.1:1080")
        self.assertIsNone(bot.activate_auto_proxy("example.com", finder=self._finder))
        bot.set_proxy_url("")
        bot.set_auto_proxy_mode("off")
        self.assertIsNone(bot.activate_auto_proxy("example.com", finder=self._finder))

    def test_initial_refused_activates(self):
        calls = []
        def fetch(url, max_bytes):
            calls.append(bot.get_proxy())
            if len(calls) == 1:
                raise bot.MirrorError("اتصال رد شد Connection refused")
            return "ok"
        cfg = bot.Config(token="x", auto_proxy="on-block")
        with patch.object(bot, "find_auto_proxies", self._finder):
            out = bot._fetch_initial_with_retry(fetch, "https://example.com/", cfg)
        self.assertEqual(out, "ok")
        self.assertIsNotNone(calls[1])


class TestCredentialGuard(AutoProxyBase):
    def test_cookie_bypasses_auto(self):
        bot.activate_auto_proxy("example.com", finder=lambda *a, **k: [
            bot.parse_proxy_url("socks5://1.1.1.1:1080")])
        seen = []
        def once(url, max_bytes, cookie_header="", auth_header=""):
            seen.append(bot.get_proxy())
            return bot.FetchResult(url, "text/html", "utf-8", b"ok")
        with patch.object(bot, "_fetch_url_once", once):
            bot.fetch_url("https://example.com/", 1000, cookie_header="s=1")
            bot.fetch_url("https://example.com/", 1000)
        self.assertIsNone(seen[0])       # credentials: direct, never free proxy
        self.assertIsNotNone(seen[1])    # public fetch may use it


class TestSocks4(AutoProxyBase):
    def test_socks4a_handshake(self):
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen(1)
        port = server.getsockname()[1]
        received = []
        def serve():
            conn, _ = server.accept()
            data = conn.recv(1024)
            received.append(data)
            conn.sendall(b"\x00\x5a" + b"\x00" * 6)
            conn.close()
            server.close()
        threading.Thread(target=serve, daemon=True).start()
        cfg = bot.parse_proxy_url(f"socks4://127.0.0.1:{port}")
        self.assertEqual(cfg.curl_url, f"socks4a://127.0.0.1:{port}")
        sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        bot._socks4_connect(sock, cfg, "example.com", 443)
        sock.close()
        self.assertIn(b"example.com", received[0])


if __name__ == "__main__":
    unittest.main()
