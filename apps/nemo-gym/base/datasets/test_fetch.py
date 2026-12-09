#!/usr/bin/env python3
"""The fetch job's choices and the catalog's shape, without the lake or the hub: python3 test_fetch.py"""
import json
import re
from pathlib import Path

import fetch

here = Path(__file__).parent
catalog = json.loads((here / "catalog.json").read_text())
fail = 0


def check(ok: bool, what: str) -> None:
    global fail
    print(("ok   " if ok else "FAIL ") + what)
    fail |= not ok


# the catalog: unique names, real 40-hex revisions, a known use, a licence said out loud
names = [d["name"] for d in catalog["datasets"]]
check(len(names) == len(set(names)), f"{len(names)} names, all different")
check(all(re.fullmatch(r"[a-z0-9][a-z0-9-]*", n) for n in names), "names are lowercase-hyphen slugs")
check(all(re.fullmatch(r"[0-9a-f]{40}", d["revision"]) for d in catalog["datasets"]), "every revision is a full commit sha")
check(all(d["use"] in {"train", "rl", "replay", "eval", "hold"} for d in catalog["datasets"]), "every use is train, rl, replay, eval or hold")
check(all(d.get("licence") for d in catalog["datasets"]), "every entry says its licence")
check(all(d.get("category") in {"platform", "agentic", "swe", "math", "data-science", "education", "marketing", "general"} for d in catalog["datasets"]), "every entry has a known category")
check(all(d["use"] == "hold" for d in catalog["datasets"] if d["licence"] == "none declared"), "nothing without a licence is used")
check(all(isinstance(d.get("allow"), list) and d["allow"] for d in catalog["datasets"] if "allow" in d), "an allow list is a non-empty list")

# what to fetch: what the lake lacks, or only the names asked for
held = {fetch.prefix(d) + "SOURCE.json" for d in catalog["datasets"][:2]}
todo = fetch.wanted(catalog, [], held.__contains__)
check([d["name"] for d in todo] == names[2:], "the lake's copies are left alone; the rest are fetched")
check([d["name"] for d in fetch.wanted(catalog, [names[0], names[3]], held.__contains__)] == [names[3]], "ONLY narrows to the names asked for")
try:
    fetch.wanted(catalog, ["no-such-set"], held.__contains__)
    check(False, "an unknown name is refused")
except SystemExit as e:
    check("no-such-set" in str(e), "an unknown name is refused")

# what a snapshot keeps: not the hub's cache or git plumbing, and only what `allow` names
check(not fetch.kept(".cache/huggingface/download/x.lock", None) and not fetch.kept(".gitattributes", None), "the hub's cache and .gitattributes stay behind")
check(fetch.kept("data/chat-00001-of-00008.parquet", ["data/chat-*.parquet", "README.md"]), "an allowed file is kept")
check(not fetch.kept("data/stem-00001-of-00660.parquet", ["data/chat-*.parquet", "README.md"]), "a file outside `allow` is not")

# the source record carries the provenance and every file's sum
rec = fetch.source_record(catalog["datasets"][0], {"a.jsonl": {"sha256": "0" * 64, "bytes": 3}, "b.jsonl": {"sha256": "1" * 64, "bytes": 4}}, "2026-10-05T00:00:00Z")
check(rec["object"] == "QuantlayDatasetSourceV1" and rec["bytes"] == 7 and rec["revision"] == catalog["datasets"][0]["revision"] and rec["licence"], "SOURCE.json says where, which revision, which licence, and every file")
raise SystemExit(fail)
