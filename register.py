"""Add one IPv4 peer to a conventional Linux wg-quick/awg-quick interface."""
import fcntl
import ipaddress
import os
import pathlib
import re
import stat
import subprocess
import sys


def register(tool, name, server, client, address):
    base = "/etc/wireguard" if tool == "wg" else "/etc/amnezia/amneziawg"
    path = pathlib.Path(base, name + ".conf")
    if path.is_symlink() or not path.is_file():
        return "Не найден обычный файл " + str(path)
    peer = ipaddress.IPv4Interface(address)
    if peer.network.prefixlen != 32:
        return "Укажите адрес клиента с маской /32"

    def show(field):
        return subprocess.check_output([tool, "show", name, field], text=True).strip()

    with path.open("r+b") as config:
        fcntl.flock(config, fcntl.LOCK_EX)
        info = os.fstat(config.fileno())
        if info.st_uid != 0 or stat.S_IMODE(info.st_mode) & 0o077:
            return "Проверьте владельца root и права 600 на файл конфигурации"
        raw = config.read()
        content = raw.decode()
        if show("public-key") != server or client == server:
            return "Проверьте публичные ключи"
        if re.search(r"(?im)^\s*SaveConfig\s*=\s*true", content):
            return "Режим SaveConfig требует ручного добавления"
        live = show("allowed-ips")
        if client in live or client in content:
            return "Такой ключ уже есть на сервере"
        local = subprocess.check_output(["ip", "-o", "-4", "addr", "show", "dev", name], text=True)
        networks = [ipaddress.ip_interface(x) for x in re.findall(r"inet ([0-9./]+)", local)]
        if any(peer.ip == n.ip for n in networks) or not any(
            peer.ip in n.network and peer.ip not in (n.network.network_address, n.network.broadcast_address)
            for n in networks
        ):
            return "Адрес занят сервером или вне его подсети"
        stored = " ".join(re.findall(r"(?im)^\s*AllowedIPs\s*=([^#\n]+)", content))
        for subnet in re.findall(r"[0-9.]+/[0-9]+", live + " " + stored):
            if peer.ip in ipaddress.ip_network(subnet, strict=False):
                return "Адрес входит в сеть другого пира"
        entry = "\n[Peer]\nPublicKey = " + client + "\nAllowedIPs = " + address + "\n"
        try:
            config.write(entry.encode())
            config.flush()
            os.fsync(config.fileno())
            subprocess.run([tool, "set", name, "peer", client, "allowed-ips", address], check=True)
        except Exception:
            config.truncate(len(raw))
            config.flush()
            os.fsync(config.fileno())
            raise
    return "OK"


if __name__ == "__main__":
    print(register(*sys.argv[1:]))
