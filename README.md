# JAM Plezy Companion

## Overview

JAM Plezy Companion helps you sort new screenshots by show and adjust the picture and subtitles in [Plezy](https://github.com/edde746/plezy) on Windows and Linux. You can compare two picture settings on a paused scene, enlarge captions for one movie, or save both choices for a whole series.

**[Download Companion](https://github.com/JramJAM/Plezy-Companion/releases/latest)** · [Get Plezy](https://github.com/edde746/plezy/releases/latest) · [Install](#installation) · [Upgrade](#upgrading-an-existing-copy) · [Troubleshooting](#troubleshooting)

Start with one of the three rows on **Select Module**. You can also switch pages using the tabs at the top.

| I want to… | Where to go |
| --- | --- |
| Save picture settings as a preset | [Conf Control](#conf-control) |
| Move or resize captions | [Subtitle Control](#subtitle-control) |
| Move new screenshots into show folders | [Screenshot Sorter](#screenshot-sorter) |
| Change what Companion remembers for a series | [Per-Show Settings](#per-show-settings) in the top tabs |
| Compare two presets during playback | [Floating switcher](#compare-presets-while-watching) on the toolbar |

![Select Module with Conf Control, Subtitle Control and Screenshot Sorter](docs/screenshots/modules.png)

The examples use sample settings and simulated playback. The main window is shown on Linux and the floating switcher on Windows. Shortcut options differ by system.

## System Requirements

- **Both systems** need Plezy and Python 3.10 or newer with Tk, the window toolkit included with many Python installations. Companion uses the player built into Plezy. You don't need to install a separate MPV player.
- **Windows** needs an installed Python that the launcher can find through the Python launcher, PATH or uv.
- **Linux** needs a graphical desktop with X11 or XWayland. Use Wayland with XWayland for playback because [Plezy 2.26 needs Wayland for video](https://github.com/edde746/plezy/blob/2.26.0/linux/runner/my_application.cc). GTK 3 support lets Companion follow desktop colors and fonts.

## Installation

### Windows

1. Open [Plezy's latest release](https://github.com/edde746/plezy/releases/latest). Under **Assets**, download and run `plezy-windows-installer.exe`. Open Plezy once, then close it so it can save its settings.
2. If needed, install [Python for Windows](https://www.python.org/downloads/windows/). Keep Tcl/Tk enabled and add Python to PATH if offered.
3. Open [Companion's latest release](https://github.com/JramJAM/Plezy-Companion/releases/latest). Under **Assets**, choose the **JAM Plezy Companion Windows ZIP**. Skip the source code archives.
4. Right-click the ZIP, choose **Extract All**, and open the extracted **JAM Plezy Companion** folder. Double-click **JAM Plezy Companion.cmd**. Keep the launcher beside the **app** folder.

### Linux

1. Install the package for your distribution from [Plezy's latest release](https://github.com/edde746/plezy/releases/latest). Open Plezy once and then close it.
2. Install Python 3 and Tk using your distribution's package manager. On Ubuntu the Tk package is `python3-tk`. For optional desktop integration, install `python3-gi` and `gir1.2-gtk-3.0`. On compatible Ubuntu-based systems, setup can download a private copy of Tk if it is missing.
3. Under **Assets** on [Companion's latest release](https://github.com/JramJAM/Plezy-Companion/releases/latest), choose the **JAM Plezy Companion Linux tar.gz**. Extract the entire archive to a folder you want to keep.
4. Open a terminal in the folder containing **JAM Plezy Companion.sh** and **app**. To add Companion to your applications menu, run these commands.

   ```sh
   chmod +x "JAM Plezy Companion.sh"
   "./JAM Plezy Companion.sh" --setup
   ```

5. Open **JAM Plezy Companion** from Applications or run `"./JAM Plezy Companion.sh"` in that folder. If asked, choose the Plezy installation you use. To locate its `shared_preferences.json`, see [Where settings are saved](#where-settings-are-saved).

Run setup again after moving the folder. To remove just the menu entry, run `"./JAM Plezy Companion.sh" --remove-menu`.

### Upgrading an existing copy

1. Check the [upgrade notes](https://github.com/JramJAM/Plezy-Companion/releases/latest) for any steps specific to your old version. On Linux, remove desktop shortcuts that point to the old launcher before moving it.
2. Close Plezy first. Wait for **Presets are saved to Plezy** in Companion, then close Companion. Resolve any conflicts before upgrading.
3. Back up both [settings folders](#where-settings-are-saved) privately. If you replaced the theme collection, save your custom file separately. Older copies use `App/modern-color-schemes.json`. The new location is `app/modern-color-schemes.json`.
4. Extract the new download into a **fresh folder** under the same account. Open the Windows launcher or repeat Linux setup. Recreate any desktop shortcut using the new location.
5. Check your presets, favorites and series choices before removing the old copy. The offline manual and its pictures are in `app/README.md` and `app/docs/screenshots`. Use a Markdown viewer to see the pictures.

## Getting Started

### Connect to Plezy

You can create and edit [picture presets](#conf-control) with Plezy closed. To see changes while watching, turn on live switching.

1. Open Companion and click **Enable live switching** at the bottom. If you see **Disable live switching**, it’s already on.
2. Click **Launch Plezy**. If Plezy is running, wait until you’re ready to interrupt playback before confirming the restart. On Linux, close Plezy when prompted. Companion waits up to a minute and reopens it.
3. Play a video. When Companion shows **Preset active in playback**, you can pause on a scene and try [larger subtitles](#subtitle-control) or [compare presets](#compare-presets-while-watching).

### Finish watching and save

Close Plezy first and leave Companion open until you see **Presets are saved to Plezy**. During playback, Companion keeps preset edits in a queue and writes them to Plezy when the player closes. If you closed Companion first, reopen it with Plezy closed to finish saving.

## How to Use

### Screenshot Sorter

**Screenshot Sorter moves the original file.** After a successful move, the screenshot is in your chosen folder under the show’s name. Existing pictures stay where they are. Watching is off by default.

1. [Enable live switching](#connect-to-plezy) and play a video in Plezy.
2. In Companion, open **Screenshot Sorter**. Beside **Move screenshots to**, click **Browse…** and choose an existing folder you can write to. Pick a separate folder, such as a new **Sorted screenshots** folder. Avoid Plezy’s own screenshot folder and any folder that contains it.
3. Click **Start watching** to save your choice. Wait for **Watching** and the detected **Plezy screenshot folder**. Companion follows changes to that folder automatically.
4. Take a screenshot as usual in Plezy. Keep the video open until the moved count increases. Click **Open Folder** to see all the show folders.
5. To change the destination, click **Stop watching**, choose another folder and start watching again.

![Screenshot Sorter with the destination field, Browse, Open Folder and Start watching](docs/screenshots/sorter.png)

Companion moves only new JPEG, PNG or WebP screenshots that Plezy confirms it saved while watching. If the show is unclear, look in **Unsorted**. Shows with the same name can share a folder. If a filename is taken, Companion adds a number to keep both pictures.

For automatic sorting, save the destination once as above. In **Startup options**, check **Start screenshot watching when Plezy launches**. Keep Companion running. It starts watching when it detects Plezy, including when Plezy is already open as Companion starts. Automatic watching ends when Plezy closes.

**Stop watching** pauses sorting until you start it again or the next automatic launch. A manual start stays active across player restarts until you stop it or close Companion. Neither button changes the startup checkbox.

### Subtitle Control

To make dialogue larger for one movie, try these steps.

1. Select a subtitle track in Plezy and pause on a line of dialogue.
2. In Companion, open **Subtitle Control** and leave **Global Override** off.
3. Choose **Bottom**, **Middle** or **Top**. Drag **Dialogue size** to **135%** to start. You can adjust it from 50% to 250%.
4. Check **Scope** before saving. If the button says **Apply to this video**, click it to remember the change for this movie. If it says **Apply to this show**, the change affects the whole series.

![Subtitle Control with Middle selected at 135 percent and Global Override off for one video](docs/screenshots/subtitles.png)

Companion chooses the scope from the information Plezy provides. The button tells you what will happen.

| Button | What Companion remembers |
| --- | --- |
| **Apply to this video** | The position and size for this video only. |
| **Apply to this show** | The same position and size for every episode of the recognized series. |
| **Apply for now** | The choice lasts until this playback ends because Companion can’t identify the video. |
| **Apply globally** | The new position and size for all videos while **Global Override** is on. |

**Use player settings** clears the choice for the current video, show or playback. Check **Scope** first, especially when watching an episode.

Turning on **Global Override** immediately uses your last global settings, or the current controls the first time. Click **Apply globally** after making further adjustments. Turn the override off to return to individual settings.

Drag the vertical line beside **Scope** to resize the panel. Companion remembers the width. With the divider focused, use the left and right arrow keys to move it. **End** restores the compact width and **Home** gives Scope the most room.

These controls adjust the primary subtitle track. Some subtitles have fixed positions. Picture-based subtitles such as PGS can extend beyond the edges when enlarged. Reduce the size or try **Middle** if part of a caption disappears.

### Conf Control

A **preset** saves a group of picture settings under one name. If you notice stripes in a smooth sky or shadow, try making a copy with **Deband** enabled so you can compare the two.

1. Select a saved preset. If you only have **Current configuration**, select it, click **Duplicate**, name the copy `Original picture` and click **Save preset**.
2. Select your starting preset and click **Duplicate**. Name the new copy `Smooth skies`.
3. Check **Deband**. Leave its number fields blank to use the player’s defaults. The controls and the corresponding lines in **mpv.conf** update together.
4. Click **Use preset** to save and activate the copy. To switch back, double-click the original preset.

A single click opens a preset for editing. Look for the dot and **Selected for Plezy** to see which preset is active. In the example below, **Quiet evening** is open for editing while **Smooth skies** is active.

![Conf Control showing a preset library, the mpv.conf editor and Deband settings](docs/screenshots/presets.png)

| Action | What it does |
| --- | --- |
| **+ New preset** | Start with a blank configuration. Enter one `option=value` per line. A line starting with `#` is a comment. |
| **Save preset** or **Ctrl+S** | Save your edits. Editing the active preset also updates the active settings. |
| **Use preset** or **Ctrl+Enter** | Save and select the preset. Pressing Enter in the list uses a saved preset. |
| **Add favorite** | Put a saved preset in one of six switcher slots. A star marks each favorite. |
| **Delete** | Confirm removal of the preset. The active picture settings can remain under **Current configuration**. |

When you select **Current configuration**, the buttons read **Save changes** and **Apply configuration**. Use **Duplicate** first if you want a named copy.

Inside **mpv.conf**, use **Ctrl+A** to select all, **Ctrl+V** to paste and **Ctrl+Z** to undo. Use **Ctrl+Tab** or **Ctrl+Shift+Tab** to leave the text editor. When switching away from unsaved edits, you can save, discard or cancel.

### Per-Show Settings

To save settings while watching, play an episode with live switching enabled and wait for the series name to appear. Companion uses Plezy’s local episode information to identify the show.

- **Picture** — Leave **Global Override** off in **Conf Control** and choose **Use preset** to associate the preset with the series.
- **Subtitles** — Leave **Global Override** off in **Subtitle Control** and choose **Apply to this show**. Each override works independently.

To edit a different series, open **Per-Show Settings** in the top row. Search for the series and select it. On the right, use **Save preset** or **Save subtitles**. You can also clear either choice without affecting the other.

![Per-Show Settings with three sample series and separate preset and subtitle controls](docs/screenshots/shows.png)

**Default Preset** in Conf Control supplies a fallback when a video has no associated show preset or playback ends. **No default** keeps the current selection. Turn on **Global Override** in Conf Control to keep one preset across videos.

### Compare presets while watching

1. Pause on a scene where you can see the difference you want to check.
2. Click **Floating switcher**. You can minimize the editor and keep the switcher open.
3. Under **A/B Toggle**, choose two different saved presets. For the [Deband example](#conf-control), choose **Original picture** for A and **Smooth skies** for B.
4. Click **Switch to A** or **Switch to B**. The top of the switcher shows the current selection. The button shows which letter comes next.

![Full switcher with a preset pair, three favorites and independent overrides](docs/screenshots/switcher.png)

- **Favorites** let you switch directly. Enable **Global shortcuts** on Windows or **In-app shortcuts** on Linux for **Ctrl+Shift+F1** through **Ctrl+Shift+F6**.
- **A/B** has its own shortcut. Click **Global key...** or **In-app key...**, press a combination and select **Save key**. Select **Turn off** to release it. Recording Tab or Esc requires the extra checkbox.
- **Compact mode** keeps the favorites, comparison button and both overrides visible. Choose **Full switcher** to change the pair or adjust **Opacity**.

![Compact switcher with the active favorite checked](docs/screenshots/compact.png)

Shortcuts require a playing or paused video that Companion can detect. Windows global keys work across applications. Choose a combination you rarely use. Linux in-app keys require focus in Companion or the switcher.

#### Linux desktop shortcuts

To switch while Plezy has focus, save an A/B key and pair first. If **Set Ctrl+Alt+B for Plezy...** appears, click it and confirm. The desktop reserves this key even while Companion is closed. Keep Companion running during playback. Use **Remove desktop Ctrl+Alt+B...** before moving the launcher.

Alternatively, add a custom shortcut in your desktop's keyboard settings. Enter the full launcher path in double quotes followed by a space and `--compare` or `--favorite 1`. Replace 1 with a slot from 1 to 6. Keep a comparison key saved for A/B or enable in-app shortcuts for favorites.

### Startup and themes

Open **Startup options** to launch Plezy when Companion opens or choose what happens when Plezy starts. You can open the floating switcher, minimize Companion and [start screenshot watching](#screenshot-sorter) independently. Resize and move the editor before closing it to remember the window placement.

Open **Color themes** with the palette button at the upper right. Click **System Default** or one of 22 themes, or use the arrow keys, Home or End. Each selection takes effect and saves immediately. A check marks your choice. Choose **Done** or press Esc to close the list and keep your selection.

The sun means light mode is active and the moon means dark mode is active. Hover over either toolbar button or focus it with the keyboard to see what it does. Click the sun or moon to switch to the opposite standard mode, even from a custom theme. If that mode matches your desktop, Companion resumes **System Default**. Otherwise it remembers your choice across restarts. Choose **System Default** to follow the desktop again. High contrast takes priority, and the switcher stays opaque when transparency is unavailable.

### Where settings are saved

Keep these folders private. Plezy's `shared_preferences.json` holds player settings and presets. Companion's `changes.json` holds pending edits and local choices. Each computer keeps its own settings.

| System | Plezy | Companion |
| --- | --- | --- |
| Windows | `%APPDATA%\com.edde746\Plezy` | `%LOCALAPPDATA%\Plezy MPV Preset Editor` |
| Linux | `~/.local/share/com.edde746.plezy/` or `~/.local/share/plezy/` | A folder for each profile inside `~/.config/Plezy MPV Preset Editor/` |

On Windows, press **Windows+R**, paste a folder path and press Enter. On Linux, press **Ctrl+H** in the file manager to show hidden folders. Flatpak keeps separate data under `~/.var/app/com.edde746.plezy/data/`. Custom Linux data and configuration locations take precedence.

## Troubleshooting

| Problem | What to try |
| --- | --- |
| Companion won't start | Extract the entire archive. Keep **app** beside the launcher. On Windows, run `python -m tkinter` to check for a Tk window. On Linux, install `python3-tk` and repeat setup. |
| Plezy settings are missing | Open and close Plezy under the same account. Check the selected profile. If **Launch Plezy** cannot find your installation, open the player yourself. |
| **Launch Plezy** can’t find a native Linux installation | From the extracted folder, run `JAM_PLEZY_EXECUTABLE="/full/path/to/plezy" "./JAM Plezy Companion.sh"` with the actual path to the Plezy executable. For Flatpak, select the Flatpak profile instead. |
| **Live switching setup pending** | Choose **Launch Plezy** and complete the restart. If you already manage `input-ipc-server`, resolve that conflict before turning on live switching. |
| Screenshots stay in the original folder | Check live switching, play a video and wait for **Watching**. Try a new screenshot. Companion skips captures if it misses the save confirmation or loses the connection. It does not go back and move older files. |
| **Watching paused** | Check that both folders are available and writable. Check both locations for your picture. If Companion reports a hidden `.plezy-recovery-*` folder, keep it and recover your screenshot before restarting. On Linux the file system must support moving files without replacing an existing file. |
| **Open Folder** fails | Check that the destination exists and is accessible. On Linux, check your file manager and the availability of `xdg-open` or `gio`. |
| Subtitle controls are unavailable | Enable live switching, restart Plezy if prompted, then open a video. A recognized series is optional. Select a visible subtitle track in Plezy to see changes. |
| **Preset partially applied** | Check the listed options. Reopen the video for changes that require a fresh start. Use Plezy's own controls for HDR. On Linux the player also manages video output and display colors. |
| A show or a saved video choice is missing | Check the override switches. Plezy's local information may be incomplete. A different file, server or playback method can give the same movie a different identity. |
| A panel is outside the window | Maximize the window or use its scrollbars. On the Subtitle Control divider press **End** to reset Scope. Larger desktop text can require extra space. |
| A shortcut fails or the switcher disappears | Check the combination and video status. On Linux, check keyboard focus. Some desktops keep full-screen video above other windows. Try windowed playback. |
| Changes conflict | Copy unsaved text and back up both settings folders. Close Plezy and retry. Use **Reload** only if you're ready to discard pending edits in favor of the saved settings. |
| Settings cannot be read | Close both programs and keep the damaged files for recovery. Restore a known-good backup. If only `changes.json` is damaged, renaming it starts a fresh local profile. Keep the original for queued edits. The file `previous-mpv-settings.json` contains only MPV fields and cannot replace Plezy's full preferences. |

## License

Copyright © 2026 JramJAM.

You may use, share and modify JAM Plezy Companion under the [GNU General Public License](LICENSE), version 3 or any later version you choose (`GPL-3.0-or-later`). Companion comes without warranty. Plezy and other separately installed software have their own licenses.

In a portable copy that includes this notice, open `app/LICENSE` for the full terms. The launcher and the Python files in `app/` are the source code you run. For the complete project, including the packaging scripts, open the GitHub release you downloaded and choose **Source code (zip)** or **Source code (tar.gz)** under **Assets**. Match the release date to your download.
