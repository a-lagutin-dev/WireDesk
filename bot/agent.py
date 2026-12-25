#!/usr/bin/python3 -Es
"""One JSON request on stdin. The privileged helper has no network listener."""

import base64
import fcntl
import hashlib
import http.client
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import ssl
import stat
import subprocess
import sys
import time
import urllib.parse

from register import register

CONFIG = Path("/etc/wiredesk-agent.json")
os.environ["PATH"] = "/usr/sbin:/usr/bin:/sbin:/bin"


def require(condition):
    if not condition:
        raise ValueError("invalid request or unsupported configuration")


def clean(value):
    return " ".join(str(value).split())[:48]


def valid_key(key):
    try:
        raw = base64.b64decode(key, validate=True)
        return len(raw) == 32 and any(raw) and base64.b64encode(raw).decode() == key
    except (ValueError, TypeError):
        return False


def ident(key):
    return hashlib.sha256(key.encode()).hexdigest()[:24]


def run(*args):
    return subprocess.check_output(
        args, text=True, timeout=8, stderr=subprocess.DEVNULL
    ).strip()


def health():
    mem = dict(
        re.findall(
            r"^(MemAvailable|MemTotal):\s+(\d+)",
            Path("/proc/meminfo").read_text(),
            re.M,
        )
    )
    disk = shutil.disk_usage("/")
    return {
        "uptime": int(float(Path("/proc/uptime").read_text().split()[0])),
        "load": round(os.getloadavg()[0], 2),
        "ram": round(100 * (1 - int(mem["MemAvailable"]) / int(mem["MemTotal"]))),
        "disk": round(100 * disk.used / disk.total),
    }


def api(cfg, suffix="", fields=None):
    # qWDTT uses a self-signed certificate. Pin the certificate before sending credentials.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    con = http.client.HTTPSConnection(
        "127.0.0.1", cfg.get("port", 56002), timeout=8, context=context
    )
    try:
        con.connect()
        pem = Path("/etc/wdtt/admin.crt").read_text()
        require(con.sock.getpeercert(binary_form=True) == ssl.PEM_cert_to_DER_cert(pem))
        headers = {
            "Authorization": "Bearer "
            + Path("/etc/wdtt/admin.token").read_text().strip(),
            "Content-Type": "application/x-www-form-urlencoded",
        }
        body = urllib.parse.urlencode(fields) if fields is not None else None
        con.request(
            "GET" if body is None else "POST",
            "/admin/passwords" + suffix,
            body,
            headers,
        )
        res = con.getresponse()
        require(200 <= res.status < 300)
        if body is None:
            return json.loads(res.read(4194304))["passwords"]
    finally:
        con.close()


def subscription(cfg, req):
    action = req["action"]
    rows = api(cfg)
    if action == "list":
        return [
            {
                "id": ident(x["password"]),
                "name": clean(x.get("label") or "Без названия"),
                "paused": bool(x.get("is_deactivated")),
                "expires": int(x.get("expires_at", 0)),
                "devices": int(x.get("max_devices", 1)),
                "online": int(x.get("active_devices", 0)),
                "traffic": int(x.get("down_bytes", 0)) + int(x.get("up_bytes", 0)),
            }
            for x in rows
            if x.get("password")
        ]
    require(action in ("create", "update", "pause", "resume"))
    fields = {}
    if action != "create":
        (x,) = [
            v for v in rows if v.get("password") and ident(v["password"]) == req["id"]
        ]
        fields["password"] = x["password"]
    if action in ("create", "update"):
        label = clean(req["name"])
        days, devices = int(req["days"]), int(req["devices"])
        require(
            label and len(label) <= 40 and 0 <= days <= 365 and 1 <= devices <= 1000
        )
        if action == "create":
            require(days and not any(clean(v.get("label", "")) == label for v in rows))
        fields.update(label=label, max_devices=devices)
        if days:
            fields["days"] = days
    api(
        cfg,
        {
            "create": "",
            "update": "/update",
            "pause": "/deactivate",
            "resume": "/activate",
        }[action],
        fields,
    )
    return True


def table(tool, name, field):
    return {
        p[0]: p[1:]
        for l in run(tool, "show", name, field).splitlines()
        if len(p := l.split()) > 1 and valid_key(p[0])
    }


def address_free(addr, live, content, local):
    target = ipaddress.IPv4Interface(addr)
    require(target.network.prefixlen == 32)
    nets = [ipaddress.ip_interface(x) for x in re.findall(r"inet ([0-9./]+)", local)]
    require(not any(target.ip == n.ip for n in nets))
    require(
        any(
            target.ip in n.network
            and target.ip
            not in (n.network.network_address, n.network.broadcast_address)
            for n in nets
        )
    )
    for subnet in re.findall(r"(?:[0-9]+\.){3}[0-9]+/[0-9]+", live + " " + content):
        require(target.ip not in ipaddress.ip_network(subnet, strict=False))


def change_peer(tool, name, path, req):
    # Only simple, single IPv4 client peers. Preserve all unrelated file content.
    with path.open("r+b") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        raw = f.read()
        content = raw.decode()
        require(not re.search(r"(?im)^\s*SaveConfig\s*=\s*true", content))
        blocks = re.split(r"(?im)(?=^[ \t]*\[Peer\][ \t]*\r?$)", content)
        live = table(tool, name, "allowed-ips")
        if req["action"] == "pause":
            (key,) = [k for k in live if ident(k) == req["id"]]
            (addr,) = live[key]
            require(ipaddress.IPv4Interface(addr).network.prefixlen == 32)

            def simple(block):
                lines = [line.split("#", 1)[0].strip() for line in block.splitlines()]
                lines = [line for line in lines if line]
                return (
                    len(lines) == 3
                    and lines[0].lower() == "[peer]"
                    and {
                        tuple(i.strip() for i in line.split("=", 1))
                        for line in lines[1:]
                    }
                    == {("PublicKey", key), ("AllowedIPs", addr)}
                )

            (index,) = [i for i, b in enumerate(blocks) if simple(b)]
            require(content.count(key) == 1)
            comments = "".join(
                line
                for line in blocks[index].splitlines(keepends=True)
                if not line.split("#", 1)[0].strip()
            )
            blocks[index] = "\n# WireDesk-paused " + key + " " + addr + "\n" + comments
            updated = "".join(blocks)
            args = ["remove"]
        else:
            (match,) = [m for m in paused(content) if ident(m[1]) == req["id"]]
            key, addr = match[1], match[2]
            require(key not in live and content.count(key) == 1)
            other = content[: match.start()] + content[match.end() :]
            saved = " ".join(re.findall(r"(?im)^\s*AllowedIPs\s*=([^#\n]+)", other))
            address_free(
                addr,
                str(live),
                saved,
                run("ip", "-o", "-4", "addr", "show", "dev", name),
            )
            updated = (
                other.rstrip()
                + "\n\n[Peer]\nPublicKey = "
                + key
                + "\nAllowedIPs = "
                + addr
                + "\n"
            )
            args = ["allowed-ips", addr]

        def write(data):
            f.seek(0)
            f.write(data)
            f.truncate()
            f.flush()
            os.fsync(f.fileno())

        try:
            write(updated.encode())
            run(tool, "set", name, "peer", key, *args)
        except Exception:
            write(raw)
            raise
    return True


def paused(content):
    return [
        m
        for m in re.finditer(r"(?m)^# WireDesk-paused (\S+) ([0-9.]+/32)$", content)
        if valid_key(m[1])
    ]


def vpn(cfg, req):
    tool, name = cfg["mode"], cfg["interface"]
    require(
        tool in ("wg", "awg") and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,14}", name)
    )
    folder = "/etc/wireguard" if tool == "wg" else "/etc/amnezia/amneziawg"
    path = Path(folder, name + ".conf")
    info = path.lstat()
    require(
        stat.S_ISREG(info.st_mode) and info.st_uid == 0 and not info.st_mode & 0o077
    )
    content = path.read_text()
    action = req["action"]
    if action == "list":
        live = table(tool, name, "allowed-ips")
        traffic = table(tool, name, "transfer")
        last = table(tool, name, "latest-handshakes")
        rows = [
            {
                "id": ident(k),
                "name": clean(" ".join(v)),
                "paused": False,
                "last": int(last.get(k, [0])[0]),
                "traffic": sum(map(int, traffic.get(k, []))),
            }
            for k, v in live.items()
        ]
        rows.extend(
            {"id": ident(m[1]), "name": m[2], "paused": True} for m in paused(content)
        )
        return rows
    require(action in ("add", "pause", "resume"))
    if action == "add":
        key, addr = req["public"], req["address"]
        require(
            valid_key(key)
            and str(ipaddress.IPv4Interface(addr)) == addr
            and addr.endswith("/32")
        )
        require(all(m[2] != addr for m in paused(content)))
        require(
            register(tool, name, run(tool, "show", name, "public-key"), key, addr)
            == "OK"
        )
        return True
    return change_peer(tool, name, path, req)


def dispatch(cfg, req):
    require(
        req["action"]
        in ("health", "restart", "list", "pause", "resume", "add", "create", "update")
    )
    unit = cfg.get("unit", "")
    if unit:
        if cfg["mode"] == "qwdtt":
            require(unit in ("wdtt.service", "wdtt-server.service"))
        else:
            require(
                cfg["mode"] in ("wg", "awg")
                and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,14}", cfg["interface"])
            )
            require(unit == cfg["mode"] + "-quick@" + cfg["interface"] + ".service")
    if req["action"] == "health":
        state = (
            run("systemctl", "show", "--property=ActiveState", "--value", unit)
            if unit
            else ""
        )
        return dict(health(), mode=cfg["mode"], unit=unit, state=state)
    if req["action"] == "restart":
        require(unit and unit == req["unit"])
        run("systemctl", "restart", unit)
        return run("systemctl", "is-active", unit) == "active"
    return subscription(cfg, req) if cfg["mode"] == "qwdtt" else vpn(cfg, req)


if __name__ == "__main__":
    try:
        cfg = json.loads(CONFIG.read_text())
        print(json.dumps(dispatch(cfg, json.loads(sys.stdin.buffer.readline(2048)))))
    except Exception:
        sys.exit(1)
