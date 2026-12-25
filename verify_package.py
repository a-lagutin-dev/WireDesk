"""Offline checks for the packaged x64 hosts and driver payloads."""
from pathlib import Path
import hashlib
import struct
import zipfile
from build import DRIVERS, OUT

def check():
    app = (OUT / "WireDesk.exe").read_bytes()
    for mode, (_, digest, member) in DRIVERS.items():
        archive = OUT / (mode + ".zip")
        assert hashlib.sha256(archive.read_bytes()).hexdigest() == digest
        with zipfile.ZipFile(archive) as z:
            assert z.read(member) == (OUT / Path(member).name).read_bytes()
    for file in ("WireDesk.exe","wg.exe","awg.exe","wireguard.dll","wintun.dll"):
        data = (OUT / file).read_bytes()
        offset = struct.unpack_from("<I",data,60)[0]
        assert data[:2] == b"MZ" and data[offset:offset+6] == b"PE\0\0\x64\x86", file
        assert data in app, file
        print(file,hashlib.sha256(data).hexdigest())
    assert b"/installtunnelservice" not in app

if __name__ == "__main__":
    check()
