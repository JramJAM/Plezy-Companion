"""Local Git safeguards for JAM Plezy Companion. Run with --install in a trusted checkout."""

from collections import Counter
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import shlex
import subprocess
import sys


# The last reviewed shared commit. New branches can include this history.
REVIEWED = "d5e8c749d62953dca068f495b2ce2e3a1f9b36a6"
THEMES_PATH = "assets/JAM Themes.json"
THEMES_SHA256 = "df238752347d2ee49eba945cb3367971075f4983d7bc2478371c96f78cb1cc0f"
CATALOG_MOVE_COMMIT = "0115f06de5222fc14a7881040eb8ba92029d45eb"
CATALOG_PATH = "assets/modern-color-schemes.json"
# Reviewed against the original public GitHub blobs. Only the indicated
# label or host comparison on one line of that historical addition can match.
LINUX_PORT = "0012a4351fdf0c8c4b2186d9fe874f32f86a6389"
PUBLIC_LINES = {
    (CATALOG_MOVE_COMMIT, CATALOG_PATH, "58e2f24991ef2fe04b4378e2145b2fc97f6d1c53"): (334, "host"),
    (LINUX_PORT, "App/linux_appearance.py", "f4478757e951bca6e5365e8a5f49ac2da943ba62"): (73, "host"),
    (LINUX_PORT, "tests/test_linux_appearance.py", "6a463a145f45a2d9d240e243bc52e088834870c4"): (57, "label"),
    (LINUX_PORT, "tests/test_linux_tailshots.py", "7ce2f6d177a58b67c1d09cefe2f24d992e0b69be"): (87, "label"),
}
# Only add a digest after independent review of a public catalog with a label collision.
# Keep older approvals for history checks. Never import the test fixture as approval.
REVIEWED_CATALOG_UPDATES = frozenset({
    "db33d45b3718d13555210a31630f3471a49b34c6d3acb9cfbfd29f769e0c038a",
})
EVENTS = ("pre-commit", "commit-msg", "pre-push")
# Exact captures approved after visual review. Never allow arbitrary binary images.
SCREENSHOTS = {
    "docs/screenshots/workspace-conf.png": "0e5202e6b45eb2011a70aa5b072e8d9dde7d2194b6ecd29c101201e41e1d7843",
    "docs/screenshots/workspace-shaders.png": "9fee642b15372714f0e899a8137a9601100944fd4b2a93e76062cabd944c26a4",
    "docs/screenshots/workspace-shows.png": "eced56918d351b5734a7b64af9c10cdde6724d4e51f88b36a50045addd03dba9",
    "docs/screenshots/workspace-sorter.png": "9da38cfe4f9ef89bb8dc0afd5e9d35b7b07c72f7ff6856f2c3ceaf511b188cf7",
    "docs/screenshots/workspace-subtitles.png": "39e3f79395c84781311cf46978f3cf90dfda7798464631d8d59c08713b9e54c1",
    "docs/screenshots/linux-manager.png": "d45f24ecb8bf4b71433294565f5b5242e3a8c27a996218db7bdacf70622f8665",
    "docs/screenshots/album-themes.png": "aeb86e590d0b96bbbafbedecaf512d93ceb5973daa3e4eafa371f4fcd813a3ed",
    "docs/screenshots/jam-manager.png": "7d51d38cd4129c33eaf753926afb5ef4da77b26a63886a1eb66c3f7fbd789da2",
    "docs/screenshots/jam-themes.png": "a03a91e75e2c82408a22f25ad051df61750fb870fe3e606cf3baa2c3ef2832c4",
    "docs/screenshots/native-compact-switcher.png": "c20eb789c5b6a7dcf26bd6a473595289e04a52f61046cefc2e399c0ab5c59bf8",
    "docs/screenshots/native-conf.png": "3572b14cfe1b2fad03ef3315fa3c1f43dcdb4acc6f51f043994080515034ca4f",
    "docs/screenshots/native-manager.png": "fb523cfee361428da5243e0d4cabd8c9c1f3d2862cca6281cea1b1d9cf19b446",
    "docs/screenshots/native-modules.png": "7a198e77ae0afeabf5fc1ac19e139e4e761c1c6412009d1731735e7e6566042b",
    "docs/screenshots/native-shaders.png": "44c01be33545243d3e0e098f3e4e370bf592ccd1a67d62197bacbe87293e87e0",
    "docs/screenshots/native-shows.png": "6664ba603ac6a2cb0d83ccb9423c0327ed9621cf7f360688fe83f4fa789ada77",
    "docs/screenshots/native-sorter.png": "a6a7373eb377cb45f0ccad36d7620c3d6d1df9d189523eea1e32fbbe7ebbec0c",
    "docs/screenshots/native-startup.png": "a5f14897e454637277a880c786a4d6746dfd2cd20a9712394c8ff2fc757c7ace",
    "docs/screenshots/native-subtitles.png": "e2344a25c1bd14cf9e2cc7a1eb30d82d2a60d0999d7a338bc1f2c8c1bb231ae1",
    "docs/screenshots/native-switcher.png": "fc972b32eafa8a78c594486e50d7205ed5bbe1b187781ad21f512e4346abbd14",
    "docs/screenshots/native-themes.png": "6677fe87523c0872c08e5f5d288b193c9c7a95301afc88dd4607139c8492a594",
    "docs/screenshots/compact-switcher-light.png": "e40fe8593af304e0b20cd54547126e25b1b05819aa56de7915d86686c6235d4b",
    "docs/screenshots/floating-switcher-light.png": "cd03edba0e9f6483eee630780179d687130fe839c6208c92a5acda477945c446",
    "docs/screenshots/manage-themes-light.png": "fac812c5c45a9ddc7d2d661bfb9cab61f729a23a06a10dae162e5f84fab053a5",
    "docs/screenshots/module-sidebar-light.png": "c50345ca159d5d8c5262c92c0cdd5c3e128f8ae3a0037ea5636a3fdcfab2f8ae",
    "docs/screenshots/picture-presets-light.png": "ee8c972405fad9e920d7b8ba545c230808ac94344fd4618895ad5b2ece48e2a6",
    "docs/screenshots/screenshot-folders-light.png": "27f15f2261403ae16030d4f04de7927b56ba6c1d71b7b303deddf112449d340e",
    "docs/screenshots/series-choices-light.png": "522eab1ba5d38ef99340ed54ec4d754f952c3984d6faa7adac5b2a335934d307",
    "docs/screenshots/shader-bands-light.png": "a7fe3f8d307624ada2c3d00e493da255031d57e923ee6b9e796356e721e0a600",
    "docs/screenshots/subtitle-position-light.png": "2cf7b0b6c3e41d273c0253e0966a525c0d508f695325d559906379505100a1e0",
    "docs/screenshots/module-sidebar.png": "63295a0d6539457d0c2cbbbf09bfddcff9710621d91011ae4fb73e3fbe066cfa",
    "docs/screenshots/picture-presets.png": "ea67aeb3bea81b2359e7d2e7fdd8f400cc59afac9055eb2bf7b4602c0f240065",
    "docs/screenshots/screenshot-folders.png": "e82f0e40ab1aeed016dd8e57ad759d7e36e311874b108a96450dd28a1d201437",
    "docs/screenshots/series-choices.png": "bb3660d22236fa1ab6b7fce7eff52a5e046119c52267cad8c892066e21a01098",
    "docs/screenshots/shader-bands.png": "38891c3bbd0148085af54ca5cd8ee881b314b42e6722b7c2043b48cdd89731fe",
    "docs/screenshots/subtitle-position.png": "e466fa820bfda3bd0c52904f94d92ea2c5c2cbdc9d6b6ebaf1be79846ea48f96",
    "docs/screenshots/auto-shaders.png": "4935c9a5eec1b91a574ca260ceecb7353dd9a88035c21ad6cbf89845139ccb82",
    "docs/screenshots/compact-switcher.png": "28f5a99e54c4da950904bf51f06b0c92c062d808c8e67a0ce6d294c93f364257",
    "docs/screenshots/conf-control.png": "71a7262dffcf593f01d9b3a63d8fcb30f769dc6ef005d558ee043589ef17e580",
    "docs/screenshots/floating-switcher.png": "ed12effed5d12d4bd21f05bb7eb304e972a96f5f0e4eb579ba6b4fffba59d014",
    "docs/screenshots/manage-themes.png": "40bed2d43b023cee98b5c1d4e141e21afd7a1ae822909ae5131424c4e6836ff0",
    "docs/screenshots/per-show.png": "a2d3f6926b2b4e733a2199cf71821c3b0d31ac4ade224a5aa831ba94f0ee699b",
    "docs/screenshots/screenshot-sorter.png": "ba068a0485cc89905212658ade796eadafc7957921c5833cdaf7f058c282560c",
    "docs/screenshots/select-module.png": "7caf6df708c46f6f0b630b08587e90658b7238e6cb290be95a28eb90b022ab7d",
    "docs/screenshots/subtitle-control.png": "376012295b308e35edab14826d7b2f47a96ad9d2fe10ba44cf066e88e3a76823",
    "docs/screenshots/compact.png": "78cf09b3c07cc4874b2442585a8c89b5243269497770f20bb7420c41007cd0d4",
    "docs/screenshots/modules.png": "afa5e2d88ce7ca10cd706003dcd7dc1623b4614b34a7428e05e74d320d2c996f",
    "docs/screenshots/presets.png": "0be38a0626243bbd6169eda92fc82593a3017fd8afbe37b02b9a27f1b1c6a88b",
    "docs/screenshots/shows.png": "220cb986060dce844ba936240b8abc5d8d7275a68104669967b256089bc3c4b7",
    "docs/screenshots/sorter.png": "3ea42a902f500cc453d11a16acbacb45f6b34cd06847dc9fd5ffe8ace10b0997",
    "docs/screenshots/subtitles.png": "dbdc1c0b8325628f8cd4b49e2b60bc6665908a30fa802bce97a5166f644ca2fd",
    "docs/screenshots/switcher.png": "0874e60c9b2b16e31abc7b3b3d86f76296cecb64957b6045a62250117c425554",
    "docs/screenshots/themes.png": "82e90d62962e2337d7fa796b59a33e49d48415cdf6e836ec0a31c30c2acdc62f",
}
HISTORICAL_SCREENSHOTS = {
    "8072f18f94805ef787292f357c959472b183e236": {
        "docs/screenshots/modules.png": "1bd84331001202252aeac50ec01d2a17d388dbe998e87ece4ab5e4b78e5c32e7",
        "docs/screenshots/presets.png": "43603af4aca3497eec05f70012283645d803bf720992a627a64d506f6bed8ac1",
        "docs/screenshots/shows.png": "a043a48e96e3736ddf3630754b07b09658eb181c4da7f62adc15da4454525520",
        "docs/screenshots/subtitles.png": "6ea4444b2fbe8ef720b7986c67712525f38ee30ee52c371a7c6e8e76ee07b46a",
    },
    "173d6d46d4ef88b9fe0dbc7d67f642d6dc8f721c": {
        "docs/screenshots/compact.png": "06a57f87d0d23a04c1bd2a44786a8a488b773d31a57665444a9f9373c265e5ab",
        "docs/screenshots/modules.png": "235258ce65fa583e56be1bc810acfbdd5667c6723c92eba17672f3cfa13b067f",
        "docs/screenshots/presets.png": "27e050c09fab06ae9a0e9f64637d0586c0a5409bdfa45592fee7d8d69934dac3",
        "docs/screenshots/shows.png": "17216eab4522cad0e30f737a0fb24209409e2cc11343e2f8e002941b949eec16",
        "docs/screenshots/subtitles.png": "f48330046d0cddcdac84f2efff8b617ccf7ff6e1559fdd5226ab551e4430a5a8",
        "docs/screenshots/switcher.png": "81f78279585532e0ab79a1aa7d9e7450db0d50d6d3562b2799f14c034721843b",
        "docs/screenshots/tailshots.png": "559d97a53e21325b03da1c3509fe2fe32b6b4110987200d20da38ebb028e084b",
        "docs/screenshots/themes.png": "348850b3a4e6fa90aa0c63f434b48af02e5cdc81fea245943377d20627ec431c",
    },
}
PRIVATE_TEXT = re.compile(
    r"\b[a-z]:[\\/]+users[\\/]+|/(?:home/[^/\s]+/|root/)|https?://[^/\s]+@|"
    r"\b(?:gh[pousr]_|github_pat_)[a-z0-9_]{20,}|-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----",
    re.IGNORECASE,
)


def git(*args):
    return subprocess.check_output(["git", "--no-replace-objects", *args], stderr=subprocess.PIPE)


def install():
    # Pin a reviewed copy outside the worktree, even when switching branches.
    directory = Path(os.fsdecode(git("rev-parse", "--git-common-dir").strip())).resolve()
    script = directory / "jam-git-privacy.py"
    script.write_bytes(Path(__file__).read_bytes())
    for event in EVENTS:
        key = f"hook.jam-privacy-{event}"
        command = shlex.join([Path(sys.executable).as_posix(), "-I", "-B", script.as_posix(), event])
        git("config", "--local", key + ".command", command)
        git("config", "--local", key + ".event", event)
        if f"jam-privacy-{event}".encode() not in git("hook", "list", event).splitlines():
            raise SystemExit("Git did not enable the privacy hooks. Check Git and local hook settings.")


def read_settings(path):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}


def normalize(value):
    return value.replace("\r\n", "\n").replace("\r", "\n").strip().casefold()


def profile_locations():
    if sys.platform == "win32":
        return [(Path(os.environ["APPDATA"]), Path(os.environ["LOCALAPPDATA"]))]
    home = Path.home()
    config = Path(os.getenv("XDG_CONFIG_HOME") or home / ".config")
    data = Path(os.getenv("XDG_DATA_HOME") or home / ".local/share")
    roots = [(config, data), (data, config)]
    if os.getenv("APPDATA") or os.getenv("LOCALAPPDATA"):
        roots.append((Path(os.getenv("APPDATA") or config), Path(os.getenv("LOCALAPPDATA") or data)))
    if any(not root.is_absolute() for pair in roots for root in pair):
        raise ValueError("Profile directories must be absolute.")
    return roots


def private_values():
    """Inspect each local profile. Never use private values as Git arguments."""
    patterns, texts, destinations = [], set(), []
    for roaming, local in profile_locations():
        pattern, protected, hosts = profile_values(roaming / "com.edde746/Plezy", local / "Plezy MPV Preset Editor")
        destinations.extend(hosts)
        patterns.append(pattern.pattern)
        texts.update(protected)
    return re.compile("|".join(patterns), re.MULTILINE), texts, destinations


def profile_values(profile, editor):
    journal = read_settings(editor / "changes.json")
    screenshots = journal.get("screenshots", {})
    host = screenshots.get("host", "").strip().rstrip(":")
    names = {journal.get("active_name")}
    settings = {journal.get("active_text")}
    folder = PureWindowsPath(screenshots.get("folder") or "")
    if folder.is_absolute() and folder.name:
        settings.update((str(folder), folder.as_posix()))
    native = PurePosixPath(screenshots.get("folder") or "")
    if native.is_absolute() and native.name:
        settings.add(str(native))
    records = []
    for path in (profile / "shared_preferences.json", editor / "previous-mpv-settings.json"):
        prefs = read_settings(path)
        settings.add(prefs.get("mpv_config_text"))
        legacy = prefs.get("mpv_config_entries") or []
        records.append({"entries": json.loads(legacy) if isinstance(legacy, str) else legacy})
        presets = prefs.get("mpv_config_presets") or []
        records.extend(json.loads(presets) if isinstance(presets, str) else presets)
    for section in (journal.get("show_titles", {}), journal.get("subtitles", {}),
                    journal.get("switcher", {}).get("shows", {})):
        settings.update(key for key in section if key.startswith("["))
    for library in (journal.get("pending") or {}).values():
        settings.add(library.get("active"))
        records.extend(library.get("presets", []))
    for section in ("favorites", "comparison", "defaults", "shows"):
        records.extend(journal.get("switcher", {}).get(section, {}).values())
    for record in records:
        names.update((record.get("name"), record.get("previous_name")))
        settings.update((record.get("createdAt"), record.get("text")))
        if "entries" in record and "text" not in record:
            settings.add("\n".join(
                ("" if item.get("isEnabled", True) else "#") + item["key"] + "=" + item.get("value", "")
                for item in record["entries"] if item.get("key")
            ))

    tokens = {normalize(n) for n in names if n and n.strip()}
    # Short labels can also be everyday words in source and documentation.
    patterns = []
    for name in tokens:
        literal = re.escape(name)
        if len(name) <= 4:
            patterns.append(rf"""(?:^|["']|\bpreset\s+){literal}(?:$|["']|\s+preset\b)""")
        else:
            patterns.append(rf"(?<!\w){literal}(?!\w)")
    destinations = []
    if host:
        host = host.casefold()
        if not re.fullmatch(r"\d+(\.\d+){3}", host):
            host = host.split(".")[0]
        destinations.append(re.compile(rf"(?<![a-z0-9]){re.escape(host)}(?![a-z0-9])"))
    texts = set()
    for setting in settings:
        if setting and setting.strip():
            texts.add(normalize(setting))
            lf = setting.replace("\r\n", "\n").replace("\r", "\n")
            for value in {setting, lf, lf.replace("\n", "\r\n")}:
                for ascii_only in (True, False):
                    encoded = value.strip()
                    for _ in range(2):  # JSON and the nested JSON in Plezy preferences
                        encoded = json.dumps(encoded, ensure_ascii=ascii_only)[1:-1]
                        texts.add(encoded.casefold())
    return re.compile("|".join(patterns) or r"(?!)", re.MULTILINE), texts, destinations


def reviewed_catalog_move(path, oid):
    # The original public catalog contains everyday words that can also be preset names.
    # Compare raw Git bytes, including encoding and line endings, without trusting disk.
    if path != CATALOG_PATH or oid != "58e2f24991ef2fe04b4378e2145b2fc97f6d1c53":
        return False
    return git("cat-file", "blob", oid) == git("cat-file", "blob", REVIEWED + ":App/modern-color-schemes.json")


def reviewed_catalog_update(path, oid):
    return (path == CATALOG_PATH
            and hashlib.sha256(git("cat-file", "blob", oid)).hexdigest() in REVIEWED_CATALOG_UPDATES)


def check_text(text, values, previous="", *, reviewed_catalog=False, public_line=None):
    pattern, texts, destinations = values
    content = normalize(text)
    if any(value in content for value in texts):
        raise SystemExit("Git blocked possible private preset or screenshot settings.")
    # Only grandfather unchanged lines, never a new copy of the same line.
    if previous:
        added = Counter(text.splitlines()) - Counter(previous.splitlines())
        content = normalize("\n".join(added))
    if PRIVATE_TEXT.search(content):
        raise SystemExit("Git blocked a possible credential or local profile path.")
    hosts = labels = content
    if public_line and not previous:
        number, kind = public_line
        lines = text.splitlines()
        lines[number - 1] = ""
        remaining = normalize("\n".join(lines))
        if kind == "host":
            hosts = remaining
        elif kind == "label":
            labels = remaining
    if any(host.search(hosts) for host in destinations) or (pattern.search(labels) and not reviewed_catalog):
        raise SystemExit("Git blocked a possible private preset or TailShots destination.")


def is_settings(value):
    if isinstance(value, list):
        return any(is_settings(child) for child in value)
    if not isinstance(value, dict):
        return False
    fields = {"mpv_config_presets", "mpv_config_text", "mpv_config_entries", "active_text",
              "screenshots", "show_titles", "switcher", "pending", "active_name", "launch_options",
              "subtitles", "global_subtitles", "appearance_theme"}
    return (bool(fields.intersection(value))
            or ("host" in value and ("folder" in value or "delete_after_sending" in value))
            or ("name" in value and ("text" in value or "entries" in value))
            or any(is_settings(child) for child in value.values()))


@lru_cache(maxsize=32)
def blob(oid):
    raw = git("cat-file", "blob", oid)
    if b"\0" in raw:
        raise SystemExit("Git blocked a binary file that could contain private data.")
    return raw.decode("utf-8-sig")


def historical_catalog_add(commit, header, path):
    # Only the original move predates the ignore rule. Never exempt the
    # index, a later re-add, or a different path, mode or blob.
    if commit != CATALOG_MOVE_COMMIT or path != CATALOG_PATH.encode():
        return False
    before, mode, old, new, status = header.decode().split()
    return (before == ":000000" and mode == "100644" and old == "0" * 40
            and status == "A" and reviewed_catalog_move(CATALOG_PATH, new))


def check_changes(values, commit=None):
    command = (["diff-tree", "--root", "-r", "-m", "--no-commit-id", commit]
               if commit else ["diff", "--cached"])
    raw = git(*command, "--raw", "--no-abbrev", "-z", "--no-renames", "--diff-filter=AMT")
    if not raw:
        return
    # Ignore rules alone do not stop forced adds or changes to an already tracked file.
    # With renames disabled the raw diff alternates headers and paths, even for merges.
    fields = raw.rstrip(b"\0").split(b"\0")
    ignored = subprocess.run(["git", "--no-replace-objects", "check-ignore", "--no-index", "-z", "--stdin"],
                             input=b"\0".join(fields[1::2]) + b"\0", capture_output=True)
    if ignored.returncode == 0:
        if (ignored.stdout != CATALOG_PATH.encode() + b"\0"
                or not any(historical_catalog_add(commit, header, path)
                           for header, path in zip(fields[::2], fields[1::2]))):
            raise SystemExit("Git blocked a file covered by local ignore rules.")
    elif ignored.returncode != 1:
        raise SystemExit("Git could not check ignored paths.")
    fields = iter(fields)
    for header in fields:
        path = next(fields).decode()
        _, mode, old, new, _ = header.decode().split()
        if path == THEMES_PATH:
            if hashlib.sha256(git("cat-file", "blob", new)).hexdigest() != THEMES_SHA256:
                raise SystemExit("Git blocked an unreviewed color collection.")
        elif path != CATALOG_PATH and re.search(
                r"\.(?:json|conf)(?:[.~]|$)|\.(?:bak|old)$", path, re.I):
            raise SystemExit("Git blocked a settings or backup file.")
        if mode not in ("100644", "100755"):
            raise SystemExit("Git blocked a symbolic link or nested repository.")
        if path.startswith("docs/screenshots/"):
            digest = hashlib.sha256(git("cat-file", "blob", new)).hexdigest()
            if SCREENSHOTS.get(path) != digest and HISTORICAL_SCREENSHOTS.get(commit, {}).get(path) != digest:
                raise SystemExit("Git blocked an unreviewed screenshot.")
            continue
        content = blob(new)
        # A renamed profile should still be caught on a computer with no settings.
        try:
            structured = json.loads(content)
        except json.JSONDecodeError:
            pass
        else:
            if is_settings(structured):
                raise SystemExit("Git blocked a possible copy of application settings.")
        if not old.strip("0"):
            check_text(path, values)
            reviewed = reviewed_catalog_move(path, new)
        else:
            reviewed = reviewed_catalog_update(path, new)
        checks = values
        if path == THEMES_PATH:
            # The exact public Theme Builder asset pinned above contains common
            # words that can also be local destination labels. Keep all other checks.
            checks = values[0], values[1], []
        public_line = PUBLIC_LINES.get((commit, path, new)) if commit and old == "0" * 40 else None
        check_text(content, checks, blob(old) if old.strip("0") else "",
                   reviewed_catalog=reviewed, public_line=public_line)


def check_push(values):
    reviewed = git("rev-list", "--ignore-missing", "--no-walk", REVIEWED).decode().strip()
    for line in sys.stdin:
        _, oid, ref, remote = line.split()
        if not oid.strip("0"):
            continue
        check_text(ref, values)
        while git("cat-file", "-t", oid).strip() == b"tag":
            tag = git("cat-file", "tag", oid).decode()
            check_text(tag, values)
            oid = tag.splitlines()[0].split()[1]
        tip = git("rev-parse", "--verify", oid + "^{commit}").decode().strip()
        exclusions = ["^" + rev for rev in (reviewed, remote) if rev.strip("0")]
        for commit in git("rev-list", tip, *exclusions).decode().splitlines():
            check_text(git("cat-file", "commit", commit).decode(), values)
            check_changes(values, commit)


def main():
    event = sys.argv[1]
    if event == "--install":
        install()
        return
    values = private_values()
    if event == "pre-commit":
        check_changes(values)
    elif event == "commit-msg":
        check_text(Path(sys.argv[2]).read_text(encoding="utf-8-sig"), values)
    elif event == "pre-push":
        check_push(values)
    else:
        raise SystemExit("Unknown privacy check.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        # Underlying errors may contain a path, an argument or private data.
        raise SystemExit("Git privacy check failed. Check Git, local settings and hook installation.") from None
