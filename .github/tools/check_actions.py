# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Report newer stable Actions without granting permission to rewrite workflows."""
import json
from pathlib import Path
import re
import subprocess


def api(path):
    return json.loads(subprocess.check_output(["gh", "api", "repos/" + path], timeout=30))


def main():
    pins = set()
    for workflow in Path(".github/workflows").glob("*.y*ml"):
        for line in workflow.read_text().splitlines():
            if re.match(r"\s*(?:- )?uses:", line):
                match = re.fullmatch(r"\s*(?:- )?uses: ([\w.-]+/[\w.-]+)(?:/[\w./-]+)?@"
                                     r"([a-f0-9]{40}) # (v\d+\.\d+\.\d+)", line)
                if not match:
                    raise ValueError("Expected a pinned action with a release comment")
                pins.add(match.groups())
    if not pins:
        raise ValueError("No pinned actions found")
    outdated = []
    for repo, sha, version in sorted(pins):
        if api(f"{repo}/commits/{version}")["sha"] != sha:
            raise ValueError(f"Check {repo} tag against the reviewed commit")
        releases = api(f"{repo}/releases?per_page=100")
        versions = [item["tag_name"] for item in releases if not item["prerelease"]
                    and not item["draft"] and re.fullmatch(r"v\d+\.\d+\.\d+", item["tag_name"])]
        latest = max(versions, key=lambda v: tuple(map(int, v[1:].split("."))))
        print(repo, version, latest)
        if version != latest:
            outdated.append(f"{repo} {version} to {latest}")
    if outdated:
        raise SystemExit("Review action updates: " + ", ".join(outdated))


if __name__ == "__main__":
    main()
