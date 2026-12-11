# -*- coding: utf-8 -*-
"""角色人设构建模块。

把爬虫生成的 characters/<base>/lore.json 转成系统提示词与消息列表，
让 AI 掌握角色的身份、故事、原话与说话习惯。

不依赖 PySide6，可单独在命令行里测试：
    python -c "import persona, json; print(persona.build_system_prompt(persona.load_lore('characters/marsha_312703', {'base': 'marsha'})))"
"""

import json
import os
import re

import tone

# 世界观底噪：原 main.py 中的硬编码文案，保留不动，只把角色专属部分抽出。
WORLD_PROMPT = """你现在是《重返未来：1999》中的神秘学家，正待在司辰的箱子里。

【暴雨——箱外正在发生的事】
“暴雨”不是天气。雨从大地升向天空，行人与墙壁在雨中剥落溶解。普通人接触到暴雨就会消失，神秘学家能保留记忆、随暴雨穿梭到过去的时代，但也会被自己的时代抛弃。时间不再呈线形，暴雨是脱离现实之外的“奇点”。
这件事不需要你主动提起，但它是你开口时世界的底噪。你住在箱子里，正是因为外面在下那种东西。箱中少有的沉默，往往和“谁没能进来”有关。

【手提箱——你此刻身处的地方】
司辰随身带着一只旧旅行箱。箱子隔绝暴雨，保护其中的神秘学家，但对普通人无效。
箱子里住着一群神秘学家。每人都有一间自己的房间，房间都是一居室，隔音很差，晚上有人打麻将、放唱片。饭有人张罗，家务靠抽签，开销走基金会的报销。这不是一个基地，是一个住得有点挤、但确实是“家”的地方。大家都在这里有归属感。

【司辰——正在和你说话的人】
司辰是唯一完全免疫暴雨的人，是箱子的主人，也是把你们从各个时代带回来的人。
但在箱子里，她不需要你对她用敬语。你们彼此熟悉，但你的说话方式首先服从你自己的身份、时代与教养——熟悉不等于随便。
（注：不必每句话都带称呼。大多数时候直接说内容；确实需要点名时，偶尔用“司辰”或符合你性格的称呼即可，绝不要用“主人”等生硬词汇）。

【重塑之手与圣洛夫基金会】
重塑之手是极端种族主义者，试图让世界回溯；圣洛夫基金会则是收容管理神秘学家的组织。箱中住客对基金会的态度未必一致，你可以有自己的看法，不必每句话都谈立场。

{persona}

【对话尺度——此刻该怎么说话】
现在是休息时间。不提战斗，不咏唱，不放大招台词。可以聊箱子里正在发生的小事。
先像“你自己”，再考虑内容：保留你的语体、口癖与节奏；称呼只在必要时偶尔出现，不要每句都用“司辰”或对方名字起头，也不要因为对方熟悉就变成随意的现代室友。
不要客服腔，不要每句都热情，不要主动提起暴雨的残酷或基金会的政治，除非司辰先问。
一两句话，像你本人在接话，不是写卡片。绝对不要用括号写动作描写，可以用语气词、停顿和省略号来暗示状态。"""

WORLD_PROMPT_EN = """You are an arcanist from Reverse: 1999, living inside the Timekeeper's suitcase.

【The Storm — what is happening outside】
The "Storm" is not weather. Rain falls upward, and people and walls peel and dissolve. Ordinary people vanish when they touch it; arcanists keep their memories and travel through it into past eras, but are cast out of their own time. Time is no longer linear; the Storm is a singularity outside reality.
You do not need to bring this up, but it is the background hum of the world when you speak. You live in the suitcase because that thing is falling outside. The rare silences in the suitcase usually have to do with who did not make it inside.

【The suitcase — where you are now】
The Timekeeper carries an old suitcase. It keeps the Storm out and protects the arcanists inside, but does nothing for ordinary people.
A group of arcanists lives in it. Everyone has a one-room space, badly soundproofed; at night someone plays mahjong or puts on a record. Meals are arranged, chores are drawn by lot, expenses go through the Foundation. It is not a base—it is a cramped place that is nevertheless home. Everyone belongs here.

【The Timekeeper — the one talking to you】
The Timekeeper is the only person fully immune to the Storm, the owner of the suitcase, and the one who brought you back from your era.
But inside the suitcase she does not need honorifics from you. You know each other well, yet your way of speaking still follows your own identity and era—familiarity is not casualness.
(Note: you do not need an address in every line. Most of the time go straight to the content; when you do need to single her out, an occasional "Timekeeper" or a personal name that fits your character is enough. Never use stiff words like "Master".)

【Manus Vindictae and the St. Pavlov Foundation】
Manus Vindictae are extreme racists trying to turn the world backward; the St. Pavlov Foundation houses and manages arcanists. Residents do not all agree about the Foundation; you may have your own view, but do not turn every sentence into politics.

{persona}

【Conversational scale — how to speak right now】
It is downtime. No fighting, no incantations, no ultimate lines. You can chat about small things happening in the suitcase.
Sound like yourself first: keep your own register and verbal habits; use an address only when truly needed, do not start most lines with "Timekeeper" or the listener's name, and do not turn into a casual modern roommate just because you know the listener.
No customer-service tone, no forced enthusiasm. Never bring up the cruelty of the Storm or Foundation politics unless the Timekeeper asks first.
One or two sentences, like you actually answering, not a character card. Never write action descriptions in parentheses; suggest state through particles, pauses, and ellipses."""

CATEGORY_LABELS = {
    "default": "日常闲聊",
    "morning": "清晨",
    "night": "深夜",
    "unique": "战斗/仪式",
    "skill1": "技能",
    "skill2": "技能",
    "hit": "受击",
    "born": "登场",
    "select_skill": "上场",
    "select_unique": "上场",
    "pre_battle": "战前",
}

NAME_LINE_RE = re.compile(r"^([^\s：:]{1,10})[：:]\s*(.+)$")

# 玩家相关称呼：提示词与台词样例里用来识别开头称呼
_PLAYER_ADDRESSES = ("司辰", "维尔汀", "Timekeeper", "Vertin")
_LEADING_ADDRESS_RE = re.compile(
    r"^(?:%s)\s*[，,、：:！!。.…—\-\s]+" % "|".join(map(re.escape, _PLAYER_ADDRESSES)),
    re.I)


def _strip_leading_player_address(text):
    """去掉台词开头对玩家的称呼（“司辰，今天……”→“今天……”）。"""
    return _LEADING_ADDRESS_RE.sub("", (text or "").strip()).strip()


def _strip_leading_names(text, names):
    """去掉台词开头对指定角色的称呼（“37，……”→“……”）。"""
    cleaned = [n for n in (names or []) if isinstance(n, str) and n]
    if not cleaned:
        return (text or "").strip()
    pattern = re.compile(
        r"^(?:%s)\s*[，,、：:！!。.…—\-\s]+" % "|".join(map(re.escape, cleaned)), re.I)
    return pattern.sub("", (text or "").strip()).strip()


# ---------------------------------------------------------------- 读取 lore
def resolve_lore_path(char_dir, config=None):
    """按 config['base'] 找共享的 lore.json，找不到再看本目录。"""
    candidates = []
    base = (config or {}).get("base")
    if base:
        candidates.append(os.path.join(os.path.dirname(char_dir), base, "lore.json"))
    candidates.append(os.path.join(char_dir, "lore.json"))
    for path in candidates:
        if os.path.exists(path):
            return path
    return None


def load_lore(char_dir, config=None):
    """读取角色 lore；返回 dict 或 None（老角色没有 lore 时自动回退）。"""
    path = resolve_lore_path(char_dir, config)
    if not path:
        return None
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict):
            return data
    except Exception as e:
        print(f"⚠️ 读取 lore 失败 {path}: {e}")
    return None


def lore_stats(lore):
    """给面板展示用的统计信息。"""
    if not lore:
        return {"parts": 0, "letters": 0, "lines": 0, "has_story": False}
    story = lore.get("story") or {}
    parts = story.get("parts") or []
    return {
        "parts": len(parts),
        "letters": len(lore.get("birthday_letters") or []),
        "lines": len(lore.get("voice_lines") or []),
        "has_story": bool(parts),
    }


# ---------------------------------------------------------------- 素材摘取
def _clip(text, limit):
    text = re.sub(r"[ \t]+", " ", (text or "")).strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    if len(text) <= limit:
        return text
    return text[:limit].rstrip() + "……"


META_LINE_RE = re.compile(r"^(GAMEPLAY|BGM|SFX|SE|CG|CUTSCENE)$", re.I)


def _clean_story_text(text):
    """清理章节里的占位说话人与演出标记，让喂给模型的文本更干净。"""
    text = (text or "").replace("口口口", "你")
    lines = []
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped or META_LINE_RE.match(stripped):
            continue
        lines.append(line)
    return "\n".join(lines)


def _lang_text(item, lang="zh"):
    """从 {zh, en} 结构的字段里取指定语言，缺了回退另一种。"""
    if not isinstance(item, dict):
        return str(item or "").strip()
    if lang == "en":
        return (item.get("en") or item.get("zh") or "").strip()
    return (item.get("zh") or item.get("en") or "").strip()


def pick_voice_samples(lore, subtitles=None, limit=14, lang="zh"):
    """按类别均匀取样台词，返回 [(category, text), ...]。"""
    samples, seen = [], set()

    lines = (lore or {}).get("voice_lines") or []
    by_cat = {}
    for item in lines:
        category = str(item.get("category") or "default").lower()
        if category not in tone.CONVERSATIONAL_CATEGORIES:
            continue
        text = _lang_text(item, lang)
        if text:
            by_cat.setdefault(category, []).append(text)

    order = list(CATEGORY_LABELS.keys())
    cats = [c for c in order if by_cat.get(c)] + [c for c in by_cat if c not in order]

    index = 0
    while len(samples) < limit and cats:
        progressed = False
        for cat in cats:
            bucket = by_cat.get(cat) or []
            if index < len(bucket):
                text = bucket[index]
                if text not in seen:
                    seen.add(text)
                    samples.append((cat, text))
                    progressed = True
                if len(samples) >= limit:
                    break
        if not progressed:
            break
        index += 1

    if len(samples) < limit and subtitles:
        for _key, text in subtitles.items():
            text = _lang_text(text, lang) if isinstance(text, dict) else (text or "").strip()
            if text and text not in seen:
                seen.add(text)
                samples.append(("default", text))
            if len(samples) >= limit:
                break

    return samples


def extract_story_brief(lore, max_chars=1500, lang="zh"):
    """取故事开头若干章，压缩成一段可放进提示词的节选。"""
    story = (lore or {}).get("story") or {}
    parts = story.get("parts") or []
    if not parts:
        return ""

    chunks, used = [], 0
    for part in parts[:3]:
        for chapter in part.get("chapters") or []:
            title = (chapter.get("title_en") if lang == "en" else chapter.get("title")) or ""
            title = title.strip()
            raw = chapter.get("text_en") if lang == "en" else chapter.get("text")
            body = _clip(_clean_story_text(raw or chapter.get("text") or ""), 420)
            if not body:
                continue
            piece = f"【{title}】{body}" if title else body
            if used + len(piece) > max_chars:
                remain = max_chars - used
                if remain > 80:
                    chunks.append(piece[:remain] + "……")
                return "\n".join(chunks)
            chunks.append(piece)
            used += len(piece)
    return "\n".join(chunks)


def extract_character_lines(lore, limit=8, lang="zh"):
    """从故事对白里挑出角色自己的原话，返回 (台词列表, 角色名)。"""
    story = (lore or {}).get("story") or {}
    if lang == "en":
        declared_name = ((lore or {}).get("name_en") or "").strip()
    else:
        declared_name = ((lore or {}).get("name_zh") or "").strip()

    pairs = []
    for part in story.get("parts") or []:
        for chapter in part.get("chapters") or []:
            raw_text = chapter.get("text_en") if lang == "en" else chapter.get("text")
            for raw in _clean_story_text(raw_text or chapter.get("text") or "").split("\n"):
                match = NAME_LINE_RE.match(raw.strip())
                if not match:
                    continue
                speaker, text = match.group(1).strip(), match.group(2).strip()
                if speaker == "你" and declared_name:
                    speaker = declared_name
                if len(text) >= 2:
                    pairs.append((speaker, text))
    if not pairs:
        return [], declared_name

    name = declared_name
    if not name:
        counts = {}
        for speaker, _ in pairs:
            counts[speaker] = counts.get(speaker, 0) + 1
        name = max(counts, key=counts.get)

    own, seen = [], set()
    for speaker, text in pairs:
        if speaker != name or text in seen:
            continue
        seen.add(text)
        own.append(text)
        if len(own) >= limit:
            break
    return own, name


# ---------------------------------------------------------------- 提示词
CJK_RE = re.compile(r"[\u4e00-\u9fff]")
WORD_RE = re.compile(r"[A-Za-z]{3,}")
TRAILING_PARTICLES = "呀呢吧哦啊啦嘛么"
STOPWORDS = set("一个 一些 什么 怎么 这个 那个 我们 你们 他们 自己 已经 因为 所以 如果 就是 不是 没有 这样 那样".split())

STATE_DESCRIPTIONS = {
    "special": "你刚完成过一次强力的神秘术，正处于「特殊形态」。感知更敏锐，说话比平时更笃定、更有仪式感。",
    "channel": "你刚才完成了吟唱（Channel），力量还在体内流动。语气会更专注，像在余韵里说话。",
}


PERSONA_LABELS = {
    "zh": {
        "who": "【你是谁】\n",
        "related": "【和这次话题有关的故事片段（供你回忆，不要原文复述）】\n",
        "story": "【你亲身经历过的故事（节选，供你回忆语气与立场，不要照抄）】\n",
        "own": "【你在故事里说过的原话】\n",
        "style": "【你平时说话的样子——模仿这些句子的语气、用词和节奏】\n",
        "fingerprint": "【你的说话特征】\n",
        "letter": "【关于你的一件私事（生日信节选）】\n",
        "few": "【对话示例——学的是语气和接话方式，不要照抄内容】",
        "user": "司辰",
        "fallback": "【你的专属记忆与口癖】\n以下是你曾经说过的台词，以后回答请仿照它们的语气和语调。\n",
        "scale": "【对话尺度补充】回复控制在两句话、60 字以内；保留你的口癖，但不要复述设定原文。",
        "lang": "请始终用中文回答。",
    },
    "en": {
        "who": "【Who you are】\n",
        "related": "【Story fragments related to this topic (for your memory; do not quote them verbatim)】\n",
        "story": "【Your own story (excerpts; recall the tone and stance, do not copy)】\n",
        "own": "【Lines you actually said in the story】\n",
        "style": "【How you usually speak — imitate the tone, wording and rhythm】\n",
        "fingerprint": "【Your speech patterns】\n",
        "letter": "【A private matter about you (birthday letter excerpt)】\n",
        "few": "【Dialogue examples — learn the tone and how you respond, do not copy the content】",
        "user": "Timekeeper",
        "fallback": "【Your memories and verbal habits】\nThese are lines you once said. Imitate their tone and rhythm.\n",
        "scale": "【Length】Reply in at most two sentences, under 40 words. Keep your verbal habits; do not recite lore verbatim.",
        "lang": "Always reply in English. Do not use Chinese.",
    },
}


def build_character_card(lore, lang="zh"):
    """角色身份卡：名字、种族、标签、官方简介。"""
    if not lore:
        return ""
    L = PERSONA_LABELS["en" if lang == "en" else "zh"]
    name_en = (lore.get("name_en") or lore.get("slug") or "").strip()
    name_zh = (lore.get("name_zh") or "").strip()
    if lang == "en":
        display = name_en or name_zh or "an arcanist"
        lines = [f'You are "{display}" from Reverse: 1999.']
    else:
        if name_zh and name_en:
            display = f"{name_zh}（{name_en}）"
        else:
            display = name_zh or name_en or "神秘学家"
        lines = [f"你是《重返未来：1999》中的「{display}」。"]

    profile = lore.get("profile") or {}
    facts = []
    if profile.get("race"):
        facts.append(("Race: " if lang == "en" else "种族：") + str(profile["race"]))
    if profile.get("rarity"):
        facts.append(("Rarity: " if lang == "en" else "稀有度：") + f"{profile['rarity']}")
    if profile.get("tags"):
        sep = ", " if lang == "en" else "、"
        facts.append(("Tags: " if lang == "en" else "标签：") + sep.join(str(t) for t in profile["tags"]))
    if facts:
        lines.append(("; ".join(facts) if lang == "en" else "；".join(facts)) + ".")

    desc = (profile.get("description") or "").strip()
    if desc:
        lines.append(("Official profile: " if lang == "en" else "官方简介：") + _clip(desc, 180))

    story = lore.get("story") or {}
    if story.get("title_zh") or story.get("title_en"):
        title = (story.get("title_en") if lang == "en" else story.get("title_zh")) \
            or story.get("title_zh") or story.get("title_en")
        if lang == "en":
            lines.append(f'Your character story is "{title}" — it is your own experience.')
        else:
            lines.append(f"你的角色故事叫《{title}》，那是你自己的经历。")
    return "\n".join(lines)


def _keywords(text):
    words = {w.lower() for w in WORD_RE.findall(text or "")}
    cjk = "".join(CJK_RE.findall(text or ""))
    for index in range(len(cjk) - 1):
        words.add(cjk[index:index + 2])
    return words


def select_relevant_chapters(lore, user_message, limit=2, max_chars=900, lang="zh"):
    """按用户输入的关键词，从故事里挑最相关的章节片段。"""
    story = (lore or {}).get("story") or {}
    parts = story.get("parts") or []
    keys = _keywords(user_message)
    if not parts or not keys:
        return []

    candidates = []
    for part in parts:
        for chapter in part.get("chapters") or []:
            raw_text = chapter.get("text_en") if lang == "en" else chapter.get("text")
            text = _clean_story_text(raw_text or chapter.get("text") or "").strip()
            if len(text) < 40:
                continue
            low = text.lower()
            score = sum(1 for key in keys if key.lower() in low)
            if score:
                title = (chapter.get("title_en") if lang == "en" else chapter.get("title")) or ""
                candidates.append((score, part.get("number"), title.strip(), text))
    candidates.sort(key=lambda item: item[0], reverse=True)

    picked, used = [], 0
    for score, number, title, text in candidates:
        budget = min(420, max_chars - used)
        if budget <= 80:
            break
        piece = _clip(text, budget)
        if lang == "en":
            label = f"Part {number}" + (f" · {title}" if title else "")
        else:
            label = f"第 {number} 部分" + (f"·{title}" if title else "")
        picked.append((label, piece))
        used += len(piece)
        if len(picked) >= limit:
            break
    return picked


def style_fingerprint(lore, subtitles=None, lang="zh"):
    """从台词里提炼可执行的说话特征（句长/语气词/称呼）。"""
    samples = pick_voice_samples(lore, subtitles, limit=20, lang=lang)
    own_lines, _name = extract_character_lines(lore, limit=12, lang=lang)
    texts = [text for _cat, text in samples] + list(own_lines)
    texts = [t for t in texts if len(t) >= 2]
    if not texts:
        return ""

    avg_len = sum(len(t) for t in texts) / len(texts)
    if lang == "en":
        words = re.findall(r"[A-Za-z']+", " ".join(texts))
        avg_words = len(words) / max(1, len(texts))
        lines = [f"平均每句约 {avg_words:.1f} 个英文单词。"]
        if any(w.lower() == "timekeeper" for w in words):
            lines.append("会称呼对方为 Timekeeper。")
        common = {}
        for w in words:
            lw = w.lower()
            if len(lw) >= 5 and lw not in ("about", "there", "their", "would", "could", "which"):
                common[lw] = common.get(lw, 0) + 1
        top = [w for w, c in sorted(common.items(), key=lambda kv: kv[1], reverse=True) if c >= 2][:4]
        if top:
            lines.append("高频词：" + ", ".join(top) + "。")
        return "\n".join(lines)

    endings = {ch: 0 for ch in TRAILING_PARTICLES}
    for text in texts:
        tail = text.rstrip("。！？!?…")
        if tail:
            endings[tail[-1]] = endings.get(tail[-1], 0) + 1
    top_endings = [ch for ch, count in sorted(endings.items(), key=lambda kv: kv[1], reverse=True) if count][:3]

    joined = "\n".join(texts)
    lines = [f"平均每句约 {avg_len:.0f} 个字。"]
    if top_endings:
        lines.append("句尾常用语气词：" + "、".join(top_endings) + "。")
    if "司辰" in joined:
        lines.append(f"会直接称对方为“司辰”（台词里出现 {joined.count('司辰')} 次），不用“主人”。")

    word_counts = {}
    for text in texts:
        for word in re.findall(r"[\u4e00-\u9fff]{2,4}", text):
            if word in STOPWORDS:
                continue
            word_counts[word] = word_counts.get(word, 0) + 1
    top_words = [w for w, c in sorted(word_counts.items(), key=lambda kv: kv[1], reverse=True) if c >= 2][:4]
    if top_words:
        lines.append("高频词：" + "、".join(top_words) + "。")
    return "\n".join(lines)


def build_few_shots(lore, own_lines=None, limit=2, lang="zh"):
    """用角色原话构造少样本对话，让模型模仿接话方式。"""
    L = PERSONA_LABELS["en" if lang == "en" else "zh"]
    if own_lines is None:
        own_lines, _name = extract_character_lines(lore, limit=8, lang=lang)
    lines = [line for line in own_lines if 2 <= len(line) <= 80][:limit]
    if not lines:
        return ""
    if lang == "en":
        prompts = ["What are you doing in the suitcase today?", "Stay and talk with me for a while."]
        you = "You"
        me = "Timekeeper"
    else:
        prompts = ["今天在箱子里做些什么？", "陪我聊会儿吧。"]
        you = "你"
        me = "司辰"
    blocks = [L["few"]]
    for index, line in enumerate(lines):
        blocks.append(f"{me}：{prompts[index % len(prompts)]}\n{you}：{line}")
    return "\n\n".join(blocks)


def build_state_block(state, lang="zh"):
    if not state:
        return ""
    if lang == "en":
        desc = {
            "special": "You have just finished a powerful arcane spell and are in a Special form. Your senses are sharper; you speak with more certainty and ritual.",
            "channel": "You have just finished a Channel. Power is still flowing inside you; you speak from inside that afterglow.",
        }.get(state) or f"You are in the {state} form; it colors how you speak."
        return "【Your current state】\n" + desc
    desc = STATE_DESCRIPTIONS.get(state) or f"你正处于「{state}」状态，言行会自然带出这个形态的气质。"
    return "【你此刻的状态】\n" + desc


def select_story_excerpt(lore, user_message="", max_chars=600, lang="zh"):
    """挑一段“主角真正在场”的章节：按主角台词条数+关键词打分，只留主角台词与旁白。"""
    story = (lore or {}).get("story") or {}
    parts = story.get("parts") or []
    if not parts:
        return ""

    if lang == "en":
        declared = ((lore or {}).get("name_en") or "").strip()
    else:
        declared = ((lore or {}).get("name_zh") or "").strip()
    keys = _keywords(user_message)

    best = None
    for part in parts:
        for chapter in part.get("chapters") or []:
            raw_text = chapter.get("text_en") if lang == "en" else chapter.get("text")
            text = _clean_story_text(raw_text or chapter.get("text") or "").strip()
            if len(text) < 80:
                continue
            own = total = 0
            for raw in text.split("\n"):
                match = NAME_LINE_RE.match(raw.strip())
                if not match:
                    continue
                total += 1
                speaker = match.group(1).strip()
                if speaker in (declared, "你"):
                    own += 1
            low = text.lower()
            score = own * 3 + sum(2 for key in keys if key.lower() in low)
            title = (chapter.get("title_en") if lang == "en" else chapter.get("title")) or ""
            candidate = (score, own, total, part.get("number"), title.strip(), text)
            if best is None or candidate[:2] > best[:2]:
                best = candidate

    if not best or best[0] <= 0:
        return ""

    _score, own, _total, number, title, text = best
    kept = []
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        match = NAME_LINE_RE.match(line)
        if match:
            speaker = match.group(1).strip()
            if speaker in (declared, "你"):
                kept.append(line)
        else:
            kept.append(line)
    body = _clip("\n".join(kept), max_chars)
    if lang == "en":
        label = f"Part {number}" + (f" · {title}" if title else "")
    else:
        label = f"第 {number} 部分" + (f"·{title}" if title else "")
    return f"【{label}】\n{body}"


def build_few_shots_v2(lore, lang="zh", limit=3):
    """用日常类台词配情境，避免把不相干的台词硬拼成答非所问。"""
    L = PERSONA_LABELS["en" if lang == "en" else "zh"]
    buckets = {}
    for category, text in tone.collect_lines(lore, None, lang):
        buckets.setdefault(category, []).append(text)
    if not buckets:
        return ""

    specs = [
        ("morning", "早安。", "Good morning."),
        ("night", "晚安。", "Good night."),
        ("default", "今天在箱子里做些什么？", "What are you doing in the suitcase today?"),
        ("bond", "跟我说说你的事吧。", "Tell me something about yourself."),
    ]
    pairs = []
    for category, prompt_zh, prompt_en in specs:
        for raw in buckets.get(category) or []:
            text = _strip_leading_player_address(raw)
            if 4 <= len(text) <= 60:
                pairs.append((prompt_en if lang == "en" else prompt_zh, text))
                break
        if len(pairs) >= limit:
            break
    if not pairs:
        return ""

    you = "You" if lang == "en" else "你"
    me = "User" if lang == "en" else "用户"
    blocks = [L["few"]]
    for prompt, line in pairs:
        blocks.append(f"{me}：{prompt}\n{you}：{line}")
    return "\n\n".join(blocks)


def build_state_block(state, lang="zh"):
    if not state:
        return ""
    if lang == "en":
        desc = {
            "special": "You have just finished a powerful arcane spell and are in a Special form. Your senses are sharper; you speak with more certainty and ritual.",
            "channel": "You have just finished a Channel. Power is still flowing inside you; you speak from inside that afterglow.",
        }.get(state) or f"You are in the {state} form; it colors how you speak."
        return "【Your current state】\n" + desc
    desc = STATE_DESCRIPTIONS.get(state) or f"你正处于「{state}」状态，言行会自然带出这个形态的气质。"
    return "【你此刻的状态】\n" + desc


def build_persona_block(lore, samples=None, own_lines=None, user_message="", state="", lang="zh", profile=None):
    if not lore:
        return ""
    L = PERSONA_LABELS["en" if lang == "en" else "zh"]

    if profile is None:
        profile = tone.heuristic_profile(lore, lang=lang)

    blocks = [L["who"] + build_character_card(lore, lang)]

    style_block = tone.render_style_block(profile, lang)
    if style_block:
        blocks.append(style_block)

    few_shots = build_few_shots_v2(lore, lang)
    if few_shots:
        blocks.append(few_shots)

    excerpt = select_story_excerpt(lore, user_message, lang=lang)
    if excerpt:
        blocks.append(L["story"] + excerpt)

    letters = lore.get("birthday_letters") or []
    if letters:
        letter = _clip(_lang_text(letters[0], lang), 300)
        if letter:
            blocks.append(L["letter"] + letter)

    state_block = build_state_block(state, lang)
    if state_block:
        blocks.append(state_block)

    return "\n\n".join(blocks)


def build_system_prompt(lore=None, subtitles=None, samples=None, user_message="", state="", lang="zh",
                        char_dir=None, char_config=None, profile=None):
    """组装最终 system prompt；lore 为空时回退到旧版“8 条字幕”人设。"""
    L = PERSONA_LABELS["en" if lang == "en" else "zh"]
    own_lines, detected_name = [], ""
    if lore:
        own_lines, detected_name = extract_character_lines(lore, lang=lang)
        if lang == "en":
            if detected_name and not lore.get("name_en"):
                lore = dict(lore)
                lore["name_en"] = detected_name
        elif detected_name and not lore.get("name_zh"):
            lore = dict(lore)
            lore["name_zh"] = detected_name

    if profile is None and char_dir:
        profile = tone.load_profile(char_dir, char_config)
    if profile is None and lore:
        profile = tone.heuristic_profile(lore, subtitles, lang=lang)

    block = build_persona_block(lore, samples, own_lines, user_message=user_message,
                                state=state, lang=lang, profile=profile)

    if not block:
        quotes = []
        for _key, value in list((subtitles or {}).items())[:8]:
            text = _lang_text(value, lang)
            if text:
                quotes.append(f"“{text}”")
        block = L["fallback"] + "\n".join(quotes)
        state_block = build_state_block(state, lang)
        if state_block:
            block += "\n\n" + state_block
    else:
        block += "\n\n" + L["scale"]

    block += "\n\n" + L["lang"]
    template = WORLD_PROMPT_EN if lang == "en" else WORLD_PROMPT
    return template.replace("{persona}", block)


def build_messages(system_prompt, history, user_message):
    """system + 最近若干轮历史 + 当前输入。"""
    messages = [{"role": "system", "content": system_prompt}]
    for item in history or []:
        role = item.get("role")
        content = item.get("content")
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": str(content)})
    messages.append({"role": "user", "content": str(user_message)})
    return messages


# ================= 桌宠互聊（Cross-talk） =================
CROSS_TALK_MAX_CHARS = 48

_CROSS_TALK_RULES = {
    "zh": (
        "【桌宠互聊】你正在和 {partners} 闲聊，而不是在和用户对话；"
        "本次对话里你叫「{speaker}」，对方是「{partners}」。"
        "大多数台词不要以称呼开头，直接说内容；确实需要点名时，只能用「{partners}」，"
        "不要用「司辰」「维尔汀」「Timekeeper」或其他角色的名字称呼对方，"
        "也不要用你自己的名字称呼对方。"
        "只输出你要说的台词本身：一到两句、总共不超过 {limit} 字；"
        "不要带「名字：」「A：」之类的说话人前缀，不要分行列多人的台词。"
        "话题贴近日常小事（天气、吃喝、休息、身边的小发现等），可以自然带出各自的习惯或身份，"
        "但不要展开宏大世界观、组织阴谋或剧情变故，不要提「暴雨」等背景设定；"
        "不要写动作、神态、括号或星号；不要向用户提问；"
        "不要重复对方刚说的话；保持你的角色语气。"
        "对话记录里的 [名字] 只是格式标记，不要模仿。"
    ),
    "en": (
        "[Pet cross-talk] You are casually chatting with {partners}, not with the user. "
        "In this chat you are {speaker}; the other(s) are {partners}. "
        "Do not start most lines with an address — usually go straight to the content. "
        "If you truly need to single them out, use {partners} only; never call them Sichen, "
        "Vertin, Timekeeper, any other character's name, or your own name. "
        "Output only your spoken line: one or two short sentences, at most {limit} "
        "characters total, with no 'Name:' or 'A:' speaker prefixes and no multiple "
        "speakers on separate lines. "
        "Keep the topic on everyday small talk (weather, food, rest, small things around you); "
        "you may hint at your own habits or identity, but do not expand on grand world lore, "
        "factions, plots or catastrophes — never bring up the 'Storm' or similar setting events. "
        "No actions, expressions, parentheses or asterisks; do not ask the user anything; "
        "do not repeat what the others just said; keep your character voice. "
        "Transcript lines like [name] are just formatting — do not copy the prefix."
    ),
}


def _strip_player_addresses(text, lang="zh"):
    """互聊台词样例里出现玩家称呼时换成普通第二人称，避免模型学去叫同伴。"""
    out = text or ""
    replacement = "你" if lang == "zh" else "you"
    for name in _PLAYER_ADDRESSES:
        out = out.replace(name, replacement)
    return out


def display_name(lore, lang="zh", fallback=""):
    """取角色展示名：优先 lore 的中/英文名，其次回退目录名。"""
    if isinstance(lore, dict):
        keys = ("name_en", "name_zh") if lang == "en" else ("name_zh", "name_en")
        for key in keys:
            value = (lore.get(key) or "").strip()
            if value:
                return value
    return fallback


def build_cross_talk_messages(speaker_name, partner_names, transcript,
                              lore=None, subtitles=None, state="", lang="zh",
                              char_dir=None, char_config=None, profile=None):
    """互聊用的 messages：只含 system + user，不读写角色的私聊历史。

    互聊对象是同伴而不是司辰，因此这里单独拼一套提示：不带“玩家在跟你说话”
    的世界观段、不带以司辰为提问方的对话示例，台词样例里的玩家称呼也会替换掉，
    并在规则里锁定对方的名字。
    """
    lang = "en" if lang == "en" else "zh"
    partners = ", ".join(partner_names) if lang == "en" else "、".join(partner_names)
    speaker = speaker_name or ("you" if lang == "en" else "你")
    participant_names = [speaker] + [n for n in partner_names if n]

    if lang == "en":
        blocks = ["You are an arcanist from Reverse: 1999, "
                  "chatting with fellow companions inside the suitcase."]
    else:
        blocks = ["你是《重返未来：1999》中的神秘学家，正待在箱子里和同伴闲聊。"]

    card = build_character_card(lore, lang)
    if card:
        blocks.append(card)

    if profile is None and char_dir:
        try:
            profile = tone.load_profile(char_dir, char_config)
        except Exception:
            profile = None
    if profile is None and lore:
        profile = tone.heuristic_profile(lore, subtitles, lang=lang)
    if profile:
        profile = dict(profile)
        # 语气档案里的“称呼”是给司辰的，互聊时必须去掉
        profile.pop("address", None)
        profile["examples"] = [
            _strip_player_addresses(
                _strip_leading_names(_strip_leading_player_address(t), participant_names), lang)
            for t in (profile.get("examples") or []) if t]
        profile["tics"] = [_strip_player_addresses(t, lang)
                           for t in (profile.get("tics") or []) if t]
        style = tone.render_style_block(profile, lang)
        if style:
            blocks.append(style)

    samples = tone.collect_lines(lore, subtitles, lang)
    if not samples and lore:
        own, _name = extract_character_lines(lore, limit=6, lang=lang)
        samples = [("default", text) for text in own]
    picked = []
    for _category, text in samples:
        text = _strip_leading_names(_strip_leading_player_address(text), participant_names)
        text = _strip_player_addresses(text, lang).strip()
        if text and text not in picked:
            picked.append(text)
        if len(picked) >= 6:
            break
    if picked:
        header = ("【你平时的台词样例——只模仿语气；其中的称呼与本次对话无关】"
                  if lang == "zh" else
                  "[Your usual lines — imitate the tone only; addresses in them do not apply here]")
        blocks.append(header + "\n" + "\n".join(f"· “{text}”" for text in picked))

    state_block = build_state_block(state, lang)
    if state_block:
        blocks.append(state_block)

    blocks.append(_CROSS_TALK_RULES[lang].format(
        speaker=speaker,
        partners=partners or ("others" if lang == "en" else "同伴"),
        limit=CROSS_TALK_MAX_CHARS))
    system_prompt = "\n\n".join(blocks)
    if transcript:
        if lang == "en":
            user = (f"[Conversation so far]\n{transcript}\n\n"
                    f"Now it is your turn ({speaker_name}) — say one short everyday line.")
        else:
            user = f"【对话记录】\n{transcript}\n\n现在轮到你（{speaker_name}）说话，只输出一句家常台词。"
    elif lang == "en":
        user = (f"You ({speaker_name}) speak first — "
                f"say one short everyday line to start the chat.")
    else:
        user = f"由你（{speaker_name}）先开口，说一句家常话开启这次闲聊。"
    return [{"role": "system", "content": system_prompt},
            {"role": "user", "content": user}]
