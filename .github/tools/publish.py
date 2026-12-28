# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Publish only a fresh, owner-created date tag at the verified main tip."""
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from portable_ci import fingerprint, package

REPO = "JramJAM/Plezy-Companion"


def gh(*args):
    return subprocess.check_output(["gh", *args], timeout=90)


def api(path="", *args):
    return json.loads(gh("api", f"repos/{REPO}{path}", *args))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def check_refs(tag, sha):
    repo = api()
    require(repo["id"] == 1490074163 and repo["visibility"] == "public"
            and repo["private"] is False and repo["default_branch"] == "main", "Unexpected repository")
    require(tag == date.today().strftime("%Y%m%d"), "Expected today's local date")
    for ref in ("heads/main", "tags/" + tag):
        require(api("/commits/" + ref)["sha"] == sha, "Ref changed")


def verify_downloads(release, expected, draft, tag):
    require(release["draft"] is draft and release["tag_name"] == release["name"] == tag,
            "Unexpected release")
    assets = release["assets"]
    require(len(assets) == len(expected) and {item["name"] for item in assets} == set(expected),
            "Unexpected asset set")
    for item in assets:
        data = gh("api", f"repos/{REPO}/releases/assets/{item['id']}",
                  "-H", "Accept: application/octet-stream")
        require(hashlib.sha256(data).hexdigest() == expected[item["name"]], "Download mismatch")


def publish(tag, sha, folder):
    check_refs(tag, sha)
    releases = json.loads(gh("api", "--paginate", "--slurp", f"repos/{REPO}/releases?per_page=100"))
    require(not any(item["tag_name"] == tag or item["name"] == tag
                    for page in releases for item in page), "Existing release or draft")
    previous = api("/releases/latest")["tag_name"]
    require(previous.isdecimal() and len(previous) == 8 and previous < tag, "Check release history")
    require(api(f"/compare/{previous}...{sha}")["status"] == "ahead", "Check previous tag ancestry")
    assets = {}
    for platform in ("Windows", "Linux"):
        linux = platform == "Linux"
        require(fingerprint(package.collect(sha, linux)) == os.environ[platform.upper()],
                "Payload differs from the native test")
        path = package.build(sha, folder, linux)
        require(f"-{tag}." in path.name, "Package date changed")
        assets[path] = hashlib.sha256(path.read_bytes()).hexdigest()
    expected = {path.name.replace(" ", "."): digest for path, digest in assets.items()}
    generated = api("/releases/generate-notes", "-f", f"tag_name={tag}",
                    "-f", f"previous_tag_name={previous}")["body"]
    notes = (f"{generated}\n\n[Source](https://github.com/{REPO}/tree/{sha}) · "
             "[Download Plezy separately](https://github.com/edde746/plezy/releases/latest)"
             "\n\n### SHA-256\n\n" + "".join(f"- `{digest}` {name}\n" for name, digest in expected.items()))
    check_refs(tag, sha)
    # No clobber, tag mutation or automatic replacement of an existing release.
    gh("release", "create", tag, "--repo", REPO, "--verify-tag", "--draft",
       "--title", tag, "--notes", notes, *map(str, assets))
    release_id = gh("release", "view", tag, "--repo", REPO, "--json", "apiUrl",
                    "--jq", ".apiUrl").decode().strip().split("/")[-1]
    require(release_id.isdecimal(), "Missing draft ID")
    endpoint = "/releases/" + release_id
    verify_downloads(api(endpoint), expected, True, tag)
    check_refs(tag, sha)
    api(endpoint, "-X", "PATCH", "-F", "draft=false")
    verify_downloads(api("/releases/tags/" + tag), expected, False, tag)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        publish(os.environ["GITHUB_REF_NAME"], os.environ["GITHUB_SHA"], Path(tmp))
