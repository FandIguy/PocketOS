"""Defensive network and file inspection tools.

Everything here runs only when you ask for it. Network tools use DNS, HTTP, HTTPS, RDAP and WHOIS,
one host at a time, with time and size limits. Whatever comes back from the network or from a file is
hostile: it is parsed defensively and returned as plain text values, never as markup.

The parsers are plain functions, so tests can feed them recorded data without a network.
"""
import base64
import calendar
import hashlib
import hmac
import ipaddress
import json
import math
import os
import re
import socket
import stat
import struct
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urljoin, urlsplit

from . import config, db, fs
from .web import ApiError, route

FALLBACK_DNS = "1.1.1.1"
AGENT = "PocketOS-SecurityLab/1.1"
_scan_lock = threading.Lock()


@db.migration("security-1")
def _tables(c):
    c.execute("""CREATE TABLE IF NOT EXISTS pos_sec_activity (
        id INTEGER PRIMARY KEY AUTOINCREMENT, at REAL NOT NULL, tool TEXT NOT NULL, target TEXT NOT NULL, detail TEXT NOT NULL)""")


def record(tool, target, detail=""):
    """Every tool that touches the network leaves a line you can look back at."""
    with db.connect() as c:
        c.execute("INSERT INTO pos_sec_activity(at,tool,target,detail) VALUES(?,?,?,?)",
                  (time.time(), tool, str(target)[:300], str(detail)[:500]))
        c.execute("DELETE FROM pos_sec_activity WHERE id <= (SELECT MAX(id) FROM pos_sec_activity) - 1000")


@route("GET", "/api/sec/activity")
def list_activity(req):
    with db.connect() as c:
        return {"items": [dict(r) for r in c.execute("SELECT * FROM pos_sec_activity ORDER BY id DESC LIMIT 200")]}


@route("POST", "/api/sec/activity/clear")
def clear_activity(req):
    if req.json.get("confirm") is not True:
        raise ApiError(400, "confirm", "Clearing the activity list needs confirmation.")
    with db.connect() as c:
        c.execute("DELETE FROM pos_sec_activity")


# -- names and addresses --------------------------------------------------
def clean_host(raw):
    """One host name or one address. Ranges and lists are refused, on purpose."""
    host = str(raw or "").strip().rstrip(".")
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if not host:
        raise ApiError(400, "missing", "Enter a host name or an address first.")
    if "/" in host or "*" in host or "," in host or re.match(r"^[0-9.]+-[0-9.]+$", host):
        raise ApiError(400, "one_host", "Enter one host name or one address, without a path, a range or a list.")
    try:
        return str(ipaddress.ip_address(host))
    except ValueError:
        pass
    if re.match(r"^[0-9.]+$", host):
        raise ApiError(400, "bad_host", "“%s” is not a complete address. An IPv4 address has four numbers from 0 to 255." % host[:80])
    try:
        out = host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise ApiError(400, "bad_host", "“%s” is not a valid host name." % host[:80])
    if len(out) > 253 or not all(re.match(r"^(?!-)[a-z0-9_-]{1,63}(?<!-)$", p) for p in out.split(".")):
        raise ApiError(400, "bad_host", "“%s” is not a valid host name." % host[:80])
    return out


def scope(ip):
    a = ipaddress.ip_address(ip)
    a = getattr(a, "ipv4_mapped", None) or a
    if a.is_loopback or a.is_unspecified:
        return "this device"
    if a.is_link_local:
        return "link-local"
    if a.is_multicast:
        return "multicast"
    if a.is_private:
        return "private network"
    if a in ipaddress.ip_network("100.64.0.0/10") if a.version == 4 else False:
        return "private network"
    return "public"


def lookup(host, port):
    try:
        found = socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise ApiError(502, "no_address", "No address was found for “%s”. Check the spelling and the internet connection." % host)
    out = []
    for f in found:
        if f[0] in (socket.AF_INET, socket.AF_INET6) and f[4][0] not in out:
            out.append(f[4][0].split("%")[0])
    if not out:
        raise ApiError(502, "no_address", "No address was found for “%s”." % host)
    return out


def clean_port(p, default=None):
    if p in (None, "") and default:
        return default
    try:
        n = int(p)
    except (TypeError, ValueError):
        n = 0
    if isinstance(p, bool) or not 1 <= n <= 65535:
        raise ApiError(400, "bad_port", "Ports are whole numbers from 1 to 65535.")
    return n


def resolv_conf(path="/etc/resolv.conf"):
    out = []
    try:
        with open(path) as f:
            for line in f.read(8192).splitlines():
                m = re.match(r"^\s*nameserver\s+([0-9A-Fa-f:.]+)", line)
                if m:
                    try:
                        out.append(str(ipaddress.ip_address(m.group(1))))
                    except ValueError:
                        pass
    except OSError:
        pass
    return out[:3]


@route("GET", "/api/sec/addresses")
def addresses(req):
    """What iSH can really see. It has no routing table or Wi-Fi information to offer."""
    rows = []

    def add(ip, source):
        ip = ip.split("%")[0]
        if ip not in [r["address"] for r in rows]:
            a = ipaddress.ip_address(ip)
            rows.append({"address": ip, "version": a.version, "scope": scope(ip), "source": source})

    for family, probe in ((socket.AF_INET, "192.0.2.1"), (socket.AF_INET6, "2001:db8::1")):
        try:      # connect() on UDP only picks a local address; no packet is sent
            with socket.socket(family, socket.SOCK_DGRAM) as s:
                s.connect((probe, 9))
                ip = s.getsockname()[0]
                if not ipaddress.ip_address(ip.split("%")[0]).is_unspecified:
                    add(ip, "Used for outgoing connections")
        except (OSError, ValueError):
            pass
    host = socket.gethostname()
    try:
        for ip in lookup(host, 9)[:8]:
            add(ip, "This device's own name (%s)" % host)
    except (ApiError, ValueError):
        pass
    try:
        names = [n for _, n in socket.if_nameindex()][:20]
    except (OSError, AttributeError):
        names = []
    missing = ["The router's address and the network mask: iSH has no routing table.",
               "The Wi-Fi name, signal and hardware address: iOS shows those only in Settings, Wi-Fi.",
               "Your public address: only a server on the internet can see it, and this page does not contact one."]
    if not names:
        missing.insert(0, "The list of network interfaces: iSH did not provide it.")
    return {"items": rows, "hostname": host, "interfaces": names, "dns": resolv_conf(), "missing": missing}


# -- DNS ------------------------------------------------------------------
TYPES = {"A": 1, "NS": 2, "CNAME": 5, "SOA": 6, "PTR": 12, "MX": 15, "TXT": 16, "AAAA": 28, "CAA": 257}
TYPE_NAMES = {v: k for k, v in TYPES.items()}
RCODES = {0: ("NOERROR", "The name exists."), 1: ("FORMERR", "The server did not understand the question."),
          2: ("SERVFAIL", "The server could not finish the lookup. A broken or badly signed domain often causes this."),
          3: ("NXDOMAIN", "This name does not exist."), 4: ("NOTIMP", "The server does not support this question."),
          5: ("REFUSED", "The server refuses to answer you.")}


class BadPacket(ValueError):
    pass


def dns_encode(name):
    out = b""
    for label in name.rstrip(".").split("."):
        raw = label.encode("ascii")
        if not 1 <= len(raw) <= 63:
            raise BadPacket("bad label")
        out += bytes([len(raw)]) + raw
    return out + b"\0"


def dns_name(data, at):
    """Read a possibly compressed name. A pointer must point backwards, so loops cannot happen."""
    labels, end, total, limit = [], None, 0, at
    while True:
        if at >= len(data):
            raise BadPacket("name runs past the end")
        n = data[at]
        if n & 0xC0 == 0xC0:
            if at + 1 >= len(data):
                raise BadPacket("name runs past the end")
            to = (n & 0x3F) << 8 | data[at + 1]
            if end is None:
                end = at + 2
            if to >= limit:
                raise BadPacket("compression loop")
            at = limit = to
            continue
        if n & 0xC0:
            raise BadPacket("unknown label type")
        at += 1
        if n == 0:
            break
        if at + n > len(data):
            raise BadPacket("name runs past the end")
        total += n + 1
        if total > 255:
            raise BadPacket("name is too long")
        labels.append("".join(chr(b) if 33 <= b <= 126 and b not in (46, 92) else "\\%03d" % b for b in data[at:at + n]))
        at += n
    return ".".join(labels) or ".", at if end is None else end


def dns_value(data, at, size, kind):
    rd = data[at:at + size]
    if kind == 1 and size == 4 or kind == 28 and size == 16:
        return str(ipaddress.ip_address(rd))
    if kind in (2, 5, 12):
        return dns_name(data, at)[0]
    if kind == 15 and size >= 3:
        return "%d %s" % (struct.unpack("!H", rd[:2])[0], dns_name(data, at + 2)[0])
    if kind == 6:
        a, p = dns_name(data, at)
        b, p = dns_name(data, p)
        if p + 20 > len(data):
            raise BadPacket("short SOA")
        return "%s %s serial %d refresh %d retry %d expire %d minimum %d" % ((a, b) + struct.unpack("!5I", data[p:p + 20]))
    if kind == 16:
        out, i = b"", 0
        while i < size:
            n = rd[i]
            if i + 1 + n > size:
                raise BadPacket("bad TXT")
            out += rd[i + 1:i + 1 + n]
            i += 1 + n
        return out.decode("utf-8", "replace")
    if kind == 257 and size >= 2 and rd[1] + 2 <= size:
        n = rd[1]
        return "%d %s %s" % (rd[0], rd[2:2 + n].decode("ascii", "replace"), rd[2 + n:].decode("utf-8", "replace"))
    return rd[:64].hex()


def dns_parse(data, qid=None, question=None):
    if len(data) < 12:
        raise BadPacket("too short")
    rid, flags, qd, an, ns, ar = struct.unpack("!6H", data[:12])
    if not flags & 0x8000 or (qid is not None and rid != qid):
        raise BadPacket("not an answer to this question")
    at = 12
    for _ in range(min(qd, 4)):
        name, at = dns_name(data, at)
        if at + 4 > len(data):
            raise BadPacket("short question")
        kind = struct.unpack("!H", data[at:at + 2])[0]
        at += 4
        if question and (name.lower(), kind) != (question[0].lower(), question[1]):
            raise BadPacket("answer to a different question")
    out = {"rcode": flags & 15, "truncated": bool(flags & 0x200), "authenticated": bool(flags & 0x20),
           "authoritative": bool(flags & 0x400), "answers": [], "authority": [], "damaged": False}
    try:
        for section, count in (("answers", an), ("authority", ns)):
            for _ in range(min(count, 200)):
                name, at = dns_name(data, at)
                if at + 10 > len(data):
                    raise BadPacket("short record")
                kind, cls, ttl, size = struct.unpack("!HHIH", data[at:at + 10])
                at += 10
                if at + size > len(data):
                    raise BadPacket("record runs past the end")
                out[section].append({"name": name, "type": TYPE_NAMES.get(kind, "TYPE%d" % kind), "ttl": ttl,
                                     "value": dns_value(data, at, size, kind)})
                at += size
    except BadPacket:
        if not out["truncated"]:
            out["damaged"] = True      # keep what was readable, and say so
    return out


def recv_exact(s, n, end):
    out = b""
    while len(out) < n:
        s.settimeout(max(0.05, end - time.monotonic()))
        got = s.recv(n - len(out))
        if not got:
            raise BadPacket("connection closed early")
        out += got
        if time.monotonic() > end:
            raise socket.timeout()
    return out


def dns_query(name, kind, server, port=53, timeout=4.0):
    """One question to one server: UDP first, TCP when the answer did not fit."""
    qid = struct.unpack("!H", os.urandom(2))[0]
    q = struct.pack("!6H", qid, 0x0120, 1, 0, 0, 0) + dns_encode(name) + struct.pack("!2H", TYPES[kind], 1)
    family = socket.AF_INET6 if ":" in server else socket.AF_INET
    ask = (name.rstrip("."), TYPES[kind])
    res = None
    for _ in range(2):
        end = time.monotonic() + timeout / 2
        with socket.socket(family, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout / 2)
            s.connect((server, port))        # only this server's replies are delivered
            s.send(q)
            while res is None and time.monotonic() < end:
                try:
                    s.settimeout(max(0.05, end - time.monotonic()))
                    res = dns_parse(s.recv(65535), qid, ask)
                except BadPacket:
                    continue                 # a stray or forged packet: keep waiting for the real one
                except socket.timeout:
                    break
        if res:
            break
    if res is None:
        raise socket.timeout("no answer")
    res["via"] = "UDP"
    if res["truncated"]:
        end = time.monotonic() + timeout * 2
        try:
            with socket.create_connection((server, port), timeout) as s:
                s.sendall(struct.pack("!H", len(q)) + q)
                n = struct.unpack("!H", recv_exact(s, 2, end))[0]
                res = dns_parse(recv_exact(s, n, end), qid, ask)
                res["via"] = "TCP, because the answer was too big for UDP"
        except (OSError, BadPacket) as e:
            res["note"] = "The answer was cut short, and asking again over TCP failed (%s). Some records may be missing." % (e or "timeout")
    return res


def parse_server(raw):
    m = re.match(r"^\[([0-9a-fA-F:]+)\](?::(\d+))?$|^([0-9.]+)(?::(\d+))?$|^([0-9a-fA-F:]+)$", raw.strip())
    try:
        ip = str(ipaddress.ip_address(m.group(1) or m.group(3) or m.group(5)))
    except (AttributeError, ValueError):
        raise ApiError(400, "bad_server", "The DNS server must be an address, like 1.1.1.1 or 192.168.1.1.")
    return ip, clean_port(m.group(2) or m.group(4) or 53)


@route("POST", "/api/sec/dns")
def dns_lookup(req):
    kind = req.arg("type", default="A").upper()
    if kind not in TYPES:
        raise ApiError(400, "bad_value", "Unknown record type.")
    name = clean_host(req.arg("name"))
    asked = name
    try:
        name = ipaddress.ip_address(name).reverse_pointer
        if kind != "PTR":
            raise ApiError(400, "need_ptr", "That is an address. Choose PTR to look up its name.")
    except ValueError:
        pass
    own, custom = resolv_conf(), (req.json.get("server") or "").strip()
    fallback = (req.json.get("fallback") or "").strip() or FALLBACK_DNS
    servers = [parse_server(custom)] if custom else [(s, 53) for s in own] + [parse_server(fallback)]
    tried = []
    for ip, port in servers:
        t = time.monotonic()
        try:
            res = dns_query(name, kind, ip, port)
        except (OSError, BadPacket) as e:
            tried.append({"server": ip, "error": "no answer in time" if isinstance(e, socket.timeout) else str(e)})
            continue
        code, meaning = RCODES.get(res["rcode"], ("RCODE%d" % res["rcode"], "Unusual answer."))
        if res["rcode"] == 0 and not any(a["type"] == kind for a in res["answers"]):
            meaning = "The name exists, but it has no %s record." % kind
        record("DNS lookup", asked, "%s from %s: %s" % (kind, ip, code))
        res.update(name=name, asked=asked, type=kind, server=ip, own=ip in own and not custom, status=code, meaning=meaning,
                   ms=int((time.monotonic() - t) * 1000), tried=tried)
        return res
    raise ApiError(504, "no_dns", "No DNS server answered: %s." % "; ".join("%s (%s)" % (t["server"], t["error"]) for t in tried), tried=tried)


# -- one bounded connection -----------------------------------------------
class Cutoff:
    """Ends a conversation after a fixed total time, however slowly the other side sends.

    Not a threading.Timer: in iSH, waiting on a lock with a timeout can return at once, and a
    Timer then fires immediately. Sleeping works there (see shim/sitecustomize.py).
    """

    def __init__(self, sock, secs):
        self.sock, self.secs, self.hit, self.done = sock, secs, False, False

    def watch(self):
        end = time.monotonic() + self.secs
        while not self.done:
            if time.monotonic() > end:
                self.hit = True
                try:
                    self.sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
                return
            time.sleep(0.2)

    def __enter__(self):
        threading.Thread(target=self.watch, daemon=True).start()
        return self

    def __exit__(self, *a):
        self.done = True


def dial(ips, port, timeout=8):
    err = None
    for ip in ips[:3]:
        try:
            return socket.create_connection((ip, port), timeout), ip
        except OSError as e:
            err = e
    raise err


def why_not(e):
    if isinstance(e, socket.timeout):
        return "timeout", "No answer. The host is off, unreachable, or a firewall is dropping the connection."
    if isinstance(e, ConnectionRefusedError):
        return "refused", "The host answered, and nothing is listening on this port."
    return "error", "%s." % ((getattr(e, "strerror", None) or str(e) or "The connection failed").rstrip("."))


def need_ssl():
    try:
        import ssl
        return ssl
    except ImportError:
        raise ApiError(501, "no_ssl", "This Python has no ssl module, so it cannot make HTTPS connections. "
                       "In iSH, run: apk add python3 ca-certificates. You can still paste a certificate to read it.")


CERT_WHY = {9: "The certificate is not valid yet. Check the date on this device too.", 10: "The certificate has expired.",
            18: "The certificate is self-signed: nobody but the server itself vouches for it. Normal for home devices, not for a public website.",
            19: "The chain ends in a certificate authority that this system does not trust.",
            20: "The issuer could not be found. The server may be leaving out an intermediate certificate, or this system has no list of trusted authorities (apk add ca-certificates).",
            21: "The first certificate in the chain could not be verified.", 62: "The certificate was issued for a different name.",
            64: "The certificate was issued for a different address."}


def tls_wrap(ip, port, host, verify, timeout=8):
    ssl = need_ssl()
    ctx = ssl.create_default_context()
    if not verify:
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
    raw = socket.create_connection((ip, port), timeout)
    try:
        with Cutoff(raw, timeout * 2):
            return ctx.wrap_socket(raw, server_hostname=host)
    except BaseException:
        raw.close()
        raise


def tls_problem(e):
    code = getattr(e, "verify_code", None)
    if code is None:
        return None
    return {"code": code, "reason": getattr(e, "verify_message", "") or "verification failed",
            "why": CERT_WHY.get(code, "The certificate could not be verified.")}


def fetch(url, limit=0, timeout=8, allow_bad_cert=False, accept="*/*", public_only=False):
    """One request, no redirects followed. Returns status, header pairs, body and where it went."""
    import http.client
    u = urlsplit(url)
    if u.scheme not in ("http", "https") or not u.hostname:
        raise ApiError(400, "bad_url", "Enter a full address that starts with http:// or https://")
    if u.username or u.password:
        raise ApiError(400, "bad_url", "Remove the user name and password from the address. They would be sent to the server.")
    try:
        port = u.port or (443 if u.scheme == "https" else 80)
    except ValueError:
        raise ApiError(400, "bad_port", "Ports are whole numbers from 1 to 65535.")
    host = clean_host(u.hostname)
    ips = lookup(host, port)
    if public_only and any(scope(i) != "public" for i in ips):      # a website must not steer this phone into your own network
        raise ApiError(403, "private_target", "%s is an address inside your own network, so it was not opened." % host)
    problem, t = None, time.monotonic()
    try:
        if u.scheme == "https":
            need_ssl()
            try:
                sock, ip = tls_wrap(ips[0], port, host, True, timeout), ips[0]
            except OSError as e:
                problem = tls_problem(e)
                if not problem or not allow_bad_cert:
                    raise
                sock, ip = tls_wrap(ips[0], port, host, False, timeout), ips[0]
        else:
            sock, ip = dial(ips, port, timeout)
    except OSError as e:
        bad = tls_problem(e)
        raise ApiError(502, "request_failed", "Could not connect to %s: %s" % (host, bad["why"] if bad else why_not(e)[1]))
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    conn.sock = sock
    default = port == (443 if u.scheme == "https" else 80)
    try:
        with Cutoff(sock, timeout * 2) as cut:
            path = re.sub(r"[^\x21-\x7e]", lambda m: "".join("%%%02X" % b for b in m.group().encode()), (u.path or "/") + ("?" + u.query if u.query else ""))
            conn.request("GET", path, headers={"Host": ("[%s]" % host if ":" in host else host) + ("" if default else ":%d" % port),
                                                "User-Agent": AGENT, "Accept": accept, "Accept-Encoding": "identity", "Connection": "close"})
            r = conn.getresponse()
            body = r.read(limit + 1) if limit else b""
            if cut.hit:
                raise socket.timeout()
        return {"url": url, "status": r.status, "reason": r.reason[:80], "version": {10: "HTTP/1.0", 11: "HTTP/1.1"}.get(r.version, "HTTP"),
                "headers": [(k[:200], v[:8000]) for k, v in r.getheaders()][:200], "body": body[:limit], "cut": len(body) > limit > 0,
                "ip": ip, "scope": scope(ip), "ms": int((time.monotonic() - t) * 1000), "tls_problem": problem}
    except (OSError, http.client.HTTPException, ValueError) as e:
        raise ApiError(502, "request_failed", "%s did not send a proper reply: %s" % (host, "it took too long" if isinstance(e, socket.timeout) else str(e)[:200] or type(e).__name__))
    finally:
        conn.close()
        sock.close()


# -- domain registration --------------------------------------------------
_rdap = {}
IANA_RDAP = "https://data.iana.org/rdap/dns.json"


def fetch_json(url, hops=4, limit=2 * 1024 * 1024):
    for _ in range(hops):
        r = fetch(url, limit=limit, timeout=10, accept="application/rdap+json, application/json", public_only=True)
        where = dict((k.lower(), v) for k, v in r["headers"]).get("location")
        if r["status"] in (301, 302, 303, 307, 308) and where:
            url = urljoin(url, where)
            if not url.startswith("https://"):
                raise ApiError(502, "rdap", "The registry sent an insecure redirect.")
            continue
        if r["status"] == 404:
            return None
        if r["status"] != 200 or r["cut"]:
            raise ApiError(502, "rdap", "The registry answered with status %d." % r["status"])
        try:
            out = json.loads(r["body"].decode("utf-8", "replace"))
        except (ValueError, RecursionError):
            out = None
        if not isinstance(out, dict):
            raise ApiError(502, "rdap", "The registry's answer was not readable.")
        return out
    raise ApiError(502, "rdap", "Too many redirects.")


def rdap_base(tld):
    if not _rdap:
        for item in (fetch_json(IANA_RDAP) or {}).get("services") or []:
            try:
                urls = [u for u in item[1] if u.startswith("https://")]
                for t in item[0]:
                    if urls:
                        _rdap[t.lower()] = urls[0]
            except (TypeError, IndexError, AttributeError):
                continue
    return _rdap.get(tld)


def rdap_parse(d):
    """The few fields worth showing from an RDAP answer, whatever shape it arrives in."""
    def lst(v):
        return v if isinstance(v, list) else []

    def text(v):
        return str(v)[:300] if isinstance(v, (str, int, float)) else ""
    out = {"domain": text(d.get("ldhName")).lower(), "handle": text(d.get("handle")), "status": [text(s) for s in lst(d.get("status"))[:20]],
           "nameservers": [], "events": {}, "registrar": "", "abuse": "", "dnssec": None, "source": "RDAP"}
    for n in lst(d.get("nameservers"))[:20]:
        if isinstance(n, dict) and n.get("ldhName"):
            out["nameservers"].append(text(n["ldhName"]).lower())
    for e in lst(d.get("events"))[:30]:
        if isinstance(e, dict):
            out["events"][text(e.get("eventAction"))] = text(e.get("eventDate"))

    def card(ent, want):
        c = ent.get("vcardArray")
        for row in lst(c[1] if isinstance(c, list) and len(c) > 1 else None)[:50]:
            if isinstance(row, list) and len(row) > 3 and row[0] == want:
                return text(row[3])
        return ""

    def walk(ents, depth):
        for ent in lst(ents)[:30]:
            if not isinstance(ent, dict):
                continue
            roles = lst(ent.get("roles"))
            if "registrar" in roles:
                out["registrar"] = out["registrar"] or card(ent, "fn")
            if "abuse" in roles:
                out["abuse"] = out["abuse"] or card(ent, "email")
            if depth < 3:
                walk(ent.get("entities"), depth + 1)
    walk(d.get("entities"), 0)
    sec = d.get("secureDNS")
    if isinstance(sec, dict) and isinstance(sec.get("delegationSigned"), bool):
        out["dnssec"] = sec["delegationSigned"]
    return out


def whois(server, query, port=43, timeout=10, limit=65536):
    end = time.monotonic() + timeout
    out = b""
    with socket.create_connection((server, port), timeout) as s:
        s.sendall(query.encode("ascii") + b"\r\n")
        while len(out) < limit:
            left = end - time.monotonic()
            if left <= 0:
                break
            s.settimeout(left)
            try:
                got = s.recv(8192)
            except socket.timeout:
                break
            if not got:
                break
            out += got
    return out[:limit].decode("utf-8", "replace")


def whois_parse(text):
    out = {"domain": "", "handle": "", "status": [], "nameservers": [], "events": {}, "registrar": "", "abuse": "", "dnssec": None, "source": "WHOIS"}
    keys = {"domain name": "domain", "domain": "domain", "registry domain id": "handle", "registrar": "registrar", "registrar abuse contact email": "abuse"}
    dates = {"creation date": "registration", "created": "registration", "registered on": "registration", "registry expiry date": "expiration",
             "registrar registration expiration date": "expiration", "expiry date": "expiration", "expires": "expiration", "paid-till": "expiration",
             "updated date": "last changed", "last updated": "last changed", "changed": "last changed"}
    for line in text.splitlines()[:1000]:
        k, sep, v = line.partition(":")
        k, v = k.strip().lower(), v.strip()[:300]
        if not sep or not v or line.startswith(("%", "#", ">")):
            continue
        if k in keys:
            out[keys[k]] = out[keys[k]] or v
        elif k in dates:
            out["events"].setdefault(dates[k], v)
        elif k in ("name server", "nserver", "nameserver") and len(out["nameservers"]) < 20:
            out["nameservers"].append(v.split()[0].lower())
        elif k in ("domain status", "status") and len(out["status"]) < 20:
            out["status"].append(v.split()[0])
        elif k == "dnssec":
            out["dnssec"] = not v.lower().startswith("unsigned") and v.lower() not in ("no", "inactive")
    out["domain"] = out["domain"].lower()
    return out


NO_MATCH = re.compile(r"no match|not found|no entries found|no data found|status:\s*(free|available)|is available for", re.I)


def whois_lookup(name):
    root = whois("whois.iana.org", name.rsplit(".", 1)[-1])
    m = re.search(r"^(?:refer|whois):\s*([A-Za-z0-9.-]+)\s*$", root, re.M)
    if not m:
        raise ApiError(404, "no_whois", "This top-level domain has no public WHOIS server.")
    server = clean_host(m.group(1))
    if any(scope(ip) != "public" for ip in lookup(server, 43)):     # a referral must not lead into your own network
        raise ApiError(502, "whois", "The WHOIS referral pointed at a private address, so it was not followed.")
    text = whois(server, name)
    out = whois_parse(text)
    free = bool(NO_MATCH.search(text[:400]) or any(len(x) < 80 and NO_MATCH.search(x) for x in text.splitlines()[:60]))
    out.update(raw=text[:20000], server=server, found=not free and bool(out["registrar"] or out["events"] or out["nameservers"]))
    out["unsure"] = not free and not out["found"]        # registries answer in many styles; one we can't read is not a "no"
    return out


@route("POST", "/api/sec/domain")
def domain(req):
    name = clean_host(req.arg("name"))
    if "." not in name or re.match(r"^[0-9.:a-f]+$", name) and (":" in name or name.replace(".", "").isdigit()):
        raise ApiError(400, "bad_domain", "Enter a registered domain, like example.com.")
    notes, out = [], None
    labels = name.split(".")
    tries = [".".join(labels[i:]) for i in range(max(0, len(labels) - 4), len(labels) - 1)]
    try:
        root = rdap_base(labels[-1])
        if not root:
            notes.append("This top-level domain has no RDAP service.")
        else:
            for t in tries:        # www.example.com is not registered itself; example.com is
                d = fetch_json(root.rstrip("/") + "/domain/" + t)
                if d:
                    out = rdap_parse(d)
                    out.update(found=True, queried=t, server=urlsplit(root).hostname)
                    break
            else:
                out = {"found": False, "queried": tries[-1], "source": "RDAP", "server": urlsplit(root).hostname}
    except ApiError as e:
        notes.append("RDAP did not work: " + e.message)
    if out is None:
        try:
            for t in tries:
                out = whois_lookup(t)
                out["queried"] = t
                if out["found"]:
                    break
        except (OSError, ApiError) as e:
            notes.append("WHOIS did not work: %s" % (e.message if isinstance(e, ApiError) else why_not(e)[1]))
            raise ApiError(502, "no_answer", " ".join(notes))
    out["notes"] = notes
    record("Domain registration", name, "%s from %s: %s" % (out["source"], out.get("server"), "registered" if out["found"] else "not found"))
    return out


# -- connection timing and ports ------------------------------------------
@route("POST", "/api/sec/connect")
def connect_test(req):
    host, port = clean_host(req.arg("host")), clean_port(req.json.get("port"), 443)
    ips = lookup(host, port)
    tries = []
    for i in range(4):
        t = time.monotonic()
        try:
            with socket.create_connection((ips[0], port), 4):
                pass
            tries.append({"ok": True, "ms": round((time.monotonic() - t) * 1000, 1)})
        except OSError as e:
            state, why = why_not(e)
            tries.append({"ok": False, "ms": round((time.monotonic() - t) * 1000, 1), "state": state, "why": why})
            if i:
                break
        time.sleep(0.2)
    good = [t["ms"] for t in tries if t["ok"]]
    record("Connection test", "%s port %d" % (host, port), "%d of %d connected" % (len(good), len(tries)))
    return {"host": host, "port": port, "ip": ips[0], "scope": scope(ips[0]), "others": ips[1:8], "tries": tries, "ok": bool(good),
            "best": min(good) if good else None, "average": round(sum(good) / len(good), 1) if good else None}


PORT_NAMES = {21: "FTP", 22: "SSH", 23: "Telnet", 25: "SMTP", 53: "DNS", 80: "HTTP", 110: "POP3", 139: "NetBIOS", 143: "IMAP", 443: "HTTPS",
              445: "SMB file sharing", 465: "SMTPS", 548: "Apple file sharing", 587: "Mail submission", 631: "Printing", 993: "IMAPS", 995: "POP3S",
              1883: "MQTT", 3000: "Development server", 3306: "MySQL", 3389: "Remote Desktop", 5000: "Development server", 5432: "PostgreSQL",
              5900: "Screen sharing (VNC)", 6379: "Redis", 8000: "Development server", 8080: "HTTP, alternative", 8443: "HTTPS, alternative",
              8787: "POCKET OS", 9100: "Printer", 32400: "Plex"}
PORT_RISK = {21: "FTP sends passwords unencrypted.", 23: "Telnet sends everything unencrypted. Use SSH instead.", 139: "Should not be reachable from the internet.",
             445: "Should not be reachable from the internet.", 3306: "Databases should not be reachable by other devices without a reason.",
             3389: "Should be behind a VPN, never open to the internet.", 5432: "Databases should not be reachable by other devices without a reason.",
             5900: "Should be behind a VPN, never open to the internet.", 6379: "Redis often has no password. It should only listen on its own machine."}


def parse_ports(raw):
    parts = raw if isinstance(raw, list) else [p for p in re.split(r"[\s,;]+", str(raw or "")) if p]
    if any("-" in str(p) for p in parts):
        raise ApiError(400, "no_ranges", "List each port, like 22, 80, 443. Ranges are not supported.")
    ports = sorted({clean_port(p) for p in parts})
    if not ports:
        raise ApiError(400, "missing", "Enter at least one port, like 22, 80, 443.")
    if len(ports) > 20:
        raise ApiError(400, "too_many", "Check at most 20 ports at a time.")
    return ports


@route("POST", "/api/sec/ports")
def port_check(req):
    """A plain, visible connection to each listed port of one host. It connects and hangs up; it sends nothing."""
    host, ports = clean_host(req.arg("host")), parse_ports(req.json.get("ports"))
    ip = lookup(host, ports[0])[0]
    where = scope(ip)
    if where == "multicast":
        raise ApiError(400, "bad_host", "That address stands for a group of devices. Enter one device.")
    if where == "public" and req.json.get("mine") is not True:
        raise ApiError(403, "confirm_own", "%s is on the public internet (%s). Only check a host that you own or have permission to test." % (host, ip), ip=ip)
    if not _scan_lock.acquire(False):
        raise ApiError(409, "busy", "Another port check is still running. Wait for it to finish.")
    try:
        def one(p):
            t = time.monotonic()
            try:
                with socket.create_connection((ip, p), 3):
                    state, why = "open", "Something accepts connections here."
            except OSError as e:
                state, why = why_not(e)
            return {"port": p, "name": PORT_NAMES.get(p, ""), "state": state, "why": why, "risk": PORT_RISK.get(p, "") if state == "open" else "",
                    "ms": int((time.monotonic() - t) * 1000)}
        with ThreadPoolExecutor(4) as pool:
            rows = list(pool.map(one, ports))
    finally:
        _scan_lock.release()
    is_open = [r["port"] for r in rows if r["state"] == "open"]
    record("Port check", "%s (%s)" % (host, ip), "ports %s; open: %s%s" % (", ".join(map(str, ports)), ", ".join(map(str, is_open)) or "none",
                                                                            "; you confirmed permission" if where == "public" else ""))
    return {"host": host, "ip": ip, "scope": where, "items": rows}


# -- HTTP headers ---------------------------------------------------------
def review_headers(url, pairs):
    """Explain the security headers of a final response. pairs: list of (name, value)."""
    have = {}
    for k, v in pairs:
        have.setdefault(k.lower(), []).append(v)
    https = url.lower().startswith("https:")
    out = []

    def add(name, state, why, fix=""):
        out.append({"name": name, "state": state, "value": " | ".join(have.get(name.lower(), []))[:600], "why": why, "fix": fix})

    v = (have.get("strict-transport-security") or [""])[0]
    m = re.search(r'max-age\s*=\s*"?(\d{1,12})', v, re.I)
    if not https:
        add("Strict-Transport-Security", "weak", "This page came over plain HTTP, so anyone on the network can read or change it. This header only works over HTTPS.", "Serve the site over HTTPS and redirect HTTP to it.")
    elif not m:
        add("Strict-Transport-Security", "missing", "Browsers may still try plain HTTP first, which can be intercepted.", "Strict-Transport-Security: max-age=31536000")
    elif int(m.group(1)) < 15552000:
        add("Strict-Transport-Security", "weak", "Tells browsers to use HTTPS only, but for less than half a year.", "Use max-age=31536000 once HTTPS works everywhere.")
    else:
        add("Strict-Transport-Security", "good", "Browsers will only use HTTPS for this site.")
    csp = ", ".join(have.get("content-security-policy", []))
    if not csp:
        add("Content-Security-Policy", "missing", "Lists what a page may load and run. Without it, injected script runs unhindered.", "Start with: default-src 'self'")
    else:
        d = {}
        for part in csp.split(";"):
            w = part.split()
            if w:
                d.setdefault(w[0].lower(), [x.lower() for x in w[1:]])
        src = d.get("script-src", d.get("default-src"))
        bad = []
        if src is None:
            bad.append("it does not limit scripts")
        else:
            strict = any(x.startswith(("'nonce-", "'sha256-", "'sha384-", "'sha512-")) for x in src)
            if "'unsafe-inline'" in src and not strict:
                bad.append("'unsafe-inline' lets injected script run")
            if "'unsafe-eval'" in src:
                bad.append("'unsafe-eval' lets text be run as code")
            if "'strict-dynamic'" not in src and {"*", "http:", "https:", "data:"} & set(src):
                bad.append("scripts may come from almost anywhere")
        add("Content-Security-Policy", "weak" if bad else "good", ("There is a policy, but " + "; ".join(bad) + ".") if bad else "Limits what the page may load and run.",
            "Move scripts into files and name the sources you use." if bad else "")
    if "x-content-type-options" in have and have["x-content-type-options"][0].strip().lower() == "nosniff":
        add("X-Content-Type-Options", "good", "Browsers will not guess a different file type.")
    else:
        add("X-Content-Type-Options", "missing", "Browsers may treat an uploaded text file as a script.", "X-Content-Type-Options: nosniff")
    xfo = (have.get("x-frame-options") or [""])[0].strip().lower()
    fa = next((d.split()[1:] for d in csp.lower().split(";") if d.split()[:1] == ["frame-ancestors"]), None)
    if fa is not None and {"*", "http:", "https:", "http://*", "https://*"} & set(fa):       # this rule wins over X-Frame-Options
        add("X-Frame-Options", "weak", "frame-ancestors in the content policy lets any site put this page in a frame, so it can be used to trick people into clicking.", "Content-Security-Policy: frame-ancestors 'self'")
    elif fa is not None or xfo in ("deny", "sameorigin"):
        add("X-Frame-Options", "good", "Other sites cannot put this page in a frame%s." % ("; frame-ancestors in the content policy does this" if fa is not None else ""))
    else:
        add("X-Frame-Options", "missing", "Another site can show this page in a hidden frame and trick people into clicking on it.", "Content-Security-Policy: frame-ancestors 'self'")
    ref = (have.get("referrer-policy") or [""])[-1].strip().lower()
    if not ref:
        add("Referrer-Policy", "info", "Not set. Current browsers then send only the site name to other sites, which is reasonable.", "Referrer-Policy: strict-origin-when-cross-origin")
    elif "unsafe-url" in ref:
        add("Referrer-Policy", "weak", "Full addresses, including anything private in them, are sent to other sites.", "Referrer-Policy: strict-origin-when-cross-origin")
    else:
        add("Referrer-Policy", "good", "Limits what other sites learn about where visitors came from.")
    if "permissions-policy" in have:
        add("Permissions-Policy", "good", "Limits features such as camera, microphone and location.")
    else:
        add("Permissions-Policy", "info", "Not set. Pages and frames can ask for the camera, microphone or location as usual.", "Permissions-Policy: camera=(), microphone=(), geolocation=()")
    if (have.get("access-control-allow-origin") or [""])[0].strip() == "*":
        cred = (have.get("access-control-allow-credentials") or [""])[0].strip().lower() == "true"
        add("Access-Control-Allow-Origin", "weak" if cred else "info", "Any website may read this response." + (" Combined with credentials this is a mistake; browsers refuse it." if cred else " Fine for public data."))
    for h in ("Server", "X-Powered-By", "X-AspNet-Version"):
        if re.search(r"\d+\.\d+", " ".join(have.get(h.lower(), []))):
            add(h, "info", "Shows an exact version, which makes it easier to look up known problems.", "Hide the version, and keep the software up to date.")
    for c in have.get("set-cookie", [])[:20]:
        name, attrs = c.split("=", 1)[0].strip()[:80], [a.strip().lower() for a in c.split(";")[1:]]
        lack = []
        if https and "secure" not in attrs:
            lack.append("Secure (it may be sent over plain HTTP)")
        if "httponly" not in attrs:
            lack.append("HttpOnly (scripts on the page can read it)")
        if not any(a.startswith("samesite") for a in attrs):
            lack.append("SameSite (other sites may cause it to be sent)")
        out.append({"name": "Cookie " + name, "state": "weak" if lack else "good", "value": "", "fix": "Add the missing attributes if this cookie holds a sign-in." if lack else "",
                    "why": ("Missing " + ", ".join(lack) + ".") if lack else "Has Secure, HttpOnly and SameSite."})
    return out


@route("POST", "/api/sec/headers")
def headers(req):
    url = req.arg("url").strip()
    if "://" not in url:
        url = "https://" + url
    if re.search(r"[\s\x00-\x1f]", url):
        raise ApiError(400, "bad_url", "An address cannot contain spaces.")
    hops, stopped, seen = [], "", set()
    while True:
        try:
            r = fetch(url, allow_bad_cert=True, public_only=bool(hops) and hops[0]["scope"] == "public")
        except ApiError as e:
            if not hops:
                raise
            stopped = "The redirect was not followed to the end: " + e.message
            break
        hops.append({k: r[k] for k in ("url", "status", "reason", "version", "headers", "ip", "scope", "ms", "tls_problem")})
        where = next((v for k, v in r["headers"] if k.lower() == "location"), None)
        if r["status"] not in (301, 302, 303, 307, 308) or not where:
            break
        seen.add(url)
        try:
            nxt = urljoin(url, where)
            u = urlsplit(nxt)
            if u.scheme not in ("http", "https"):
                stopped = "It redirects to “%s”, which is not a web address, so that was not opened." % nxt[:200]
            elif nxt in seen:
                stopped = "The redirects go round in a circle."
            elif len(hops) >= 8:
                stopped = "Stopped after 8 redirects."
        except ValueError:
            stopped = "It redirects to an address that does not work: %s" % where[:200]
        if stopped:
            hops[-1]["next"] = where[:500]
            break
        hops[-1]["next"] = nxt
        url = nxt
    last = hops[-1]
    record("Headers", hops[0]["url"], "status %d after %d redirect(s)" % (last["status"], len(hops) - 1))
    return {"hops": hops, "final": last["url"], "stopped": stopped, "review": review_headers(last["url"], last["headers"])}


# -- certificates ---------------------------------------------------------
OIDS = {"2.5.4.3": "CN", "2.5.4.5": "serialNumber", "2.5.4.6": "C", "2.5.4.7": "L", "2.5.4.8": "ST", "2.5.4.10": "O", "2.5.4.11": "OU",
        "1.2.840.113549.1.9.1": "email", "0.9.2342.19200300.100.1.25": "DC", "1.2.840.113549.1.1.1": "RSA", "1.2.840.10045.2.1": "EC",
        "1.3.101.112": "Ed25519", "1.3.101.113": "Ed448", "1.2.840.113549.1.1.4": "MD5 with RSA", "1.2.840.113549.1.1.5": "SHA-1 with RSA",
        "1.2.840.113549.1.1.10": "RSA-PSS", "1.2.840.113549.1.1.11": "SHA-256 with RSA", "1.2.840.113549.1.1.12": "SHA-384 with RSA",
        "1.2.840.113549.1.1.13": "SHA-512 with RSA", "1.2.840.10045.4.1": "SHA-1 with ECDSA", "1.2.840.10045.4.3.2": "SHA-256 with ECDSA",
        "1.2.840.10045.4.3.3": "SHA-384 with ECDSA", "1.2.840.10045.4.3.4": "SHA-512 with ECDSA", "1.2.840.10045.3.1.7": "P-256",
        "1.3.132.0.34": "P-384", "1.3.132.0.35": "P-521", "1.3.132.0.10": "secp256k1", "1.3.6.1.5.5.7.3.1": "web server",
        "1.3.6.1.5.5.7.3.2": "client sign-in", "1.3.6.1.5.5.7.3.3": "code signing", "1.3.6.1.5.5.7.3.4": "email", "1.3.6.1.5.5.7.3.8": "time stamping"}


class Der:
    """Just enough DER to read a certificate: tag, length, value, with every length checked."""

    def __init__(self, data, at=0, end=None):
        self.data, self.at, self.end = data, at, len(data) if end is None else end

    def more(self):
        return self.at < self.end

    def peek(self):
        return self.data[self.at] if self.more() else None

    def next(self):
        d, at = self.data, self.at
        if at + 2 > self.end:
            raise ValueError("the certificate ends too early")
        tag, n = d[at], d[at + 1]
        at += 2
        if tag & 31 == 31:
            raise ValueError("unsupported tag")
        if n & 0x80:
            k = n & 0x7F
            if not 1 <= k <= 4 or at + k > self.end:
                raise ValueError("bad length")
            n = int.from_bytes(d[at:at + k], "big")
            at += k
        if at + n > self.end:
            raise ValueError("a length runs past the end")
        self.at = at + n
        return tag, Der(d, at, at + n)

    def expect(self, tag):
        t, v = self.next()
        if t != tag:
            raise ValueError("unexpected content (0x%02x)" % t)
        return v

    def raw(self):
        return self.data[self.at:self.end]


def der_oid(b):
    if not b:
        raise ValueError("empty identifier")
    out, n = [], 0
    for i, x in enumerate(b[:64]):
        n = n << 7 | x & 0x7F
        if not x & 0x80:
            if not out:
                out += [min(n // 40, 2), n - 40 * min(n // 40, 2)]
            else:
                out.append(n)
            n = 0
    return ".".join(map(str, out))


def der_text(tag, raw):
    return raw.decode({0x1E: "utf-16-be", 0x14: "latin-1", 0x1C: "utf-32-be"}.get(tag, "utf-8"), "replace")[:500]


def der_name(node):
    out = []
    while node.more() and len(out) < 40:
        rdn = node.expect(0x31)
        while rdn.more():
            pair = rdn.expect(0x30)
            oid = der_oid(pair.expect(6).raw())
            tag, v = pair.next()
            out.append((OIDS.get(oid, oid), der_text(tag, v.raw())))
    return out


def der_time(tag, raw):
    s = raw.decode("ascii", "replace").rstrip("Z")
    if tag == 0x17:
        s = ("19" if int(s[:2]) >= 50 else "20") + s
    return calendar.timegm((int(s[:4]), int(s[4:6]), int(s[6:8]), int(s[8:10]), int(s[10:12]), int(s[12:14] or 0)))


def parse_cert(der):
    """Read an X.509 certificate without trusting any of it. Raises ValueError when it makes no sense."""
    top = Der(der).expect(0x30)
    tbs = top.expect(0x30)
    out = {"version": 1, "sans": [], "ca": False, "usage": [], "notes": [], "size": len(der),
           "sha256": hashlib.sha256(der).hexdigest(), "sha1": hashlib.sha1(der).hexdigest()}
    if tbs.peek() == 0xA0:
        out["version"] = int.from_bytes(tbs.next()[1].expect(2).raw(), "big") + 1
    out["serial"] = tbs.expect(2).raw().hex()
    oid = der_oid(tbs.expect(0x30).expect(6).raw())
    out["signature"] = OIDS.get(oid, oid)
    issuer_raw = tbs.expect(0x30)
    issuer_bytes = issuer_raw.raw()
    out["issuer"] = der_name(issuer_raw)
    val = tbs.expect(0x30)
    t, v = val.next()
    out["from"] = der_time(t, v.raw())
    t, v = val.next()
    out["to"] = der_time(t, v.raw())
    subject_raw = tbs.expect(0x30)
    out["self_issued"] = subject_raw.raw() == issuer_bytes
    out["subject"] = der_name(subject_raw)
    spki = tbs.expect(0x30)
    alg = spki.expect(0x30)
    oid = der_oid(alg.expect(6).raw())
    key = {"type": OIDS.get(oid, oid), "bits": None, "curve": ""}
    if key["type"] == "EC" and alg.peek() == 6:
        c = der_oid(alg.next()[1].raw())
        key["curve"] = OIDS.get(c, c)
    elif key["type"] == "RSA":
        bits = spki.expect(3).raw()
        n = Der(bits[1:]).expect(0x30).expect(2).raw()
        key["bits"] = int.from_bytes(n, "big").bit_length()
    out["key"] = key
    while tbs.more():
        tag, node = tbs.next()
        if tag != 0xA3:
            continue
        exts = node.expect(0x30)
        for _ in range(60):
            if not exts.more():
                break
            ext = exts.expect(0x30)
            oid = der_oid(ext.expect(6).raw())
            if ext.peek() == 1:
                ext.next()
            body = Der(ext.expect(4).raw())
            if oid == "2.5.29.17":
                names = body.expect(0x30)
                while names.more() and len(out["sans"]) < 500:
                    t, v = names.next()
                    if t == 0x82:
                        out["sans"].append(v.raw().decode("ascii", "replace"))
                    elif t == 0x87 and len(v.raw()) in (4, 16):
                        out["sans"].append(str(ipaddress.ip_address(v.raw())))
                    elif t in (0x81, 0x86):
                        out["sans"].append(v.raw().decode("utf-8", "replace"))
            elif oid == "2.5.29.19":
                bc = body.expect(0x30)
                out["ca"] = bc.peek() == 1 and bc.next()[1].raw() not in (b"", b"\0")
            elif oid == "2.5.29.37":
                seq = body.expect(0x30)
                while seq.more():
                    o = der_oid(seq.expect(6).raw())
                    out["usage"].append(OIDS.get(o, o))
    now = time.time()
    if now > out["to"]:
        out["notes"].append("It expired %d days ago." % ((now - out["to"]) // 86400))
    elif now < out["from"]:
        out["notes"].append("It is not valid yet.")
    elif out["to"] - now < 21 * 86400:
        out["notes"].append("It expires in %d days. It should be renewed soon." % ((out["to"] - now) // 86400))
    if out["self_issued"]:
        out["notes"].append("Its issuer is itself (self-signed)%s." % (", as root authorities are" if out["ca"] else ""))
    if key["type"] == "RSA" and key["bits"] < 2048:
        out["notes"].append("A %d-bit RSA key is too short. Use at least 2048 bits." % key["bits"])
    if re.match(r"MD5|SHA-1 ", out["signature"]):
        out["notes"].append("It is signed with %s, which is no longer safe." % out["signature"])
    return out


def cert_covers(cert, host):
    host = host.lower().rstrip(".")
    for n in (s.lower() for s in cert["sans"]):
        if n == host:
            return True
        if n.startswith("*.") and "." in host and host.split(".", 1)[1] == n[2:]:
            return True
    return False


def cert_from_text(text):
    m = re.search(r"-----BEGIN CERTIFICATE-----([A-Za-z0-9+/=\s]+)-----END CERTIFICATE-----", text)
    try:
        return base64.b64decode(re.sub(r"\s", "", m.group(1)), validate=True)
    except (AttributeError, ValueError):
        raise ApiError(400, "bad_cert", "Paste a certificate that starts with -----BEGIN CERTIFICATE-----")


@route("POST", "/api/sec/cert")
def read_cert(req):
    """Read a pasted PEM certificate or a .pem, .crt or .der file. Works without the ssl module."""
    if req.json.get("path"):
        path = fs.resolve(req.arg("path"))
        with open(path, "rb") as f:
            data = f.read(200000)
        der = data if data[:1] == b"\x30" else cert_from_text(data.decode("latin-1"))
    else:
        der = cert_from_text(req.arg("pem")[:200000])
    try:
        return {"cert": parse_cert(der)}
    except (ValueError, IndexError, OverflowError) as e:
        raise ApiError(422, "bad_cert", "This certificate could not be read: %s." % e)


def inspect_tls(host, port, ips):
    ssl = need_ssl()
    try:
        s = tls_wrap(ips[0], port, host, False)
    except ssl.SSLError as e:
        raise ApiError(502, "tls_failed", "%s answered on port %d, but not with TLS that this system accepts (%s)." % (host, port, getattr(e, "reason", None) or e))
    except OSError as e:
        raise ApiError(502, "tls_failed", "Could not connect to %s port %d. %s" % (host, port, why_not(e)[1]))
    with s:
        der, version, cipher = s.getpeercert(True), s.version(), s.cipher()
        chain = []
        try:
            chain = [c for c in s.get_unverified_chain() or [] if isinstance(c, bytes)]     # Python 3.13 and newer
        except AttributeError:
            pass
    out = {"host": host, "port": port, "ip": ips[0], "scope": scope(ips[0]), "protocol": version, "cipher": cipher and cipher[0], "problem": None, "chain": []}
    try:
        out["cert"] = parse_cert(der)
        out["covers"] = cert_covers(out["cert"], host)
    except (ValueError, IndexError, TypeError) as e:
        out["cert"], out["covers"] = None, None
        out["unreadable"] = "The certificate could not be read: %s." % e
    for c in chain[1:8]:
        try:
            p = parse_cert(c)
            out["chain"].append({k: p[k] for k in ("subject", "issuer", "to", "ca")})
        except (ValueError, IndexError):
            continue
    try:
        with tls_wrap(ips[0], port, host, True):
            out["trusted"] = True
    except OSError as e:
        out["trusted"] = False
        out["problem"] = tls_problem(e) or {"code": None, "reason": str(e)[:200], "why": "The second, strict connection failed, so trust could not be checked."}
    out["protocol_note"] = "" if version in ("TLSv1.2", "TLSv1.3") else "This protocol version is out of date. Servers should offer TLS 1.2 or 1.3."
    return out


@route("POST", "/api/sec/tls")
def tls(req):
    host, port = clean_host(req.arg("host")), clean_port(req.json.get("port"), 443)
    need_ssl()
    out = inspect_tls(host, port, lookup(host, port))
    record("Certificate", "%s port %d" % (host, port), "trusted" if out["trusted"] else "not trusted: " + out["problem"]["reason"])
    return out


# -- tokens ---------------------------------------------------------------
@route("POST", "/api/sec/jwt")
def jwt_verify(req):
    """Check an HMAC signature. The secret comes from you, is used once and is not stored."""
    token, secret = req.arg("token").strip(), req.arg("secret")
    parts = token.split(".")
    try:
        head = json.loads(base64.urlsafe_b64decode(parts[0] + "=" * (-len(parts[0]) % 4)))
        sig = base64.urlsafe_b64decode(parts[2] + "=" * (-len(parts[2]) % 4))
        alg = {"HS256": "sha256", "HS384": "sha384", "HS512": "sha512"}.get(head["alg"])
    except (IndexError, ValueError, KeyError, TypeError):
        raise ApiError(400, "bad_token", "That is not a complete signed token.")
    if not alg:
        raise ApiError(400, "bad_alg", "This token uses %s. Only HS256, HS384 and HS512 can be checked with a shared secret." % str(head["alg"])[:20])
    good = hmac.new(secret.encode(), (parts[0] + "." + parts[1]).encode(), alg).digest()
    return {"valid": hmac.compare_digest(good, sig), "alg": head["alg"]}


# -- file inspector -------------------------------------------------------
MAGIC = [(b"\xff\xd8\xff", "JPEG image", ("jpg", "jpeg", "jpe")), (b"\x89PNG\r\n\x1a\n", "PNG image", ("png",)), (b"GIF8", "GIF image", ("gif",)),
         (b"%PDF-", "PDF document", ("pdf",)), (b"PK\x03\x04", "ZIP archive", ("zip", "docx", "xlsx", "pptx", "jar", "apk", "epub", "odt", "ods", "ipa", "whl", "cbz")),
         (b"PK\x05\x06", "ZIP archive (empty)", ("zip",)), (b"\x7fELF", "Linux program (ELF)", ("", "so", "o", "bin", "elf")), (b"MZ", "Windows program", ("exe", "dll", "sys", "scr")),
         (b"\x1f\x8b", "gzip data", ("gz", "tgz")), (b"BZh", "bzip2 data", ("bz2",)), (b"\xfd7zXZ\0", "xz data", ("xz",)), (b"7z\xbc\xaf\x27\x1c", "7-Zip archive", ("7z",)),
         (b"Rar!\x1a\x07", "RAR archive", ("rar",)), (b"SQLite format 3\0", "SQLite database", ("db", "sqlite", "sqlite3")), (b"ID3", "MP3 audio", ("mp3",)), (b"\xff\xfb", "MP3 audio", ("mp3",)),
         (b"OggS", "Ogg media", ("ogg", "oga", "ogv", "opus")), (b"fLaC", "FLAC audio", ("flac",)), (b"\xca\xfe\xba\xbe", "Java class or macOS program", ("class", "dylib", "")),
         (b"\xcf\xfa\xed\xfe", "macOS or iOS program", ("", "dylib")), (b"II*\0", "TIFF image", ("tif", "tiff", "dng")), (b"MM\0*", "TIFF image", ("tif", "tiff")), (b"BM", "BMP image", ("bmp",)),
         (b"\0\0\1\0", "icon", ("ico",)), (b"wOFF", "web font", ("woff",)), (b"wOF2", "web font", ("woff2",)), (b"{\\rtf", "RTF document", ("rtf",)),
         (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "older Office document", ("doc", "xls", "ppt", "msi")), (b"GDPC", "Godot package", ("pck",)),
         (b"-----BEGIN CERTIFICATE", "certificate (text)", ("pem", "crt", "cer")), (b"-----BEGIN", "key or certificate (text)", ("pem", "key", "crt", "asc", "")), (b"bplist", "Apple property list", ("plist",)),
         (b"\xd4\xc3\xb2\xa1", "network capture", ("pcap", "cap")), (b"\n\r\r\n", "network capture", ("pcapng",))]
BINARY_EXT = {e for _, _, es in MAGIC for e in es if e} | {"heic", "mp4", "mov", "webp", "wav", "tar"}


def sniff(head):
    """(description, extensions that fit) from the first bytes."""
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"heic", b"heix", b"mif1", b"msf1", b"hevc"):
            return "HEIC image", ("heic", "heif")
        if brand == b"avif":
            return "AVIF image", ("avif",)
        return ("QuickTime video", ("mov",)) if brand == b"qt  " else ("M4A audio", ("m4a", "m4b")) if brand[:3] == b"M4A" else ("MP4 video", ("mp4", "m4v", "mov"))
    if head[:4] == b"RIFF":
        k = head[8:12]
        return {b"WAVE": ("WAV audio", ("wav",)), b"WEBP": ("WebP image", ("webp",)), b"AVI ": ("AVI video", ("avi",))}.get(k, ("RIFF data", ()))
    if head[257:262] == b"ustar":
        return "tar archive", ("tar",)
    for sig, name, exts in MAGIC:
        if head.startswith(sig) and not (sig in (b"MZ", b"BM") and b"\0" not in head[:512]):
            return name, exts
    if head.startswith(b"#!"):
        return "script for " + head[2:80].split(b"\n")[0].decode("utf-8", "replace").strip(), None
    if not head:
        return "empty file", None
    if b"\0" not in head:
        try:
            text = head.decode("utf-8")
        except UnicodeDecodeError as e:
            text = head[:e.start].decode("utf-8") if e.start > len(head) - 4 else None
        if text is None:
            return ("text in an older encoding", None) if sum(b < 9 or 13 < b < 32 for b in head) == 0 else ("unknown binary data", ())
        low = text.lstrip().lower()
        return ("HTML page" if low.startswith(("<!doctype html", "<html")) else "XML or SVG text" if low.startswith(("<?xml", "<svg")) else "plain text"), None
    return "unknown binary data", ()


def entropy(data):
    if not data:
        return 0.0
    n = float(len(data))
    return -sum(c / n * math.log(c / n, 2) for c in Counter(data).values())


EXIF_TAGS = {0x010E: "Description", 0x010F: "Camera maker", 0x0110: "Camera model", 0x0112: "Orientation", 0x0131: "Software", 0x0132: "Changed",
             0x013B: "Artist", 0x8298: "Copyright", 0x9003: "Taken", 0x9004: "Digitised", 0x9010: "Time zone", 0x9011: "Time zone when taken", 0x829A: "Exposure time",
             0x829D: "Aperture", 0x8827: "ISO", 0x920A: "Focal length", 0xA002: "Width", 0xA003: "Height", 0xA430: "Owner", 0xA431: "Camera serial number",
             0xA433: "Lens maker", 0xA434: "Lens model", 0xA435: "Lens serial number", 0x9C9B: "Title", 0x9C9C: "Comment", 0x9C9D: "Author"}


def parse_tiff(t):
    """EXIF lives in a small TIFF structure. Offsets come from the file, so each one is checked."""
    if t[:2] not in (b"II", b"MM"):
        return {}
    e = "<" if t[:2] == b"II" else ">"
    sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 7: 1, 9: 4, 10: 8}

    def ifd(at):
        out = {}
        if at + 2 > len(t):
            return out
        for i in range(min(struct.unpack(e + "H", t[at:at + 2])[0], 200)):
            p = at + 2 + i * 12
            if p + 12 > len(t):
                break
            tag, kind, n = struct.unpack(e + "HHI", t[p:p + 8])
            size = sizes.get(kind, 0) * n
            if not size or size > 65536:
                continue
            q = p + 8 if size <= 4 else struct.unpack(e + "I", t[p + 8:p + 12])[0]
            raw = t[q:q + size]
            if len(raw) < size:
                continue
            if kind == 2:
                out[tag] = raw.split(b"\0")[0].decode("utf-8", "replace").strip()
            elif kind in (5, 10):
                v = struct.unpack(e + ("II" if kind == 5 else "ii") * n, raw)
                out[tag] = [a / float(b) if b else 0.0 for a, b in zip(v[::2], v[1::2])]
            elif kind in (3, 4, 9):
                out[tag] = list(struct.unpack(e + {3: "H", 4: "I", 9: "i"}[kind] * n, raw))
            else:
                out[tag] = raw
        return out
    if len(t) < 8:
        return {}
    first = ifd(struct.unpack(e + "I", t[4:8])[0])
    rows, gps = {}, None

    def show(v):
        if isinstance(v, bytes):
            return v.decode("utf-16-le", "replace").rstrip("\0")
        if isinstance(v, list):
            return ", ".join("%g" % x for x in v[:8])
        return v
    sub = first.get(0x8769)
    for d in (first, ifd(sub[0]) if isinstance(sub, list) and sub else {}):
        for tag, name in EXIF_TAGS.items():
            if tag in d and str(show(d[tag])).strip():
                rows[name] = str(show(d[tag]))[:300]
    if rows.get("Exposure time"):
        try:
            x = float(rows["Exposure time"])
            rows["Exposure time"] = "1/%d s" % round(1 / x) if 0 < x < 1 else "%g s" % x
        except ValueError:
            pass
    g = first.get(0x8825)
    g = ifd(g[0]) if isinstance(g, list) and g else {}
    try:
        lat, lon = ([v[0] + v[1] / 60 + v[2] / 3600 for v in (g[2], g[4])])
        lat, lon = -lat if g.get(1) == "S" else lat, -lon if g.get(3) == "W" else lon
        if -90 <= lat <= 90 and -180 <= lon <= 180:
            gps = {"lat": round(lat, 6), "lon": round(lon, 6)}
            if isinstance(g.get(6), list) and g[6]:
                gps["alt"] = round(g[6][0], 1)
            if g.get(29):
                gps["date"] = str(g[29])[:40]
    except (KeyError, IndexError, TypeError):
        pass
    return {"rows": rows, "gps": gps}


PLACE = "Details in XMP form, with a location"


def jpeg_exif(data):
    at = 2
    while at + 4 <= len(data) and data[at] == 0xFF:
        m, n = data[at + 1], struct.unpack("!H", data[at + 2:at + 4])[0]
        if m == 0xDA or n < 2:
            break
        if m == 0xE1 and data[at + 4:at + 10] == b"Exif\0\0":
            return parse_tiff(data[at + 10:at + 2 + n])
        at += 2 + n
    return {}


def png_info(f, size):
    import zlib
    rows, exif, at = [], {}, 8
    for _ in range(2000):
        f.seek(at)
        head = f.read(8)
        if len(head) < 8:
            break
        n, kind = struct.unpack("!I4s", head)
        if n > size:
            break
        if kind == b"IHDR":
            d = f.read(13)
            if len(d) == 13:
                rows.append(("Size", "%d by %d pixels" % struct.unpack("!II", d[:8])))
        elif kind in (b"tEXt", b"zTXt", b"iTXt") and n < 1 << 20 and len(rows) < 50:
            k, _, rest = f.read(n).partition(b"\0")
            try:
                if kind == b"zTXt":
                    rest = zlib.decompressobj().decompress(rest[1:], 20000)
                elif kind == b"iTXt":
                    packed = rest[:1] == b"\1"
                    rest = rest[2:].split(b"\0", 2)[2]
                    if packed:
                        rest = zlib.decompressobj().decompress(rest, 4 << 20)
                        if b"GPSLatitude" in rest:
                            rest = PLACE.encode()
            except (zlib.error, IndexError):
                rest = b"(damaged)"
            rows.append((k.decode("latin-1")[:80], rest[:2000].decode("utf-8" if kind == b"iTXt" else "latin-1", "replace")))
        elif kind == b"eXIf" and n < 1 << 20:
            exif = parse_tiff(f.read(n))
        elif kind == b"IEND":
            extra = size - (at + 12)
            if extra > 0:
                rows.append(("After the end", "%d bytes follow the end of the image. That can be harmless, or something hidden." % extra))
            break
        at += 12 + n
    return rows, exif


def pdf_info(data):
    rows = [("Version", data[5:8].decode("latin-1"))]
    for k, label in ((b"Title", "Title"), (b"Author", "Author"), (b"Creator", "Made with"), (b"Producer", "Produced by"), (b"CreationDate", "Created"), (b"ModDate", "Changed")):
        m = re.search(rb"/" + k + rb"\s{0,4}(?:\(((?:[^()\\]|\\.){0,400})\)|<([0-9A-Fa-f]{0,800})>)", data)
        if m:
            try:
                raw = bytes.fromhex(m.group(2).decode()) if m.group(2) else re.sub(rb"\\([()\\])", rb"\1", m.group(1) or b"")
            except ValueError:
                raw = b""
            v = raw[2:].decode("utf-16-be", "replace") if raw[:2] == b"\xfe\xff" else raw.decode("latin-1")
            if v.strip():
                rows.append((label, v[:300]))
    pages = len(re.findall(rb"/Type\s{0,4}/Page(?![A-Za-z])", data))
    if pages:
        rows.append(("Pages", str(pages)))
    warn = [why for k, why in ((rb"/JavaScript|/JS\b", "It contains JavaScript, which can run when it is opened."), (rb"/OpenAction|/AA\b", "It does something by itself when it is opened."),
                               (rb"/Launch\b", "It tries to start another program."), (rb"/EmbeddedFile", "Other files are attached inside it."),
                               (rb"/Encrypt\b", "It is encrypted, so most of its details cannot be read here.")) if re.search(k, data)]
    return rows, warn


def zip_info(path, size):
    import zipfile
    with open(path, "rb") as f:
        f.seek(max(0, size - 65557))
        tail = f.read()
    at = tail.rfind(b"PK\5\6")
    if at < 0 or len(tail) - at < 22:
        return None, ["The list of contents is missing or damaged."]
    if struct.unpack("<I", tail[at + 12:at + 16])[0] > 4 * 1024 * 1024:
        return None, ["It contains a very large number of files, so the list was not read."]
    warn, items = [], []
    try:
        with zipfile.ZipFile(path) as z:
            infos = z.infolist()
    except (zipfile.BadZipFile, ValueError, OSError, NotImplementedError):
        return None, ["The archive is damaged."]
    total, packed = sum(i.file_size for i in infos), sum(i.compress_size for i in infos)
    for i in infos[:200]:
        items.append({"name": i.filename[:300], "size": i.file_size, "date": "%04d-%02d-%02d %02d:%02d" % i.date_time[:5], "encrypted": bool(i.flag_bits & 1)})
    if any(i.filename.startswith("/") or ".." in i.filename.replace("\\", "/").split("/") for i in infos):
        warn.append("A file name tries to escape the folder it is unpacked into (path traversal).")
    if any(i.flag_bits & 1 for i in infos):
        warn.append("Some files are protected with a password.")
    if total > 100 * 1024 * 1024 and total > 200 * max(1, packed):
        warn.append("It unpacks to %d MB from %d KB. That is typical of a zip bomb." % (total // 1048576, packed // 1024))
    if any(re.search(r"\.(jpg|jpeg|png|pdf|docx?|xlsx?|txt)\s*\.(exe|scr|js|vbs|bat|cmd|com|lnk)$", i.filename, re.I) for i in infos):
        warn.append("A program is disguised with a double extension.")
    if any(i.filename.lower().endswith("vbaproject.bin") for i in infos):
        warn.append("This Office document contains macros.")
    return {"count": len(infos), "total": total, "items": items}, warn


SAMPLE = 1024 * 1024


def inspect_file(path):
    st = os.stat(path)
    if not stat.S_ISREG(st.st_mode):
        raise ApiError(400, "not_file", "That is not a regular file.")
    with open(path, "rb") as f:
        data = f.read(SAMPLE)
        kind, fits = sniff(data[:8192])
        name = fs.clean(os.path.basename(path))
        ext = name.rsplit(".", 1)[1].lower() if "." in name.strip(".") else ""
        out = {"path": path, "name": name, "size": st.st_size, "kind": kind, "ext": ext, "mode": stat.S_IMODE(st.st_mode), "modestr": stat.filemode(st.st_mode),
               "uid": st.st_uid, "gid": st.st_gid, "links": st.st_nlink, "mtime": st.st_mtime, "atime": st.st_atime, "ctime": st.st_ctime,
               "warnings": [], "rows": [], "exif": {}, "zip": None, "sampled": st.st_size > SAMPLE}
        warn = out["warnings"]
        if fits and ext not in fits:
            if ext or "" not in fits:
                warn.append("The content is %s, but the name ends in “%s”. A wrong extension can be an accident or a disguise." % (kind, "." + ext if ext else "nothing"))
        elif fits is None and ext in BINARY_EXT and data and not (ext in ("pem", "crt", "cer", "asc", "key", "bin", "o", "plist")):
            warn.append("The name ends in “.%s”, but the content is %s." % (ext, kind))
        if kind == "JPEG image":
            out["exif"] = jpeg_exif(data)
            if b"GPSLatitude" in data and not out["exif"].get("gps"):
                warn.append("The photo names the place where it was taken in a second block of details (XMP). Remove the location before you share it.")
        elif kind == "HEIC image":
            at = data.find(b"Exif\0\0")
            if at >= 0:
                out["exif"] = parse_tiff(data[at + 6:at + 70000])
                out["rows"].append(("Note", "Details were found by searching the HEIC file, not by reading its full structure."))
        elif kind == "TIFF image":
            out["exif"] = parse_tiff(data)
        elif kind == "PNG image":
            out["rows"], out["exif"] = png_info(f, st.st_size)
            f.seek(0)
            if b"GPSLatitude" in data and not out["exif"].get("gps") or any(r[1] == PLACE for r in out["rows"]):
                warn.append("The picture names the place where it was taken in its text details (XMP). Remove the location before you share it.")
        elif kind == "PDF document":
            if st.st_size > SAMPLE:                 # the details are usually at the end
                f.seek(max(SAMPLE, st.st_size - SAMPLE))
                data += f.read(SAMPLE)
            out["rows"], w = pdf_info(data)
            warn += w
            out["rows"].append(("Note", "Only uncompressed parts of the PDF are searched, so something may be missed."))
        elif kind.startswith("ZIP"):
            out["zip"], w = zip_info(path, st.st_size)
            warn += w
    out["exif"] = out["exif"] or {"rows": {}, "gps": None}
    if out["exif"].get("gps"):
        warn.append("The photo contains the exact place where it was taken. Remove the location before you share it with people who should not know.")
    if out["mode"] & 0o002:
        warn.append("Every user on this system may change this file.")
    if out["mode"] & 0o6000:
        warn.append("This program runs with its owner's rights (setuid or setgid).")
    if (kind.startswith("script") or "program" in kind) and ext in ("jpg", "jpeg", "png", "pdf", "txt", "doc", "docx", "mp3", "mp4"):
        warn.append("This is a program with the name of a document.")
    e = entropy(data[:256 * 1024])
    out["entropy"] = round(e, 2)
    packed = re.match(r"JPEG|PNG|ZIP|gzip|bzip2|xz|7-Zip|RAR|HEIC|MP|M4A|WebP|FLAC|Ogg|QuickTime|PDF|web font|AVIF|GIF", kind)
    out["entropy_note"] = "Empty." if not data else "High, as expected for compressed data." if e > 7.5 and packed else \
        "High. The content is compressed or encrypted." if e > 7.5 else "Typical of programs and mixed data." if e > 5.5 else "Typical of text and simple data." if e > 1 else "Almost all the same byte."
    out["strings"] = [s.decode("ascii")[:200] for s in re.findall(rb"[\x20-\x7e]{6,400}", data[:SAMPLE])[:200]]
    return out


@route("GET", "/api/sec/file")
def file_info(req):
    return inspect_file(fs.resolve(req.q("path")))


# -- log analyser ---------------------------------------------------------
MONTHS = {m: i + 1 for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split())}
WEB_LINE = re.compile(r'^(\S+) (\S+) (\S+) \[([^\]]{10,40})\] "((?:[^"\\]|\\.)*)" (\d{3}) (\S+)(?: "((?:[^"\\]|\\.)*)" "((?:[^"\\]|\\.)*)")?')
OWN_LINE = re.compile(r'^(\d\d:\d\d:\d\d)  "([^"]*)" (\d{3}) (\S+)')
SYS_LINE = re.compile(r"^(?:<\d+>)?(?:([A-Z][a-z]{2}) +(\d{1,2}) (\d\d):(\d\d):(\d\d)|(\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d)\S*) (?:(\S*[^\s:]) )?([^:\[\s]{1,60})(?:\[(\d+)\])?: ?(.*)$")
IP_IN = re.compile(r"(?:from|rhost=|\[)\s*((?:\d{1,3}\.){3}\d{1,3}|[0-9a-fA-F]*:[0-9a-fA-F:]+:[0-9a-fA-F]*)")
WEB_SIGNS = [
    ("traversal", "Attempts to leave the web folder", re.compile(r"\.\./|\.\.%2f|%2e%2e|%252e|/etc/passwd", re.I),
     "The request contains ../ or a system file name, trying to read files outside the site. A 200 or 206 answer deserves a closer look."),
    ("sqli", "Possible SQL injection attempts", re.compile(r"(?:'|%27)(?:\s|\+|%20|/\*)*(?:or|and|union|;|--)\b|union(?:\s|\+|%20)+(?:all(?:\s|\+|%20)+)?select|(?:\s|\+|%20)or(?:\s|\+|%20)+1(?:=|%3d)1|sleep\(\d|information_schema", re.I),
     "The request contains pieces of database language. It shows that someone tried, not that it worked."),
    ("xss", "Possible script injection attempts", re.compile(r"<script|%3cscript|javascript:|onerror(?:=|%3d)|%3csvg|%3cimg", re.I),
     "The request tries to place script in a page. It matters if the site shows this text back without escaping it."),
    ("probe", "Looking for sensitive files", re.compile(r"/\.env|/\.git/|/\.aws|/wp-login|/wp-admin|/phpmyadmin|/\.ssh|/id_rsa|\.(?:bak|sql|old)(?:\?| |$)|/xmlrpc\.php|/actuator|/cgi-bin/", re.I),
     "Automated scanners ask every site for these. Make sure none of them answered with status 200."),
    ("command", "Possible command injection attempts", re.compile(r"(?:;|\||%3b|%7c|`|\$\()(?:\s|\+|%20)*(?:cat|wget|curl|nc|bash|sh|id|whoami|ping)\b", re.I),
     "The request contains shell commands."),
]
SCANNER = re.compile(r"sqlmap|nikto|nmap|masscan|zgrab|gobuster|dirbuster|wpscan|nuclei|acunetix|nessus|feroxbuster|ffuf", re.I)


def web_time(s):
    m = re.match(r"^(\d{1,2})/([A-Z][a-z]{2})/(\d{4})[: ](\d\d):(\d\d):(\d\d)(?: ([+-])(\d\d)(\d\d))?", s)
    if not m or m.group(2) not in MONTHS:
        return None
    t = calendar.timegm((int(m.group(3)), MONTHS[m.group(2)], int(m.group(1)), int(m.group(4)), int(m.group(5)), int(m.group(6))))
    if m.group(7):
        t -= (1 if m.group(7) == "+" else -1) * (int(m.group(8)) * 3600 + int(m.group(9)) * 60)
    return t


def parse_line(line, year):
    """One log line as a dict with kind web, own, sys or None."""
    if '"' in line:
        m = WEB_LINE.match(line)
        if m:
            req = m.group(5).split(" ")
            return {"kind": "web", "ip": m.group(1), "user": m.group(3), "t": web_time(m.group(4)), "method": req[0][:12], "path": (req[1] if len(req) > 1 else "")[:500],
                    "status": int(m.group(6)), "size": int(m.group(7)) if m.group(7).isdigit() else 0, "agent": (m.group(9) or "")[:300]}
        m = OWN_LINE.match(line)
        if m:
            req = m.group(2).split(" ")
            h = m.group(1).split(":")
            return {"kind": "own", "ip": "", "user": "-", "t": int(h[0]) * 3600 + int(h[1]) * 60 + int(h[2]), "method": req[0][:12], "path": (req[1] if len(req) > 1 else "")[:500],
                    "status": int(m.group(3)), "size": 0, "agent": ""}
    m = SYS_LINE.match(line)
    if m and (m.group(7) or m.group(9) or m.group(8) in ("sudo", "su", "doas", "login", "sshd", "dropbear", "CRON", "cron")):        # the computer's name may be missing, but then a process number shows it is a system log
        try:
            if m.group(6):
                t = calendar.timegm(time.strptime(m.group(6).replace("T", " "), "%Y-%m-%d %H:%M:%S"))
            else:
                t = calendar.timegm((year, MONTHS[m.group(1)], int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5))))
        except (KeyError, ValueError):
            t = None
        msg = m.group(10)
        ip = IP_IN.search(msg)
        return {"kind": "sys", "ip": ip.group(1) if ip else "", "t": t, "host": m.group(7) or "", "prog": m.group(8), "pid": m.group(9), "msg": msg, "status": None}
    return None


FAILED = re.compile(r"(?:Failed|Invalid) (?:password|publickey|keyboard-interactive\S*|user) (?:for )?(?:invalid user )?(\S*)|authentication failure|Bad password attempt for '([^']*)'|bad password for (\S+)|Login attempt for nonexistent user", re.I)
PASSED = re.compile(r"Accepted (\S+) for (\S+) from|Password auth succeeded for '([^']*)'|Pubkey auth succeeded for '([^']*)'", re.I)


REPEATED = re.compile(r"^message repeated (\d{1,6}) times: \[ ?(.*)\]$")


def failure(msg):
    """(kind, how many, match) for a line about a failed sign-in. One attempt can write three such lines, so the
    kinds are ranked, and only the best kind of each process is counted."""
    m = REPEATED.match(msg)
    times, msg = (int(m.group(1)), m.group(2)) if m else (1, msg)
    f = FAILED.search(msg)
    if not f:
        return 0, 0, None
    more = re.search(r"PAM (\d{1,4}) more", msg)
    kind = 1 if re.match(r"Invalid user", msg, re.I) else 2 if "authentication failure" in msg.lower() else 3
    return kind, times * (int(more.group(1)) if more else 1), f


def analyse_log(text, want=None, budget=12.0, year=None, max_lines=30000):
    """want: optional filters ip, status, contains, finding. Bounded by lines and time."""
    want = {k: v for k, v in (want or {}).items() if v}
    end = time.monotonic() + budget
    year = year or time.gmtime().tm_year
    lines = text.splitlines()
    out = {"lines": len(lines), "read": 0, "parsed": 0, "partial": len(lines) > max_lines, "matches": [], "matched": 0}
    kinds, ips, status, methods, paths, progs, agents = (Counter() for _ in range(7))
    per_ip = {}      # ip -> [requests, 404, 401/403, failed sign-ins, successes after failures]
    found = {}
    times = []
    fails, streak, users_failed = Counter(), Counter(), Counter()

    def hit(fid, title, why, line, n, level="warn"):
        f = found.setdefault(fid, {"id": fid, "title": title, "why": why, "level": level, "count": 0, "ips": Counter(), "samples": []})
        f["count"] += 1
        if len(f["samples"]) < 4:
            f["samples"].append({"n": n, "text": line[:400]})
        return f
    rows, best = [], {}
    for line in lines[-max_lines:]:
        if time.monotonic() > end - budget / 2:
            break
        if "ailed" in line or "ailure" in line or "nvalid user" in line:
            r = parse_line(line[:4000], year)
            if r and r["kind"] == "sys":
                k = (r["prog"], r["pid"])
                best[k] = max(best.get(k, 0), failure(r["msg"])[0])
    for n, line in enumerate(lines[-max_lines:], max(0, len(lines) - max_lines) + 1):
        if n % 200 == 0 and time.monotonic() > end:
            out["partial"] = True
            break
        out["read"] += 1
        line = line[:4000]
        if not line.strip():
            continue
        r = parse_line(line, year)
        tags = set()
        if r:
            out["parsed"] += 1
            kinds[r["kind"]] += 1
            if r["t"] is not None:
                times.append((r["t"], (r["status"] or 0) >= 400))
            ip = r["ip"]
            if ip:
                ips[ip] += 1
            if r["kind"] in ("web", "own"):
                status[r["status"]] += 1
                methods[r["method"]] += 1
                paths[r["path"].split("?")[0]] += 1
                p = per_ip.setdefault(ip, [0, 0, 0])
                p[0] += 1
                p[1] += r["status"] == 404
                p[2] += r["status"] in (401, 403)
                for fid, title, rx, why in WEB_SIGNS:
                    if rx.search(r["path"]) or fid == "xss" and rx.search(r["agent"]):
                        f = hit(fid, title, why, line, n)
                        f["ips"][ip] += 1
                        f["ok"] = f.get("ok", 0) + (r["status"] < 300)
                        tags.add(fid)
                if r["agent"]:
                    agents[r["agent"]] += 1
                    if SCANNER.search(r["agent"]):
                        hit("scanner", "Security scanners", "The program names itself as a scanner. If it was not you, someone is testing this server.", line, n)["ips"][ip] += 1
                        tags.add("scanner")
                if r["status"] >= 500:
                    hit("server_error", "Server errors", "The server failed while answering. This may be a bug, or a sign that odd input reached something it should not.", line, n, "info")["ips"][ip] += 1
                    tags.add("server_error")
            else:
                progs[r["prog"]] += 1
                rank, times_, m = failure(r["msg"])
                if m and rank >= best.get((r["prog"], r["pid"]), 0):
                    who = next((g for g in m.groups() if g), "")
                    fails[ip] += times_
                    streak[ip] += times_
                    if who:
                        users_failed[who] += times_
                    hit("failed", "Failed sign-ins", "A few are normal typing mistakes. Many from one address, or many different names, suggest password guessing.", line, n, "info")["ips"][ip] += times_
                    found["failed"]["count"] += times_ - 1
                    tags.add("failed")
                m = PASSED.search(r["msg"])
                if m:
                    who = next((g for g in m.groups()[1:] if g), "")
                    if streak.pop(ip, 0) >= 5:       # failures since the last success, so ordinary typing mistakes do not add up
                        hit("breach", "Sign-in after many failures", "This address failed several times and then got in. If that was not you, treat the account as taken over: change the password and check what happened next.", line, n, "bad")["ips"][ip] += 1
                        tags.add("breach")
                    if who == "root":
                        hit("root", "Direct sign-in as root", "It works, but it leaves no trace of which person it was. Sign in as a normal user instead.", line, n, "info")["ips"][ip] += 1
                        tags.add("root")
                if r["prog"] == "sudo" and "COMMAND=" in r["msg"]:
                    hit("sudo", "Commands run as administrator", "Check that these are commands you expect.", line, n, "info")
                    tags.add("sudo")
        elif re.search(r"\b(error|traceback|critical|fatal|exception)\b", line, re.I):
            hit("errors", "Errors in the log", "Lines that mention an error, an exception or a failure.", line, n, "info")
            tags.add("errors")
        rows.append((n, line, r, tags))
    for ip, (total, missing, denied) in per_ip.items():
        if missing >= 15 and missing > total * 0.5:
            f = found.setdefault("many404", {"id": "many404", "title": "Guessing addresses", "why": "One address asked for many pages that do not exist. That is typical of an automated search for weak spots.",
                                             "level": "warn", "count": 0, "ips": Counter(), "samples": []})
            f["count"] += missing
            f["ips"][ip] = missing
        if denied >= 10:
            f = found.setdefault("denied", {"id": "denied", "title": "Refused again and again", "why": "One address was refused many times. It may be guessing a password, or a program has an old one.",
                                            "level": "warn", "count": 0, "ips": Counter(), "samples": []})
            f["count"] += denied
            f["ips"][ip] = denied
    for ip, n in fails.items():
        if n >= 10 and ip:
            f = found.setdefault("guessing", {"id": "guessing", "title": "Password guessing", "why": "Ten or more failed sign-ins from one address. Use keys instead of passwords, and block repeated failures.",
                                              "level": "warn", "count": 0, "ips": Counter(), "samples": []})
            f["count"] += n
            f["ips"][ip] = n

    fid, fip = want.get("finding"), want.get("ip")
    group = {"many404": lambda r: r and r["status"] == 404, "denied": lambda r: r and r["status"] in (401, 403)}
    for n, line, r, tags in rows:
        if not want:
            break
        if fip and (not r or r["ip"] != fip):
            continue
        if want.get("status") and (not r or not str(r["status"] or "").startswith(str(want["status"]).rstrip("x"))):
            continue
        if want.get("contains") and want["contains"].lower() not in line.lower():
            continue
        if fid:
            if fid in group or fid == "guessing":
                if not r or r["ip"] not in found.get(fid, {"ips": {}})["ips"] or not (group[fid](r) if fid in group else "failed" in tags):
                    continue
            elif fid not in tags:
                continue
        out["matched"] += 1
        if len(out["matches"]) < 300:
            out["matches"].append({"n": n, "text": line[:1000]})
    order = {"bad": 0, "warn": 1, "info": 2}
    out["findings"] = [dict(f, ips=[[k, v] for k, v in f["ips"].most_common(5) if k]) for f in sorted(found.values(), key=lambda f: (order[f["level"]], -f["count"]))]
    top = kinds.most_common(1)
    out["format"] = {"web": "Web access log", "own": "POCKET OS static server log", "sys": "System log"}.get(top[0][0] if top else "", "Unknown format")
    out["year_guess"] = kinds["sys"] > 0 and not any(re.match(r"^\d{4}-", x) for x in lines[:5])
    out.update(ips=ips.most_common(12), distinct=len(ips), status=sorted(status.items()), methods=methods.most_common(8), paths=paths.most_common(12), programs=progs.most_common(8),
               users=users_failed.most_common(8), agents=agents.most_common(6))
    out["timeline"] = None
    if times:
        lo, hi = min(t for t, _ in times), max(t for t, _ in times)
        step = next((s for s in (60, 300, 900, 3600, 10800, 21600, 86400, 604800, 2592000) if (hi - lo) / s <= 40), 31536000)
        lo0 = lo - lo % step
        n = min(60, (hi - lo0) // step + 1)
        bins = [[0, 0] for _ in range(n)]
        for t, bad in times:
            i = min(n - 1, (t - lo0) // step)
            bins[i][0] += 1
            bins[i][1] += bad
        out["timeline"] = {"start": lo0, "step": step, "bins": bins, "first": lo, "last": hi, "clock_only": kinds["own"] > 0 and not kinds["web"] and not kinds["sys"]}
    return out


MAX_LOG = 3 * 1024 * 1024


def log_sources():
    out = []
    names = {"server-%s.log" % s.get("id"): s.get("name") for s in (config.read_json("servers.json", []) or []) if isinstance(s, dict)}
    try:
        for n in sorted(os.listdir(config.LOGS)):
            if re.match(r"^[A-Za-z0-9_-]+\.log$", n):
                out.append({"id": n, "name": "POCKET OS backend" if n == "backend.log" else "Server: %s" % names.get(n, n), "size": os.path.getsize(os.path.join(config.LOGS, n))})
    except OSError:
        pass
    return out


@route("GET", "/api/sec/logs")
def logs(req):
    system = []
    for p in ("/var/log/messages", "/var/log/auth.log", "/var/log/nginx/access.log", "/var/log/apache2/access.log", "/var/log/lighttpd/access.log"):
        if os.path.isfile(p):
            system.append({"id": p, "name": p, "size": os.path.getsize(p)})
    return {"items": log_sources() + system}


@route("POST", "/api/sec/log")
def log_analyse(req):
    src = req.json.get("source")
    if src:
        ok = {s["id"] for s in logs(None)["items"]}          # only names from this list, never a path
        if src not in ok:
            raise ApiError(404, "not_found", "That log is no longer there.")
        path = src if src.startswith("/") else os.path.join(config.LOGS, src)
    elif req.json.get("path"):
        path = fs.resolve(req.arg("path"))
    else:
        path = None
    cut = False
    if path:
        if not os.path.isfile(path):
            raise ApiError(400, "not_file", "Choose a log file.")
        size = os.path.getsize(path)
        with open(path, "rb") as f:
            cut = size > MAX_LOG
            if cut:
                f.seek(size - MAX_LOG)
                f.readline()
            data = f.read(MAX_LOG)
        if data[:2] == b"\x1f\x8b":
            raise ApiError(415, "packed", "This log is compressed. Unpack it first with gunzip in the Terminal.")
        if b"\0" in data[:4096]:
            raise ApiError(415, "binary", "This is a binary file, not a text log.")
        text = data.decode("utf-8", "replace")
    else:
        text = req.arg("text")[-MAX_LOG:]
    want = {k: str(req.json.get(k) or "")[:200] for k in ("ip", "status", "contains", "finding")}
    out = analyse_log(text, want)
    out.update(path=path or "", cut=cut)
    return out


# -- system check ---------------------------------------------------------
CRED_URL = re.compile(r"(\w+://)([^/\s:@]+):([^/\s@]+)@")


def check_system(home, budget=6.0):
    rows = []

    def add(level, title, detail, app=None, params=None, label=None):
        rows.append({"level": level, "title": title, "detail": detail, "fix": {"app": app, "params": params or {}, "label": label} if app else None})

    def perms(path):
        try:
            return stat.S_IMODE(os.lstat(path).st_mode)
        except OSError:
            return None

    def term(cmd, label="Fix in the Terminal"):
        return {"app": "terminal", "params": {"cwd": "~", "run": cmd, "title": "Fix", "fresh": True}, "label": label}

    def q(p):
        return "'" + p.replace("'", "'\\''") + "'"
    loose = [n for n in ("", "pocketos.db", "config.json", "sessions.json", "servers.json", "run", "backups") if (perms(os.path.join(config.DATA, n)) or 0) & 0o077]
    if loose:
        add("bad", "POCKET OS data can be read by other users", "These should only be readable by you: %s." % ", ".join(n or config.DATA for n in loose), **term("chmod -R go-rwx " + q(config.DATA)))
    else:
        add("ok", "POCKET OS data is private", "%s is closed to other users of this iSH system." % config.DATA)
    from . import auth
    n = len(auth.sessions())
    add("info" if n > 1 else "ok", "%d paired browser%s" % (n, "" if n == 1 else "s"), "A paired browser can do everything you can. Remove the ones you do not recognise.", "settings", {"tab": "sec"}, "Open Settings")
    servers = [s for s in (config.read_json("servers.json", []) or []) if isinstance(s, dict)]
    lan = [s for s in servers if s.get("lan")]
    if lan:
        add("warn", "%d server%s open to Wi-Fi" % (len(lan), "" if len(lan) == 1 else "s"), "Everyone on the same network can open: %s. Turn this off when you do not need it." % ", ".join("%s (port %s)" % (s.get("name"), s.get("port")) for s in lan[:8]), "servers", {}, "Open Servers")
    else:
        add("ok", "No server is set to be open to Wi-Fi", "Only this phone can reach your servers.")
    wide = [s for s in servers if not s.get("lan") and re.search(r"0\.0\.0\.0|--host(?![= ]+(?:127|localhost))|\[::\]", s.get("cmd") or "")]
    if wide:
        add("warn", "A server command may listen on the network", "The command of %s names a public address, whatever the Wi-Fi setting says." % ", ".join(str(s.get("name")) for s in wide[:5]), "servers", {}, "Open Servers")
    for s in servers[:20]:
        d = s.get("dir") or ""
        risky = [n for n in ("id_rsa", "id_ed25519", "backup.sql", "database.sqlite") if d and not s.get("cmd") and os.path.exists(os.path.join(d, n))]
        if risky:
            add("warn", "“%s” publishes private-looking files" % s.get("name"), "%s would be served to anyone who can open this server." % ", ".join(risky), "files", {"path": d, "fresh": True}, "Show the folder")
    ssh = os.path.join(home, ".ssh")
    if os.path.isdir(ssh):
        bad = []
        if (perms(ssh) or 0) & 0o077:
            bad.append((ssh, "700"))
        plain = []
        try:
            for n in sorted(os.listdir(ssh))[:100]:
                p = os.path.join(ssh, n)
                if not os.path.isfile(p):
                    continue
                with open(p, "rb") as f:
                    head = f.read(4096)
                if b"PRIVATE KEY" in head[:100]:
                    if (perms(p) or 0) & 0o077:
                        bad.append((p, "600"))
                    if key_unprotected(head):
                        plain.append(n)
                elif n in ("authorized_keys", "config") and (perms(p) or 0) & 0o022:
                    bad.append((p, "600"))
        except OSError:
            pass
        if bad:
            add("bad", "SSH files are too open", "SSH refuses keys that others can read, and others could copy them: %s." % ", ".join(p for p, _ in bad), **term(" && ".join("chmod %s %s" % (m, q(p)) for p, m in bad)))
        else:
            add("ok", "SSH files are private", "The permissions in ~/.ssh are right.")
        if plain:
            add("info", "SSH key without a passphrase", "%s can be used by anyone who gets a copy of the file. ssh-keygen -p adds a passphrase." % ", ".join(plain), **term("ssh-keygen -p -f " + q(os.path.join(ssh, plain[0])), "Add a passphrase"))
    else:
        add("ok", "No SSH keys", "There is no ~/.ssh folder.")
    try:
        with socket.create_connection(("127.0.0.1", 22), 1):
            add("warn", "An SSH server is running", "Other devices on the network may be able to sign in to iSH. Use keys, not a password, and stop it when you are done.")
    except OSError:
        pass
    for n, what in ((".git-credentials", "Git stores passwords here as plain text. Use an SSH key or a token with few rights."), (".netrc", "Passwords for servers are stored here as plain text.")):
        p = os.path.join(home, n)
        if os.path.exists(p):
            open_ = (perms(p) or 0) & 0o077
            add("bad" if open_ else "info", "Saved passwords in ~/%s" % n, what + (" Other users can read it too." if open_ else ""), **(term("chmod 600 " + q(p)) if open_ else {}))
    end = time.monotonic() + budget
    seen, writable, leaks, partial = 0, [], [], False
    for base, dirs, files in os.walk(home):
        if ".git" in dirs:
            try:
                with open(os.path.join(base, ".git", "config"), encoding="utf-8", errors="replace") as f:
                    m = CRED_URL.search(f.read(100000))
                if m:
                    leaks.append(base)
            except OSError:
                pass
        dirs[:] = [d for d in dirs if d not in fs.SKIP_DIRS and not fs.inside(os.path.join(base, d), config.DATA)]
        for n in files + dirs:
            seen += 1
            p = os.path.join(base, n)
            try:
                m = os.lstat(p).st_mode
            except OSError:
                continue
            if m & 0o002 and not stat.S_ISLNK(m) and not m & 0o1000:
                writable.append(p)
        if time.monotonic() > end or seen > 40000:
            partial = True
            break
    tail = " The search stopped early, after %d files." % seen if partial else ""
    if writable:
        add("warn", "%d file%s anyone may change" % (len(writable), "" if len(writable) == 1 else "s"), "For example %s.%s" % (", ".join(writable[:4]), tail), **term("chmod o-w " + " ".join(q(p) for p in writable[:50])))
    else:
        add("ok", "No files that anyone may change", "Checked %d files in your home folder.%s" % (seen, tail))
    if leaks:
        add("bad", "A Git remote contains a password", "The address stored in %s includes a user name and password or token. Replace it with git remote set-url, and cancel the old token." % ", ".join(leaks[:5]), "terminal", {"cwd": leaks[0], "fresh": True}, "Open a terminal there")
    else:
        add("ok", "No passwords in Git remotes", "Looked at the repositories in your home folder.%s" % tail)
    try:
        import ssl
        add("ok", "HTTPS works in Python", ssl.OPENSSL_VERSION)
    except ImportError:
        add("info", "Python has no HTTPS support", "Certificate checks and domain lookups over RDAP do not work without it.", "packages", {}, "Open Packages")
    order = {"bad": 0, "warn": 1, "info": 2, "ok": 3}
    rows.sort(key=lambda r: order[r["level"]])
    return {"items": rows, "partial": partial, "files": seen}


def key_unprotected(head):
    """True when a private key file is stored without a passphrase."""
    if b"ENCRYPTED" in head:
        return False
    m = re.search(rb"BEGIN OPENSSH PRIVATE KEY-----([A-Za-z0-9+/=\s]+)", head)
    if m:
        try:
            raw = base64.b64decode(re.sub(rb"\s", b"", m.group(1))[:64])
            return raw[15:23] == b"\0\0\0\4none"
        except ValueError:
            return False
    return True


@route("GET", "/api/sec/check")
def system_check(req):
    return check_system(config.HOME)
