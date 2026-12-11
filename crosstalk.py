"""桌宠互聊的纯逻辑（无 Qt 依赖）：频率、参与者筛选、台词计划与台词清洗。"""

import random
import re

LEVELS = ("off", "low", "normal", "high")
DEFAULT_LEVEL = "low"
# 两段对话之间的基础间隔（秒）；实际调度还会叠加首轮系数 / 会话后冷却
INTERVALS = {"low": (360, 540), "normal": (180, 300), "high": (90, 150)}
COOLDOWN = {"low": 120, "normal": 180, "high": 240}
FIRST_SCALE = 1.5
QUIET_SECONDS = 30.0

_QUOTES = "\"'“”‘’「」『』"
_ACTION_RE = re.compile(r"\*[^*]*\*|（[^）]*）|\([^)]*\)|【[^】]*】|\[[^\]]*\]")
_SPEAKER_RE = re.compile(r"^(我|助理|AI|角色)[：:]\s*")
# 模型会模仿对话记录输出「名字：」前缀；排除数字开头（避免误伤 12:30 这类时间）
_NAME_PREFIX_RE = re.compile(r"^(?![0-9])[^\s：:，。！？!?\[\]（）()]{1,16}\s*[：:]\s*")
_SENTENCE_RE = re.compile(r"(?<=[。！？!?])")


def normalize_level(level):
    value = level.strip().lower() if isinstance(level, str) else ""
    return value if value in LEVELS else DEFAULT_LEVEL


def next_delay(level, rng=random, after_talk=False):
    """下一轮调度延迟（秒）；off 返回 None。after_talk 追加对话后的冷却。"""
    level = normalize_level(level)
    if level == "off":
        return None
    lo, hi = INTERVALS[level]
    delay = rng.uniform(lo, hi)
    if after_talk:
        delay += COOLDOWN[level]
    return delay


def first_delay(level, rng=random, restored=False):
    """启动后的首次检查：比常规间隔更保守；恢复名录时再延后一点。"""
    delay = next_delay(level, rng)
    if delay is None:
        return None
    delay *= FIRST_SCALE
    if restored:
        delay += 20.0
    return delay


def is_eligible(pet, now, quiet=QUIET_SECONDS):
    """可见、空闲、不在切换/尤提姆/拖动/睡眠，且最近没有用户互动才参与。"""
    visible = getattr(pet, "isVisible", None)
    if callable(visible) and not visible():
        return False
    for attr in ("is_sleeping", "is_dragging", "is_switching", "is_walking", "_in_udimo_mode"):
        if getattr(pet, attr, False):
            return False
    # 有荒原模型的角色只在荒原形态下互聊，避免战斗形态/切换途中集合时没有 walk 剪辑
    if getattr(pet, "_room_loaded", False) and getattr(pet, "_persona", "") != "room":
        return False
    worker = getattr(pet, "ai_worker", None)
    if worker is not None and getattr(worker, "isRunning", lambda: False)():
        return False
    last = getattr(pet, "_last_interaction_at", 0.0) or 0.0
    return (now - last) >= quiet


def pick_participants(pets, rng=random):
    pets = list(pets)
    if len(pets) < 2:
        return []
    return rng.sample(pets, rng.randint(2, min(3, len(pets))))


def plan_lines(participants, rng=random):
    """2~4 个说话者下标，避免相邻重复。"""
    count = len(participants)
    if count < 2:
        return []
    plan, last = [], -1
    for _ in range(rng.randint(2, 4)):
        choices = [idx for idx in range(count) if idx != last]
        pick = rng.choice(choices)
        plan.append(pick)
        last = pick
    return plan


def line_duration(text):
    length = len((text or "").strip())
    return max(4.0, min(7.0, 1.5 + 0.16 * length))


def clean_line(text, limit=48, names=None):
    """把模型输出修成一句可直接上字幕的台词（只取第一行，去掉说话人前缀）。"""
    text = (text or "").strip()
    if not text:
        return ""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    text = lines[0] if lines else ""
    text = _ACTION_RE.sub("", text).strip()
    # 先按真实参与角色名剥前缀（兼容「37：」这类数字开头的名字）
    for name in sorted((names or []), key=len, reverse=True):
        if name and text.startswith(name):
            rest = text[len(name):].lstrip()
            if rest[:1] in ("：", ":"):
                text = rest[1:].strip()
                break
    # 再剥通用的「A：」「B:」形式前缀（最多两层，防止「A：B：...」）
    for _ in range(2):
        stripped = _NAME_PREFIX_RE.sub("", text, count=1)
        if stripped == text:
            break
        text = stripped
    text = text.strip(_QUOTES + " ")
    text = _SPEAKER_RE.sub("", text)
    text = text.strip(_QUOTES + " ")
    parts = _SENTENCE_RE.split(text, maxsplit=1)
    if parts and parts[0].strip():
        text = parts[0].strip()
    text = text.strip(_QUOTES + " ")
    if len(text) > limit:
        text = text[:limit].rstrip("，,、 ") + "…"
    return text


def transcript_text(entries, limit=6):
    # 用 [名字] 而不是「名字：」，避免模型照抄成说话人前缀
    lines = [f"[{name}] {line}" for name, line in list(entries)[-limit:]]
    return "\n".join(lines)
