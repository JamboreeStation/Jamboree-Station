# SPDX-FileCopyrightText: 2024 Piras314 <92357316+Piras314@users.noreply.github.com>
# SPDX-FileCopyrightText: 2025 Aiden <28298836+Aidenkrz@users.noreply.github.com>
# SPDX-License-Identifier: AGPL-3.0-or-later
# Changelog parsing behaviour adapted from Tools/changelog/changelog.js.
"""Reconcile missing Jamboree changelog entries against merged PRs on master."""

import argparse
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import yaml

ROOT = Path(__file__).resolve().parents[2]
CHANGELOG = ROOT / "Resources/Changelog/JamboreeChangelog.yml"
# Entry 198, the last existing entry before the changelog outage. Do not replay
# the entire project history. A specifically requested PR can predate this.
CUTOFF = "2026-11-24T17:11:39Z"
COMMENT = re.compile(r"<!--.*?-->", re.S)
HEADER = re.compile(r"^[ \t]*(?::cl:|🆑)[ \t]*([^\r\n]*)\r?$", re.I | re.M)
CHANGE = re.compile(r"^[ \t]*[*-]?[ \t]*(add|remove|tweak|fix):[ \t]*([^\r\n]+)", re.I | re.M)


def timestamp(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError(f"Invalid changelog timestamp: {value!r}")
    return value.astimezone(timezone.utc)


def api_get(repo, path, **params):
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
        raise ValueError("Expected owner/repository")
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "Jamboree-Changelog"}
    if token := os.environ.get("GITHUB_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    url = f"https://api.github.com/repos/{repo}/{path}"
    if params:
        url += "?" + urlencode(params)
    with urlopen(Request(url, headers=headers), timeout=30) as response:
        return json.load(response)


def merged_prs(repo, number=None, get=api_get):
    if number is not None:
        pr = get(repo, f"pulls/{number}")
        if not pr.get("merged_at") or pr["base"]["ref"] != "master":
            raise ValueError(f"PR #{number} was not merged into master")
        return [pr]
    found = {}
    cutoff = timestamp(CUTOFF)
    page = 1
    while True:
        # REST pull listing, not search: no search-index delay or 1000-result cap.
        prs = get(repo, "pulls", state="closed", base="master", sort="updated",
                  direction="desc", per_page=100, page=page)
        if not isinstance(prs, list):
            raise ValueError("Unexpected GitHub PR response")
        for pr in prs:
            if (pr.get("merged_at") and pr["base"]["ref"] == "master"
                    and timestamp(pr["merged_at"]) > cutoff):
                found[pr["number"]] = pr
        if len(prs) < 100 or timestamp(prs[-1]["updated_at"]) <= cutoff:
            break
        page += 1
    return sorted(found.values(), key=lambda pr: (timestamp(pr["merged_at"]), pr["number"]))


def build_entry(repo, pr, next_id):
    if not pr.get("merged_at") or pr["base"]["ref"] != "master":
        return None
    body = COMMENT.sub("", pr.get("body") or "")
    header = HEADER.search(body)
    if not header:
        return None
    changes = [{"type": kind.capitalize(), "message": message.strip()}
               for kind, message in CHANGE.findall(body[header.end():]) if message.strip()]
    if not changes:
        return None
    return {
        "author": header.group(1).strip() or pr["user"]["login"],
        "changes": changes,
        "id": next_id,
        "time": timestamp(pr["merged_at"]).strftime("%Y-%m-%dT%H:%M:%S.0000000+00:00"),
        "url": f"https://github.com/{repo}/pull/{pr['number']}",
    }


def new_entries(repo, existing, prs):
    # Existing entries may not have a PR URL (including manually recovered #421).
    # Match the merge timestamp and author as a legacy identity, retaining old IDs.
    urls = {entry.get("url") for entry in existing}
    legacy = {(timestamp(entry["time"]), entry["author"].strip().casefold())
              for entry in existing if not entry.get("url")}
    ids = [entry["id"] for entry in existing]
    if any(type(i) is not int for i in ids) or len(ids) != len(set(ids)):
        raise ValueError("Existing changelog has invalid or duplicate IDs")
    next_id = max(ids, default=-1) + 1
    result = []
    eligible = (pr for pr in prs if pr.get("merged_at") and pr["base"]["ref"] == "master")
    for pr in sorted(eligible, key=lambda pr: (timestamp(pr["merged_at"]), pr["number"])):
        entry = build_entry(repo, pr, next_id)
        if entry is None:
            continue
        identity = (timestamp(entry["time"]), entry["author"].casefold())
        if entry["url"] in urls or identity in legacy:
            continue
        result.append(entry)
        urls.add(entry["url"])
        next_id += 1
    return result


def append_entries(original, entries):
    data = yaml.safe_load(original)
    if not isinstance(data, dict) or not isinstance(data.get("Entries"), list):
        raise ValueError("Expected existing Jamboree changelog with Entries list")
    if not entries:
        return original
    # The existing file is an indentationless sequence at the end of the YAML.
    # Keep its bytes and formatting rather than reserializing old entries.
    addition = yaml.safe_dump(entries, allow_unicode=True, sort_keys=False, width=100)
    updated = original + ("" if original.endswith("\n") else "\n") + addition
    expected = dict(data, Entries=data["Entries"] + entries)
    if yaml.safe_load(updated) != expected:
        raise ValueError("Changelog structure changed unexpectedly; refusing to write")
    return updated


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", "JamboreeStation/Jamboree-Station"))
    parser.add_argument("--pr", type=int, help="Only reconcile this merged PR")
    parser.add_argument("--dry-run", action="store_true", help="Report changes without writing")
    args = parser.parse_args()
    if args.pr is not None and args.pr <= 0:
        parser.error("--pr must be a positive integer")
    original = CHANGELOG.read_bytes().decode("utf-8")
    data = yaml.safe_load(original)
    entries = new_entries(args.repo, data["Entries"], merged_prs(args.repo, args.pr))
    updated = append_entries(original, entries)
    for entry in entries:
        print(f"Missing PR #{entry['url'].rsplit('/', 1)[1]} -> changelog ID {entry['id']}")
    print(f"{len(entries)} new entries" + (" (dry run)" if args.dry_run else ""))
    if entries and not args.dry_run:
        CHANGELOG.write_bytes(updated.encode("utf-8"))


if __name__ == "__main__":
    main()
