"""Security Lab, Investigations and Learning Lab. Everything here is offline: small servers on 127.0.0.1."""
import base64
import glob
import hashlib
import hmac
import io
import json
import os
import re
import socket
import struct
import tempfile
import threading
import time
import unittest
import zipfile
import zlib

from harness import P, T, call, get, post
from pocketd import cases, learn, security as sec
from pocketd.web import ApiError

# A throwaway certificate and key, made for this test only. They protect nothing.
CERT = """-----BEGIN CERTIFICATE-----
MIIBxDCCAWugAwIBAgIEEjSrzTAKBggqhkjOPQQDAjA/MQswCQYDVQQGEwJVUzEc
MBoGA1UECgwTUE9DS0VUIE9TIHNlbGYtdGVzdDESMBAGA1UEAwwJbG9jYWxob3N0
MCAXDTIwMDEwMTAwMDAwMFoYDzIwNTAwMTAxMDAwMDAwWjA/MQswCQYDVQQGEwJV
UzEcMBoGA1UECgwTUE9DS0VUIE9TIHNlbGYtdGVzdDESMBAGA1UEAwwJbG9jYWxo
b3N0MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAELQ6ReFii8dEpsaEaBjBEL1rt
iqvBkrhfkIG3hBs8OnktSqZNtbwtUPbcLBNzpR4EluEi4qGw6NgU66kw6zlv66NT
MFEwKQYDVR0RBCIwIIIJbG9jYWxob3N0gg0qLnBvY2tldC50ZXN0hwR/AAABMA8G
A1UdEwEB/wQFMAMBAf8wEwYDVR0lBAwwCgYIKwYBBQUHAwEwCgYIKoZIzj0EAwID
RwAwRAIgOULIG6mB8/ishZNXVuWNUBkov6ZYM3ec7f6AEZrL8GMCIFJSD88bXoxc
riFZXqpuZAm5JTJO4/ooHNw6WCJDmXka
-----END CERTIFICATE-----
"""
KEY = """-----BEGIN PRIVATE KEY-----
MIGHAgEAMBMGByqGSM49AgEGCCqGSM49AwEHBG0wawIBAQQgbSag/QBYcComUj6u
guLVnxdDVb6bWZ8Q2WBA4UxI2lyhRANCAAQtDpF4WKLx0SmxoRoGMEQvWu2Kq8GS
uF+QgbeEGzw6eS1Kpk21vC1Q9twsE3OlHgSW4SLiobDo2BTrqTDrOW/r
-----END PRIVATE KEY-----
"""
OLD_CERT = """-----BEGIN CERTIFICATE-----
MIICOzCCAaSgAwIBAgIEEjSrzTANBgkqhkiG9w0BAQsFADBBMQswCQYDVQQGEwJV
UzEcMBoGA1UECgwTUE9DS0VUIE9TIHNlbGYtdGVzdDEUMBIGA1UEAwwLb2xkLmV4
YW1wbGUwHhcNMTkwMTAxMDAwMDAwWhcNMjAwMTAxMDAwMDAwWjBBMQswCQYDVQQG
EwJVUzEcMBoGA1UECgwTUE9DS0VUIE9TIHNlbGYtdGVzdDEUMBIGA1UEAwwLb2xk
LmV4YW1wbGUwgZ8wDQYJKoZIhvcNAQEBBQADgY0AMIGJAoGBAKv0sWE7ScH6MSlw
84Kyc2kp7rJimOX6MX/fiZYAmYef1pfAkqXLcPjX9/OJhVHowHQ33ZlA2zEfZN2a
yidob6nY42C+l7H5y2QYexM/dg5/vaLzMXZHn5zXMofbKGlLaeIlEEuMHDv6q8Jq
k9I9QnEfCF3AS4aJV9YZ4ieS/4vpAgMBAAGjQDA+MBYGA1UdEQQPMA2CC29sZC5l
eGFtcGxlMA8GA1UdEwEB/wQFMAMBAf8wEwYDVR0lBAwwCgYIKwYBBQUHAwEwDQYJ
KoZIhvcNAQELBQADgYEAn7hKJnWQaHbDqNrekVBBNK6/dc+nygi+oceE2OzGkEHp
t3cDdHATz3G8mZqE0D27RniDmrURKghUycV0I8/avyNMoTz70nazzx2+Y1HGoZYy
RW+MmormFgr8BBzO+MQ/eOdvy6JJClKPcv8tCDQ9nH825tjfmeaToGGU/k3AkmY=
-----END CERTIFICATE-----"""
try:
    import ssl
except ImportError:
    ssl = None


def name(n):
    return b"".join(bytes([len(x)]) + x.encode() for x in n.split(".")) + b"\0"


def rr(kind, data, ttl=300, owner=b"\xc0\x0c"):
    return owner + struct.pack("!HHIH", kind, 1, ttl, len(data)) + data


ZONE = {
    1: [rr(5, name("web.pocket.test")), rr(1, bytes([192, 0, 2, 7]), owner=name("web.pocket.test"))],
    28: [rr(28, bytes.fromhex("20010db8" + "0" * 23 + "1"))],
    15: [rr(15, b"\0\x0a" + b"\4mail\xc0\x0c")],
    16: [rr(16, b"\x0bv=spf1 -all" + b"\x03<b>")],
    2: [rr(2, b"\3ns1\xc0\x0c")],
    6: [rr(6, b"\3ns1\xc0\x0c" + b"\4root\xc0\x0c" + struct.pack("!5I", 5, 60, 61, 62, 63))],
    12: [rr(12, name("host.pocket.test"))],
    257: [rr(257, b"\0\x05issueca.example")],
}


class Dns:
    """Answers over UDP and TCP on one port. The name chooses the behaviour."""

    def __init__(self):
        for _ in range(20):
            self.u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.u.bind(("127.0.0.1", 0))
            self.port = self.u.getsockname()[1]
            self.t = socket.socket()
            self.t.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                self.t.bind(("127.0.0.1", self.port))
                break
            except OSError:
                self.u.close()
                self.t.close()
        self.t.listen(5)
        for f in (self.udp, self.tcp):
            threading.Thread(target=f, daemon=True).start()

    def answer(self, q, tcp):
        qid, end = q[:2], q.index(b"\0", 12) + 5
        ask, kind = q[12:end], struct.unpack("!H", q[end - 4:end - 2])[0]
        first = q[13:13 + q[12]].decode()
        flags, rrs = 0x8180, ZONE.get(kind, [])
        if first == "missing":
            flags, rrs = 0x8183, []
        if first == "big":
            if not tcp:
                return qid + struct.pack("!5H", 0x8380, 1, 0, 0, 0) + ask
            rrs = [rr(16, bytes([200]) + b"x" * 200) for _ in range(10)]
        if first == "loop":
            rrs = [rr(5, b"\xc0" + bytes([end + 12]))]         # a name that points at itself
        if first == "lies":
            rrs = [b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, 60, 4000) + b"\1\2"]
        return qid + struct.pack("!5H", flags, 1, len(rrs), 0, 0) + ask + b"".join(rrs)

    def udp(self):
        while True:
            try:
                q, who = self.u.recvfrom(2048)
            except OSError:
                return
            if b"\6forged" in q:       # a wrong id first, the honest answer after it
                self.u.sendto(b"\0\0" + self.answer(q, False)[2:] if q[:2] != b"\0\0" else b"\1\1", who)
            if b"\6silent" not in q:
                self.u.sendto(self.answer(q, False), who)

    def tcp(self):
        while True:
            try:
                c, _ = self.t.accept()
            except OSError:
                return
            with c:
                n = struct.unpack("!H", c.recv(2))[0]
                a = self.answer(c.recv(n), True)
                c.sendall(struct.pack("!H", len(a)) + a[:50])
                time.sleep(0.05)
                c.sendall(a[50:])

    def close(self):
        self.u.close()
        self.t.close()


class Web:
    """A tiny HTTP server with fixed answers, optionally over TLS."""

    def __init__(self, pages, ctx=None):
        self.s = socket.socket()
        self.s.bind(("127.0.0.1", 0))
        self.s.listen(8)
        self.port, self.pages, self.ctx, self.seen = self.s.getsockname()[1], pages, ctx, []
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            try:
                c, _ = self.s.accept()
            except OSError:
                return
            threading.Thread(target=self.one, args=(c,), daemon=True).start()

    def one(self, c):
        try:
            c.settimeout(10)
            if self.ctx:
                c = self.ctx.wrap_socket(c, server_side=True)
            q = b""
            while b"\r\n\r\n" not in q:
                d = c.recv(4096)
                if not d or d[:1] == b"\x16":        # a TLS greeting on a plain port
                    return
                q += d
            self.seen.append(q)
            page = self.pages.get(q.split(b" ")[1].decode(), b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")
            c.sendall(page.replace(b"PORT", str(self.port).encode()))
            time.sleep(0.05)
        except OSError:
            pass
        finally:
            c.close()

    def close(self):
        self.s.close()


class T_network(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dns = Dns()
        cls.at = "127.0.0.1:%d" % cls.dns.port

    @classmethod
    def tearDownClass(cls):
        cls.dns.close()

    def ask(self, n, t):
        return post("/api/sec/dns", name=n, type=t, server=self.at)

    def test_dns_record_types(self):
        code, r = self.ask("Www.Pocket.Test", "A")
        self.assertEqual((code, r["status"], r["via"], [a["value"] for a in r["answers"]]), (200, "NOERROR", "UDP", ["web.pocket.test", "192.0.2.7"]))
        want = {"AAAA": "2001:db8::1", "MX": "10 mail.www.pocket.test", "TXT": "v=spf1 -all<b>", "NS": "ns1.www.pocket.test", "CAA": "0 issue ca.example",
                "SOA": "ns1.www.pocket.test root.www.pocket.test serial 5 refresh 60 retry 61 expire 62 minimum 63"}
        for t, v in want.items():
            self.assertEqual([a["value"] for a in self.ask("www.pocket.test", t)[1]["answers"]], [v], t)
        self.assertEqual(self.ask("192.0.2.7", "PTR")[1]["name"], "7.2.0.192.in-addr.arpa")
        self.assertEqual(self.ask("192.0.2.7", "A")[1]["error"], "need_ptr")
        self.assertEqual(self.ask("missing.pocket.test", "A")[1]["status"], "NXDOMAIN")

    def test_dns_hostile_answers(self):
        r = self.ask("big.pocket.test", "TXT")[1]
        self.assertTrue(r["via"].startswith("TCP"))
        self.assertEqual(len(r["answers"]), 10)
        self.assertEqual(self.ask("forged.pocket.test", "A")[1]["answers"][-1]["value"], "192.0.2.7")
        for n in ("loop", "lies"):
            r = self.ask(n + ".pocket.test", "A")[1]
            self.assertTrue(r["damaged"], n)
            self.assertEqual(r["answers"], [])

    def test_dns_parser_never_loops_or_crashes(self):
        with self.assertRaises(sec.BadPacket):
            sec.dns_name(b"\xc0\x00", 0)
        with self.assertRaises(sec.BadPacket):
            sec.dns_name(b"\1a\xc0\x03\1b\xc0\x00", 4)      # forwards pointer, then back
        with self.assertRaises(sec.BadPacket):
            sec.dns_name((b"\x3f" + b"a" * 63) * 5 + b"\0", 0)
        self.assertEqual(sec.dns_name(b"\3a.b\0", 0)[0], "a\\046b")
        good = struct.pack("!6H", 1, 0x8180, 1, 1, 0, 0) + name("a.test") + struct.pack("!2H", 6, 1) + ZONE[6][0]
        for i in range(len(good)):
            for bad in (good[:i], good[:i] + b"\xff" + good[i + 1:]):
                try:
                    sec.dns_parse(bad, 1)
                except sec.BadPacket:
                    pass

    def test_hosts_and_ports_are_limited(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(16)
        port = s.getsockname()[1]
        closed = socket.socket()
        closed.bind(("127.0.0.1", 0))
        code, r = post("/api/sec/ports", host="127.0.0.1", ports="%d %d" % (port, closed.getsockname()[1]))
        self.assertEqual({i["port"]: i["state"] for i in r["items"]}, {port: "open", closed.getsockname()[1]: "refused"})
        r = post("/api/sec/connect", host="localhost", port=port)[1]
        self.assertTrue(r["ok"] and r["average"] >= 0)
        self.assertFalse(post("/api/sec/connect", host="127.0.0.1", port=closed.getsockname()[1])[1]["ok"])
        s.close()
        closed.close()
        for host in ("192.168.1.0/24", "192.168.1.1-20", "a.example,b.example", "*.example.com", "", "300.1.1.1", "a b"):
            self.assertEqual(post("/api/sec/ports", host=host, ports="80")[0], 400, host)
        for ports in ("1-1000", "0", "70000", "", " ".join(map(str, range(1, 22)))):
            self.assertEqual(post("/api/sec/ports", host="127.0.0.1", ports=ports)[0], 400, ports)
        code, r = post("/api/sec/ports", host="1.1.1.1", ports="80")
        self.assertEqual((code, r["error"]), (403, "confirm_own"))          # refused before any connection
        log = get("/api/sec/activity")[1]["items"]
        self.assertIn("127.0.0.1", [i["target"] for i in log if i["tool"] == "Port check"][0])
        self.assertEqual(post("/api/sec/activity/clear")[0], 400)

    def test_addresses_and_scopes(self):
        r = get("/api/sec/addresses")[1]
        self.assertTrue(r["missing"] and isinstance(r["items"], list))
        self.assertEqual([sec.scope(a) for a in ("127.0.0.1", "10.0.0.1", "::ffff:192.168.0.1", "100.64.3.3", "8.8.8.8", "fe80::1", "224.0.0.1")],
                         ["this device", "private network", "private network", "private network", "public", "link-local", "multicast"])

    def test_headers_and_redirects(self):
        ok = (b"HTTP/1.1 200 OK\r\nServer: thing/1.2.3\r\nContent-Security-Policy: default-src 'self' 'unsafe-inline'\r\nX-Content-Type-Options: nosniff\r\n"
              b"Set-Cookie: sid=1; HttpOnly\r\nX-Html: <script>x</script>\r\nContent-Length: 2\r\n\r\nhi")
        go = lambda to: b"HTTP/1.1 302 Found\r\nLocation: " + to + b"\r\nContent-Length: 0\r\n\r\n"  # noqa: E731
        w = Web({"/": ok, "/a": go(b"/b"), "/b": go(b"http://127.0.0.1:PORT/"), "/loop": go(b"/loop"), "/file": go(b"file:///etc/passwd"), "/bad": b"nonsense\r\n\r\n"})
        base = "http://127.0.0.1:%d" % w.port
        r = post("/api/sec/headers", url=base + "/a")[1]
        self.assertEqual([h["status"] for h in r.get("hops", [r])], [302, 302, 200], r)
        rev = {x["name"]: x["state"] for x in r["review"]}
        self.assertEqual((rev["Content-Security-Policy"], rev["X-Content-Type-Options"], rev["X-Frame-Options"], rev["Cookie sid"], rev["Server"]), ("weak", "good", "missing", "weak", "info"))
        self.assertIn("circle", post("/api/sec/headers", url=base + "/loop")[1]["stopped"])
        self.assertIn("not a web address", post("/api/sec/headers", url=base + "/file")[1]["stopped"])
        self.assertEqual(post("/api/sec/headers", url=base + "/bad")[0], 502)
        for u in ("file:///etc/passwd", "ftp://127.0.0.1/", "http://user:pw@127.0.0.1/", "http://127.0.0.1/a b"):
            self.assertEqual(post("/api/sec/headers", url=u)[0], 400, u)
        self.assertFalse(any(b"Cookie" in q or T["key"].encode() in q for q in w.seen))
        with self.assertRaises(ApiError) as e:       # after a public page, a redirect into the home network is refused
            sec.fetch(base + "/", public_only=True)
        self.assertEqual(e.exception.code, "private_target")
        w.close()

    def test_header_review_details(self):
        def state(url, *pairs):
            return {x["name"]: x["state"] for x in sec.review_headers(url, pairs)}
        r = state("https://x.test/", ("strict-transport-security", "max-age=63072000"), ("content-security-policy", "script-src 'nonce-a' 'unsafe-inline'; frame-ancestors 'none'"), ("set-cookie", "a=b; Secure; HttpOnly; SameSite=Lax"))
        self.assertEqual((r["Strict-Transport-Security"], r["Content-Security-Policy"], r["X-Frame-Options"], r["Cookie a"]), ("good",) * 4)
        self.assertEqual(state("https://x.test/", ("strict-transport-security", "max-age=60"))["Strict-Transport-Security"], "weak")
        for bad in ("*", "https:", "'self' *"):
            self.assertEqual(state("https://x.test/", ("x-frame-options", "deny"), ("content-security-policy", "script-src 'self'; frame-ancestors " + bad))["X-Frame-Options"], "weak")
        self.assertEqual(state("https://x.test/", ("content-security-policy", "img-src 'self'"))["Content-Security-Policy"], "weak")

    def test_slow_servers_are_cut_off(self):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(1)

        def drip():
            c, _ = s.accept()
            try:
                c.sendall(b"HTTP/1.1 200 OK\r\n")
                for i in range(200):
                    c.sendall(b"X-%d: y\r\n" % i)
                    time.sleep(0.2)
            except OSError:
                pass
            c.close()
        threading.Thread(target=drip, daemon=True).start()
        t = time.monotonic()
        with self.assertRaises(ApiError):
            sec.fetch("http://127.0.0.1:%d/" % s.getsockname()[1], timeout=1)
        self.assertLess(time.monotonic() - t, 12)
        s.close()

    def test_one_attempt_is_counted_once(self):
        def go(rows):
            return {x["id"]: x for x in sec.analyse_log("\n".join("Mar  7 10:%02d:00 host sshd[%d]: %s" % (i, p, m) for i, (p, m) in enumerate(rows)), year=2026)["findings"]}
        three = lambda p: [(p, "Invalid user bob from 192.0.2.5 port 1"), (p, "pam_unix(sshd:auth): authentication failure; logname= uid=0 rhost=192.0.2.5"), (p, "Failed password for invalid user bob from 192.0.2.5 port 1 ssh2")]      # noqa: E731
        f = go(three(1) + three(2) + three(3) + [(4, "Accepted password for bob from 192.0.2.5 port 1 ssh2")])
        self.assertEqual(f["failed"]["count"], 3)
        self.assertNotIn("breach", f)
        self.assertNotIn("guessing", go(three(1) + three(2) + three(3) + three(4)))
        f = go([(1, "Failed password for root from 192.0.2.5 port 1 ssh2"), (1, "message repeated 40 times: [ Failed password for root from 192.0.2.5 port 1 ssh2]")])
        self.assertEqual((f["failed"]["count"], f["guessing"]["ips"]), (41, [["192.0.2.5", 41]]))
        self.assertEqual(go([(9, "Invalid user x from 192.0.2.5 port 1")])["failed"]["count"], 1)

    def test_the_sample_log_of_the_project_template_is_understood(self):
        from pocketd import templates
        r = sec.analyse_log(templates.AUTH_LOG, year=2026)
        self.assertEqual((r["format"], r["parsed"]), ("System log", r["lines"]))
        self.assertTrue(r["findings"])
        self.assertIsNone(sec.parse_line("2026-03-02 08:01:12 ERROR: it broke", 2026), "an app's own log is not a system log")

    def test_whois_answers_in_other_styles(self):
        old = sec.whois
        try:
            for text, want in (("Domain: google.test\nStatus: connect\n", (False, True)), ("[Domain Name] X.TEST\n[Registrant] Someone\n", (False, True)),
                               ("Domain: x.test\nStatus: free\n", (False, False)), ("% note\n" * 30 + "No match!!\n", (False, False)), ("Domain: x.test\nRegistrar: Y\n", (True, False))):
                sec.whois = lambda server, name: "refer: 192.0.2.1\n" if server == "whois.iana.org" else text
                look, sec.lookup, sc, sec.scope = sec.lookup, lambda *a: ["9.9.9.9"], sec.scope, lambda ip: "public"
                try:
                    r = sec.whois_lookup("x.test")
                finally:
                    sec.lookup, sec.scope = look, sc
                self.assertEqual((r["found"], r["unsure"]), want, text)
        finally:
            sec.whois = old

    def test_rdap_and_whois_parsing(self):
        d = {"ldhName": "EXAMPLE.TEST", "status": ["active"], "events": [{"eventAction": "registration", "eventDate": "1995-08-14T04:00:00Z"}, 5], "nameservers": [{"ldhName": "A.NS.TEST"}, None],
             "secureDNS": {"delegationSigned": True}, "entities": [{"roles": ["registrar"], "vcardArray": ["vcard", [["version", {}, "text", "4.0"], ["fn", {}, "text", "Test Registrar"]]],
                                                                   "entities": [{"roles": ["abuse"], "vcardArray": ["vcard", [["email", {}, "text", "abuse@reg.test"]]]}]}]}
        r = sec.rdap_parse(d)
        self.assertEqual((r["domain"], r["registrar"], r["abuse"], r["nameservers"], r["events"]["registration"], r["dnssec"]), ("example.test", "Test Registrar", "abuse@reg.test", ["a.ns.test"], "1995-08-14T04:00:00Z", True))
        for junk in ({}, {"entities": 5, "events": "x", "status": {"a": 1}, "nameservers": [1]}, {"entities": [{"roles": "registrar", "vcardArray": [1, 2]}]}):
            sec.rdap_parse(junk)
        text = "% note\n   Domain Name: EXAMPLE.TEST\n   Registrar: Test Registrar\n   Creation Date: 1995-08-14\n   Registry Expiry Date: 2030-08-13\n   Name Server: A.NS.TEST\n   Name Server: B.NS.TEST\n   Domain Status: ok https://icann.org\n   DNSSEC: unsigned\n"
        r = sec.whois_parse(text)
        self.assertEqual((r["registrar"], r["events"], r["nameservers"], r["status"], r["dnssec"]), ("Test Registrar", {"registration": "1995-08-14", "expiration": "2030-08-13"}, ["a.ns.test", "b.ns.test"], ["ok"], False))
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        s.listen(1)

        def serve():
            c, _ = s.accept()
            q = c.recv(100)
            c.sendall(b"asked " + q + b"x" * 100000)
            c.close()
        threading.Thread(target=serve, daemon=True).start()
        got = sec.whois("127.0.0.1", "example.test", s.getsockname()[1])
        self.assertTrue(got.startswith("asked example.test\r\n") and len(got) == 65536)
        s.close()

    def test_certificates_are_read(self):
        code, r = post("/api/sec/cert", pem="text before\n" + CERT)
        c = r["cert"]
        self.assertEqual((code, dict(c["subject"])["CN"], c["sans"], c["key"], c["signature"], c["serial"], c["ca"], c["usage"]),
                         (200, "localhost", ["localhost", "*.pocket.test", "127.0.0.1"], {"type": "EC", "bits": None, "curve": "P-256"}, "SHA-256 with ECDSA", "1234abcd", True, ["web server"]))
        self.assertEqual(c["sha256"], "e1a565977b4de251036f211d5a0b5b178990b6416ebd7ac9448eab226d34d15f")
        self.assertEqual((c["from"], c["to"]), (1577836800, 2524608000))
        self.assertTrue(sec.cert_covers(c, "a.pocket.test") and sec.cert_covers(c, "127.0.0.1") and not sec.cert_covers(c, "a.b.pocket.test") and not sec.cert_covers(c, "evil.test"))
        old = post("/api/sec/cert", pem=OLD_CERT)[1]["cert"]
        self.assertEqual(old["key"]["bits"], 1024)
        self.assertTrue(re.search("expired.*too short", " ".join(old["notes"])))
        self.assertEqual(post("/api/sec/cert", pem="hello")[0], 400)
        der = sec.cert_from_text(CERT)
        for i in range(0, len(der), 3):
            for bad in (der[:i], der[:i] + b"\xff" + der[i + 1:]):
                try:
                    sec.parse_cert(bad)
                except (ValueError, IndexError, OverflowError):
                    pass

    def test_tls_inspection(self):
        if not ssl:
            self.assertEqual(post("/api/sec/tls", host="127.0.0.1", port=1)[1]["error"], "no_ssl")
            self.skipTest("this Python has no ssl module; the app says so")
        d = tempfile.mkdtemp(dir=T["tmp"])
        for n, t in (("c", CERT), ("k", KEY)):
            with open(os.path.join(d, n), "w") as f:
                f.write(t)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(os.path.join(d, "c"), os.path.join(d, "k"))
        w = Web({"/": b"HTTP/1.1 200 OK\r\nStrict-Transport-Security: max-age=31536000\r\nContent-Length: 0\r\n\r\n"}, ctx)
        code, r = post("/api/sec/tls", host="localhost", port=w.port)
        self.assertEqual((code, r["trusted"], r["problem"]["code"], r["covers"], r["cert"]["serial"]), (200, False, 18, True, "1234abcd"))
        self.assertIn(r["protocol"], ("TLSv1.2", "TLSv1.3"))
        r = post("/api/sec/headers", url="https://localhost:%d/" % w.port)[1]
        self.assertEqual(r["hops"][0]["tls_problem"]["code"], 18)
        with self.assertRaises(ApiError):            # RDAP and everything else insists on a valid certificate
            sec.fetch("https://localhost:%d/" % w.port)
        w.close()
        plain = Web({})
        self.assertEqual(post("/api/sec/tls", host="127.0.0.1", port=plain.port)[1]["error"], "tls_failed")
        plain.close()

    def test_jwt_signature(self):
        enc = lambda b: base64.urlsafe_b64encode(b).rstrip(b"=").decode()  # noqa: E731
        body = enc(b'{"alg":"HS256"}') + "." + enc(b'{"sub":"1"}')
        tok = body + "." + enc(hmac.new(b"key", body.encode(), "sha256").digest())
        self.assertTrue(post("/api/sec/jwt", token=tok, secret="key")[1]["valid"])
        self.assertFalse(post("/api/sec/jwt", token=tok, secret="other")[1]["valid"])
        for bad in ("x", "a.b.c", enc(b'{"alg":"none"}') + ".e30.", enc(b"[]") + ".e30.e30", enc(b'{"alg":["HS256"]}') + ".e30.e30"):
            self.assertEqual(post("/api/sec/jwt", token=bad, secret="key")[0], 400, bad)


def tiff(gps=True):
    """A small EXIF block: camera model, time taken and a place."""
    def e(tag, kind, n, val):
        return struct.pack("<HHI", tag, kind, n) + val.ljust(4, b"\0")
    base, head = 8, b"II*\0" + struct.pack("<I", 8)
    ifd0_size, sub_size = 2 + 3 * 12 + 4, 2 + 12 + 4
    sub_at = base + ifd0_size
    gps_at = sub_at + sub_size
    data_at = gps_at + 2 + 4 * 12 + 4
    data, off = b"", {}
    for k, v in (("model", b"Test Phone\0"), ("taken", b"2026:03:07 10:15:32\0"), ("lat", struct.pack("<6I", 44, 1, 50, 1, 5400, 100)), ("lon", struct.pack("<6I", 93, 1, 2, 1, 3000, 100))):
        off[k] = data_at + len(data)
        data += v
    p = lambda k: struct.pack("<I", off[k])  # noqa: E731
    ifd0 = struct.pack("<H", 3) + e(0x110, 2, 11, p("model")) + e(0x8769, 4, 1, struct.pack("<I", sub_at)) + e(0x8825, 4, 1, struct.pack("<I", gps_at)) + b"\0" * 4
    sub = struct.pack("<H", 1) + e(0x9003, 2, 20, p("taken")) + b"\0" * 4
    g = struct.pack("<H", 4) + e(1, 2, 2, b"N\0") + e(2, 5, 3, p("lat")) + e(3, 2, 2, b"W\0") + e(4, 5, 3, p("lon")) + b"\0" * 4
    return head + ifd0 + sub + g + data


def write(path, data, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data if isinstance(data, bytes) else data.encode())
    os.chmod(path, mode)
    return path


class T_files(unittest.TestCase):
    def info(self, n, data, mode=0o644):
        code, r = get("/api/sec/file", path=write(P("inspect", n), data, mode))
        self.assertEqual(code, 200, r)
        return r

    def test_photo_details_and_place(self):
        x = b"Exif\0\0" + tiff()
        r = self.info("a.jpg", b"\xff\xd8\xff\xe1" + struct.pack("!H", len(x) + 2) + x + b"\xff\xda\0\2")
        self.assertEqual(r["exif"]["rows"], {"Camera model": "Test Phone", "Taken": "2026:03:07 10:15:32"})
        self.assertAlmostEqual(r["exif"]["gps"]["lat"], 44.848333, 5)
        self.assertAlmostEqual(r["exif"]["gps"]["lon"], -93.041667, 5)
        self.assertTrue(any("exact place" in w for w in r["warnings"]))
        xmp = b"http://ns.adobe.com/xap/1.0/\0<x exif:GPSLatitude='1'/>"
        r = self.info("xmp.jpg", b"\xff\xd8\xff\xe1" + struct.pack("!H", len(xmp) + 2) + xmp + b"\xff\xda\0\2")
        self.assertTrue(any("XMP" in w for w in r["warnings"]))
        t = tiff()
        for i in range(len(t)):
            for b in (0, 255):
                sec.parse_tiff(t[:i] + bytes([b]) + t[i + 1:])
            sec.parse_tiff(t[:i])

    def test_types_and_disguises(self):
        chunk = lambda k, d: struct.pack("!I", len(d)) + k + d + b"\0\0\0\0"  # noqa: E731
        png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack("!II", 40, 30) + b"\x08\2\0\0\0") + chunk(b"tEXt", b"Author\0Ana <b>") + chunk(b"zTXt", b"Note\0\0" + zlib.compress(b"hi " * 10)) + chunk(b"IEND", b"") + b"hidden"
        r = self.info("a.png", png)
        rows = dict(r["rows"])
        self.assertEqual((rows["Size"], rows["Author"], rows["Note"][:5]), ("40 by 30 pixels", "Ana <b>", "hi hi"))
        self.assertIn("6 bytes follow", rows["After the end"])
        self.assertTrue(any("disguise" in w for w in self.info("photo.txt", png)["warnings"]))
        r = self.info("invoice.pdf", "#!/bin/sh\necho hi\n", 0o666)
        self.assertEqual(r["kind"], "script for /bin/sh")
        self.assertTrue(any("name of a document" in w for w in r["warnings"]) and any("Every user" in w for w in r["warnings"]))
        self.assertGreater(self.info("random.bin", os.urandom(65536))["entropy"], 7.9)
        r = self.info("plain.txt", "hello world\n")
        self.assertEqual((r["kind"], r["warnings"], r["strings"]), ("plain text", [], ["hello world"]))
        self.assertEqual(self.info("empty.txt", "")["kind"], "empty file")
        r = self.info("b.pdf", b"%PDF-1.7\n1 0 obj <</Title (Bill \\(1\\)) /Author <FEFF0041006E0061> /OpenAction 2 0 R /JavaScript (x)>> /Type /Page /Type /Pages")
        self.assertEqual((dict(r["rows"])["Title"], dict(r["rows"])["Author"], dict(r["rows"])["Pages"], len(r["warnings"])), ("Bill (1)", "Ana", "1", 2))

    def test_zip_listing(self):
        b = io.BytesIO()
        with zipfile.ZipFile(b, "w") as z:
            z.writestr("a.txt", "x" * 50)
            z.writestr("../../evil.sh", "x")
            z.writestr("photo.jpg.exe", "x")
        r = self.info("a.zip", b.getvalue())
        self.assertEqual((r["zip"]["count"], r["zip"]["items"][0]["name"]), (3, "a.txt"))
        self.assertTrue(any("traversal" in w for w in r["warnings"]) and any("double extension" in w for w in r["warnings"]))
        self.assertIsNone(self.info("broken.zip", b.getvalue()[:60])["zip"])

    def test_paths_are_checked(self):
        self.assertEqual(get("/api/sec/file", path="/etc/passwd")[0], 403)
        self.assertEqual(get("/api/sec/file", path=os.path.join(T["data"], "sessions.json"))[0], 403)
        self.assertEqual(post("/api/sec/log", path="/etc/passwd")[0], 403)
        self.assertEqual(post("/api/sec/log", source="../sessions.json")[0], 404)
        self.assertEqual(post("/api/cases/create", title="paths")[0], 200)

    def test_web_log_analysis(self):
        line = '%s - - [07/Mar/2026:10:%02d:00 +0100] "GET %s HTTP/1.1" %d 10 "-" "%s"'
        rows = [line % ("192.0.2.1", i, "/", 200, "Safari") for i in range(20)] + [line % ("203.0.113.9", i % 60, "/x%d" % i, 404, "zgrab") for i in range(20)]
        rows += [line % ("203.0.113.9", 30, "/../../etc/passwd", 400, "x"), line % ("203.0.113.9", 31, "/?id=1%27%20or%201=1", 200, "x"), line % ("203.0.113.9", 32, "/?q=%3Cscript%3E", 200, "x"), "garbage <b>"]
        code, r = post("/api/sec/log", text="\n".join(rows), ip="203.0.113.9", status="4xx")
        self.assertEqual((code, r["format"], r["parsed"], r["lines"], r["matched"]), (200, "Web access log", 43, 44, 21))
        ids = {f["id"] for f in r["findings"]}
        self.assertTrue({"traversal", "sqli", "xss", "many404", "scanner"} <= ids, ids)
        self.assertEqual(r["ips"][0], ["203.0.113.9", 23])
        self.assertEqual(r["timeline"]["first"], 1772874000)     # 09:00 UTC
        self.assertEqual(sum(b[0] for b in r["timeline"]["bins"]), 43)
        self.assertEqual(post("/api/sec/log", text="\n".join(rows), finding="many404")[1]["matched"], 20)
        self.assertEqual(post("/api/sec/log", text="\n".join(rows), contains="GARBAGE")[1]["matched"], 1)

    def test_sign_in_log_analysis(self):
        row = "Mar  7 10:%02d:00 host sshd[1]: %s"
        rows = [row % (i, "Failed password for invalid user admin from 203.0.113.9 port 1 ssh2") for i in range(12)] + [row % (20, "Accepted password for ana from 203.0.113.9 port 1 ssh2"), row % (21, "Accepted publickey for ben from 192.0.2.1 port 1 ssh2")]
        r = sec.analyse_log("\n".join(rows), {"finding": "breach"}, year=2026)
        f = {x["id"]: x for x in r["findings"]}
        self.assertEqual((r["format"], f["failed"]["count"], f["guessing"]["ips"], f["breach"]["count"], r["matched"], r["users"]), ("System log", 12, [["203.0.113.9", 12]], 1, 1, [("admin", 12)]))
        self.assertEqual(r["findings"][0]["id"], "breach")

    def test_logs_are_bounded(self):
        t = time.monotonic()
        r = sec.analyse_log("a" * 300000 + "\n" + '1.1.1.1 - - [' + '"\\' * 50000 + "\n" + "x\n" * 2000, budget=5, max_lines=1000)
        self.assertTrue(r["partial"])
        self.assertLess(time.monotonic() - t, 20)
        own = next(s for s in get("/api/sec/logs")[1]["items"] if True) if get("/api/sec/logs")[1]["items"] else None
        if own:
            self.assertEqual(post("/api/sec/log", source=own["id"])[0], 200)
        r = sec.analyse_log('10:00:01  "GET /a.html HTTP/1.1" 200 -\n10:00:02  "GET /b HTTP/1.1" 404 -')
        self.assertEqual((r["format"], r["status"]), ("POCKET OS static server log", [(200, 1), (404, 1)]))

    def test_system_check_finds_planted_problems(self):
        h = os.path.join(T["tmp"], "checked home")
        write(os.path.join(h, ".ssh", "id_test"), "-----BEGIN RSA PRIVATE KEY-----\nabc\n", 0o644)
        write(os.path.join(h, "open.txt"), "x", 0o666)
        write(os.path.join(h, "repo", ".git", "config"), '[remote "origin"]\n\turl = https://ana:tok-secret-123@example.com/r.git\n')
        r = sec.check_system(h)
        text = json.dumps(r)
        titles = {i["title"]: i["level"] for i in r["items"]}
        self.assertEqual((titles["SSH files are too open"], titles["1 file anyone may change"], titles["A Git remote contains a password"]), ("bad", "warn", "bad"))
        self.assertIn("SSH key without a passphrase", titles)
        self.assertNotIn("tok-secret", text)
        self.assertEqual(oct(os.stat(os.path.join(h, "open.txt")).st_mode)[-3:], "666")       # it changes nothing
        self.assertTrue(sec.key_unprotected(b"-----BEGIN OPENSSH PRIVATE KEY-----\n" + base64.b64encode(b"openssh-key-v1\0\0\0\0\4none" + b"\0" * 40)))
        self.assertFalse(sec.key_unprotected(b"-----BEGIN OPENSSH PRIVATE KEY-----\n" + base64.b64encode(b"openssh-key-v1\0\0\0\0\x0aaes256-ctr" + b"\0" * 40)))
        code, r = get("/api/sec/check")
        self.assertEqual(code, 200)
        self.assertIn("POCKET OS data is private", [i["title"] for i in r["items"]])


class T_cases(unittest.TestCase):
    def new(self, title="Case"):
        code, c = post("/api/cases/create", title=title, description="d", tags="a, b, a")
        self.assertEqual(code, 200, c)
        return c

    def full(self, c):
        return get("/api/cases/get", id=c["id"])[1]

    def test_indicators_are_normalised(self):
        want = {"Example[.]COM.": ("domain", "example.com"), "hxxps://Evil[.]example:443/A?b=1": ("url", "https://evil.example/A?b=1"), "2001:DB8:0::1": ("ip", "2001:db8::1"), "Ana@EXAMPLE.com": ("email", "Ana@example.com"),
                "D41D8CD98F00B204E9800998ECF8427E": ("hash", "d41d8cd98f00b204e9800998ecf8427e"), "m\u00fcnchen.de": ("domain", "xn--mnchen-3ya.de"), "http://192.0.2.1:8080": ("url", "http://192.0.2.1:8080/")}
        for raw, out in want.items():
            self.assertEqual(cases.indicator(raw), out)
        for bad in ("", "hello", "a b.com", "999.1.1.1", "javascript:alert(1)", "-a.com", "x" * 3000, "a@b"):
            with self.assertRaises(ApiError, msg=bad):
                cases.indicator(bad)
        with self.assertRaises(ApiError):
            cases.indicator("example.com", "ip")
        c = self.new("indicators")
        self.assertEqual(post("/api/cases/add", case=c["id"], kind="indicator", data={"value": "example.com"})[0], 200)
        self.assertEqual(post("/api/cases/add", case=c["id"], kind="indicator", data={"value": "EXAMPLE.com"})[1]["error"], "duplicate")

    def test_history_is_append_only(self):
        import sqlite3
        c = self.new("history")
        e = post("/api/cases/add", case=c["id"], kind="note", data={"text": "first"})[1]
        post("/api/cases/add", case=c["id"], kind="result", tool="DNS lookup", data={"title": "T", "text": "out"})
        self.assertEqual(post("/api/cases/add", case=c["id"], kind="result", data={"title": "T", "text": "x"})[0], 400)
        post("/api/cases/correct", id=e["id"], data={"text": "second"}, reason="typo")
        self.assertEqual(post("/api/cases/correct", id=e["id"], withdrawn=True)[0], 400)       # needs a reason
        post("/api/cases/correct", id=e["id"], withdrawn=True, reason="wrong case")
        d = self.full(c)
        n = d["entries"][0]
        self.assertEqual((n["data"]["text"], n["withdrawn"], [h["data"]["text"] for h in n["history"]], n["origin"]), ("second", True, ["first", "second"], "user"))
        self.assertEqual((d["entries"][1]["origin"], d["entries"][1]["tool"]), ("tool", "DNS lookup"))
        self.assertTrue(any("typo" in x["text"] for x in d["log"]))
        db = sqlite3.connect(os.path.join(T["data"], "pocketos.db"), timeout=10)
        for sql in ("DELETE FROM pos_case_revisions", "UPDATE pos_case_revisions SET data='x'", "UPDATE pos_case_log SET text='x'", "DELETE FROM pos_case_log", "UPDATE pos_case_entries SET origin='user'"):
            with self.assertRaises(sqlite3.DatabaseError, msg=sql):
                db.execute(sql)
        db.close()
        post("/api/cases/update", id=c["id"], status="closed")
        self.assertTrue(any("closed" in x["text"] for x in self.full(c)["log"]))
        self.assertEqual(post("/api/cases/update", id=c["id"], status="gone")[0], 400)

    def test_timeline_times(self):
        c = self.new("timeline")
        add = lambda **d: post("/api/cases/add", case=c["id"], kind="event", data=d)  # noqa: E731
        self.assertEqual(add(local="2026-03-07T10:00", zone="America/Chicago", offset=-360, text="x")[1]["data"]["utc"], 1772899200)
        for bad in (dict(local="2026-02-30T10:00", zone="UTC", offset=0, text="x"), dict(local="2026-03-07T10:00", zone="UTC", offset=5000, text="x"), dict(local="2026-03-07T10:00", zone="<b>", offset=0, text="x"), dict(local="yesterday", zone="UTC", offset=0, text="x")):
            self.assertEqual(add(**bad)[0], 400, bad)

    def test_evidence_integrity(self):
        c = self.new("evidence")
        src = write(P("ev", "mail <b>.eml"), "From: x\n" * 1000)
        os.utime(src, (1700000000, 1700000000))
        code, e = post("/api/cases/evidence", case=c["id"], path=src, note="from Ana")
        self.assertEqual(code, 200, e)
        d, copy = e["data"], os.path.join(c["folder"], "evidence", e["data"]["name"])
        self.assertEqual((d["sha256"], d["original"], d["mtime"]), (hashlib.sha256(open(src, "rb").read()).hexdigest(), src, 1700000000))
        self.assertEqual((oct(os.stat(copy).st_mode)[-3:], os.path.exists(src)), ("444", True))
        self.assertTrue(post("/api/cases/verify", id=c["id"])[1]["ok"])
        os.chmod(copy, 0o600)
        with open(copy, "ab") as f:
            f.write(b"!")
        r = post("/api/cases/verify", id=c["id"])[1]
        self.assertEqual((r["ok"], r["items"][0]["state"]), (False, "changed"))
        os.unlink(copy)
        os.symlink(src, copy)            # a link to the right content is still not the copy
        self.assertEqual(post("/api/cases/verify", id=c["id"])[1]["items"][0]["state"], "missing")
        self.assertIn("missing", self.full(c)["log"][0]["text"])
        self.assertEqual(post("/api/cases/evidence", case=c["id"], path="/etc/passwd")[0], 403)
        self.assertEqual(post("/api/cases/evidence", case=c["id"], path=T["home"])[0], 400)
        ev = os.path.join(c["folder"], "evidence")
        os.rename(ev, ev + ".old")
        os.symlink(P("ev"), ev)
        self.assertEqual(post("/api/cases/evidence", case=c["id"], path=src)[1]["error"], "moved")

    def test_reports_and_zip(self):
        bad = '<img src=x onerror=alert(1)> [link](javascript:x) | `code`'
        c = self.new(bad)
        self.assertTrue(c["folder"].startswith(P("Investigations") + "/") and "<" not in c["folder"])
        post("/api/cases/add", case=c["id"], kind="note", data={"text": bad})
        post("/api/cases/add", case=c["id"], kind="result", tool="DNS lookup", data={"title": bad, "text": "```\n# out\n</pre><script>1</script>"})
        post("/api/cases/add", case=c["id"], kind="event", data=dict(local="2026-03-07T10:00", zone="Asia/Kolkata", offset=330, text="seen"))
        post("/api/cases/add", case=c["id"], kind="indicator", data={"value": "example.com"})
        good = post("/api/cases/evidence", case=c["id"], path=write(P("ev", "a.txt"), "evidence"))[1]
        html = post("/api/cases/export", id=c["id"], format="html")[1]
        text = open(html["path"], encoding="utf-8").read()
        self.assertFalse(re.search(r"<(?:img|script|a)\b", text))
        for want in ("Entered by you", "Collected automatically by DNS lookup", "UTC+05:30", "2026-03-07 04:30:00 UTC", good["data"]["sha256"], "Matches the recorded SHA-256"):
            self.assertIn(want, text)
        r, body = call("GET", "/api/cases/view?id=%d&name=%s" % (c["id"], html["name"]), raw=True)
        self.assertEqual((r.status, body.decode()), (200, text))
        self.assertIn("sandbox", r.getheader("Content-Security-Policy"))
        for n in ("../../x.html", "evidence", html["name"] + "/.."):
            self.assertEqual(get("/api/cases/view", id=c["id"], name=n)[0], 404)
        m = open(post("/api/cases/export", id=c["id"], format="md")[1]["path"], encoding="utf-8").read()
        self.assertFalse(re.search(r"(?m)^(?!    ).*(?<!\\)<img", m))
        self.assertIn("````text\n```\n# out", m)
        z = post("/api/cases/export", id=c["id"], format="zip")[1]
        with zipfile.ZipFile(z["path"]) as f:
            man = json.loads(f.read("manifest.json").decode())
            self.assertTrue({"report.md", "report.html", "case.json", "evidence/" + good["data"]["name"]} <= {x["name"] for x in man["files"]})
            for x in man["files"]:
                self.assertEqual(hashlib.sha256(f.read(x["name"])).hexdigest(), x["sha256"])
            self.assertEqual(f.read("SHA256SUMS").decode().count("\n"), len(man["files"]))
        self.assertEqual(len(self.full(c)["exports"]), 3)


class T_learning(unittest.TestCase):
    def test_progress(self):
        self.assertEqual(post("/api/learn/answer", item="ports/refused", solved=False)[0], 200)
        post("/api/learn/answer", item="ports/refused", solved=True)
        post("/api/learn/answer", item="ports/refused", solved=False)
        self.assertEqual(get("/api/learn/progress")[1]["items"]["ports/refused"], {"tries": 3, "solved": True})
        self.assertEqual(post("/api/learn/answer", item="term/find-the-note", solved=True)[0], 400)      # only the checker may say so
        self.assertEqual(post("/api/learn/reset")[0], 400)

    def test_terminal_exercises_can_be_solved(self):
        import subprocess
        solve = {"find-the-note": "mkdir reports; cp $(find . -name '.*.txt') reports/found.txt", "file-permissions": "chmod 600 secret.txt; chmod 755 run.sh; ./run.sh",
                 "search-a-log": "grep ERROR events.log > errors.txt; grep -o 'user=[a-z]*' events.log | sort -u > users.txt", "check-downloads": "sha256sum -c SHA256SUMS 2>/dev/null | grep FAILED | cut -d: -f1 > changed.txt"}
        self.assertEqual(set(solve), set(learn.TERM))
        for n, cmd in solve.items():
            d = post("/api/learn/term/start", name=n)[1]["folder"]
            self.assertEqual(d, P("LearningLab", n))
            r = post("/api/learn/term/check", name=n)[1]
            self.assertFalse(r["solved"], n)
            self.assertTrue(any(s["hint"] for s in r["steps"]))
            subprocess.run(["/bin/sh", "-c", cmd], cwd=d, stdin=subprocess.DEVNULL, timeout=60)
            r = post("/api/learn/term/check", name=n)[1]
            self.assertTrue(r["solved"], (n, r))
        write(P("LearningLab", "find-the-note", "mine.txt"), "keep")
        post("/api/learn/term/start", name="find-the-note")
        self.assertIn(P("LearningLab", "find-the-note"), [i["path"] for i in get("/api/fs/trash")[1]["items"]])     # moved, not deleted
        self.assertEqual(post("/api/learn/term/start", name="../x")[0], 404)

    def test_checker_does_not_follow_links_out(self):
        d = post("/api/learn/term/start", name="find-the-note")[1]["folder"]
        os.mkdir(os.path.join(d, "reports"))
        os.symlink("/etc/passwd", os.path.join(d, "reports", "found.txt"))
        self.assertFalse(post("/api/learn/term/check", name="find-the-note")[1]["steps"][1]["ok"])

    def test_log_challenges_are_solvable_and_fresh(self):
        import random
        for n, make in learn.LOGS.items():
            for seed in range(12):
                _, lines, qs = make(random.Random(seed))
                r, right = sec.analyse_log("\n".join(lines), year=2026), {q[0]: q[2] for q in qs}
                self.assertEqual(r["parsed"], len(lines), n)
                if n == "scanner-in-the-web-log":
                    f = {x["id"]: x for x in r["findings"]}
                    self.assertEqual(f["scanner"]["ips"][0][0], right["ip"])
                    self.assertEqual([x.split('"')[1].split()[1] for x in lines if x.startswith(right["ip"] + " ") and '" 200 ' in x], [right["leak"]])
                    self.assertEqual(sum(x.startswith(right["ip"] + " ") and '" 404 ' in x for x in lines), int(right["count"]))
                elif n == "break-in-over-ssh":
                    f = {x["id"]: x for x in r["findings"]}
                    self.assertEqual((f["breach"]["ips"][0][0], f["breach"]["count"]), (right["ip"], 1))
                    hit = [x for x in lines if "Accepted password" in x]
                    self.assertTrue(len(hit) == 1 and right["user"] in hit[0] and right["time"] in hit[0])
                else:
                    self.assertEqual(sum("query[TXT]" in x for x in lines), int(right["count"]))
        n = "odd-dns-questions"
        a = post("/api/learn/log/start", name=n)[1]
        self.assertNotIn("answers", json.dumps(a["questions"]))
        self.assertNotEqual(a["text"], post("/api/learn/log/start", name=n)[1]["text"])
        text = get("/api/learn/log/get", name=n)[1]["text"]
        txt = [x for x in text.splitlines() if "query[TXT]" in x]
        r = post("/api/learn/log/check", name=n, answers={"ip": txt[0].split()[-1], "zone": ".".join(txt[0].split()[-3].split(".")[-2:]), "count": "1"})[1]
        self.assertEqual([(i["ok"], bool(i["hint"]), bool(i["why"])) for i in r["items"]], [(True, False, True), (True, False, True), (False, True, False)])

    def test_sql_simulation_is_contained(self):
        go = lambda n, p="x", fixed=False: post("/api/learn/sim/sql", name=n, password=p, fixed=fixed)[1]  # noqa: E731
        self.assertEqual((go("ana", "sunflower-toy")["signed_in"], go("ana")["signed_in"]), ("ana", None))
        r = go("admin' --")
        self.assertEqual((r["signed_in"], r["bypass"]), ("admin", True))
        self.assertIsNone(go("admin' --", fixed=True)["signed_in"])
        self.assertEqual(len(go("' UNION SELECT name, password FROM users --")["rows"]), 3)
        for q in ("' UNION SELECT name, sql FROM sqlite_master --", "'; DROP TABLE users --", "' UNION SELECT hex(zeroblob(99999)), 1 --", "' UNION SELECT load_extension('x'), 1 --",
                  "' UNION WITH RECURSIVE c(x) AS (SELECT 1 UNION ALL SELECT x+1 FROM c) SELECT count(*), 1 FROM c --", "' UNION SELECT 1, printf('%.*c', 9999, 'x') --"):
            r = go(q)
            self.assertTrue(r["error"] and not r["rows"], (q, r))
        for q in ("ATTACH DATABASE '/tmp/x' AS y", "PRAGMA database_list", "DELETE FROM users", "INSERT INTO users VALUES(1,2,3)", "CREATE TABLE z(a)"):
            self.assertTrue(learn.sql_run(q)[1], q)
        t = time.monotonic()
        rows, err = learn.sql_run("SELECT count(*) FROM " + ", ".join("users u%d" % i for i in range(20)))
        self.assertEqual((rows, err), ([], "interrupted"))
        self.assertLess(time.monotonic() - t, 15)
        self.assertEqual(post("/api/learn/sim/sql", name="x" * 201, password="")[0], 413)

    def test_other_simulations(self):
        post("/api/learn/sim/xss", clear=True)
        r = post("/api/learn/sim/xss", comment="<img src=x onerror=alert(1)>")[1]["items"][0]
        self.assertTrue(r["runs"] and "&lt;img" in r["safe"] and "<img" in r["unsafe"])
        self.assertEqual(learn.would_run("Nice < lamp on = sale"), [])
        self.assertTrue(learn.would_run('<a href="JavaScript:x">') and learn.would_run("<svg/onload=x>") and learn.would_run("<b>x</b>"))
        go = lambda i, f: post("/api/learn/sim/idor", id=i, fixed=f)[1]  # noqa: E731
        self.assertEqual((go(103, False)["leak"], go(103, True), go(101, True)["status"]), (True, dict(go(999, True)), 200))
        r = post("/api/learn/sim/hash", guess="sunshine")[1]["rows"]
        self.assertEqual([x["user"] for x in r if x["match"]], ["ana", "carla"])
        r = post("/api/learn/sim/hash", guess="sunshine", fixed=True)[1]["rows"]
        self.assertEqual(len({x["stored"] for x in r}), 5)
        self.assertEqual([x["user"] for x in r if x["match"]], ["ana", "carla"])

    def test_every_lesson_exercise_exists_here(self):
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        with open(os.path.join(root, "web", "js", "lab", "lessons.js"), encoding="utf-8") as f:
            js = f.read()
        self.assertEqual(set(re.findall(r"term: '([a-z-]+)'", js)), set(learn.TERM))
        self.assertEqual(set(re.findall(r"log: '([a-z-]+)'", js)), set(learn.LOGS))
        self.assertEqual(set(re.findall(r"sim: '([a-z-]+)'", js)), {"sql", "xss", "idor", "hash"})
        self.assertFalse(glob.glob(os.path.join(root, "web", "js", "lab", "*.py")))
