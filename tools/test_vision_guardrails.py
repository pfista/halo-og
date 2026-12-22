#!/usr/bin/env python3
"""Automated guardrails enforcing Halo OG's core product vision and invariants.

Checks machine-verifiable contracts from AGENTS.md so regressions cannot creep
in silently:
1. Stock Xbox defaults in port/linux/src/port_config.c (non-OG audio, visual,
   input, experimental netcode, and debug toggles stay defaulted off).
2. Excluded OpenCE subsystems (PC menus, server browser, non-OG rendering keys)
   do not enter the build graph or shader-key structs.
3. HALO_RELEASE parity across all five platform build pipelines.
4. 260-byte 32-bit guest ABI stability for struct nv2a_pixel_shader_key.
5. AGENTS.md stays compact (<= 100 lines / <= 8192 bytes) and links only to
   existing repository documents.
"""

import json
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]

# Config entries that must preserve stock Xbox defaults unless explicitly
# revised in docs/xbox-fidelity.md.
STOCK_DEFAULT_EXPECTATIONS = {
    "display.anisotropic_filtering": "0",
    "display.stats_log": "false",
    "audio.channels": '"stereo"',
    "audio.stereo_doppler": "false",
    "audio.xbox_spatial": "false",
    "audio.reverb": "false",
    "audio.muffling": "false",
    "audio.timer_items": "false",
    "input.mouse_aim_assist": "false",
    "input.left_stick_deadzone": "9000",
    "input.right_stick_deadzone": "9000",
    "input.look_acceleration": "true",
    "input.look_sensitivity_horizontal": "0",
    "input.look_sensitivity_vertical": "0",
    "network.experimental_powerup_sync": "false",
}

# These Metal defaults are shared. Async submission is checked separately
# because only iOS enables it for native 60 FPS pacing.
ALLOWED_TRUE_DEBUG_BOOLEANS = {
    "debug.metal_gpu_vertex_decode",
    "debug.metal_geometry_cache",
    "debug.metal_cache_bindings",
    "debug.metal_texture_cache",
    "debug.metal_uniform_cache",
}

# Excluded OpenCE subsystems/files that violate Halo OG's red lines.
EXCLUDED_OPENCE_PATHS = (
    "port/linux/src/menu_tags.c",
    "port/linux/game/server_browser.c",
    "port/android/host/touch_input.c",
)

EXCLUDED_SHADER_KEY_FIELDS = (
    "modern_shadow",
    "bloom",
    "hdr",
)


def parse_port_config_defaults() -> dict[str, tuple[str, str]]:
    """Extract {setting_name: (config_type, default_literal)} from port_config.c."""
    text = (ROOT / "port/linux/src/port_config.c").read_text(encoding="utf-8")
    table_start = text.index("static const struct config_setting config_settings[]")
    table_end = text.index("#define NUMBER_OF_CONFIG_SETTINGS", table_start)
    table = text[table_start:table_end]

    pattern = re.compile(
        r'\{\s*"([^"]+)"\s*,\s*(_config_\w+)\s*,\s*("(?:\\.|[^"\\])*"|[A-Z0-9_]+)\s*,'
    )
    entries: dict[str, tuple[str, str]] = {}
    for match in pattern.finditer(table):
        name, config_type, raw_default = match.groups()
        # Unwrap outer C string literal quotes if present.
        if raw_default.startswith('"') and raw_default.endswith('"'):
            default_value = raw_default[1:-1].replace('\\"', '"')
        else:
            default_value = raw_default
        entries[name] = (config_type, default_value)
    return entries


class VisionGuardrailTests(unittest.TestCase):
    def test_stock_xbox_config_defaults_remain_intact(self):
        entries = parse_port_config_defaults()
        self.assertGreater(len(entries), 40, "failed to parse port_config.c settings table")

        for key, expected in STOCK_DEFAULT_EXPECTATIONS.items():
            with self.subTest(setting=key):
                self.assertIn(key, entries, f"missing expected setting {key} in port_config.c")
                _, actual = entries[key]
                self.assertEqual(
                    actual,
                    expected,
                    f"{key} default changed from {expected!r} to {actual!r}; "
                    "non-OG departures must default to original Xbox behavior",
                )

    def test_enhanced_picture_defaults(self):
        entries = parse_port_config_defaults()
        for key, expected in {
            "fullscreen": "false",
            "vsync": "true",
            "interpolation": "true",
            "high_res_hud": "true",
            "frame_limit": "NATIVE_FRAME_LIMIT_DEFAULT",
            "render_height": "NATIVE_RENDER_HEIGHT_DEFAULT",
            "anti_aliasing": "NATIVE_ANTI_ALIASING_DEFAULT",
        }.items():
            with self.subTest(setting=key):
                self.assertEqual(entries[f"display.{key}"][1], expected)
        source = (ROOT / "port/linux/src/port_config.c").read_text()
        self.assertIn('#define NATIVE_FRAME_LIMIT_DEFAULT "60"', source)
        self.assertIn('#define NATIVE_RENDER_HEIGHT_DEFAULT "0"', source)
        self.assertRegex(
            source,
            r'#if defined\(HALO_IOS\)\s+#define NATIVE_ANTI_ALIASING_DEFAULT "\\"off\\""\s+'
            r'#define METAL_ASYNC_SUBMIT_DEFAULT "true"\s+#else\s+'
            r'#define NATIVE_ANTI_ALIASING_DEFAULT "\\"fxaa\\""\s+'
            r'#define METAL_ASYNC_SUBMIT_DEFAULT "false"\s+#endif',
        )

    def test_debug_boolean_flags_default_off_unless_allowlisted(self):
        entries = parse_port_config_defaults()
        debug_booleans = {
            name: val
            for name, (cfg_type, val) in entries.items()
            if name.startswith("debug.") and cfg_type == "_config_boolean"
        }
        self.assertGreater(len(debug_booleans), 10)
        for name, val in sorted(debug_booleans.items()):
            with self.subTest(setting=name):
                if name == "debug.metal_async_submit":
                    self.assertEqual(val, "METAL_ASYNC_SUBMIT_DEFAULT")
                elif name in ALLOWED_TRUE_DEBUG_BOOLEANS:
                    self.assertEqual(val, "true")
                else:
                    self.assertEqual(
                        val,
                        "false",
                        f"debug boolean {name} defaulted to {val!r}; debug flags must default off",
                    )

    def test_excluded_opence_subsystems_not_imported(self):
        for rel_path in EXCLUDED_OPENCE_PATHS:
            with self.subTest(path=rel_path):
                self.assertFalse(
                    (ROOT / rel_path).exists(),
                    f"excluded OpenCE file {rel_path} exists in halo-og",
                )

        port_json = json.loads((ROOT / "port/linux/port.json").read_text(encoding="utf-8"))
        sources = json.dumps(port_json)
        for forbidden in ("menu_tags.c", "server_browser", "touch_input.c"):
            self.assertNotIn(forbidden, sources, f"excluded OpenCE unit {forbidden} in port.json")

        xgpu_h = (ROOT / "port/linux/src/xgpu.h").read_text(encoding="utf-8")
        key_match = re.search(r"struct nv2a_pixel_shader_key\s*\{([^}]+)\};", xgpu_h, re.S)
        self.assertIsNotNone(key_match, "struct nv2a_pixel_shader_key not found in xgpu.h")
        key_body = key_match.group(1)
        for field in EXCLUDED_SHADER_KEY_FIELDS:
            self.assertNotRegex(
                key_body,
                rf"\b{re.escape(field)}\b",
                f"excluded non-OG shader-key field {field!r} found in nv2a_pixel_shader_key",
            )

    def test_nv2a_pixel_shader_key_preserves_260_byte_tail(self):
        for rel_path in ("port/linux/src/xgpu.h", "port/linux/src/xgpu_shader_standalone.h"):
            with self.subTest(header=rel_path):
                text = (ROOT / rel_path).read_text(encoding="utf-8")
                match = re.search(r"struct nv2a_pixel_shader_key\s*\{([^}]+)\};", text, re.S)
                self.assertIsNotNone(match, f"struct nv2a_pixel_shader_key missing in {rel_path}")
                # Strip C comments and verify coverage_alpha remains the final field.
                body = re.sub(r"/\*.*?\*/", "", match.group(1), flags=re.S)
                body = re.sub(r"//.*", "", body)
                statements = [s.strip() for s in body.split(";") if s.strip()]
                self.assertTrue(
                    statements and statements[-1].endswith("coverage_alpha"),
                    f"{rel_path}: struct nv2a_pixel_shader_key grew past coverage_alpha "
                    f"(last declaration: {statements[-1] if statements else None!r}); "
                    "keep the 260-byte Metal pixel-shader key ABI intact",
                )

    def test_halo_release_wired_across_all_five_platforms(self):
        configure_py = (ROOT / "configure.py").read_text(encoding="utf-8")
        ci_build_py = (ROOT / "tools/ci_build.py").read_text(encoding="utf-8")
        macos_build_py = (ROOT / "tools/macos_build.py").read_text(encoding="utf-8")
        ios_build_py = (ROOT / "tools/ios_build.py").read_text(encoding="utf-8")

        self.assertIn("port_release=args.release", configure_py)
        for builder in ("tools/linux_build.py", "tools/windows_build.py", "tools/android_build.py"):
            with self.subTest(builder=builder):
                self.assertIn("-DHALO_RELEASE", (ROOT / builder).read_text(encoding="utf-8"))
        self.assertIn('configure.append("--release")', ci_build_py)
        self.assertRegex(macos_build_py, r"""['"]--release['"]""")
        self.assertRegex(ios_build_py, r"""['"]--release['"]""")

    def test_agents_md_stays_compact_with_valid_doc_links(self):
        agents_path = ROOT / "AGENTS.md"
        text = agents_path.read_text(encoding="utf-8")
        lines = text.splitlines()
        self.assertLessEqual(
            len(lines),
            100,
            f"AGENTS.md grew to {len(lines)} lines (limit 100); keep detailed rules in docs/",
        )
        self.assertLessEqual(
            len(text.encode("utf-8")),
            8192,
            f"AGENTS.md grew past 8 KiB ({len(text.encode('utf-8'))} bytes)",
        )
        self.assertIn("## Hard red lines", text)
        self.assertIn("## Conditional reading", text)

        for target in re.findall(r"\[[^\]]+\]\(([^)#]+)(?:#[^)]+)?\)", text):
            if target.startswith(("http://", "https://")):
                continue
            resolved = (agents_path.parent / target).resolve()
            self.assertTrue(
                resolved.exists(),
                f"AGENTS.md links to missing file {target!r}",
            )


if __name__ == "__main__":
    unittest.main()
