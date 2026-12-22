# JAM Plezy Companion

## Overview

JAM Plezy Companion helps you adjust the picture and subtitles while you watch in [Plezy](https://github.com/edde746/plezy). You can compare two settings on the same paused scene, keep larger captions for one series or have Companion move new screenshots into a folder for each show.

Plezy plays the video. Companion runs alongside it on Windows or Linux. If you’re new here, [check the requirements](#system-requirements) and [install both apps](#installation) first.

## Getting Started

1. Open Plezy once, then close it so it can save its settings.
2. In the extracted **JAM Plezy Companion** folder, double-click **JAM Plezy Companion.cmd** on Windows. On Linux, run `"./JAM Plezy Companion.sh"` in a terminal in that folder. If asked, choose the Plezy installation you use.
3. Look at the bottom right of **Select Module**. Choose **Enable live switching** so Companion can make changes while you watch. If the button says **Disable live switching**, live switching is already on.
4. Choose **Launch Plezy** on the toolbar and play a video. If Plezy is still open, a restart interrupts playback. On Linux, confirm the restart and close Plezy yourself within a minute. Companion reopens it.

![Select Module with Launch Plezy on the toolbar and Enable live switching at the bottom right](docs/screenshots/modules.png)

When you see **Preset active in playback**, pause on a line of dialogue and try [larger subtitles](#move-or-enlarge-subtitles). You can also [compare picture settings](#compare-two-presets-on-the-same-scene) or [sort screenshots](#sort-new-screenshots-by-show). Use the tabs at the top to switch tasks.

**When you finish, close Plezy first.** Companion holds preset edits while Plezy is open. Wait for **Presets are saved to Plezy** before closing Companion. If you closed Companion first, reopen it with Plezy closed to finish saving.

The pictures use sample settings and simulated playback. The main window is shown on Linux and the floating switcher on Windows.

## How to Use

### Move or enlarge subtitles

1. In Plezy, select a subtitle track and pause where you can see a caption.
2. Open **Subtitle Control** in Companion. Leave **Global Override** off for an individual video or show.
3. Choose **Bottom**, **Middle** or **Top**. Drag **Dialogue size** to **135%** to try larger text. The slider goes from 50% to 250%.
4. Check **Scope** on the right. If the button at the bottom matches what you want, select it.

![Subtitle Control with Middle and 135% selected and Apply to this video ready](docs/screenshots/subtitles.png)

In this example, **Apply to this video** saves the change for one movie. The button changes according to what Companion can identify.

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

1. Open **Conf Control**. Select **Current configuration**, choose **Duplicate** and enter `Original picture` under **Preset name**. Choose **Save preset**.
2. Select **Original picture**, choose **Duplicate** again and name the copy `Smooth skies`.
3. Check **Deband**. Leave the number fields empty to use the player’s defaults. Watch the matching lines change in **mpv.conf**, the player’s settings editor.
4. Choose **Use preset** to save and switch to **Smooth skies**. Double-click **Original picture** to switch back.

![Conf Control with Quiet evening open for editing and a dot beside Smooth skies](docs/screenshots/presets.png)

A single click opens a preset for editing. Here, **Quiet evening** is highlighted, but the dot beside **Smooth skies** and the **Selected for Plezy** label show which preset is active.

- **Save preset** (**Ctrl+S**) saves your edits. Saving the active preset updates the picture settings too. **Use preset** (**Ctrl+Enter**) saves and selects it.
- **+ New preset** starts with a blank editor. Enter one `option=value` per line. Start a comment with `#`. Press **Ctrl+Z** to undo an edit or **Ctrl+Tab** to leave the editor.
- **Delete** asks for confirmation. If you delete the active preset, its settings stay under **Current configuration**.

When editing **Current configuration**, look for **Save changes** and **Apply configuration**. Choose **Duplicate** first to keep a named copy.

### Compare two presets on the same scene

During an episode, switching presets can [save a choice for the series](#remember-settings-for-a-series). To compare without changing that choice, turn on **Global Override** in **Conf Control** first. Turn it off again when you’re done.

1. Pause the video. Select **Floating switcher** on the toolbar. You can minimize the main window.
2. Under **A/B Toggle**, choose two different saved presets. For the example above, set **A** to **Original picture** and **B** to **Smooth skies**.
3. Read the current preset at the top. Select **Switch to A** or **Switch to B** to see the other version. Repeat as often as you like.

![Floating switcher with Smooth skies active as B and Switch to A ready](docs/screenshots/switcher.png)

To put a preset one click away, select it in **Conf Control** and choose **Add favorite**. You can keep up to six favorites. The check mark shows which one is active.

Choose **Compact mode** to keep the favorites, comparison button and both override switches on screen. Choose **Full switcher** to change the pair or adjust **Opacity**.

![Compact switcher with Smooth skies checked and separate picture and subtitle overrides](docs/screenshots/compact.png)

#### Switch from the keyboard

Keep Companion running with a video playing or paused. Windows **Global shortcuts** work while another app has focus. Linux **In-app shortcuts** work while Companion or its switcher has focus.

- For favorites, check **Global shortcuts** or **In-app shortcuts** and press **Ctrl+Shift+F1** through **Ctrl+Shift+F6** for the corresponding slot.
- For A/B, choose **Global key…** or **In-app key…**, press a combination and choose **Save key**. This key works independently of the favorites checkbox. Open the same dialog and choose **Turn off** to release it.

On Linux, to switch while Plezy has focus, save the A/B pair and an in-app key first. If **Set Ctrl+Alt+B for Plezy…** appears, select it and confirm. The desktop reserves that key even when Companion is closed. Choose **Remove desktop Ctrl+Alt+B…** before moving the launcher.

You can also create a custom shortcut in your Linux desktop’s keyboard settings. Enter the full path to **JAM Plezy Companion.sh** in double quotes, then a space and `--compare` or `--favorite 1`. Use a slot from 1 to 6. Keep the A/B key saved for comparisons or enable the favorites checkbox for numbered slots.

### Remember settings for a series

Open **Per-Show Settings** and search for a show. Companion builds the list from episode information Plezy keeps on this computer.

1. Select the show on the left.
2. Choose a **Preset** on the right and select **Save preset**.
3. Choose a subtitle position and **Dialogue size**, then select **Save subtitles**. Check the two saved columns beside the show’s name.

![Per-Show Settings showing Garden Club saved with Smooth skies and Middle at 135%](docs/screenshots/shows.png)

Here, the next recognized episode of **Garden Club** uses **Smooth skies** with subtitles in the middle at **135%**. Choose **Clear preset** or **Clear subtitles** to remove just one choice.

You can also save choices while watching. Wait for the series name, then choose **Use preset** in **Conf Control** or **Apply to this show** in **Subtitle Control**. Leave **Global Override** off in the corresponding tab. The two overrides work independently, so you can keep the same picture everywhere and still use different subtitles for each series.

Use **Default Preset** in **Conf Control** to choose a fallback when a video has no saved show preset or playback ends. **No default** leaves the current selection in place.

### Sort new screenshots by show

**Screenshot Sorter moves the original file.** After a successful move, the picture is in your chosen folder under the show’s name. Older screenshots stay where they are. Watching is off by default.

1. [Enable live switching](#getting-started) and play a video in Plezy.
2. Open **Screenshot Sorter** and select **Browse…** beside **Move screenshots to**. Choose a folder you can write to, such as a new **Sorted screenshots** folder. Keep it separate from Plezy’s screenshot folder.
3. Select **Start watching** to save your choice. Wait for **Watching** and the detected **Plezy screenshot folder**.
4. Take a screenshot in Plezy and keep the video open until the moved count increases. Choose **Open Folder** in Companion to find the picture.

![Screenshot Sorter before setup with an empty destination and Watching is off](docs/screenshots/sorter.png)

Companion follows changes to Plezy’s screenshot folder. It moves only new JPEG, PNG or WebP files that Plezy confirms it saved. If Companion can’t identify the show, check **Unsorted**. Shows with the same name can share a folder. If a filename is already in use, Companion adds a number to keep both pictures.

- **Change the destination** by choosing **Stop watching**, browsing to another folder and starting again. A manual start stays in effect across player restarts until you stop watching or close Companion.
- **Sort automatically** by saving a destination once and checking **Start screenshot watching when Plezy launches** under **Startup options**. Keep Companion open. Automatic watching ends when Plezy closes. **Stop watching** pauses it until you start again or Plezy next launches.

### Choose what opens and how it looks

Open **Startup options** to launch Plezy when Companion opens. You can also have Companion open the floating switcher, minimize the main window or start sorting screenshots when it detects Plezy. Choose each option separately.

Use the **sun or moon** at the top right to switch between light and dark. The icon shows the current mode. For a different color scheme, select the **palette** beside it. The published version offers **System Default** and 22 built-in themes.

Select a theme to apply and save it immediately. Choose **Done** or press **Esc** to close **Color themes**. Choose **System Default** to follow your desktop again. High contrast takes priority.

## System Requirements

Both systems need [Plezy](https://github.com/edde746/plezy/releases/latest) and **Python 3.10 or newer with Tk**, the window toolkit Companion uses. Plezy includes the MPV player, so there’s no separate MPV installation.

- **Windows** — The launcher looks for an installed Python through uv, the Windows Python launcher or your PATH.
- **Linux** — Companion needs X11 or XWayland. For video with Plezy 2.26, use a Wayland session with XWayland enabled. GTK 3 integration is optional and helps Companion follow desktop colors and fonts.

## Installation

Install [Plezy from its developer](https://github.com/edde746/plezy/releases/latest) and download [JAM Plezy Companion from its latest release](https://github.com/JramJAM/Plezy-Companion/releases/latest). Each page has its own **Assets** section. Skip the source code archives.

### Windows

1. Under Plezy’s **Assets**, download and run `plezy-windows-installer.exe`.
2. If needed, install [Python for Windows](https://www.python.org/downloads/windows/). Keep Tcl/Tk enabled and add Python to PATH if offered.
3. Under Companion’s **Assets**, download the **JAM Plezy Companion Windows ZIP**.
4. Right-click the ZIP, choose **Extract All** and open the extracted **JAM Plezy Companion** folder. Follow [Getting Started](#getting-started) to connect the two apps.

### Linux

1. Install the Plezy package for your distribution and processor.
2. Install Python 3 and Tk with your package manager. On Ubuntu the Tk package is `python3-tk`. For optional GTK integration, install `python3-gi` and `gir1.2-gtk-3.0`.
3. Under Companion’s **Assets**, download the **JAM Plezy Companion Linux TAR.GZ**. Extract the whole archive to a folder you want to keep.
4. Open a terminal in the extracted **JAM Plezy Companion** folder. To make the launcher executable and add Companion to your applications menu, run these commands.

   ```sh
   chmod +x "JAM Plezy Companion.sh"
   "./JAM Plezy Companion.sh" --setup
   ```

5. Follow [Getting Started](#getting-started). You can now open **JAM Plezy Companion** from Applications or run `"./JAM Plezy Companion.sh"` in the extracted folder.

Repeat setup if you move the folder. To remove just the menu entry, run `"./JAM Plezy Companion.sh" --remove-menu`.

On both systems, keep the launcher beside the **app** folder. Open `app/README.md` in a Markdown viewer to read the illustrated guide offline.

### Upgrade an existing copy

1. Check the [latest upgrade notes](https://github.com/JramJAM/Plezy-Companion/releases/latest). On Linux, remove any desktop shortcuts that point to the old launcher.
2. Close Plezy. Wait for **Presets are saved to Plezy**, then close Companion.
3. Back up both [settings folders](#where-to-find-your-settings) privately. If you replaced the bundled theme file, save your copy of `modern-color-schemes.json` separately.
4. Extract the new download into a **fresh folder**. Use the same account on the same computer. On Linux, repeat setup and recreate your shortcuts.
5. Check your presets, favorites and series choices in the new copy before removing the old folder.

## Troubleshooting

### Companion won’t start or can’t find Plezy

Extract the whole download and check that **app** is beside the launcher. On Windows, try `python -m tkinter` in a terminal. A small window confirms that Python can open Tk. On Linux, check Tk and repeat setup.

Open and close Plezy under the same account. If asked to locate `shared_preferences.json`, use the [settings folders below](#where-to-find-your-settings). If **Launch Plezy** can’t find the player, open Plezy yourself. On Linux, select the Flatpak profile for Flatpak. For a native installation, substitute the actual executable path in this command.

```sh
JAM_PLEZY_EXECUTABLE="/full/path/to/plezy" "./JAM Plezy Companion.sh"
```

### The picture or subtitles don’t change

- **Live switching setup pending** means Plezy needs a restart. Choose **Launch Plezy** when you’re ready to interrupt playback. If you already set `input-ipc-server` yourself, resolve that conflict first.
- **Preset partially applied** lists settings that didn’t take effect. Reopen the video to retry. Use Plezy’s own controls for HDR. On Linux, Plezy also manages video output and display colors.
- For subtitles, select a visible track in Plezy and check **Scope**. Drag the divider for more room or focus it and press **End** to restore the compact width.
- If a saved choice seems to be missing, check both override switches. Plezy may have incomplete episode information. Playing a different file or using a different server can also make a movie appear new.

### A screenshot is missing or watching paused

Check the show folder, **Unsorted** and Plezy’s original folder. A lost connection or missing save confirmation can leave a picture in the original folder. Wait for **Watching** and try a new screenshot.

If you see **Watching paused**, check that both folders are available and writable. If Companion reports a hidden `.plezy-recovery-*` folder, keep it and recover your picture before restarting. On Linux, the file system must support moving files without replacing an existing file.

### A shortcut or the floating switcher stops working

Check that Companion detects a playing or paused video. Verify the A/B key or the favorites checkbox. On Linux, focus Companion for in-app shortcuts. If full-screen playback covers the switcher, try windowed playback.

### Where to find your settings

Plezy stores presets in `shared_preferences.json`. Companion keeps local choices and pending edits in `changes.json`. Keep both files private.

| System | Plezy | Companion |
| --- | --- | --- |
| Windows | `%APPDATA%\com.edde746\Plezy` | `%LOCALAPPDATA%\Plezy MPV Preset Editor` |
| Linux | `~/.local/share/com.edde746.plezy/` or `~/.local/share/plezy/` | One folder per profile under `~/.config/Plezy MPV Preset Editor/` |

On Windows, press **Windows+R**, paste the folder path and press **Enter**. On Linux, press **Ctrl+H** in the file manager to show hidden folders. Flatpak keeps Plezy data under `~/.var/app/com.edde746.plezy/data/`. Custom Linux data and configuration folders take precedence.

### Changes conflict or settings won’t load

Copy any unsaved text, back up both settings folders and close Plezy before retrying. **Reload** can discard pending edits in favor of the saved settings.

If a file is damaged, close both apps and keep the original for recovery. Restore a known-good backup. If only `changes.json` is damaged, renaming it starts a fresh Companion profile. Keep the renamed file for any pending edits. `previous-mpv-settings.json` contains only MPV settings and can’t replace Plezy’s full preferences.

---

Copyright © 2026 JramJAM. You may use, share and modify JAM Plezy Companion under the [GNU General Public License](LICENSE), version 3 or any later version (`GPL-3.0-or-later`). Companion comes without warranty. Plezy and other separately installed software have their own licenses.

In a portable copy that includes this notice, open `app/LICENSE` for the full terms. The launcher and the Python files in `app/` are the source code you run. For the complete project, including packaging scripts, choose **Source code (zip)** or **Source code (tar.gz)** under **Assets** on the release page matching your download.
