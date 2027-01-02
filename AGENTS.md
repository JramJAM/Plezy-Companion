# JAM Plezy Companion

Use the current global AGENTS.md for task scope, protection, delegation, testing, cleanup and release policy. Inspection alone is read-only. These notes describe the owner's development checkout.

## Plezy player

Use [edde746/plezy](https://github.com/edde746/plezy) as the authoritative source for the separate Plezy player and for checking compatibility. Direct users to [the author's latest release](https://github.com/edde746/plezy/releases/latest) in setup instructions and release notes. Verify the Windows installer filename before naming it. Keep player downloads separate from Companion downloads.

## Development

- Maintain Windows and Linux together in this checkout. Share the editor, Store, validation, playback rules, show cache logic and themes. Isolate native imports. Keep profiles independent and verify changes on both systems or report outstanding checks.
- Linux uses Python 3.10+ and Tk on X11 or XWayland, with optional GTK 3 introspection. Run `"./JAM Plezy Companion.sh"` or use `--setup` for the user menu. No compilation. Plezy 2.26 video requires Wayland. Preserve the focused shortcut and desktop command alternatives, cooperative restart and socket ownership checks.
- src/desktop.py selects the OS adapter. Linux uses linux_start.py, linux_desktop.py, linux_player.py and linux_appearance.py. Windows uses windows.py and windows_appearance.py. Keep the platform file lists in tools/package.py aligned. Use `python3 -I -B tools/package.py --linux` for Linux and `python -I -B tools/package.py` for Windows. Keep packages separate.

- Windows, Python 3.10+ with Tk. From the root use `uv sync --locked` and `& '.\JAM Plezy Companion.cmd'`. No compilation step. The project and lockfile live at the root. Run commands below with a Tk-enabled Python, e.g. `.\.venv\Scripts\python.exe` if `python` is a Store alias.
- Keep the launcher and authoritative public README at the root. Use src for runtime code. The portable layout uses lowercase `app/`. Use tests for app tests, tools for packaging, docs for screenshots and supplementary guides.
- In src, editor.py owns startup, navigation and playback polling. switcher.py owns both floating layouts and shortcut recording. live.py and windows.py handle local MPV, processes, shortcuts and monitor geometry. Route settings through presets.Store and settings_validation.py. shows.py and show_library.py handle the read-only series cache and saved associations.
- Use four spaces, snake_case functions and PascalCase classes. Keep Tk calls on the UI thread. Preserve the existing Windows profile paths, journal format, queue conflict checks, independent overrides and backward compatibility.
- Use `python -B -m unittest discover -s tests -v` and `python -I -B .github/tools/test_git_privacy.py -v`. The second suite uses disposable local Git repositories. See [development and package checks](docs/development.md) for isolated launches, screenshots and ZIP verification. Distinguish fixture tests from live results in reports and pull requests. Include a screenshot for layout changes.

## Appearance exceptions

System Default follows the desktop. Show the current mode, including custom themes, with a sun for light and a moon for dark. Keep the tooltip and accessible name focused on the action. Switch straight from any theme to the opposite light or dark mode. Follow System Default if it matches, otherwise remember the app-only override. In contrast keep the button active to restore System Default. Selecting System Default again clears that override immediately. Keep the palette and Add/Remove Themes controls available with an empty library. Use personal version 2 theme imports through theme_library.py and theme_picker.py. Never synchronize the library with another project. Change any bundled collection only on explicit request. Persist imported colors and the selected ID through Store, including across discard. Ordinary Windows accent and mode changes leave custom choices intact. Desktop high contrast temporarily overrides them. Respect live text scaling and transparency in all modes.

Use appearance.py semantic Colors, Appearance.make/configure, shared ttk styles, configure_status and theme_dialogs.py. Check popups, title bars, selection, keyboard focus, disabled, hover and pressed states. Exercise single themes, collections, removal, invalid-file fallback, restart and restoration.

## Reviewed synchronization

The owner authorizes automatic fetches, safe fast-forwards and normal reviewed pushes only to **JramJAM/Plezy-Companion main**. Accept both public and private visibility for the same verified repository. Keep all privacy checks in both modes and never change visibility during sync. Honor local-only requests. Contributors use their own workflow. Never publish the private predecessor master or its descendants. Routine sync excludes tags and releases. Never bypass hooks or rewrite history.

On Windows follow these steps. On Linux use the shared Linux workflow below.

1. For authorized work check `git status --short --branch` and run `python -I -B .github/tools/sync_main.py` from the root with GitHub CLI authenticated as the owner. It checks the repository identity, access, default branch, origin URLs, upstream and shared history. Review and validate any outgoing work before adding new work. Preserve unrelated work on local-only references.
2. Review .github/tools/git_privacy.py before first use and after updates. Run `python -I -B .github/tools/git_privacy.py --install` after review, moving the checkout or changing Python. Use Git with configurable hooks (tested with Git for Windows 2.56). Verify `git hook list` for pre-commit, commit-msg and pre-push. Preserve the additional local history safeguard. The guard compares against local settings only. Never print real presets, show associations or legacy screenshot destinations. Only visually reviewed documentation captures with pinned paths and SHA-256 hashes may pass the binary guard.
3. Review ignored and tracked files, staged changes and commit message. Use a short imperative subject. Both identities must use GitHub no-reply addresses. If missing, set a repository-local name and ID-based no-reply email for the authenticated owner.
4. Run the sync check again. Inspect all paths and `git log --format=fuller -p -m origin/main..HEAD` privately, including intermediate changes. Stop for unsafe content, access errors, destination changes or divergence. After review run `python -I -B .github/tools/sync_main.py --publish <reviewed-full-commit-ID>`. Confirm matching tips, clean status and zero counts with `git rev-list --left-right --count 'HEAD...@{upstream}'`.

## Shared Linux workflow

For the owner's linked Linux checkout, run these steps automatically on authorized development and synchronization tasks. Skip them for read-only requests. Use the existing Windows procedure on Windows.

Linux privacy policy (one JSON line for the owner helper)

```json
{"repository":"Plezy-Companion","id":1490074163,"branch":"main","scanner":".github/tools/git_privacy.py","sha256":"0b122e77cd13ef55342647e92bee8aa01cb3dc005ae5f04c9b0c4eda748be8cc","mode":"hooks"}
```

Set `helper="${CODEX_HOME:-$HOME/.codex}/shared/project_sync.py"`. Before first use or a policy change, independently verify the destination, scanner, mode and SHA-256 against reviewed history. During migration compare with the previous trusted pin. After review run `python3 -I -B "$helper" --approve-policy DIGEST` with the SHA-256 of the exact JSON line without its newline. Never approve based solely on checkout contents. Keep approvals outside this repository on each computer. Changes to this scanner require an updated policy here and a fresh local review. Preserve existing hooks throughout migration.

1. From the project root, check status, current branch, upstream and origin URLs. Run `python3 -I -B "$helper"` before editing. It verifies the repository, fetches, fast-forwards when safe and installs or verifies the reviewed local hooks. Preserve custom hooks. Stop on conflicts or an unrecognized scanner.
2. Review staged files and identities, test affected behavior, then commit only the task. Run the helper again. After the privacy checks pass, inspect every outgoing commit, message, file and binary in the reported range. Check for private data known only on other computers. Keep profiles local.
3. For the exact reviewed range run `python3 -I -B "$helper" --publish BASE TIP` with the two full commit IDs. Verify the shared branch matches GitHub. Never force, skip protection or publish unrelated work. Keep local commits pending if access, validation or review fails.

The shared helper runs the pinned Companion guard with standard Git hooks. On Linux the guard checks Plezy and editor profiles under XDG configuration and data directories and any configured APPDATA and LOCALAPPDATA locations. Run the LinuxProfiles test with `python3 -I -B .github/tools/test_git_privacy.py LinuxProfiles -v`.


Also run `python3 -I -B .github/tools/check_linux_profiles.py --staged` before committing on Linux and `python3 -I -B .github/tools/check_linux_profiles.py BASE TIP` before publishing. These checks add Linux player directories, Flatpak and per-profile journals to the existing privacy checks. Stop on any failure. The Linux policy above pins the scanner including approved screenshot hashes. Keep new captures outside Git until the scanner and local policy can be reviewed and updated together with authorization.
