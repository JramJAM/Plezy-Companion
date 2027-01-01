# Development and packaging

## Windows environment

From the project root use Git for Windows with configurable hooks, GitHub CLI for owner sync, and Python 3.10 or newer with Tk. The project uses only Python’s standard library. Python 3.13, Tk 8.6 and uv 0.13 are a tested combination. Install Plezy separately for live playback.

```powershell
uv sync --locked
$python = '.\.venv\Scripts\python.exe'
& $python -B -m unittest discover -s tests -v
& $python -I -B .github/tools/test_git_privacy.py -v
```

The launcher looks for an installed Python through uv, the Windows Python launcher or pythonw. It does not download an interpreter. No installer, compilation or third-party Python dependencies are needed for Companion.

## Linux environment

Use the distribution’s Python 3.10 or newer. The launcher defaults to `/usr/bin/python3`. On Ubuntu install `python3-gi` and `gir1.2-gtk-3.0` for native Wayland, and `python3-tk` for X11. The Wayland editor does not load Tk or require XWayland. The optional private Tk 8.6 setup remains available on X11. No runtime packages are redistributed.

Run `"./JAM Plezy Companion.sh" --setup` from the checkout or the extracted application to add the menu entry. The menu uses the same launcher, so it follows the active session. If set, `JAM_PLEZY_PYTHON` must point to an absolute interpreter with the selected toolkit. Rerun setup after moving the application or changing interpreters.

### Native Wayland

A Wayland session or socket selects GTK even when the desktop also sets DISPLAY. An explicit X11 session with DISPLAY uses Tk. For diagnostics set `JAM_PLEZY_UI=wayland` or `JAM_PLEZY_UI=tk` for one launch. The latter also supports a custom interpreter with a Wayland build of Tk. An unavailable native GTK backend reports an error instead of silently connecting to X11.

In a Wayland session, run these checks from the project root. The package test uses Python 3.12+, builds HEAD, extracts it into a temporary folder and checks the desktop entry and the Wayland surface of the real launcher.

```sh
env -u DISPLAY GDK_BACKEND=wayland GSETTINGS_BACKEND=memory /usr/bin/python3 -B -m unittest discover -s tests -p 'test_wayland*.py' -v
env -u DISPLAY /usr/bin/python3 -I -B .github/tools/wayland_ci.py
```

Use the disposable fixture below to check both switcher layouts, dialogs, native file choosers, large text, window resizing and themes. Narrow windows use a module selector and the menu for launch and switcher controls. GTK uses the same preset queue, playback rules, show cache, theme files and shortcut commands as Tk.

Wayland compositors place and stack windows. Companion restores the editor size, preserves the last X11 position, and leaves the switcher opaque without changing saved opacity. A compositor can keep fullscreen video above the switcher. Use its window menu to pin the switcher when available. App shortcuts work with focus. For other applications use desktop-assigned commands, with explicit approval for GNOME shortcut changes. Close Plezy yourself when prompted for a restart.

### X11 and shared checks

Run Tk tests on a disposable X server. Use process-local GTK_THEME and GSETTINGS_BACKEND=memory for appearance simulations. The full Git suite uses configurable Git hooks in temporary copies and needs Git 2.56 or compatible. See AGENTS.md for the additional owner profile checks.

```sh
env -u WAYLAND_DISPLAY -u WAYLAND_SOCKET XDG_SESSION_TYPE=x11 GSETTINGS_BACKEND=memory xvfb-run -a -s "-screen 0 1920x1200x24" /usr/bin/python3 -B -m unittest discover -s tests -v
python3 -I -B .github/tools/test_git_privacy.py LinuxProfiles -v
python3 -I -B .github/tools/test_git_privacy.py -v
```

With private Tk only, run the Tk tests through the loader from the root.

```sh
python3 -I -B -c 'import sys,unittest; sys.path.insert(0,"src"); import linux_start; linux_start.load_tk(); unittest.main(module=None, argv=["tests","discover","-s","tests","-v"])'
```

### Linux integration boundaries

- [Flutter’s Linux path provider](https://github.com/flutter/packages/blob/main/packages/path_provider/path_provider_linux/lib/src/path_provider_linux.dart) uses the application ID and supports older executable-name folders. Check [Plezy’s player settings](https://github.com/edde746/plezy/blob/2.26.0/lib/screens/video_player_screen.dart) and [Linux runner](https://github.com/edde746/plezy/blob/2.26.0/linux/runner/my_application.cc) before changing profile selection or video options. For nonstandard installations set JAM_PLEZY_PREFERENCES to the absolute preferences filename and JAM_PLEZY_EXECUTABLE to the launcher path or `flatpak`. Test with synthetic settings only.
- [MPV JSON IPC](https://mpv.io/manual/stable/#json-ipc) uses a bounded AF_UNIX connection inside XDG_RUNTIME_DIR with a private cache fallback. Flatpak uses a private directory under its own data root. Verify the peer UID and detected PID before commands. Never broaden sandbox permissions. XDG_CONFIG_HOME holds independent queues by profile. Use the native launcher or the desktop’s own custom shortcuts. Do not monitor all keys.

## Exercise an isolated copy

Create a unique temporary folder, save an empty JSON object as prefs.json and run the actual launcher with the two absolute paths.

```powershell
$fixture = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid()))
$prefs = Join-Path $fixture.FullName 'prefs.json'
'{}' | Set-Content -Encoding ascii -LiteralPath $prefs
& '.\JAM Plezy Companion.cmd' --fixture $prefs (Join-Path $fixture.FullName 'changes.json')
```

On Linux create an empty JSON object as prefs.json in a private temporary folder and run `"./JAM Plezy Companion.sh" --fixture "$folder/prefs.json" "$folder/changes.json"` with folder set to that absolute path. The Linux launcher waits for exit. For menu tests isolate HOME, XDG_CONFIG_HOME and XDG_DATA_HOME, then run setup and `gtk-launch jam-plezy-companion` with a synthetic player profile in the isolated data tree.

The Windows launcher returns before the editor closes. Fixture mode uses its own mutex, simulates Plezy being closed and blocks launching the player. Use separate paths for the preferences, journal and recovery file. Close the test windows, wait for test processes, then remove and verify removal of only the disposable folder.

Check create, duplicate, edit, apply, delete, favorites, both switcher modes, A/B and key recording. Verify that drafts survive navigation and live style changes. Use the synthetic playback tests for idle, playing, paused, conflicts and independent overrides. Check that older profiles retain unknown settings across saves and that only supported startup options take effect.

Capture only the running program with synthetic content. Inspect every pixel area for private information, exclude metadata, place reviewed PNGs in docs/screenshots and embed them in the root README. After visual review, updating the exact SHA-256 entries also requires an authorized coordinated update of the Linux scanner pin in AGENTS.md and renewed local approval. Until then retain new captures separately. Review the guard diff, reinstall it and rerun both suites.

## Check Auto Shaders

Use a temporary profile and a local test player. Keep the module off until you have selected the four shader presets. Check that the toggle survives reopening. At the default cutoffs, Low is below 10 Mbps, Medium includes 10 through 20, High is over 20 through 30, and Gigas is above 30. Older profiles inherit High for Gigas. If the existing upper cutoff is at least 30, the new cutoff starts at twice that value. Use file bytes multiplied by eight, divided by duration in seconds and then by one million. Test consecutive playlist entries, replay, a delayed file size, and a stream without a duration. The last case should leave playback alone.

Compare the choices with Plezy 2.26.0’s [built-in presets](https://github.com/edde746/plezy/blob/2.26.0/lib/models/shader_preset.dart) and [asset order](https://github.com/edde746/plezy/blob/2.26.0/lib/services/shader_asset_loader.dart). Both platforms use the running player’s bundled assets. Include repeated Anime4K passes and the NVScaler HDR exception. Verify the entire chain before applying it.

Plezy can [restore a remembered choice after an episode change](https://github.com/edde746/plezy/blob/2.26.0/lib/screens/video_player/parts/playback_reload.dart). Simulate that during startup. Check the warning about **Remember Player Changes → Shader Preset**. Companion only sets the file-local MPV shader list, so Plezy’s menu can still display its own selection. Inspect the active MPV list during playback. Select a different shader manually and verify it survives further polling and disabling. Without a manual change, disabling should restore the previous list. Keep Plezy’s preferences unchanged during playback tests.

Test **Set Plezy to Don’t save** only with a disposable profile. With Plezy closed the button sets only `shader_preset_scope` to `off`, the enum name used by [Plezy’s settings service](https://github.com/edde746/plezy/blob/2.26.0/lib/services/settings_service.dart). Test an already disabled setting, an unsupported value, a running player, concurrent edits and a failed write. Verify that toggling Auto Shaders never changes this preference.

## Check Screenshot Organizer

In Startup options, check **Start screenshot watching when Plezy launches**. Verify that watching starts once when Companion detects Plezy, including a player already running on first detection. An automatic watcher stops when the player closes. Manual Stop lasts until the next player launch. Manual Start stays active until stopped or Companion closes. Neither button changes the startup checkbox. An unavailable destination should leave the folder controls editable.

Use a fresh fixture with disposable folders. A fixture has no live player. The organizer tests simulate the player connection and screenshot confirmations. Verify that an older copy-only profile keeps its destination and requires an explicit start before moving. After opt-in, check reopening, stopping and changing the destination.

The watcher subscribes to [MPV log events](https://mpv.io/manual/stable/#json-ipc) over a separate connection to the verified Plezy process. It expands the active screenshot directory through MPV. Only a new JPEG, PNG or WebP with a matching [successful screenshot message](https://github.com/mpv-player/mpv/blob/v0.41.0/player/screenshot.c#L87-L100) can move. The wording is version dependent. Missing confirmations, uncertain folders and files present on connection or folder changes are skipped. Unknown or changing playback sends a confirmed capture to Unsorted.

Use disposable captures to test same-volume and cross-volume moves. Check collisions, replacement races, cancellation and failed writes. Linux needs filesystem support for no-replace rename. After an interrupted move, inspect any .plezy-recovery-* directory in the source folder before restarting. Keep the original until the destination is verified.

## Verify the color picker

Use disposable preferences and a journal containing old `custom_themes` and an old selection. The new library uses a separate `color-themes-v1.json` beside the journal. The name isolates this generation from the old entries. Only standard modes carry over. A new selection uses `palette_version` and a `theme:` prefix for opaque IDs. Check the older entries and unrelated settings after saving and discarding a queued edit.

Both a clean profile and an upgrade should show System Default followed by 13 alphabetized cards. Preview with Tab and Space, apply with Enter, and check arrow keys, Home, End, Escape and focus restoration. Resize from three columns to one. Check a linked pair with different names, a one-way link, two same-mode links and high contrast. Verify the toolbar follows reciprocal links, otherwise selects manual mode, and resets with right-click or Shift-click. Check open dialogs, the switcher and an unsaved draft.

Check that toggling a preview changes only the sample album and swatches. Applying a different appearance fades over 200 ms with quadratic ease-out on Windows and CSS ease-out on Linux. Check rapid changes and switching back to System Default. Disable animation in a test provider and simulate high contrast to verify immediate updates. Windows fades the previous client frame. Linux interpolates colors when GTK reports that animations are enabled.

Use Add/remove themes to add a single theme and a collection. Check validation, duplicate IDs, removal, failed saves and reopening after moving the input files. The first library edit records the offered IDs in `jamDefaultThemes`. Previously removed IDs stay removed, even after clearing the library. Compare exports with Theme Builder’s reader. Verify one Source field per file, all 40 roles and five swatches, exact extension metadata, the light-first pair, separate variants retaining their links and whole-collection order. Check both packages against the exact bundled asset in Git.

## Stage a runnable copy

Run `python -I -B tools/package.py --stage` on Windows or `python3 -I -B tools/package.py --stage --linux` on Linux. The default destinations are `dist/windows/JAM Plezy Companion` and `dist/linux/JAM Plezy Companion`. Choose a fresh parent with `--output` if a copy exists. Both commands read HEAD by default. Use `--revision` with a reviewed tree to test uncommitted changes. Keep the whole staged folder together and launch it with the disposable fixture above.

The checkout launchers use `src/`. The builder redirects them to `app/` in the staged and archived copies. Keep personal theme files out of both distributions. Archive builds default to `dist/packages/`.

## License and source checks

Both portable formats distribute editable source. Verify that `app/LICENSE` matches the root `LICENSE` byte for byte and that the manual links to it. Keep the launcher, Python modules and their notices intact. Linux menu setup points to the extracted files, so keep the entire folder together.

Build both archives from the release commit. Link to that exact commit in the release notes and verify that the release's source downloads include `LICENSE`, both launchers, `src/`, `tools/package.py` and its helper `.github/tools/git_privacy.py`. Keep the matching source available alongside each release, including after same-day updates.

The shared sync tool checks the exact bytes of `.github/tools/git_privacy.py`. Its SPDX notice lives in the adjacent `git_privacy.py.license` file so the check remains valid.

## Build and check the Linux archive

Run `python3 -I -B tools/package.py --linux --revision HEAD --output dist/packages`. As with the ZIP, a staged Git tree can be used before committing. Extract the entire tar.gz under a new directory with spaces and non-ASCII characters. Verify the executable .sh, `app/` directory, SVG icon, GTK and shortcut modules, theme importer and offline manual. Check the desktop entry with desktop-file-validate, run the fixture, move the extracted copy and confirm that rerunning setup repoints the menu while preserving the test journal. Remove the isolated menu and temporary files. This command does not publish an asset.

## Build and check a portable ZIP

Use the reviewed revision and a fresh output folder. This command only builds locally.

```powershell
& $python -I -B tools/package.py --revision HEAD --output dist/packages
```

For a pre-commit rehearsal, pass the reviewed tree ID from `git write-tree` instead. The builder reads only listed runtime files from Git, checks the manual images against the reviewed hashes, verifies the ZIP contents and reports the SHA-256. It refuses to overwrite an existing file. Use a different empty directory for another build on the same day.

1. Check the local date and expected name `JAM Plezy Companion-Windows-YYYYMMDD.zip`. The sole top-level folder is `JAM Plezy Companion`. It contains only the CMD launcher and `app/`. The manual and its relative screenshot links live under `app/`.
2. Inspect all paths and contents for private data. This distribution does not bundle Python, Windows components or Plezy. Check rights and required notices again before introducing any new bundled material.
3. Extract outside the checkout, including to a path with spaces and non-ASCII characters. Test a clean fixture, move the extracted folder and launch again. Check every referenced image and the theme importer. For upgrade checks, use the preceding published ZIP to prepare synthetic settings, preserve a private test copy, open the new copy with the same disposable paths and verify the settings and queued writes. Do not use the installed player.
4. Publication requires a separate release request. Use the global release workflow, including the exact local YYYYMMDD tag and title, previous distinct release comparison and verification of both tag targets. The legacy 12122026 release must not be repurposed. For a verified same-day update keep the release URL and unrelated assets, retain and verify private rollback copies of the tag objects, refs, commit, metadata, notes and ZIP before any mutation. Recheck for concurrent changes, use conditional tag updates, replace only the superseded asset and verify the downloaded checksum and cumulative notes. Stop on ambiguity or unexpected changes and follow the global recovery procedure. The package builder performs no GitHub writes.

## Run independent package checks

Open **Actions → Check release packages → Run workflow** on **main**, or use `gh workflow run check-release.yml --ref main`. Pushes to main, pull requests targeting main and a weekly schedule also run checks. Verify that both platforms and CodeQL succeeded on the intended commit. Skipped jobs provide no verification.

Each standard runner builds its native portable package, checks its contents, and runs the extracted editor with disposable preferences before and after moving it. Linux uses Xvfb. The summary records the revision and digest. Manual builds are ephemeral. To keep a copy, use the local package commands above at that revision. No Actions artifacts or build caches are requested.

CodeQL scans Python and Actions. Review findings under **Security**. Weekly and manual checks verify action pins and flag newer stable releases. Review upstream changes before updating the commit and version comment together. Runtime dependencies are standard library only. Managed dependency update jobs are omitted because they cannot use the workflow visibility gate.

## Publish a new date tag

Only on an explicit release request, complete the release review and upgrade checks above. The owner can push a new eight-digit Eastern local date tag pointing at main. This triggers publication after checks succeed. Other tag formats, manual checks, moved tags and existing releases are excluded. Keep same-day replacements under the separate reviewed procedure above.

The publisher rebuilds both source packages on one runner, compares their file digests with both tested distributions and creates a draft with generated notes, source and player links, and checksums. It downloads and verifies both assets before publishing and checks the public pair again. Inspect any failed run and draft before retrying. A failed post-publication check requires manual recovery. No workflow rewrites tags or replaces assets.
