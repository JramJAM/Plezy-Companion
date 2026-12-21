# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Sync the owner's main branch at task boundaries. Never stage or commit files."""

import argparse
import json
from pathlib import Path
import subprocess


REPO = "JramJAM/Plezy-Companion"
REPO_ID = "R_kgDOWNC6Mw"
PUBLIC_ROOT = "5415eedd83a290ec6f929ead73a93c7eb96a1af2"
URLS = {f"https://github.com/{REPO}.git", f"https://github.com/{REPO}", f"git@github.com:{REPO}.git"}
MAIN = "refs/heads/main"
UPSTREAM = "refs/remotes/origin/main"


def run(*args):
    # Git errors can contain credentials, local paths or private file names.
    try:
        result = subprocess.run(args, capture_output=True, timeout=120)
    except subprocess.TimeoutExpired:
        raise SystemExit("Sync timed out. Recheck both branch tips before retrying.") from None
    if result.returncode:
        command = args[2] if args[0] == "git" else "GitHub lookup"
        raise SystemExit(f"Sync stopped during {command}. Check access, hooks and branch state.")
    return result.stdout.decode("utf-8").strip()


def git(*args):
    return run("git", "--no-replace-objects", *args)


def check_checkout():
    if git("symbolic-ref", "HEAD") != MAIN or git("rev-parse", "--symbolic-full-name", "@{upstream}") != UPSTREAM:
        raise SystemExit("Sync requires main tracking origin/main.")
    for options in ((), ("--push",)):
        if git("remote", "get-url", "--all", *options, "origin") not in URLS:
            raise SystemExit("Unexpected origin URL. Check both fetch and push destinations.")
    if git("rev-list", "--max-parents=0", "HEAD") != PUBLIC_ROOT:
        raise SystemExit("Expected only the reviewed public history. Check for a shallow clone or unrelated history.")


def check_repository():
    account = json.loads(run("gh", "api", "user"))
    if account["login"] != REPO.split("/")[0]:
        raise SystemExit("Sync requires the repository owner's GitHub account.")
    repo = json.loads(run("gh", "api", f"repos/{REPO}"))
    if (repo["node_id"] != REPO_ID or repo["full_name"] != REPO
            or repo["visibility"] not in ("public", "private")
            or repo.get("private") is not (repo["visibility"] == "private")
            or repo.get("permissions", {}).get("push") is not True
            or repo["default_branch"] != "main" or repo["archived"]):
        raise SystemExit("Expected the active JAM Plezy Companion repository with push access and default branch main.")


def check_hooks():
    installed = Path(git("rev-parse", "--git-common-dir")) / "jam-git-privacy.py"
    if not installed.is_file() or installed.read_bytes() != Path(".github/tools/git_privacy.py").read_bytes():
        raise SystemExit("Review and install the current privacy hooks before publishing.")
    for event in ("pre-commit", "commit-msg", "pre-push"):
        hooks = subprocess.run(["git", "hook", "list", event], capture_output=True)
        if hooks.returncode or f"jam-privacy-{event}".encode() not in hooks.stdout.splitlines():
            raise SystemExit(f"Missing privacy hook for {event}. Check installation and enablement.")


def fetch():
    git("fetch", "--no-tags", "--no-recurse-submodules", "--refmap=", "origin", f"{MAIN}:{UPSTREAM}")
    if git("rev-list", "--max-parents=0", UPSTREAM) != PUBLIC_ROOT:
        raise SystemExit("Unexpected remote history. No integration attempted.")
    ahead, behind = git("rev-list", "--left-right", "--count", f"HEAD...{UPSTREAM}").split()
    return int(ahead), int(behind)


def sync(reviewed=None):
    check_checkout()
    check_repository()
    ahead, behind = fetch()
    if ahead and behind:
        raise SystemExit("Local and remote main have diverged. Both histories were preserved.")
    if reviewed is not None and (reviewed != git("rev-parse", "HEAD") or behind):
        raise SystemExit("The reviewed commit or upstream changed. Sync and review again.")
    if behind:
        if git("status", "--porcelain"):
            raise SystemExit("Local changes present. Preserve them before fast-forwarding main.")
        git("merge", "--ff-only", "--no-autostash", "--no-overwrite-ignore", UPSTREAM)
    elif ahead:
        if reviewed is None:
            print(f"Local main is {ahead} commit(s) ahead. Review origin/main..HEAD before publishing.")
            return
        check_hooks()
        # Both identities are published, including those in intermediate commits.
        emails = git("log", "--format=%ae%n%ce", f"{UPSTREAM}..{reviewed}").splitlines()
        if not emails or any(not address.lower().endswith("@users.noreply.github.com") for address in emails):
            raise SystemExit("Automatic sync stopped. Check outgoing author and committer email privacy.")
        check_checkout()
        check_repository()
        # Pin the exact reviewed object. A concurrent commit must wait for its own review.
        git("push", "--no-follow-tags", "--recurse-submodules=no", "origin", f"{reviewed}:{MAIN}")
        check_checkout()
        fetch()
    head = git("rev-parse", "HEAD")
    if head != git("rev-parse", UPSTREAM) or (reviewed and head != reviewed):
        raise SystemExit("Main changed during synchronization. Fetch and review again.")
    print(f"main and origin/main match at {head}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", metavar="SHA", help="Publish only this reviewed full main commit ID.")
    try:
        sync(parser.parse_args().publish)
    except (OSError, ValueError, KeyError):
        raise SystemExit("Sync failed. Check Git, GitHub CLI, authentication and the checkout.") from None
