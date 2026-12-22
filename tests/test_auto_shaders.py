# SPDX-FileCopyrightText: 2026 JramJAM
# SPDX-License-Identifier: GPL-3.0-or-later

"""Exercise playback transitions through the live worker without a real profile."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from auto_shaders import DEFAULTS, LOCAL, OPTION, PRESETS, average_mbps, valid_rules
from live import LivePlayer, MpvError
from test_playback import PlayerStub


class ShaderPipe(PlayerStub):
    def __init__(self):
        super().__init__()
        self.props = {"file-size": 12500000, "duration": 10, "playlist-playing-pos": 0,
                      "playlist/0/id": 1, OPTION: ["previous.glsl"]}
        self.writes = []

    def command(self, op, key, *args):
        if op == "get_property" and key in self.props:
            value = self.props[key]
            if isinstance(value, Exception):
                raise value
            return value
        if key == LOCAL:
            self.writes.append(args[0])
            self.props[OPTION] = args[0]
            return
        return super().command(op, key, *args)


class ShaderTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, XDG_RUNTIME_DIR=folder.name)
        env.start()
        self.addCleanup(env.stop)
        self.player = LivePlayer(Path(folder.name) / "prefs.json")
        self.pipe = ShaderPipe()
        self.player.pipe = self.pipe
        self.rules = dict(DEFAULTS, enabled=True, low="NVScaler", middle="Off", high="ArtCNN C4F32",
                          gigas="Anime4K HQ A")
        paths = patch("auto_shaders.shader_paths", side_effect=lambda pid, key: list(PRESETS[key]))
        self.paths = paths.start()
        self.addCleanup(paths.stop)

    def poll(self, times=1):
        line = self.player.line
        for _ in range(times):
            status = self.player.poll({42}, line, line, shaders=self.rules)[0]
            self.assertEqual(status, ("live", ()))

    def test_average_boundaries_autoplay_and_replay(self):
        for entry, size, choice in ((1, 12499999, "NVScaler"), (2, 12500000, "Off"),
                                    (3, 25000000, "Off"), (4, 25000001, "ArtCNN C4F32"),
                                    (5, 37500000, "ArtCNN C4F32"), (6, 37500001, "Anime4K HQ A")):
            self.pipe.props.update({"playlist/0/id": entry, "file-size": size, OPTION: ["previous.glsl"]})
            self.poll(2)
            self.assertEqual(self.pipe.writes[-1], list(PRESETS[choice]))
            self.assertEqual(self.player.shaders.confirmed_name, None if choice == "Off" else choice)
            self.pipe.props["duration"] = 500
            self.poll(2)
            self.assertEqual(len(self.pipe.writes), entry)
            self.pipe.props["duration"] = 10
        self.pipe.on_event({"event": "start-file"})
        self.pipe.props["file-size"] = 12500000
        self.poll(2)
        self.assertEqual(self.pipe.writes[-1], [])
        self.pipe.idle = True
        self.assertFalse(self.player.poll({42}, self.player.line, self.player.line, shaders=self.rules)[3])
        self.pipe.idle = False
        self.pipe.props[OPTION] = ["previous.glsl"]
        self.poll(2)
        self.assertEqual(len(self.pipe.writes), 8)

    def test_confirmed_name_requires_current_readback_and_ownership(self):
        self.rules["middle"] = "ArtCNN C4F16"
        self.poll()
        self.assertIsNone(self.player.shaders.confirmed_name)
        self.poll()
        self.assertEqual(self.player.shaders.confirmed_name, "ArtCNN C4F16")
        self.rules["middle"] = "NVScaler"
        self.pipe.props[OPTION] = MpvError("unavailable")
        self.poll()
        self.assertIsNone(self.player.shaders.confirmed_name)
        self.pipe.props[OPTION] = list(PRESETS["ArtCNN C4F16"])
        self.poll()
        self.assertEqual(self.player.shaders.confirmed_name, "ArtCNN C4F16")
        self.pipe.props[OPTION] = list(PRESETS["NVScaler"])
        self.poll()
        self.assertIsNone(self.player.shaders.confirmed_name)
        self.pipe.on_event({"event": "start-file"})
        self.poll(2)
        # Plezy already had this chain. Companion did not apply it.
        self.assertIsNone(self.player.shaders.confirmed_name)
        self.assertEqual(len(self.pipe.writes), 1)

    def test_unconfirmed_write_has_no_name(self):
        self.rules["middle"] = "NVScaler"
        command = self.pipe.command

        def replaced(op, key, *args):
            result = command(op, key, *args)
            if key == LOCAL:
                self.pipe.props[OPTION] = ["manual.glsl"]
            return result

        self.pipe.command = replaced
        self.poll(3)
        self.assertEqual(len(self.pipe.writes), 1)
        self.assertIsNone(self.player.shaders.confirmed_name)

    def test_invalid_inputs_and_delayed_metadata(self):
        self.assertEqual(average_mbps(22712500, 10), 18.17)
        for bad in (True, None, "10", 0, -1, float("nan"), float("inf"), 10**500):
            self.assertIsNone(average_mbps(bad, 1))
            self.assertIsNone(average_mbps(1, bad))
            self.assertFalse(valid_rules(dict(self.rules, lower=bad)))
        for key, value in (("lower", 20), ("upper", 9), ("gigas_cutoff", 20),
                           ("gigas_cutoff", 15), ("gigas", "unknown"), ("middle", "unknown"), ("enabled", 1)):
            self.assertFalse(valid_rules({**self.rules, key: value}))
        for size in (None, 0, MpvError("unavailable")):
            self.pipe.props["file-size"] = size
            self.poll(2)
        self.assertEqual(self.pipe.writes, [])
        self.pipe.props["file-size"] = 12500000
        self.poll(3)
        self.assertEqual(self.pipe.writes, [[]])

    def test_disabled_toggle_restore_manual_change_and_shutdown(self):
        self.rules["enabled"] = False
        self.poll(3)
        self.assertFalse(self.paths.called)
        self.rules["enabled"] = True
        self.poll(3)
        self.rules["enabled"] = False
        self.poll()
        self.assertEqual(self.pipe.writes, [[], ["previous.glsl"]])
        self.rules["enabled"] = True
        self.poll(2)
        self.pipe.props[OPTION] = ["manual.glsl"]
        self.poll(3)
        self.player.disconnect()
        self.assertEqual(self.pipe.props[OPTION], ["manual.glsl"])
        self.assertEqual(len(self.pipe.writes), 3)

    def test_ambient_survives_off_and_close(self):
        self.pipe.props[OPTION].append("ambient_lighting.glsl")
        self.poll(2)
        self.player.disconnect()
        self.assertEqual(self.pipe.writes, [["ambient_lighting.glsl"], ["previous.glsl", "ambient_lighting.glsl"]])

    def test_missing_files_and_hdr_skip(self):
        self.pipe.props.update({"video-params/gamma": "pq", "file-size": 1})
        self.poll(2)
        self.assertIn("HDR", self.player.shaders.status)
        self.assertIsNone(self.player.shaders.confirmed_name)
        self.pipe.props.update({"playlist/0/id": 2, "file-size": 30000000})
        self.paths.side_effect = FileNotFoundError
        self.poll(3)
        self.assertIn("unavailable", self.player.shaders.status)
        self.assertIsNone(self.player.shaders.confirmed_name)
        self.assertEqual(self.pipe.writes, [])

    def test_remembered_preset_during_startup_and_manual_change_later(self):
        self.pipe.props[OPTION] = []
        self.poll()
        self.pipe.props[OPTION] = ["remembered.glsl"]
        self.poll(2)
        self.assertEqual(self.pipe.writes, [[]])
        self.rules["enabled"] = False
        self.poll()
        self.assertEqual(self.pipe.props[OPTION], ["remembered.glsl"])
        self.rules["enabled"] = True
        self.pipe.props["playlist/0/id"] = 2
        self.poll()
        self.pipe.props[OPTION] = ["next-remembered.glsl"]
        self.poll(2)
        self.assertEqual(self.pipe.props[OPTION], [])
        self.pipe.props[OPTION] = ["manual.glsl"]
        self.poll(3)
        self.rules["enabled"] = False
        self.poll()
        self.assertEqual(self.pipe.props[OPTION], ["manual.glsl"])

    def test_change_while_waiting_or_before_write(self):
        self.pipe.props["duration"] = None
        self.poll(2)
        self.pipe.props["duration"] = 10
        self.pipe.props[OPTION] = ["manual.glsl"]
        self.poll(2)
        self.pipe.props["playlist/0/id"] = 2
        with patch.object(self.player, "same_playback", return_value=False):
            self.poll(2)
        self.assertEqual(self.pipe.writes, [])

    def test_manual_configuration_captures_original_shader(self):
        self.poll(2)
        target = self.player.decorate("glsl-shaders=manual.glsl", True)
        self.player.poll({42}, self.player.line, target, shaders=self.rules)
        self.assertEqual(self.pipe.writes, [[], ["previous.glsl"]])
        self.assertIsNone(self.player.shaders.applied)

    def test_plezy_chains(self):
        self.assertEqual(len(PRESETS), 20)
        self.assertEqual(PRESETS["ArtCNN C4F16 Denoise + Sharpen"], ("artcnn/ArtCNN_C4F16_DS.glsl",))
        self.assertEqual(PRESETS["Anime4K HQ B+B"], (
            "anime4k/Anime4K_Clamp_Highlights.glsl", "anime4k/Anime4K_Restore_CNN_VL.glsl",
            "anime4k/Anime4K_Restore_CNN_VL.glsl", "anime4k/Anime4K_Upscale_CNN_x2_VL.glsl",
            "anime4k/Anime4K_AutoDownscalePre_x2.glsl"))
