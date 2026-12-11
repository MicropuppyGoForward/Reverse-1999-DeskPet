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

    # 荒原（room）资源：独立主机白名单 + 纯解析/挑选助手
    assert spider._safe_room_url(
        "https://raw.githubusercontent.com/myssal/Reverse-1999-CN-Asset/master/roles/302001_bolinyidong/302001_bolinyidong_room.skel"
    ).startswith("https://raw.githubusercontent.com/")
    assert spider._safe_room_url("https://api.github.com/repos/a/b") == "https://api.github.com/repos/a/b"
    assert spider._safe_room_url("http://raw.githubusercontent.com/a") == ""
    assert spider._safe_room_url("https://evil.example/a") == ""
    assert spider._safe_room_url("https://user:pass@raw.githubusercontent.com/a") == ""
    assert spider._room_basename("v1a9_304803_yuanlv") == "304803_yuanlv"
    assert spider._room_basename("302001_bolinyidong") == "302001_bolinyidong"
    assert spider._room_page_names(
        "302001.png\nsize:512,1024\nfilter:Linear,Linear\n302001_c_bq\nbounds:1,2,3,4\n"
    ) == ["302001.png"]
    assert spider._room_pick_assets(
        ["304803_yuanlv_room.skel", "304803_yuanlv.atlas", "304803_yuanlv.png"],
        "304803_yuanlv",
    ) == ("304803_yuanlv_room.skel", "304803_yuanlv.atlas")
    assert spider._room_pick_assets(
        ["v1_room.skel", "v1_fight.atlas", "v1.atlas"], "x"
    ) == ("v1_room.skel", "v1.atlas")
    parsed = spider._room_parse_arcanist([{
        "live2d": [{
            "id": 302001,
            "spine": "https://github.com/myssal/Reverse-1999-CN-Asset/tree/master/roles/302001_bolinyidong",
        }]
    }], "master")
    assert parsed["302001"]["dir"] == "roles/302001_bolinyidong"
    with tempfile.TemporaryDirectory() as tmp:
        assert spider._room_missing(tmp, None) is True
        assert spider._room_missing(tmp, {"skel": "room/a.skel", "atlas": "room/a.atlas"}) is True
        room = os.path.join(tmp, "room")
        os.makedirs(room)
        for name, data in (("a_room.skel", b"x"), ("a.atlas", b"a.png\nsize:1,1\nbounds:0,0,1,1\n")):
            with open(os.path.join(room, name), "wb") as f:
                f.write(data)
        entry = {"skel": "room/a_room.skel", "atlas": "room/a.atlas"}
        assert spider._room_missing(tmp, entry) is True  # 贴图页缺失
        with open(os.path.join(room, "a.png"), "wb") as f:
            f.write(b"x")
        assert spider._room_missing(tmp, entry) is False
    assert spider.supplement_room("") is False
    assert spider.supplement_room("../evil") is False
    assert spider.supplement_room("__smoke_no_such_base__") is False
    old_retry = spider.ROOM_RETRY_SEC
    try:
        spider.ROOM_RETRY_SEC = 60
        assert spider.room_retry_label() == "60 秒"
        spider.ROOM_RETRY_SEC = 600
        assert spider.room_retry_label() == "10 分钟"
    finally:
        spider.ROOM_RETRY_SEC = old_retry
    assert 1 <= spider.ROOM_RETRY_SEC <= 3600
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
    assert i18n.normalize_app_config({})["cross_talk"] == "low"
    assert i18n.normalize_app_config({"cross_talk": "HIGH"})["cross_talk"] == "high"
    assert i18n.normalize_app_config({"cross_talk": "off"})["cross_talk"] == "off"
    assert i18n.normalize_app_config({"cross_talk": "bogus"})["cross_talk"] == "low"
    assert i18n.normalize_app_config(None)["cross_talk"] == "low"
    assert i18n.normalize_app_config({})["room_persona"] == "on"
    assert i18n.normalize_app_config({"room_persona": "OFF"})["room_persona"] == "off"
    assert i18n.normalize_app_config({"room_persona": "bogus"})["room_persona"] == "on"
    assert i18n.normalize_app_config(None)["room_persona"] == "on"


class _FixedRng:
    """Deterministic rng for the cross-talk helpers: uniform→midpoint, choice→script."""

    def __init__(self, picks=None, randint_hi=False):
        self.picks = list(picks or [])
        self.randint_hi = randint_hi

    def uniform(self, lo, hi):
        return (lo + hi) / 2.0

    def randint(self, lo, hi):
        return hi if self.randint_hi else lo

    def sample(self, population, k):
        return list(population)[:k]

    def choice(self, seq):
        return self.picks.pop(0) if self.picks else seq[-1]

    def random(self):
        return 0.5


def test_crosstalk_helpers() -> None:
    import crosstalk
    import persona

    assert crosstalk.normalize_level("HIGH") == "high"
    assert crosstalk.normalize_level("bogus") == "low"
    rng = _FixedRng()
    assert crosstalk.next_delay("off") is None
    assert crosstalk.next_delay("low", rng) == 450.0
    assert crosstalk.next_delay("normal", rng) == 240.0
    assert crosstalk.next_delay("high", rng) == 120.0
    assert crosstalk.next_delay("low", rng, after_talk=True) == 450.0 + 120
    assert crosstalk.first_delay("off") is None
    assert crosstalk.first_delay("low", rng) == 675.0
    assert crosstalk.first_delay("low", rng, restored=True) == 695.0

    class Pet:
        def __init__(self, **kw):
            self.is_sleeping = self.is_dragging = self.is_switching = self._in_udimo_mode = False
            self.ai_worker = None
            self._last_interaction_at = 0.0
            self._visible = True
            self.__dict__.update(kw)

        def isVisible(self):
            return self._visible

    class Worker:
        def isRunning(self):
            return True

    now = 1000.0
    assert crosstalk.is_eligible(Pet(), now)
    assert not crosstalk.is_eligible(Pet(_visible=False), now)
    assert not crosstalk.is_eligible(Pet(is_sleeping=True), now)
    assert not crosstalk.is_eligible(Pet(is_dragging=True), now)
    assert not crosstalk.is_eligible(Pet(is_switching=True), now)
    assert not crosstalk.is_eligible(Pet(is_walking=True), now)
    assert not crosstalk.is_eligible(Pet(_in_udimo_mode=True), now)
    assert not crosstalk.is_eligible(Pet(ai_worker=Worker()), now)
    assert not crosstalk.is_eligible(Pet(_last_interaction_at=now - 5), now)
    # 有荒原模型的角色只在荒原形态下参与互聊
    assert not crosstalk.is_eligible(Pet(_room_loaded=True, _persona="fight"), now)
    assert crosstalk.is_eligible(Pet(_room_loaded=True, _persona="room"), now)

    pets = [Pet() for _ in range(4)]
    picked = crosstalk.pick_participants(pets, _FixedRng())
    assert len(picked) == 2 and len({id(p) for p in picked}) == 2
    assert crosstalk.pick_participants([Pet()], _FixedRng()) == []

    plan = crosstalk.plan_lines([Pet(), Pet(), Pet()], _FixedRng([0, 1, 0, 1], randint_hi=True))
    assert 2 <= len(plan) <= 4
    assert all(a != b for a, b in zip(plan, plan[1:]))

    assert crosstalk.line_duration("短") == 4.0
    assert crosstalk.line_duration("字" * 100) == 7.0
    assert 4.0 < crosstalk.line_duration("字" * 20) < 7.0

    assert crosstalk.clean_line("「*叹气* 今天也好累啊。第二句不要」") == "今天也好累啊。"
    assert crosstalk.clean_line("A：今天风好大。") == "今天风好大。"
    assert crosstalk.clean_line("B: 哈哈，好吧。") == "哈哈，好吧。"
    assert crosstalk.clean_line("37：我来了。", names=["37"]) == "我来了。"
    assert crosstalk.clean_line("A：第一句。\nB：第二句。") == "第一句。"
    assert crosstalk.clean_line("12:30 到楼下集合。") == "12:30 到楼下集合。"
    truncated = crosstalk.clean_line("啊" * 100)
    assert len(truncated) <= 49 and truncated.endswith("…")
    assert crosstalk.clean_line("") == ""

    text = crosstalk.transcript_text([("A", "一"), ("B", "二")])
    assert "[A] 一" in text and "[B] 二" in text

    msgs = persona.build_cross_talk_messages("A", ["B", "C"], "[B] 你好", lang="zh")
    assert [m["role"] for m in msgs] == ["system", "user"]
    assert "桌宠互聊" in msgs[0]["content"] and "B、C" in msgs[0]["content"]
    assert "日常小事" in msgs[0]["content"] and "暴雨" in msgs[0]["content"]
    assert "司辰" in msgs[0]["content"] and "前缀" in msgs[0]["content"]
    assert "本次对话里你叫「A」" in msgs[0]["content"]
    assert "维尔汀" in msgs[0]["content"]
    assert "你自己的名字" in msgs[0]["content"]
    assert "对话记录" in msgs[1]["content"] and "[B] 你好" in msgs[1]["content"]
    en = persona.build_cross_talk_messages("A", ["B"], "", lang="en")
    assert "cross-talk" in en[0]["content"].lower()
    assert "everyday small talk" in en[0]["content"] and "Storm" in en[0]["content"]
    assert "Timekeeper" in en[0]["content"] and "speaker prefixes" in en[0]["content"]
    assert "In this chat you are A" in en[0]["content"]
    assert "Vertin" in en[0]["content"] and "your own name" in en[0]["content"]
    assert "speak first" in en[1]["content"]

    # 互聊台词样例里的玩家称呼会被替换/去掉，避免模型学去叫同伴
    lore = {"name_zh": "测试", "voice_lines": [
        {"category": "default", "zh": "司辰，今天风好大。"},
        {"category": "default", "zh": "玛蒂尔达，别站在风口。"}]}
    sample_msgs = persona.build_cross_talk_messages(
        "测试", ["玛蒂尔达"], "", lore=lore, lang="zh")
    assert "· “今天风好大。”" in sample_msgs[0]["content"]
    assert "· “别站在风口。”" in sample_msgs[0]["content"]
    assert "司辰，今天风好大" not in sample_msgs[0]["content"]
    assert "玛蒂尔达，别站在风口" not in sample_msgs[0]["content"]
    assert persona.display_name({"name_zh": "中", "name_en": "En"}, "en") == "En"
    assert persona.display_name(None, "zh", "fallback") == "fallback"


def test_skill_animation_sequence() -> None:
    import app_paths

    app_paths.legacy_dirs = lambda: []
    import main

    anims = ["idle", "skill1", "skill2", "skill2_1", "skill2_2", "skill2_channel",
             "unique", "unique_1", "unique_2"]
    assert main.skill_animation_sequence("skill2", anims) == ["skill2", "skill2_1", "skill2_2"]
    assert main.skill_animation_sequence("skill1", anims) == ["skill1"]
    assert main.skill_animation_sequence("skill3", anims) == ["skill3"]
    assert main.skill_animation_sequence("skill2", ["skill2_2", "skill2_1"]) == ["skill2_1", "skill2_2"]
    explicit = [{"id": "skill2", "sequence": ["skill2_2", "skill2"]}]
    assert main.skill_animation_sequence("skill2", anims, explicit) == ["skill2_2", "skill2"]
    single = [{"id": "skill2", "sequence": ["skill2"]}]
    assert main.skill_animation_sequence("skill2", anims, single) == ["skill2", "skill2_1", "skill2_2"]
    assert "skill2_channel" not in main.skill_animation_sequence("skill2", anims)


def test_room_action_pool() -> None:
    import app_paths

    app_paths.legacy_dirs = lambda: []
    import main

    anims = ["idle", "sleep", "walk", "run", "click_1", "click_2", "hit",
             "idle_birthday_up", "idle_birthday_loop"]
    pool = main.room_action_pool(anims)
    assert pool.count("click_1") == 6 and pool.count("click_2") == 6
    assert "hit" in pool
    assert "walk" not in pool and "run" not in pool
    assert "idle" not in pool and "sleep" not in pool
    assert pool.count("idle_birthday_up") == 1
    assert "idle_birthday_loop" not in pool
    assert main.room_action_pool([]) == []
    assert main.room_action_pool(None) == []
    only_loop = ["idle_birthday_loop"]
    assert main.room_action_pool(only_loop) == ["idle_birthday_loop"]


def test_gather_walk_speed() -> None:
    import app_paths

    app_paths.legacy_dirs = lambda: []
    import main

    assert main.gather_walk_speed(50) == 60
    assert main.gather_walk_speed(65) == 70
    assert main.gather_walk_speed(120) == 120
    assert main.gather_walk_speed(10) == 20
    assert main.gather_walk_speed("bogus") == 60
    assert main.gather_walk_speed(None) == 60


def test_address_style() -> None:
    import persona

    zh = persona.build_system_prompt(None, lang="zh")
    en = persona.build_system_prompt(None, lang="en")
    assert "不必每句话都带称呼" in zh
    assert "不要每句都用“司辰”或对方名字起头" in zh
    assert "do not need an address in every line" in en
    assert "do not start most lines" in en
    few = persona.build_few_shots_v2(
        {"voice_lines": [{"category": "default", "zh": "司辰，早上好。",
                          "en": "Timekeeper, good morning."}]}, lang="zh")
    assert "用户：" in few
    assert "司辰，早上好" not in few
    assert "早上好。" in few


def test_ai_max_tokens() -> None:
    import app_paths

    app_paths.legacy_dirs = lambda: []
    import main

    assert main.ai_max_tokens(120) == 1024
    assert main.ai_max_tokens(2048) == 2048
    assert main.ai_max_tokens(None) == 1024
    assert main.ai_max_tokens("bad") == 1024
    assert main.ai_max_tokens(80, 512) == 512
    assert main.ai_max_tokens(900, 512) == 900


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
    check("skill animation sequence", test_skill_animation_sequence)
    check("room action pool", test_room_action_pool)
    check("gather walk speed", test_gather_walk_speed)
    check("address style", test_address_style)
    check("ai max tokens", test_ai_max_tokens)
    check("app config normalization", test_app_config_normalization)
    check("cross-talk helpers", test_crosstalk_helpers)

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
