# JAM Plezy Companion

## Overview

JAM Plezy Companion helps you adjust the picture and subtitles while you watch in [Plezy](https://github.com/edde746/plezy). Choose a shader automatically for each video, compare two picture presets on a paused scene, keep larger captions for one series or sort new screenshots by show.

Plezy plays the video. Companion runs alongside it on Windows or Linux. If you’re new here, [check the requirements](#system-requirements) and [install both apps](#installation) first.

## Getting Started

1. Open Plezy once, then close it so it can save its settings.
2. In the extracted **JAM Plezy Companion** folder, double-click **JAM Plezy Companion.cmd** on Windows. On Linux, run `"./JAM Plezy Companion.sh"` in a terminal in that folder. If asked, choose the Plezy installation you use.
3. Companion opens in **Conf Control**. Turn on **Live switching** at the right end of the module tabs so you can change settings while watching.
4. Choose **Launch Plezy** on the top toolbar and play a video. If Plezy is still open, a restart interrupts playback. On Linux, confirm the restart and close Plezy yourself within a minute. Companion reopens it.

Choose a tab to change modules. On Wayland, use the module list in a narrow window and the menu for launch and switcher options. The following toolbar instructions and screenshots show Windows. To see what each module does, select the app name at the top left or choose **View → Select Module**. Use **Tab** to reach a choice and **Enter** or **Space** to open it. Switching modules keeps your unfinished preset edits.

![Select Module with all five tools, the top toolbar and Live switching enabled](docs/screenshots/native-modules.png)

Choose **View → Compact navigation** for icons. A narrow window also hides labels automatically. Hover over an icon or use **Tab** to see its name. Choose **Shortcuts** at the bottom right for a keyboard reference.

During playback, the line below the tabs shows the video or series when available, the active picture preset, the confirmed shader and the saved subtitle setting. Hover over a shortened message ending in **…** to read it in full. Use the circular arrow on the right to reload settings.

**When you finish, close Plezy first.** Companion holds preset edits while Plezy is open. Wait for **Presets are saved to Plezy** before closing Companion. If you closed Companion first, reopen it with Plezy closed to finish saving.

The pictures show the Windows app in dark mode with sample settings and simulated playback. **Launch Plezy** is disabled in these examples. Linux has the same modules, with different shortcut options.

## How to Use

### Choose shaders automatically

A shader changes how Plezy processes the picture. **Auto Shaders** can pick one of Plezy’s built-in shaders for each video. It starts **off**, and all four ranges start at **Keep Plezy setting**.

1. [Enable live switching](#getting-started). In Plezy, go to **Settings → Video Playback → Remember Player Changes → Shader Preset** and choose **Don’t save** so a remembered choice won’t compete with Companion. Alternatively, close Plezy and choose **Set Plezy to Don’t save** in Companion’s **Auto Shaders** module. That button changes only this preference. Enabling Auto Shaders alone leaves it unchanged.
2. Pick a shader for each range you want to change. **Keep Plezy setting** leaves that range alone. **Off** removes shader processing for that range. The choices save automatically.
3. To change the ranges, enter three positive numbers in increasing order and choose **Save cutoffs**. The same ranges apply to all videos.
4. Check **Enable Auto Shaders**. You can also use **Auto Shaders** in either switcher layout. All three checkboxes control the same saved setting.
5. Play a video. A check mark shows which bitrate range Companion chose. Read **Current playback** to see what happened. The marker shows the measured bitrate against your saved cutoffs. In the example, the average is 15.90 Mbps, so Companion selected **Medium** and applied **NVScaler**.

![Auto Shaders with Medium checked and NVScaler applied to a 15.90 Mbps video](docs/screenshots/workspace-shaders.png)

| Range | Default average bitrate |
| --- | --- |
| Low | Below 10 Mbps |
| Medium | 10 through 20 Mbps, including both limits |
| High | Above 20 and up to 30 Mbps |
| Gigas | Above 30 Mbps |

Companion calculates the average from the file size and duration. It chooses once per playback, including each autoplay episode or replay. Editing a range or shader affects the next video. If you pick a different shader in Plezy during playback, Companion leaves that choice in place for the rest of the video.

Plezy’s in-player selector can still show **Off** or a different preset while the effect is active. Check the playback line or floating switcher for the confirmed shader name. If you disable Auto Shaders, Companion tries to restore the previous shader for that video unless you changed it yourself.

### Move or enlarge subtitles

1. In Plezy, select a subtitle track and pause where you can see a caption.
2. Open **Subtitle Control** in Companion. Leave **Global Override** off for an individual video or show.
3. Choose **Bottom**, **Middle** or **Top**. You can also use the arrow keys when a position has focus. Drag **Dialogue size** to **115%** to try larger text. Watch the sample caption change as you adjust the controls. The slider goes from 50% to 250%.
4. Check **Scope** below the slider to see which video or series will change. If the button at the bottom matches what you want, select it.

![Subtitle Control preview of Bottom at 115% for Garden Club](docs/screenshots/workspace-subtitles.png)

In this example, **Apply to this show** saves the change for Garden Club. The button changes according to what Companion can identify.

| Button | Where the change applies |
| --- | --- |
| **Apply to this video** | Just this video, including the next time you play it. |
| **Apply to this show** | Every episode of the recognized series. |
| **Apply for now** | Only this playback. Companion couldn’t identify the video. |
| **Apply globally** | All videos while **Global Override** is on. |

To undo an individual choice, check **Scope** and choose **Use player settings**. To use the same subtitles everywhere, turn on **Global Override**. Your last global choice takes effect immediately, or Companion uses the current controls the first time. Choose **Apply globally** after further edits. Turn the override off to use individual choices again.

These controls affect the primary subtitle track. Some subtitles have a fixed position. If enlarged picture-based captions run off the screen, reduce the size or try **Middle**.

### Save a picture preset

A **preset** saves several picture settings under one name. If you see stripes in a smooth sky, try **Deband** on a copy. You can make both presets with Plezy closed.

1. Open **Conf Control**. Select **Current configuration**, choose **Duplicate** and enter `Original picture` in the name field above the editor. Choose **Save preset**.
2. Select **Original picture**, choose **Duplicate** again and name the copy `Smooth skies`.
3. Check **Deband**. Leave the number fields empty to use the player’s defaults. Watch the matching lines change in **mpv.conf**, the player’s settings editor.
4. Choose **Use preset** to save and switch to **Smooth skies**. Double-click **Original picture** to switch back.

![Conf Control with Quiet evening open for editing and Smooth skies marked Active](docs/screenshots/workspace-conf.png)

A single click opens a preset for editing. Here, **Quiet evening** is highlighted for editing. **● Active** beside **Smooth skies** shows which preset is in use. A **★** marks each favorite.

Type part of a name in **Search presets** to filter the list. Press **Esc** in the search box to clear it. Use the expand icon beside **mpv.conf** to expand the editor and press the same button again to restore the side panels. On wide screens, the read-only pane shows the active settings beside your draft. In a narrow window, look below the preset list for **Playback settings**.

- **Save preset** (**Ctrl+S**) saves your edits. Saving the active preset updates the picture settings too. **Use preset** (**Ctrl+Enter**) saves and selects it.
- **New** starts with a blank editor. Enter one `option=value` per line. Start a comment with `#`. Press **Ctrl+Z** to undo an edit or **Ctrl+Tab** to leave the editor.
- The trash icon or **Preset → Delete** asks for confirmation. If you delete the active preset, its settings stay under **Current configuration**.

When editing **Current configuration**, look for **Save changes** and **Apply configuration**. Choose **Duplicate** first to keep a named copy.

### Compare two presets on the same scene

During an episode, switching presets can [save a choice for the series](#remember-settings-for-a-series). To compare without changing that choice, turn on **Global Override** in **Conf Control** first. Turn it off again when you’re done.

1. Pause the video. Use **A/B Toggle** in **Conf Control**, or choose **Floating switcher** on the top toolbar if you want to minimize the editor.
2. Under **A/B Toggle**, choose two different saved presets. For the example above, set **A** to **Original picture** and **B** to **Smooth skies**.
3. Read the active preset in the playback line or at the top of the switcher. Select **Switch to A** or **Switch to B** to see the other version. Repeat as often as you like.

![Floating switcher with Smooth skies active as B and Switch to A ready](docs/screenshots/native-switcher.png)

To put a preset one click away, select it in **Conf Control** and click the star beside the preset name or choose **Add favorite** on Wayland. Favorites appear together in shortcut order. You can keep up to six favorites. The check mark shows which one is active.

Choose **Compact mode** to keep the favorites, comparison button, both override switches and **Auto Shaders** on screen. Choose **Full switcher** to change the pair or adjust **Opacity** when available.

![Compact switcher with Smooth skies selected and Auto Shaders enabled](docs/screenshots/native-compact-switcher.png)

#### Switch from the keyboard

Keep Companion running with a video playing or paused. Windows **Global shortcuts** work while another app has focus. Linux **In-app shortcuts** work while Companion or its switcher has focus.

- For favorites, check **Global shortcuts** or **In-app shortcuts** and press **Ctrl+Shift+F1** through **Ctrl+Shift+F6** for the corresponding slot.
- For A/B, use the keyboard icon beside **A/B Toggle**. You can also open the switcher and choose **Global key…** or **In-app key…**, press a combination and choose **Save key**. This key works independently of the favorites checkbox. Open the same dialog and choose **Turn off** to release it.

On Linux, to switch while Plezy has focus, save the A/B pair and an in-app key first. If **Set Ctrl+Alt+B for Plezy…** appears, select it and confirm. The desktop reserves that key even when Companion is closed. Choose **Remove desktop Ctrl+Alt+B…** before moving the launcher.

You can also create a custom shortcut in your Linux desktop’s keyboard settings. Enter the full path to **JAM Plezy Companion.sh** in double quotes, then a space and `--compare` or `--favorite 1`. Use a slot from 1 to 6. Keep the A/B key saved for comparisons or enable the favorites checkbox for numbered slots. These commands send your choice to the running copy of Companion. They work even when the shortcut itself has no access to the display.

### Remember settings for a series

Open the **Per-Show Settings** tab and type part of a title in **Search shows**. Companion builds the list from episode information Plezy keeps on this computer.

1. Select the show on the left.
2. Choose a **Preset** on the right and select **Save preset**.
3. Choose a subtitle position and **Dialogue size**, then select **Save subtitles**. Check the two saved columns beside the show’s name.

![Per-Show Settings showing Garden Club saved with Smooth skies and Bottom at 115%](docs/screenshots/workspace-shows.png)

Here, the next recognized episode of **Garden Club** uses **Smooth skies** with subtitles at the bottom at **115%**. Choose **Clear preset** or **Clear subtitles** to remove just one choice.

You can also save choices while watching. Wait for the series name, then choose **Use preset** in **Conf Control** or **Apply to this show** in **Subtitle Control**. Leave **Global Override** off in the corresponding module. The two overrides work independently, so you can keep the same picture everywhere and still use different subtitles for each series.

Use **Default Preset** in **Conf Control** to choose a fallback when a video has no saved show preset or playback ends. **No default** leaves the current selection in place.

### Sort new screenshots by show

**Screenshot Sorter moves the original file.** After a successful move, the picture is in your chosen folder under the show’s name. Older screenshots stay where they are. Watching is off by default.

1. [Enable live switching](#getting-started) and play a video in Plezy.
2. Open **Screenshot Sorter** and select **Browse…** beside **Move screenshots to**. Choose a folder you can write to, such as a new **Sorted screenshots** folder. Keep it separate from Plezy’s screenshot folder.
3. Select **Start watching** to save your choice. Wait for **Watching** and the detected **Plezy screenshot folder**.
4. Take a screenshot in Plezy and keep the video open until the moved count increases. Choose **Open Folder** in Companion to find the picture.

![Screenshot Sorter with a sample destination, a folder preview and watching turned off](docs/screenshots/workspace-sorter.png)

Companion follows changes to Plezy’s screenshot folder. It moves only new JPEG, PNG or WebP files that Plezy confirms it saved. If Companion can’t identify the show, check **Unsorted**. Shows with the same name can share a folder. If a filename is already in use, Companion adds a number to keep both pictures.

- **Change the destination** by choosing **Stop watching**, browsing to another folder and starting again. A manual start stays in effect across player restarts until you stop watching or close Companion.
- **Sort automatically** by saving a destination once and checking **Start screenshot watching when Plezy launches** under **Startup options**. Keep Companion open. Automatic watching ends when Plezy closes. **Stop watching** pauses it until you start again or Plezy next launches.

### Choose what opens and how it looks

Choose **Tools → Startup options** (on Wayland, open **Startup and shortcuts** from the menu) to launch Plezy when Companion opens. You can also have Companion open the floating switcher, minimize the main window or start sorting screenshots when it detects Plezy. Choose each option separately.

![Startup options for opening the player, showing the switcher, minimizing the editor and sorting screenshots](docs/screenshots/native-startup.png)

Choose the **palette** at the top right to open **Color themes**. **System Default** follows your desktop. Each of the 13 included themes has light and dark colors. Desktop high contrast takes priority, and your choice returns when high contrast ends.

1. Click the sun or moon **on a card** to preview its other colors. The miniature shows all five modules and a fictional preset called Blue Hour. Previewing leaves your current colors unchanged. Click the card to apply and save the version you see. Colors fade briefly when desktop animations are available and high contrast is off. The check mark identifies the active version.
2. Use **Tab** and **Space** to try a preview with the keyboard. On a card, the arrow keys, **Home** and **End** select and apply themes. Choose **Done** or press **Esc** to close the picker.
3. The sun or moon **on the toolbar** shows the current mode. Click it to switch between linked versions. With an unpaired theme or System Default, it switches to the opposite standard mode. Right-click or Shift-click it to follow the desktop again.

![Windows color picker with Apple Dark selected and five-module previews on each card](docs/screenshots/jam-themes.png)

Open **Add/remove themes** to manage the light and dark versions separately.

- **Add themes…** copies themes from one or more JSON files. Companion leaves the originals alone and skips duplicates already in your personal collection. Themes can share a name. If a personal theme has the same ID as an installed one, the personal version appears in its place. Choose **Close** to see the new cards.
- **Export…** saves one version or both linked versions. Save both together in one JSON file or separately in a folder. Adding both files restores the link. You can also right-click a card or press **Shift+F10** for export options. Choose **Export whole collection…** to back up all your colors. Use new filenames to avoid overwriting files.
- **Remove…** names the file it will change. Check the filename before confirming. Removing a personal version can reveal the installed one again. Removing the active version restores System Default. Removing only one version leaves the other available on its own.

![Linux theme manager listing light and dark versions alphabetically with separate export and removal buttons](docs/screenshots/linux-manager.png)

The picker combines two files into one alphabetical list. Companion reads them at startup and each time you open **Color themes**.

- **Installed themes** live in `app/assets/JAM Themes.json` inside the extracted folder. Removing one edits that file for everyone using that copy. Replacing it changes the installed list without reinstalling Companion.
- **Personal themes** live in `User Themes.json` beside [your Companion settings](#where-to-find-your-settings). Companion creates it on your first successful import. Your themes remain available even if the installed file is empty, damaged or missing.

## System Requirements

Both systems need [Plezy](https://github.com/edde746/plezy/releases/latest) and **Python 3.10 or newer**. Plezy includes the MPV player, so there’s no separate MPV installation.

- **Windows** — Install Python with Tk. The launcher looks for an installed Python through uv, the Windows Python launcher or your PATH.
- **Linux** — Companion uses GTK 3 on Wayland and Tk on X11. Plezy 2.26 needs Wayland for video. Companion can run [directly on Wayland](#native-wayland) without XWayland.

## Installation

Install [Plezy from its developer](https://github.com/edde746/plezy/releases/latest) and download [JAM Plezy Companion from its latest release](https://github.com/JramJAM/Plezy-Companion/releases/latest). Each page has its own **Assets** section. Skip the source code archives.

### Windows

1. Under Plezy’s **Assets**, download and run `plezy-windows-installer.exe`.
2. If needed, install [Python for Windows](https://www.python.org/downloads/windows/). Keep Tcl/Tk enabled and add Python to PATH if offered.
3. Under Companion’s **Assets**, download the **JAM Plezy Companion Windows ZIP**.
4. Right-click the ZIP, choose **Extract All** and open the extracted **JAM Plezy Companion** folder. Follow [Getting Started](#getting-started) to connect the two apps.

### Linux

1. Install the Plezy package for your distribution and processor.
2. Install Python 3 with your package manager. For Wayland, install the Python bindings for GTK 3. On Ubuntu, install `python3-gi` and `gir1.2-gtk-3.0`. For X11, install Tk (`python3-tk` on Ubuntu). Install both sets if you switch between sessions.
3. Under Companion’s **Assets**, download the **JAM Plezy Companion Linux TAR.GZ**. Extract the whole archive to a folder you want to keep.
4. Open a terminal in the extracted **JAM Plezy Companion** folder. To make the launcher executable and add Companion to your applications menu, run these commands.

   ```sh
   chmod +x "JAM Plezy Companion.sh"
   "./JAM Plezy Companion.sh" --setup
   ```

5. Follow [Getting Started](#getting-started). You can now open **JAM Plezy Companion** from Applications or run `"./JAM Plezy Companion.sh"` in the extracted folder.

Repeat setup if you move the folder. To remove just the menu entry, run `"./JAM Plezy Companion.sh" --remove-menu`.

On both systems, keep the launcher beside the **app** folder. Open `app/README.md` in a Markdown viewer to read the illustrated guide offline.

### Native Wayland

The launcher chooses GTK 3 automatically in a Wayland session. If you see a missing GTK message, install the packages listed above for your system Python. If you use a different Python installation, set `JAM_PLEZY_PYTHON` to its full path before running setup. That Python must also have the GTK bindings.

In native Wayland mode, your desktop decides where windows appear and which one stays on top. Companion remembers the editor size. The switcher stays opaque and keeps your previous opacity setting for the next time you use X11 or XWayland.

### Upgrade an existing copy

1. Check the [latest upgrade notes](https://github.com/JramJAM/Plezy-Companion/releases/latest). On Linux, remove any desktop shortcuts that point to the old launcher.
2. Close Plezy. Wait for **Presets are saved to Plezy**, then close Companion.
3. Back up both [settings folders](#where-to-find-your-settings) privately. If your old copy includes `app/modern-color-schemes.json`, save it before removing that folder. The collection is no longer bundled.
4. Extract the new download into a **fresh folder**. Use the same account on the same computer. On Linux, repeat setup and recreate your shortcuts.
5. Check your presets, favorites and series choices. The new download replaces the installed list, so removed defaults can return. Back up any edits to the installed file first. Your personal file stays separate. Companion ignores older imports in settings and the old combined library (`color-themes-v1.json`). To use an older theme again, [add its original JSON file](#choose-what-opens-and-how-it-looks). Keep the old folder until you’ve verified the new copy.

## Troubleshooting

### Companion won’t start or can’t find Plezy

Extract the whole download and check that **app** is beside the launcher. On Windows, try `python -m tkinter` in a terminal. A small window confirms that Python can open Tk. On Linux, check GTK 3 on Wayland or Tk on X11 and repeat setup.

Open and close Plezy under the same account. If asked to locate `shared_preferences.json`, use the [settings folders below](#where-to-find-your-settings). If **Launch Plezy** can’t find the player, open Plezy yourself. On Linux, select the Flatpak profile for Flatpak. For a native installation, substitute the actual executable path in this command.

```sh
JAM_PLEZY_EXECUTABLE="/full/path/to/plezy" "./JAM Plezy Companion.sh"
```

### The picture or subtitles don’t change

- **Live switching setup pending** means Plezy needs a restart. Choose **Launch Plezy** when you’re ready to interrupt playback. If you already set `input-ipc-server` yourself, resolve that conflict first.
- **Preset partially applied** lists settings that didn’t take effect. Reopen the video to retry. Use Plezy’s own controls for HDR. On Linux, Plezy also manages video output and display colors.
- For subtitles, select a visible track in Plezy and check **Scope**. To give the message more room, drag the divider toward **Global Override** or focus the divider and press **End**.
- If a saved choice seems to be missing, check both override switches. Plezy may have incomplete episode information. Playing a different file or using a different server can also make a movie appear new.

### A shader doesn’t appear

Open **Auto Shaders** and read **Current playback**. If the file size or duration is missing, Companion waits and leaves Plezy’s shader in place. NVScaler is skipped for HDR video. If the selected shader is unavailable, check that Plezy is installed with its shader files. Check the [shader settings](#choose-shaders-automatically) and start a new playback to try again.

### A screenshot is missing or watching paused

Check the show folder, **Unsorted** and Plezy’s original folder. A lost connection or missing save confirmation can leave a picture in the original folder. Wait for **Watching** and try a new screenshot.

If you see **Watching paused**, check that both folders are available and writable. If Companion reports a hidden `.plezy-recovery-*` folder, keep it and recover your picture before restarting. On Linux, the file system must support moving files without replacing an existing file.

### A shortcut or the floating switcher stops working

Check that Companion detects a playing or paused video. Verify the A/B key or the favorites checkbox. On Linux, focus Companion for in-app shortcuts. If full-screen playback covers the switcher, try windowed playback.

### Where to find your settings

Plezy stores presets in `shared_preferences.json`. Companion keeps local choices and pending edits in `changes.json`. Look for `User Themes.json` in the same folder after importing a theme. Keep your settings files private.

| System | Plezy | Companion |
| --- | --- | --- |
| Windows | `%APPDATA%\com.edde746\Plezy` | `%LOCALAPPDATA%\Plezy MPV Preset Editor` |
| Linux | `~/.local/share/com.edde746.plezy/` or `~/.local/share/plezy/` | One folder per profile under `~/.config/Plezy MPV Preset Editor/` |

On Windows, press **Windows+R**, paste the folder path and press **Enter**. On Linux, press **Ctrl+H** in the file manager to show hidden folders. Flatpak keeps Plezy data under `~/.var/app/com.edde746.plezy/data/`. Custom Linux data and configuration folders take precedence.

### A theme is missing

Close and reopen **Color themes** after editing a file. If the selected theme is unavailable, Companion uses System Default. With no themes available you can still use the toolbar sun or moon and import personal themes.

To restore the installed list, back up your changes and copy `app/assets/JAM Themes.json` from a freshly extracted download into the same location in your copy. If the folder is read-only, move the whole app to a folder you can write to before removing installed themes. For a damaged personal file, close Companion, back up the damaged file and restore your own good copy of `User Themes.json`.

### Changes conflict or settings won’t load

Copy any unsaved text, back up both settings folders and close Plezy before retrying. **Reload** can discard pending edits in favor of the saved settings.

If a file is damaged, close both apps and keep the original for recovery. Restore a known-good backup. If only `changes.json` is damaged, renaming it starts a fresh Companion profile. Keep the renamed file for any pending edits. `previous-mpv-settings.json` contains only MPV settings and can’t replace Plezy’s full preferences.

---

Copyright © 2026 JramJAM. You may use, share and modify JAM Plezy Companion under the [GNU General Public License](LICENSE), version 3 or any later version (`GPL-3.0-or-later`). Companion comes without warranty. Plezy and other separately installed software have their own licenses.

In a portable copy that includes this notice, open `app/LICENSE` for the full terms. The launcher and the Python files in `app/` are the source code you run. For the complete project, including packaging scripts, choose **Source code (zip)** or **Source code (tar.gz)** under **Assets** on the release page matching your download.
