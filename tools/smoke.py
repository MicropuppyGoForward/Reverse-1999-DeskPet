"""Fast, offline smoke checks for chibi_r1999.

Run from the repository root:

    python tools/smoke.py          # pure-Python checks (seconds)
    python tools/smoke.py --ui     # additionally instantiate Qt widgets offscreen

The script never touches the user's real configuration: when --ui is used it
points REVERSE1999_DATA_DIR at a temporary directory.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

REQUIRED_MODULES = [
    "app_paths",
    "i18n",
    "persona",
    "secretbox",
    "spider",
    "tone",
    "uninstall_cleanup",
    "version",
]

failures: list[str] = []


def check(name: str, fn) -> None:
    try:
        fn()
    except Exception as exc:  # noqa: BLE001 - report every failure in one pass
        failures.append(f"{name}: {type(exc).__name__}: {exc}")
        print(f"[FAIL] {name}: {exc}")
    else:
        print(f"[ OK ] {name}")


def test_imports() -> None:
    import importlib

    for name in REQUIRED_MODULES:
        importlib.import_module(name)


def test_i18n_parity() -> None:
    import i18n

    zh = set(i18n._STRINGS["zh"])
    en = set(i18n._STRINGS["en"])
    missing_en = sorted(zh - en)
    missing_zh = sorted(en - zh)
    if missing_en or missing_zh:
        raise AssertionError(
            f"i18n key mismatch; missing en={missing_en[:8]}, missing zh={missing_zh[:8]}"
        )
    assert "settings_walk" in zh


def test_version() -> None:
    import version

    assert version.APP_VERSION.count(".") >= 1, version.APP_VERSION


def test_app_paths_isolated() -> None:
    import app_paths

    data_root = Path(os.environ["REVERSE1999_DATA_DIR"])
    assert Path(app_paths.setting_path()).name == "setting.txt"
    assert Path(app_paths.ai_config_path()).name == "ai_config.json"
    assert Path(app_paths.app_config_path()).name == "app_config.json"
    assert Path(app_paths.setting_path()).parent == data_root


def test_secretbox() -> None:
    import secretbox

    if not secretbox.available():
        print("[SKIP] secretbox: DPAPI unavailable on this platform")
        return
    token = secretbox.protect("smoke-test-key")
    assert token.startswith(secretbox.MAGIC)
    assert secretbox.unprotect(token) == "smoke-test-key"
    assert secretbox.decode(token) == "smoke-test-key"
    assert secretbox.decode("plain-value") == "plain-value"


def test_spider_pure_helpers() -> None:
    import spider

    assert spider.slug_from_name("Ms. Stranger") == "ms._stranger"
    converted = spider._js_array_to_json('[{ID:3163,Name:"37"}]')
    assert '"ID"' in converted and '"Name"' in converted

    assert spider._safe_profile_slug("ms._stranger") == ("ms._stranger", "ms__stranger")
    assert spider._safe_profile_slug("../setting") == ("", "")
    assert spider._safe_profile_slug("..\\setting") == ("", "")
    assert spider._safe_asset_id("313401") == "313401"
    assert spider._safe_asset_id("../313401") == ""
    assert spider._safe_rel_path("%2e%2e/secret") == ""
    assert spider._safe_rel_path("voice/a b") == "voice/a b"
    assert spider._safe_file_name("../x.ogg") == ""
    assert spider._safe_file_name("CON.ogg") == ""
    assert spider._safe_file_name("default_1.ogg") == "default_1.ogg"
    assert spider._safe_https_url("https://voice.merui.net/a.ogg") == "https://voice.merui.net/a.ogg"
    assert spider._safe_https_url("http://voice.merui.net/a.ogg") == ""
    assert spider._safe_https_url("https://evil.example/a.ogg") == ""
    assert spider._is_under_characters(os.path.join(spider.BASE_DIR, "characters", "__smoke__.ogg"))
    assert not spider._is_under_characters(os.path.join(tempfile.gettempdir(), "__smoke__.ogg"))
    assert not spider.download_file(
        "https://evil.example/a.ogg",
        os.path.join(spider.BASE_DIR, "characters", "__smoke__.ogg"),
    )
    assert not spider.download_file(
        "https://voice.merui.net/zh/a.ogg",
        os.path.join(tempfile.gettempdir(), "__smoke__.ogg"),
    )
    assert spider._safe_https_url(
        "https://model.merui.net/udimo/304801/304801.atlas"
    ) == "https://model.merui.net/udimo/304801/304801.atlas"
    assert spider._udimo_atlas_ok("") is False
    assert spider._udimo_atlas_ok("../304801") is False
    with tempfile.TemporaryDirectory() as tmp:
        assert spider._udimo_missing(tmp, "304801") == ["skel", "atlas", "webp"]
        assert spider._udimo_missing(tmp, "../x") == ["skel", "atlas", "webp"]
        udimo_dir = os.path.join(tmp, "udimo")
        os.makedirs(udimo_dir)
        with open(os.path.join(udimo_dir, "304801.skel"), "wb") as f:
            f.write(b"x")
        assert spider._udimo_missing(tmp, "304801") == ["atlas", "webp"]
    assert spider.supplement_udimo("") is False
    assert spider.supplement_udimo("../evil") is False
    assert spider.supplement_udimo("__smoke_no_such_base__") is False
    import json as _json
    with tempfile.TemporaryDirectory() as tmp:
        default = os.path.join(tmp, "default")
        skin = os.path.join(tmp, "skin")
        for lang in ("zh", "en"):
            os.makedirs(os.path.join(default, "sounds", lang))
            os.makedirs(os.path.join(skin, "sounds", lang))
            for folder in (default, skin):
                with open(os.path.join(folder, "sounds", lang, "born_1.ogg"), "wb") as f:
                    f.write(b"x")
        with open(os.path.join(default, "subtitles.json"), "w", encoding="utf-8") as f:
            _json.dump({"born_1.ogg": {"zh": "z", "en": "e"}}, f)
        skin_cfg = {"action_sounds": {}, "idle_chats": {"default": []}}
        base_cfg = {"action_sounds": {"born": ["born_1.ogg"]}, "idle_chats": {"default": []}}
        spider._share_default_audio(default, skin, skin_cfg, base_cfg)
        assert skin_cfg["action_sounds"].get("born") == ["born_1.ogg"]
        skin_subs = _json.load(open(os.path.join(skin, "subtitles.json"), encoding="utf-8"))
        assert skin_subs.get("born_1.ogg") == {"zh": "z", "en": "e"}


def test_app_config_normalization() -> None:
    import i18n

    assert i18n.normalize_app_config({"walk_effect": "star"})["walk_effect"] == "star"
    assert i18n.normalize_app_config({"walk_effect": "STAR"})["walk_effect"] == "star"
    assert i18n.normalize_app_config({"walk_effect": "bogus"})["walk_effect"] == "dust"
    assert i18n.normalize_app_config(None)["walk_effect"] == "dust"
    assert i18n.normalize_app_config({"walk_activity": "high"})["walk_activity"] == "high"


def test_pet_roster() -> None:
    import app_paths

    app_paths.legacy_dirs = lambda: []  # never migrate the user's real configs into the smoke dir
    import main

    with tempfile.TemporaryDirectory() as tmp:
        root = os.path.join(tmp, "characters")
        for name in ("alpha", "beta", "gamma"):
            os.makedirs(os.path.join(root, name))
        entries = [
            "alpha",
            "alpha",       # duplicate
            "missing",     # not installed
            "../alpha",    # traversal
            "",            # empty
            42,            # non-str
            "beta",
            "gamma",       # beyond the limit
        ]
        got = main._sanitize_roster(entries, char_root=root, limit=2)
        assert got == ["alpha", "beta"], got
        assert main._sanitize_roster("alpha", char_root=root) == []
        assert main._sanitize_roster(None, char_root=root) == []
        assert main._sanitize_roster(["alpha"], char_root=root, limit=0) == []


def run_ui_smoke() -> None:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    tmp = os.environ["REVERSE1999_DATA_DIR"]
    print(f"[INFO] UI smoke data dir: {tmp}")

    import app_paths
    app_paths.legacy_dirs = lambda: []  # never migrate the user's real configs into the smoke dir

    from PySide6.QtWidgets import QApplication

    import panel
    import main

    app = QApplication.instance() or QApplication([])

    # Avoid a second IPC server / tray side effects while instantiating.
    panel.PanelWindow.setup_ipc_server = lambda self: None
    window = panel.PanelWindow()
    window.close()

    pet = main.DesktopPet()
    pet.close()
    app.processEvents()
    print("[ OK ] Qt instantiation (panel + pet)")


def main() -> int:
    tmp = tempfile.mkdtemp(prefix="r1999-smoke-")
    os.environ["REVERSE1999_DATA_DIR"] = tmp
    print(f"[INFO] smoke data dir: {tmp}")

    if "--ui-child" in sys.argv:
        check("Qt instantiation", run_ui_smoke)
        return 1 if failures else 0

    check("import modules", test_imports)
    check("i18n zh/en parity", test_i18n_parity)
    check("version string", test_version)
    check("app_paths isolation", test_app_paths_isolated)
    check("secretbox DPAPI roundtrip", test_secretbox)
    check("spider pure helpers", test_spider_pure_helpers)
    check("pet roster sanitizer", test_pet_roster)
    check("app config normalization", test_app_config_normalization)

    if failures:
        print(f"\n{len(failures)} check(s) failed.")
        return 1

    if "--ui" in sys.argv:
        # Importing spider before Qt and then creating both windows crashes on
        # interpreter shutdown (exit 127); run the UI check in a clean process.
        child = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--ui-child"],
            env=os.environ.copy(),
        )
        if child.returncode != 0:
            print(f"\nUI smoke failed (exit code {child.returncode}).")
            return 1

    print("\nAll smoke checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
