#!/usr/bin/env python3
"""Stage a run's datasets onto the work volume: each `name@version` argument, a curated version in
the lake's datasets bucket (datasets/<name>/<version>/manifest.json and the files it lists), lands in
$WORK/data/<name>/<version>/ with every file checked against its sha256 in the manifest.

The copy is built beside the destination and moved into place only when whole; a `.staged` mark
holds the manifest's digest, so a run on the next night skips a version already here (and a changed
manifest stages it again). A run trains from local disk, never from S3.

  stage.py devops-k8s-sft-100k@v1 hermes-function-calling@v1

Environment: WORK (/work); S3_ENDPOINT, S3_REGION, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY,
S3_BUCKET_DATASETS (datasets), from nemo-gym's s3-training key. STAGE_FROM_DIR (tests): a directory
laid out like the bucket, read instead of S3.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import sys
from pathlib import Path, PurePosixPath
from typing import Any


class DirSource:
    """A directory laid out like the bucket (tests)."""

    def __init__(self, root: str) -> None:
        self.root = Path(root)

    def read(self, key: str) -> bytes:
        return (self.root / key).read_bytes()

    def download(self, key: str, dest: Path) -> None:
        shutil.copyfile(self.root / key, dest)


class S3Source:
    def __init__(self) -> None:
        import boto3
        from botocore.config import Config

        self.bucket = os.environ.get("S3_BUCKET_DATASETS", "datasets")
        self.s3 = boto3.client(
            "s3",
            endpoint_url=os.environ["S3_ENDPOINT"],
            region_name=os.environ.get("S3_REGION", "garage"),
            aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
            aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
            config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 5, "mode": "standard"}),
        )

    def read(self, key: str) -> bytes:
        return self.s3.get_object(Bucket=self.bucket, Key=key)["Body"].read()

    def download(self, key: str, dest: Path) -> None:
        self.s3.download_file(self.bucket, key, str(dest))


def sha256(data: bytes | Path) -> str:
    h = hashlib.sha256()
    if isinstance(data, bytes):
        h.update(data)
    else:
        with data.open("rb") as f:
            for block in iter(lambda: f.read(1 << 20), b""):
                h.update(block)
    return h.hexdigest()


def safe(rel: str) -> str:
    """A manifest's file name, refused when it would leave the version's directory."""
    p = PurePosixPath(rel)
    if p.is_absolute() or ".." in p.parts or not p.parts:
        raise SystemExit(f"manifest names a file outside its version: {rel!r}")
    return p.as_posix()


def stage(ref: str, src: Any, work: Path) -> Path:
    name, _, version = ref.partition("@")
    if not name or not version or "/" in name or "/" in version:
        raise SystemExit(f"{ref!r}: expected name@version")
    raw = src.read(f"{name}/{version}/manifest.json")
    manifest: dict[str, Any] = json.loads(raw)
    files: dict[str, dict[str, Any]] = {safe(k): v for k, v in (manifest.get("files") or {}).items()}
    if not files:
        raise SystemExit(f"{ref}: its manifest lists no files")
    digest = sha256(raw)
    dest = work / "data" / name / version
    mark = dest / ".staged"
    if mark.is_file() and mark.read_text().strip() == digest and all((dest / f).is_file() and (dest / f).stat().st_size == m["bytes"] for f, m in files.items()):
        print(f"{ref}: already staged in {dest}")
        return dest
    partial = dest.with_name(version + ".partial")
    shutil.rmtree(partial, ignore_errors=True)
    partial.mkdir(parents=True)
    for rel, meta in files.items():
        out = partial / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        src.download(f"{name}/{version}/{rel}", out)
        if sha256(out) != meta["sha256"]:
            shutil.rmtree(partial, ignore_errors=True)
            raise SystemExit(f"{ref}: {rel} does not match its manifest")
    (partial / "manifest.json").write_bytes(raw)
    (partial / ".staged").write_text(digest + "\n")
    shutil.rmtree(dest, ignore_errors=True)
    partial.rename(dest)
    size = sum(m["bytes"] for m in files.values())
    print(f"{ref}: staged {len(files)} file{'s' if len(files) != 1 else ''}, {size / 1e6:.1f} MB into {dest} ({manifest.get('use', 'train')})")
    return dest


def main(argv: list[str]) -> None:
    if not argv:
        raise SystemExit("usage: stage.py name@version …")
    work = Path(os.environ.get("WORK", "/work"))
    src: Any = DirSource(os.environ["STAGE_FROM_DIR"]) if os.environ.get("STAGE_FROM_DIR") else S3Source()
    for ref in argv:
        stage(ref, src, work)


if __name__ == "__main__":
    main(sys.argv[1:])
