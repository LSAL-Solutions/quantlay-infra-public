#!/usr/bin/env python3
"""Fetch the catalog's datasets into the lake: each entry the lake does not hold yet, at its pinned
revision, into datasets-raw/<name>/<revision>/ exactly as published, and SOURCE.json last (repo,
revision, licence, use, why, and every file's sha256 and size). SOURCE.json is the mark of a whole
copy: without it the next run fetches the entry again; with it the entry is left alone.

Runs as nemo-gym's dataset-fetch job with the dataset-fetch key (it can write datasets-raw and
nothing else). Environment: S3_ENDPOINT, S3_REGION, AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY,
S3_BUCKET (datasets-raw); CATALOG (default /fetch/catalog.json); STAGING (a scratch directory);
ONLY (names, space separated, to fetch a subset); HF_TOKEN only for a gated dataset.
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterable

SKIP = {".gitattributes"}


def prefix(entry: dict[str, Any]) -> str:
    return f"{entry['name']}/{entry['revision']}/"


def wanted(catalog: dict[str, Any], only: Iterable[str], held: Callable[[str], bool]) -> list[dict[str, Any]]:
    """The entries to fetch: those named in `only` (all when empty) whose SOURCE.json the lake lacks."""
    names = {n for n in only if n}
    unknown = names - {d["name"] for d in catalog["datasets"]}
    if unknown:
        raise SystemExit(f"not in the catalog: {', '.join(sorted(unknown))}")
    return [d for d in catalog["datasets"] if (not names or d["name"] in names) and not held(prefix(d) + "SOURCE.json")]


def kept(rel: str, allow: list[str] | None) -> bool:
    """A file of the snapshot worth keeping: not git plumbing or the hub's cache, and inside `allow`."""
    parts = rel.split("/")
    if parts[0] == ".cache" or parts[-1] in SKIP:
        return False
    return not allow or any(fnmatch.fnmatch(rel, p) for p in allow)


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def source_record(entry: dict[str, Any], files: dict[str, dict[str, Any]], fetched_at: str) -> dict[str, Any]:
    return {
        "object": "QuantlayDatasetSourceV1",
        "name": entry["name"],
        "source": entry.get("source", "huggingface"),
        "repo": entry["repo"],
        "url": f"https://huggingface.co/datasets/{entry['repo']}/tree/{entry['revision']}",
        "revision": entry["revision"],
        "licence": entry["licence"],
        "use": entry["use"],
        "why": entry.get("why", ""),
        "notes": entry.get("notes", ""),
        "allow": entry.get("allow"),
        "fetchedAt": fetched_at,
        "bytes": sum(f["bytes"] for f in files.values()),
        "files": files,
    }


def main() -> None:
    import boto3  # the job installs these; the functions above need neither
    from botocore.config import Config
    from botocore.exceptions import ClientError
    from huggingface_hub import snapshot_download

    catalog = json.loads(Path(os.environ.get("CATALOG", "/fetch/catalog.json")).read_text())
    bucket = os.environ.get("S3_BUCKET", "datasets-raw")
    staging = Path(os.environ.get("STAGING", "/staging"))
    s3 = boto3.client(
        "s3",
        endpoint_url=os.environ["S3_ENDPOINT"],
        region_name=os.environ.get("S3_REGION", "garage"),
        aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
        config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 5, "mode": "standard"}),
    )

    def held(key: str) -> bool:
        try:
            s3.head_object(Bucket=bucket, Key=key)
            return True
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return False
            raise

    todo = wanted(catalog, os.environ.get("ONLY", "").split(), held)
    print(f"{len(catalog['datasets'])} in the catalog, {len(todo)} to fetch: {' '.join(d['name'] for d in todo) or 'none'}")
    for entry in todo:
        started = time.time()
        work = staging / entry["name"]
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        try:
            snapshot_download(repo_id=entry["repo"], repo_type="dataset", revision=entry["revision"], local_dir=str(work),
                              allow_patterns=entry.get("allow"), token=os.environ.get("HF_TOKEN") or None)
            files: dict[str, dict[str, Any]] = {}
            for path in sorted(p for p in work.rglob("*") if p.is_file()):
                rel = path.relative_to(work).as_posix()
                if not kept(rel, entry.get("allow")):
                    continue
                files[rel] = {"sha256": sha256(path), "bytes": path.stat().st_size}
                s3.upload_file(str(path), bucket, prefix(entry) + rel)
            if not files:
                raise SystemExit(f"{entry['name']}: the snapshot holds no files (check `allow`)")
            record = source_record(entry, files, time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
            s3.put_object(Bucket=bucket, Key=prefix(entry) + "SOURCE.json", Body=json.dumps(record, indent=1).encode(), ContentType="application/json")
            print(f"{entry['name']}@{entry['revision'][:12]}: {len(files)} files, {record['bytes'] / 1e6:.1f} MB in {time.time() - started:.0f} s ({entry['use']}, {entry['licence']})")
        finally:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
