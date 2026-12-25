"""Cross-build the x64 Windows package with verified upstream drivers."""
import hashlib
import os
from pathlib import Path
import subprocess
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
OUT = ROOT / "build"
OUT.mkdir(exist_ok=True)
DRIVERS = {
    "wg": ("https://download.wireguard.com/wireguard-nt/wireguard-nt-1.1.zip",
           "dceb30a9bc4be48cce0f74160fc88a585a2c2627366e8f846fc6658f9038dace",
           "wireguard-nt/bin/amd64/wireguard.dll"),
    "awg": ("https://www.wintun.net/builds/wintun-0.14.1.zip",
            "07c256185d6ee3652e09fa55c0b673e2624b565e02c4b9091c79ca7d2f24ef51",
            "wintun/bin/amd64/wintun.dll"),
}


def compile_windows(package, filename):
    subprocess.run(["go", "build", "-mod=readonly", "-trimpath", "-buildvcs=false",
                    "-ldflags=-s -w -H windowsgui", "-o", str(OUT / filename), package],
                   env=dict(os.environ, GOOS="windows", GOARCH="amd64", CGO_ENABLED="0"), check=True)


def engines():
    for name, (url, digest, member) in DRIVERS.items():
        archive = OUT / (name + ".zip")
        if not archive.exists():
            with urllib.request.urlopen(url, timeout=60) as response:
                data = response.read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError(url)
            archive.write_bytes(data)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
            raise ValueError("Driver checksum mismatch: " + name)
        with zipfile.ZipFile(archive) as z:
            (OUT / Path(member).name).write_bytes(z.read(member))
            (OUT / (name + "-license.txt")).write_bytes(z.read(member.split("/")[0]+"/LICENSE.txt"))
        compile_windows("./engine/" + name, name + ".exe")


if __name__ == "__main__":
    engines()
    compile_windows(".", "WireDesk.exe")
