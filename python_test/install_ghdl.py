#!/usr/bin/env python3
"""Install a checksum-pinned official GHDL archive locally on Apple Silicon."""

import argparse
import hashlib
from pathlib import Path
import platform
import shutil
import subprocess
import tarfile
import tempfile

URL="https://github.com/ghdl/ghdl/releases/download/v6.0.0/ghdl-llvm-6.0.0-macos15-aarch64.tar.gz"
SHA256="69beb5913a490b5971980bd045af6a63b6f52e861b444fa990bffac436587478"
ROOT=Path(__file__).resolve().parent


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive",type=Path,help="Use a previously downloaded official archive")
    args=parser.parse_args()
    if platform.system()!="Darwin" or platform.machine()!="arm64":
        parser.error("On this platform install GHDL using the system package manager and pass --ghdl to run.py.")
    target=ROOT/".tools/ghdl"
    if (target/"bin/ghdl").exists():
        subprocess.run([target/"bin/ghdl","--version"],check=True)
        return
    with tempfile.TemporaryDirectory(prefix="thesis-ghdl-") as tmp:
        tmp=Path(tmp)
        archive=args.archive or tmp/"ghdl.tar.gz"
        if args.archive is None:
            subprocess.run(["curl","--http1.1","-fLsS","--connect-timeout","15","--max-time","180","-o",str(archive),URL],check=True)
        digest=hashlib.sha256(archive.read_bytes()).hexdigest()
        if digest!=SHA256: raise RuntimeError("Official archive SHA256 mismatch")
        with tarfile.open(archive) as tf: tf.extractall(tmp/"unpacked",filter="data")
        unpacked=next((tmp/"unpacked").iterdir())
        target.parent.mkdir(parents=True,exist_ok=True)
        shutil.move(str(unpacked),str(target))
    subprocess.run([target/"bin/ghdl","--version"],check=True)


if __name__=="__main__": main()
