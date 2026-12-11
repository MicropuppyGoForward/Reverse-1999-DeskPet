# -*- coding: utf-8 -*-
"""角色语气档案（voice profile）。

从 lore.json 的日常台词出发，提炼“怎么说话”而不是“说过什么”：
称呼、自称、语体、句长、语气词、口癖与应避免的表达。

两种来源：
- heuristic：本地规则，永远可用；
- llm：面板里用 GLM 提炼成 JSON，存到 characters/<base>/voice_profile.json。

persona.py 优先读取 voice_profile.json，没有就用 heuristic 即时生成。
"""

import json
import os
import re

PROFILE_NAME = "voice_profile.json"

# 只把这些类别的台词当作“说话方式”的样本；战斗/技能台词不参与。
CONVERSATIONAL_CATEGORIES = ("default", "morning", "night", "bond", "idle", "greeting")

PARTICLES = ("呢", "吧", "啊", "呀", "哦", "嘛", "么", "啦")
STAGE_RE = re.compile(r"[【】\[\]（）()]|^[（(].*[）)]$")
META_RE = re.compile(r"^(GAMEPLAY|BGM|SFX|SE|CG|CUTSCENE)$", re.I)
CJK_RE = re.compile(r"[\u4e00-\u9fff]")

ADDRESS_TERMS = ("司辰", "Timekeeper", "您", "你")
SELF_TERMS = ("本人", "吾", "我")
CLASSICAL_MARKERS = ("吾", "汝", "亦", "便", "罢了", "岂", "焉", "毋", "莫")

STOPWORDS = set(
    "一个 一些 什么 怎么 这个 那个 我们 你们 他们 自己 已经 因为 所以 如果 就是 不是 没有 "
    "这样 那样 可以 还是 不过 只是 真的 一样 时候 现在 知道 觉得 应该 也许".split()
)

LANG_LABELS = {
    "zh": {
        "header": "【你的说话方式——这是最高优先级的规则，先像这个人，再考虑内容】",
        "address": "称呼对方（仅在必要时偶尔使用）：{value}",
        "self": "自称：{value}",
        "register": "语体：{value}",
        "sentence": "句子：{value}",
        "particles": "句尾习惯：{value}",
        "tics": "口癖/意象：{value}",
        "avoid": "绝不要：{value}",
        "examples": "语气样例（只学语气，不要复述内容）：",
        "rules": "保持这个语气回答；不要客服腔，不要解释自己是 AI，不要连续感叹号。",
        "empty": "",
    },
    "en": {
        "header": "【How you speak — highest priority: sound like this person before anything else】",
        "address": "Address the listener (only occasionally, when truly needed): {value}",
        "self": "Refer to yourself as: {value}",
        "register": "Register: {value}",
        "sentence": "Sentences: {value}",
        "particles": "Sentence endings: {value}",
        "tics": "Verbal habits / imagery: {value}",
        "avoid": "Never: {value}",
        "examples": "Tone examples (copy the tone, not the content):",
        "rules": "Answer in this voice. No customer-service tone, no explaining that you are an AI, no chains of exclamation marks.",
        "empty": "",
    },
}


def resolve_profile_path(char_dir, config=None):
    """和 lore 一样：优先同角色的 base 目录，其次当前皮肤目录。"""
    candidates = []
    base = (config or {}).get("base")
    if base:
        candidates.append(os.path.join(os.path.dirname(char_dir), base, PROFILE_NAME))
    candidates.append(os.path.join(char_dir, PROFILE_NAME))
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def load_profile(char_dir, config=None):
    path = resolve_profile_path(char_dir, config)
    if not path:
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return normalize_profile(data)
    except Exception as e:
        print(f"⚠️ 读取语气档案失败 {path}: {e}")
    return None


def save_profile(char_dir, profile, config=None):
    base = (config or {}).get("base")
    folder = os.path.join(os.path.dirname(char_dir), base) if base else char_dir
    if not os.path.isdir(folder):
        folder = char_dir
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, PROFILE_NAME)
    profile = normalize_profile(profile)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(profile, f, ensure_ascii=False, indent=2)
    return path


def _text(item, lang="zh"):
    if not isinstance(item, dict):
        return str(item or "").strip()
    if lang == "en":
        return (item.get("en") or item.get("zh") or "").strip()
    return (item.get("zh") or item.get("en") or "").strip()


def _clean_line(text):
    text = (text or "").strip()
    text = re.sub(r"[ \t]+", " ", text)
    if not text or META_RE.match(text):
        return ""
    if STAGE_RE.search(text):
        # 纯舞台提示丢掉；正文里夹带括号描述的也去掉括号部分
        text = re.sub(r"[（(][^）)]*[）)]", "", text).strip()
    text = text.replace("口口口", "你")
    return text


def collect_lines(lore, subtitles=None, lang="zh"):
    """只收日常类台词，返回 [(category, text)]。"""
    out = []
    for item in (lore or {}).get("voice_lines") or []:
        category = str(item.get("category") or "default").lower()
        if category not in CONVERSATIONAL_CATEGORIES:
            continue
        text = _clean_line(_text(item, lang))
        if 3 <= len(text) <= 90:
            out.append((category, text))

    if subtitles and not out:
        for value in subtitles.values():
            text = _clean_line(_text(value, lang))
            if 3 <= len(text) <= 90:
                out.append(("default", text))
    return out


def _count_terms(texts, terms):
    counts = {}
    for text in texts:
        low = text.lower()
        for term in terms:
            counts[term] = counts.get(term, 0) + low.count(term.lower())
    return counts


BAD_PREFIXES = ("我", "你", "他", "她", "它", "这", "那", "不", "没", "很", "就", "也", "都", "又", "还", "是", "在", "有", "会", "要")


def _top_phrases(texts, names, limit=3):
    counts = {}
    for text in texts:
        seen = set()
        for size in (2, 3):
            for index in range(len(text) - size + 1):
                piece = text[index:index + size]
                if not re.fullmatch(r"[\u4e00-\u9fff]{2,3}", piece):
                    continue
                if piece in STOPWORDS or piece in names or piece.startswith(BAD_PREFIXES):
                    continue
                if piece in seen:
                    continue
                seen.add(piece)
                counts[piece] = counts.get(piece, 0) + 1
    ordered = [p for p, c in sorted(counts.items(), key=lambda kv: kv[1], reverse=True) if c >= 3]
    # 去掉被更长词包含的短词
    result = []
    for phrase in ordered:
        if any(phrase != longer and phrase in longer for longer in result):
            continue
        result.append(phrase)
        if len(result) >= limit:
            break
    return result


def _pick_examples(lines, limit=8):
    buckets = {}
    for category, text in lines:
        buckets.setdefault(category, []).append(text)
    examples, seen = [], set()
    index = 0
    order = [c for c in CONVERSATIONAL_CATEGORIES if buckets.get(c)] + [c for c in buckets if c not in CONVERSATIONAL_CATEGORIES]
    while len(examples) < limit and order:
        progressed = False
        for category in order:
            bucket = buckets.get(category) or []
            if index < len(bucket):
                text = bucket[index]
                if text not in seen and 4 <= len(text) <= 80:
                    seen.add(text)
                    examples.append(text)
                    progressed = True
                if len(examples) >= limit:
                    break
        if not progressed:
            break
        index += 1
    return examples


def heuristic_profile(lore, subtitles=None, lang="zh"):
    """本地规则生成语气档案；没有台词时返回空档案（渲染为空串）。"""
    lines = collect_lines(lore, subtitles, lang)
    texts = [text for _category, text in lines]
    if not texts:
        return {}

    profile = {
        "version": 1,
        "source": "heuristic",
        "generated_at": "",
        "address": "",
        "self_reference": "",
        "register": "",
        "sentence": "",
        "particles": [],
        "tics": [],
        "avoid": [],
        "examples": [],
        "summary": "",
    }

    address_counts = _count_terms(texts, ("司辰", "您", "你"))
    if address_counts.get("司辰"):
        profile["address"] = "司辰"
    elif address_counts.get("您", 0) > address_counts.get("你", 0):
        profile["address"] = "您"
    elif address_counts.get("你"):
        profile["address"] = "你"

    self_counts = _count_terms(texts, SELF_TERMS)
    if self_counts.get("本人"):
        profile["self_reference"] = "本人"
    elif self_counts.get("吾"):
        profile["self_reference"] = "吾"
    else:
        profile["self_reference"] = "我"

    avg_len = sum(len(t) for t in texts) / max(1, len(texts))
    if avg_len <= 14:
        profile["sentence"] = "短句为主，通常一到两个小句，不铺陈"
    elif avg_len <= 26:
        profile["sentence"] = "中等长度，一句话说完重点，偶尔补一句解释"
    else:
        profile["sentence"] = "句子偏长，会展开描述，但避免一口气说太多"

    classical = sum(_count_terms(texts, CLASSICAL_MARKERS).values())
    exclaim = sum(text.count("！") + text.count("!") for text in texts)
    if classical >= 2 or address_counts.get("您"):
        profile["register"] = "偏书面、克制，带一点旧时代的礼节感"
    elif exclaim >= max(2, len(texts) // 4):
        profile["register"] = "情绪外放，语气强，允许感叹"
    elif avg_len <= 14:
        profile["register"] = "简短、克制，像不愿多解释"
    else:
        profile["register"] = "口语化但不随便，保留自己的用词习惯"

    particles = {}
    for text in texts:
        tail = text.rstrip("。！？!?…")
        if tail and tail[-1] in PARTICLES:
            particles[tail[-1]] = particles.get(tail[-1], 0) + 1
    profile["particles"] = [p for p, _c in sorted(particles.items(), key=lambda kv: kv[1], reverse=True)[:3]]

    names = {str((lore or {}).get("name_zh") or ""), str((lore or {}).get("name_en") or "")}
    names |= {p.get("name") for p in ((lore or {}).get("story") or {}).get("parts") or [] if isinstance(p, dict)}
    profile["tics"] = _top_phrases(texts, {n for n in names if n}, limit=3)

    profile["avoid"] = ["现代网络用语", "客服腔", "每句都加感叹号", "解释自己是 AI"]
    profile["examples"] = _pick_examples(lines)

    summary_bits = [profile["register"], profile["sentence"]]
    if profile["particles"]:
        summary_bits.append("句尾常用" + "、".join(profile["particles"]))
    profile["summary"] = "；".join(bit for bit in summary_bits if bit)
    return profile


def normalize_profile(data):
    """补齐字段并做基本类型收敛，避免坏档案把提示词搞乱。"""
    profile = {
        "version": 1,
        "source": str((data or {}).get("source") or "heuristic"),
        "generated_at": str((data or {}).get("generated_at") or ""),
        "address": str((data or {}).get("address") or "").strip(),
        "self_reference": str((data or {}).get("self_reference") or "").strip(),
        "register": str((data or {}).get("register") or "").strip(),
        "sentence": str((data or {}).get("sentence") or "").strip(),
        "summary": str((data or {}).get("summary") or "").strip(),
    }
    for key in ("particles", "tics", "avoid", "examples"):
        value = (data or {}).get(key) or []
        if isinstance(value, str):
            value = [value]
        profile[key] = [str(item).strip() for item in value if str(item).strip()][:10]
    return profile


def render_style_block(profile, lang="zh"):
    """把语气档案渲染成提示词块；空档案返回空串。"""
    if not profile:
        return ""
    labels = LANG_LABELS["en" if lang == "en" else "zh"]
    lines = [labels["header"]]

    if profile.get("address"):
        lines.append(labels["address"].format(value=profile["address"]))
    if profile.get("self_reference"):
        lines.append(labels["self"].format(value=profile["self_reference"]))
    if profile.get("register"):
        lines.append(labels["register"].format(value=profile["register"]))
    if profile.get("sentence"):
        lines.append(labels["sentence"].format(value=profile["sentence"]))
    if profile.get("particles"):
        lines.append(labels["particles"].format(value="、".join(profile["particles"])))
    tics = [t for t in (profile.get("tics") or []) if t]
    if tics:
        lines.append(labels["tics"].format(value="、".join(tics)))
    if profile.get("avoid"):
        lines.append(labels["avoid"].format(value="、".join(profile["avoid"])))

    examples = [text for text in profile.get("examples") or [] if text][:6]
    if examples:
        lines.append(labels["examples"])
        for text in examples:
            lines.append(f"· “{text}”")

    lines.append(labels["rules"])
    return "\n".join(lines)


def summary_line(profile, lang="zh"):
    if not profile:
        return ""
    return (profile.get("summary") or "").strip()


def build_llm_messages(lore, lines=None, lang="zh"):
    """构造“让模型提炼语气档案”的消息；只允许输出 JSON。"""
    name = (lore or {}).get("name_zh") or (lore or {}).get("name_en") or "角色"
    story = ((lore or {}).get("story") or {}).get("title_zh") or ""
    samples = lines if lines is not None else collect_lines(lore, None, lang)
    sample_texts = [text for _category, text in samples][:30]

    system = (
        "你是一个角色语气分析器。只分析说话方式，不写剧情。"
        "必须只输出一个 JSON 对象，不要 markdown、不要解释。"
    )
    user = (
        f"角色：{name}\n"
        f"故事：{story}\n"
        "以下是这个角色在日常/清晨/深夜场景说过的台词（不含战斗台词）：\n"
        + "\n".join(f"- {text}" for text in sample_texts)
        + "\n\n请输出 JSON，字段："
        "address（如何称呼对话者）、self_reference（自称）、register（语体风格，20字内）、"
        "sentence（句长与节奏，30字内）、particles（句尾语气词数组）、"
        "tics（口癖或常用意象数组，最多3条）、avoid（应避免的表达数组，最多3条）、"
        "examples（最能代表语气的原台词数组，最多5条，必须逐字来自上面）、"
        "summary（一句话总结说话方式，40字内）。"
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def parse_profile_json(text):
    """从模型回复里抠出 JSON；失败返回 None。"""
    if not text:
        return None
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?", "", cleaned).strip()
    cleaned = re.sub(r"```$", "", cleaned).strip()
    match = re.search(r"\{[\s\S]*\}", cleaned)
    if not match:
        return None
    try:
        data = json.loads(match.group(0))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    profile = normalize_profile(data)
    if not profile.get("summary") and not profile.get("examples"):
        return None
    return profile

def llm_profile(lore, cfg, lang="zh", timeout=40):
    """调用一次 LLM 把台词归纳成 voice_profile；失败返回 None，由调用方回退启发式。"""
    key = (cfg or {}).get("api_key") or ""
    if not key:
        return None
    import requests
    base = ((cfg or {}).get("base_url") or "https://open.bigmodel.cn/api/paas/v4").rstrip("/")
    model = (cfg or {}).get("model") or "glm-4-flash"
    messages = build_llm_messages(lore, lang=lang)
    try:
        resp = requests.post(
            base + "/chat/completions",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
            json={"model": model, "messages": messages, "temperature": 0.4, "max_tokens": 900},
            timeout=(5, timeout),
        )
        if resp.status_code != 200:
            return None
        content = resp.json()["choices"][0]["message"]["content"]
    except Exception:
        return None
    profile = parse_profile_json(content)
    if not profile:
        return None
    profile = normalize_profile(profile)
    profile["source"] = "llm"
    return profile
