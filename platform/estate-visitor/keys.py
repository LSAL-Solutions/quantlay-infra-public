#!/usr/bin/env python3
"""The visitor-token signing key: an Ed25519 pair made here, in memory.

  python3 platform/estate-visitor/keys.py new [--kid live-resume-1] [--rotate]

  * the private key goes to OpenBao, kv/personal/prod/live-resume, as ESTATE_TOKEN_KEY (base64
    PKCS#8 DER: what the live résumé's lib/visitor-token.ts reads, signing with kid live-resume-1);
    the résumé's ExternalSecret carries it into its Secret. Written with `bao kv patch` (the
    object's other fields stay), as the root token, the token and the key on stdin only: neither is
    ever in an argument, a file or the terminal;
  * the public key is written to keys/<kid>.pem, then render.py puts it in the ops service's
    config. Only public keys belong in git (render.py refuses anything else).

Rotation: `new --rotate` replaces the key under the same kid (the résumé signs with live-resume-1);
every outstanding visitor token stops working at once, and they live at most ten minutes anyway.
"""
from __future__ import annotations

import argparse
import base64
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
INIT = Path.home() / ".env" / "openbao-init.json"
KUBECTL = ["sudo", "-n", "k3s", "kubectl", "-n", "shared-services"]
POD = "openbao-0"
PATH = "personal/prod/live-resume"


def bao(args: list[str], stdin: bytes) -> None:
    """A bao command in the OpenBao pod as root: the first stdin line is the token, the rest the
    command's own stdin."""
    token = json.loads(INIT.read_text())["root_token"].encode()
    result = subprocess.run([*KUBECTL, "exec", "-i", POD, "--", "sh", "-c", 'read -r BAO_TOKEN; export BAO_TOKEN; exec bao "$@"', "--", *args],
                            input=token + b"\n" + stdin, capture_output=True, timeout=60, check=False)
    if result.returncode != 0:
        # bao's own words name the path and the refusal, never a value
        raise SystemExit(f"bao {args[0]} {args[1]} failed: {result.stderr.decode(errors='replace').strip()[:300]}")


def new(kid: str, *, rotate: bool = False) -> None:
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    pem_out = HERE / "keys" / f"{kid}.pem"
    if pem_out.exists() and not rotate:
        raise SystemExit(f"keys/{kid}.pem exists: pass --rotate to replace the key (outstanding visitor tokens stop working)")
    private = Ed25519PrivateKey.generate()
    der = private.private_bytes(serialization.Encoding.DER, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    public_pem = private.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    bao(["kv", "patch", "-mount=kv", PATH, "ESTATE_TOKEN_KEY=-"], base64.b64encode(der))
    del private, der
    pem_out.parent.mkdir(exist_ok=True)
    pem_out.write_bytes(public_pem)
    subprocess.run(["python3", str(HERE / "render.py")], check=True)
    print(f"signing key {kid}: private in OpenBao kv/{PATH} (ESTATE_TOKEN_KEY); public at keys/{kid}.pem")


def main() -> None:
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new")
    n.add_argument("--kid", default="live-resume-1")
    n.add_argument("--rotate", action="store_true")
    args = parser.parse_args()
    if args.cmd == "new":
        new(args.kid, rotate=args.rotate)


if __name__ == "__main__":
    main()
