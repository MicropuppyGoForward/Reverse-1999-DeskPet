# -*- coding: utf-8 -*-
"""极简中英双语支持：界面文案 + 语言配置（app_config.json）。

设计原则：
- 不依赖 Qt；面板和桌宠都能直接用。
- 缺 key 时回退中文，再回退 key 本身，绝不因为漏翻译崩溃。
- 语言配置与 setting.txt、ai_config.json 平级，单独放 app_config.json。
"""
import json
import os

import app_paths

APP_CONFIG_NAME = "app_config.json"

APP_DEFAULTS = {
    "ui_lang": "zh",
    "voice_lang": "zh",
    "subtitle_lang": "zh",
    "oobe_done": False,
    "oobe_version": 0,
    "oobe_completed_at": "",
    "walk_activity": "normal",
    "walk_effect": "dust",
    "cross_talk": "low",
    "room_persona": "on",
}

WALK_LEVELS = ("off", "low", "normal", "high")
# 走动特效（index.html 注册表 GAIT_EFFECTS 的内置 id）；新增特效时三处同步：这里、index.html、面板下拉
WALK_EFFECTS = ("dust", "star")
# 桌宠互聊频率档位（main.py 的 CrossTalkManager 消费）
CROSS_TALK_LEVELS = ("off", "low", "normal", "high")
# 荒原模型形态开关（main.py 解析角色 config.room 时消费）
ROOM_PERSONA_LEVELS = ("on", "off")

UI_LANGS = ("zh", "en")
VOICE_LANGS = ("zh", "en")
SUBTITLE_LANGS = ("zh", "en", "both")

_STRINGS = {
    "zh": {
        # 通用
        "app_title": "重返未来 1999 · 桌宠控制面板",
        "yes": "确定",
        "no": "取消",
        "close": "关闭",
        "save": "保存",
        "saving": "保存中…",
        "restart_hint": "重启后生效。",
        "error": "错误",
        "success": "成功",
        "notice": "提示",
        "warning": "警告",
        "loading": "加载中…",
        "empty": "暂无内容",
        # 托盘 / 右键
        "tray_tooltip": "桌宠运行中 - {name}",
        "menu_open_panel": "⚙️ 打开控制面板",
        "menu_switch_char": "🔄 切换角色",
        "menu_actions": "🎬 播放动作",
        "menu_actions_room": "🌿 荒原动作",
        "menu_actions_fight": "⚔️ 战斗动作",
        "menu_idle_chat": "💬 让她说点什么",
        "menu_sounds": "🔊 听听声音",
        "menu_states": "🌟 切换形态",
        "menu_state_off": "恢复普通",
        "menu_stop_talk": "🛑 停止说话",
        "menu_forget": "🧹 忘记刚才的对话",
        "menu_quit": "❌ 退出桌宠",
        "menu_toggle_pet": "👁️ 显示/隐藏桌宠",
        "menu_quit_all": "❌ 彻底退出",
        "menu_add_pet": "🐾 添加伙伴",
        "menu_add_pet_cap": "已达上限（最多 {max} 只）",
        "menu_close_pet": "🚪 关闭此角色",
        "menu_close_all": "🚪 关闭全部角色",
        "menu_play": "播放",
        "menu_voice": "语音",
        "menu_walk": "🚶 让她散散步",
        "menu_walk_stop": "🛑 停下来",
        # 状态
        "state_special": "特殊形态",
        "state_channel": "吟唱形态",
        "state_trans": "吟唱形态",
        "state_badge": "形态·{label}",
        "no_key_hint": "请先在控制面板 → 偏好设置里填入 API Key 哦~",
        "thinking": "……",
        "stopped": "好，我不说了。",
        "skill_not_ready": "激情还不够……再攒 {left} 点吧。",
        "skill_enhanced": "【合卡·3星强化释放】",
        "skill_enhanced_short": "3星强化释放",
        "forgot_chat": "好，刚才聊的都忘掉啦。",
        # AI 错误
        "ai_auth": "钥匙好像不对……检查一下 API Key 吧。",
        "ai_rate": "问得太快啦，稍等一下再问。",
        "ai_timeout": "信号不好……再试一次？",
        "ai_network": "网络断开了，等你回来。",
        "ai_empty": "我张了张嘴，没想出说什么……",
        "ai_server": "对面的服务器打了个喷嚏，稍后再试。",
        "ai_unknown": "信号不好……听不清呢。",
        # 面板 - 顶部
        "panel_launch": "✨ 启动桌宠 ✨",
        "panel_about": "ℹ️ 关于与致谢",
        "tab_characters": "👥 角色库",
        "tab_settings": "⚙️ 偏好设置",
        "tab_installer": "📥 安装向导",
        # 面板 - 角色库
        "char_list": "已安装角色",
        "default_badge": "⭐ 默认启动",
        "key_decrypt_failed": "⚠️ Key 无法解密（可能来自其他电脑/用户），请重新填写",
        "key_save_failed": "API Key 保存失败：系统加密不可用或配置目录不可写。",
        "data_dir_hint": "配置保存在：{path}",
        "char_name": "角色名",
        "char_scale": "显示比例",
        "btn_save_scale": "💾 保存比例",
        "btn_details": "🔍 查看详情",
        "btn_set_default": "⭐ 设为默认",
        "btn_delete": "🗑️ 删除角色",
        "btn_fetch_all_lore": "📚 补全全部角色故事",
        "btn_fetch_all_voice": "🌐 批量补齐双语语音",
        "btn_fetch_all_udimo": "🐾 批量补充尤提姆模型",
        "btn_fetch_all_room": "🌿 批量补充荒原模型",
        "no_characters": "还没有安装角色",
        "scale_saved": "{name} 的缩放已保存！\n重启桌宠后生效。",
        "delete_title": "删除角色",
        "delete_confirm_all": "确定删除角色「{name}」的全部 {n} 个皮肤吗？此操作不可恢复。",
        "delete_all_skins": "删除整个角色",
        "delete_one_skin": "只删除当前皮肤",
        "delete_done": "已删除 {n} 个皮肤目录。",
        "confirm_delete": "确定删除角色 {name} 吗？该操作不可恢复。",
        "default_set": "已把 {name} 设为默认角色。",
        # 面板 - 设置
        "settings_run": "桌宠行为",
        "sleep_threshold": "自动睡眠（秒）",
        "long_press": "长按判定（毫秒）",
        "idle_chat": "闲聊间隔（秒）",
        "action_interval": "动作间隔（秒）",
        "window_width": "窗口宽度",
        "window_height": "窗口高度",
        "settings_walk": "自动走动积极性",
        "walk_off": "关闭（仍可右键手动散步）",
        "walk_low": "低（偶尔走两步）",
        "walk_normal": "中（正常活跃）",
        "walk_high": "高（经常溜达）",
        "walk_manual_hint": "关闭自动走动后，也可以右键桌宠 → 让她散散步。",
        "settings_walk_effect": "走动特效",
        "walk_effect_dust": "扬尘（默认）",
        "walk_effect_star": "星空（漂浮蓝白星星）",
        "settings_cross_talk": "桌宠互聊频率",
        "cross_talk_off": "关闭",
        "cross_talk_low": "低（约 6–9 分钟一次）",
        "cross_talk_normal": "中（约 3–5 分钟一次）",
        "cross_talk_high": "高（约 1.5–2.5 分钟一次）",
        "cross_talk_hint": "同屏至少 2 只桌宠时会自己聊几句；未配置 AI 时改用角色自带闲聊语音。",
        "settings_room_persona": "荒原动作形态",
        "room_persona_on": "开启（待机/行走使用荒原模型）",
        "room_persona_off": "关闭（只使用战斗模型）",
        "room_persona_hint": "已下载荒原动作的角色，待机、点击与走动会用荒原模型；长按技能盘时切回战斗模型。每只桌宠会常驻两个模型，机器吃力时建议关闭。",
        "settings_ai": "AI 对话设置（Z.AI / 智谱 GLM）",
        "ai_preset": "服务预设",
        "ai_key": "API Key",
        "ai_base_url": "Base URL",
        "ai_model": "模型",
        "ai_history": "记忆轮数",
        "ai_stream": "流式输出",
        "btn_test_ai": "🔌 测试连接",
        "btn_save_settings": "💾 保存设置",
        "btn_rerun_oobe": "🧭 重新运行入门引导",
        "settings_saved": "设置已保存，重启桌宠后生效。",
        "settings_language": "🌐 语言 / Language",
        "ui_lang": "界面语言",
        "voice_lang": "语音语言",
        "subtitle_lang": "字幕语言",
        "lang_zh": "中文",
        "lang_en": "English",
        "lang_both": "中英对照 / Both",
        # 面板 - 详情
        "detail_title": "角色详情 - {name}",
        "detail_actions": "作战动作",
        "detail_idle": "闲聊台词",
        "detail_lore": "角色故事与档案",
        "detail_story": "故事（{n} 部分）",
        "detail_letters": "生日信（{n} 封）",
        "detail_voice_stats": "语音台词：{n} 条",
        "detail_anecdotes": "轶事（{n} 篇）",
        "detail_anecdote_chapter": "第 {n} 章",
        "detail_fetched": "抓取时间：{time}",
        "detail_no_lore": "还没有这个角色的故事档案，点击“补全角色故事”抓取。",
        "btn_fetch_lore": "📖 补全 / 更新角色故事",
        "btn_fetch_voice": "🌐 补齐双语语音",
        "btn_fetch_udimo": "🐾 补充尤提姆模型",
        "btn_fetch_room": "🌿 补充荒原动作",
        "room_done": "荒原动作补齐完成。",
        "room_failed": "荒原动作补齐失败：{err}",
        "fetching": "正在抓取…",
        "cancel_fetch": "⏹ 取消抓取",
        "lore_done": "故事抓取完成。",
        "lore_failed": "故事抓取失败：{err}",
        "voice_done": "语音补齐完成。",
        "voice_failed": "语音补齐失败：{err}",
        "batch_title": "📚 批量补全角色故事",
        "batch_voice_title": "🌐 批量补齐双语语音",
        "batch_running": "批量任务已经进行中了。",
        "batch_start": "开始处理 {n} 个角色…",
        "batch_done": "完成：成功 {ok} 个，失败 {bad} 个。",
        # 面板 - 安装
        "installer_title": "角色安装",
        "installer_url": "UTTU 角色主页 URL",
        "installer_hint": "自动下载角色模型、皮肤、技能图标、中英语音、档案与故事；不再需要浏览器。",
        "installer_placeholder": "完整 URL 或角色 tag，例如 regulus",
        "installer_add": "➕ 加入安装队列",
        "installer_add_checked": "➕ 把勾选角色加入队列",
        "installer_catalog": "角色列表（可勾选，双击加入队列）",
        "installer_search": "搜索中文名 / 英文名 / slug",
        "installer_refresh": "🔄 刷新列表",
        "installer_loading": "⏳ 加载中…",
        "installer_installed": "已安装",
        "installer_invalid": "URL 或 tag 格式不对，例如 https://uttu.merui.net/profiles/regulus/ 或 regulus",
        "installer_none_checked": "还没有勾选任何角色。",
        "installer_queue": "安装队列（批量串行安装）",
        "installer_remove": "移除选中",
        "installer_clear": "清空队列",
        "installer_start_batch": "🚀 开始批量安装",
        "installer_stop": "⏹ 停止",
        "installer_empty_queue": "队列和勾选都是空的。",
        "installer_batch_start": "开始批量安装 {n} 个角色……",
        "installer_preparing": "准备中…",
        "installer_stopping": "已请求停止：当前角色装完后就停。",
        "installer_batch_done": "批量结束：成功 {ok} 个，失败 {bad} 个。",
        "installer_btn": "🚀 一键抓取并安装",
        "installer_running": "正在安装…",
        "installer_done": "安装完成。",
        "install_start": "开始安装：{url}",
        "url_required": "请先填写角色主页 URL。",
        # 关于
        "about_title": "关于与致谢",
        "about_ok": "知道了",
        # 语言
        "lang_row_zh": "中文",
        "lang_row_en": "English",
        "oobe_title": "欢迎来到重返未来 1999 桌面宠物",
        "oobe_subtitle": "三步完成开箱设置，之后随时可以在控制面板里改。",
        "oobe_step_lang": "语言",
        "oobe_step_api": "AI 对话",
        "oobe_step_char": "角色",
        "oobe_step_done": "开始使用",
        "oobe_next": "下一步",
        "oobe_back": "上一步",
        "oobe_skip": "暂时跳过",
        "oobe_finish": "完成并启动",
        "oobe_install": "安装这个角色",
        "oobe_installing": "正在安装……",
        "oobe_installed": "安装完成，可以继续。",
        "oobe_install_failed": "安装失败，可稍后在控制面板重试。",
        "oobe_recommend": "推荐先装一个角色（约 5–8 MB）：",
        "oobe_char_hint": "角色素材不随安装包分发，首次使用需要联网下载；也可以在控制面板里随时补装。",
        "oobe_api_hint": "填入智谱 / Z.AI 的 API Key，桌宠才能聊天。没有也可以先跳过，之后在偏好设置里补。",
        "oobe_test": "测试连接",
        "oobe_tested": "连接成功",
        "oobe_test_failed": "连接失败",
        "oobe_guide_title": "基本操作",
        "oobe_guide_text": "• 双击桌宠：和角色聊天\n• 长按桌宠：打开技能盘\n• 右键桌宠：切换角色、形态、语音\n• 拖动桌宠：移动位置\n• 托盘图标：打开控制面板 / 显示隐藏 / 退出",
        "oobe_choose_later": "我稍后自己安装",
        "oobe_existing": "已经有角色，直接开始",
    },
    "en": {
        "app_title": "Reverse: 1999 · Desktop Pet Panel",
        "yes": "OK",
        "no": "Cancel",
        "close": "Close",
        "save": "Save",
        "saving": "Saving…",
        "restart_hint": "Restart to apply.",
        "error": "Error",
        "success": "Done",
        "notice": "Notice",
        "warning": "Warning",
        "loading": "Loading…",
        "empty": "Nothing here yet",
        "tray_tooltip": "Desktop pet running - {name}",
        "menu_open_panel": "⚙️ Open panel",
        "menu_switch_char": "🔄 Switch character",
        "menu_actions": "🎬 Play action",
        "menu_actions_room": "🌿 Wilderness actions",
        "menu_actions_fight": "⚔️ Combat actions",
        "menu_idle_chat": "💬 Say something",
        "menu_sounds": "🔊 Listen",
        "menu_states": "🌟 Switch form",
        "menu_state_off": "Back to normal",
        "menu_stop_talk": "🛑 Stop talking",
        "menu_forget": "🧹 Forget the conversation",
        "menu_quit": "❌ Quit",
        "menu_toggle_pet": "👁️ Show/hide pet",
        "menu_quit_all": "❌ Quit completely",
        "menu_add_pet": "🐾 Add companion",
        "menu_add_pet_cap": "Limit reached (max {max} pets)",
        "menu_close_pet": "🚪 Close this pet",
        "menu_close_all": "🚪 Close all pets",
        "menu_play": "Play",
        "menu_voice": "Voice",
        "menu_walk": "🚶 Take a walk",
        "menu_walk_stop": "🛑 Stop walking",
        "state_special": "Special form",
        "state_channel": "Channel form",
        "state_trans": "Channel form",
        "state_badge": "Form · {label}",
        "no_key_hint": "Set your API Key in the panel → Preferences first.",
        "thinking": "……",
        "stopped": "Okay, I'll stop.",
        "skill_not_ready": "Not enough passion… {left} more to go.",
        "skill_enhanced": "[Merge · 3-star enhanced]",
        "skill_enhanced_short": "3-star enhanced",
        "forgot_chat": "All forgotten.",
        "ai_auth": "That key looks wrong… please check it.",
        "ai_rate": "So many questions! Give me a moment.",
        "ai_timeout": "Bad signal… try again?",
        "ai_network": "Connection lost. I'll wait.",
        "ai_empty": "I opened my mouth, but nothing came out…",
        "ai_server": "The server sneezed. Try again later.",
        "ai_unknown": "Bad signal… I can't hear you.",
        "panel_launch": "✨ Launch pet ✨",
        "panel_about": "ℹ️ About & credits",
        "tab_characters": "👥 Characters",
        "tab_settings": "⚙️ Preferences",
        "tab_installer": "📥 Installer",
        "char_list": "Installed characters",
        "default_badge": "⭐ Default",
        "key_decrypt_failed": "⚠️ Key cannot be decrypted on this account. Please enter it again.",
        "key_save_failed": "Failed to save the API key: encryption unavailable or config folder is not writable.",
        "data_dir_hint": "Config folder: {path}",
        "char_name": "Character",
        "char_scale": "Scale",
        "btn_save_scale": "💾 Save scale",
        "btn_details": "🔍 Details",
        "btn_set_default": "⭐ Set default",
        "btn_delete": "🗑️ Delete",
        "btn_fetch_all_lore": "📚 Fetch all stories",
        "btn_fetch_all_voice": "🌐 Sync all bilingual voices",
        "btn_fetch_all_udimo": "🐾 Add udimo for all",
        "btn_fetch_all_room": "🌿 Add wilderness for all",
        "no_characters": "No characters installed",
        "scale_saved": "Scale saved for {name}.\nRestart the pet to apply.",
        "delete_title": "Delete character",
        "delete_confirm_all": "Delete all {n} skins of \"{name}\"? This cannot be undone.",
        "delete_all_skins": "Delete whole character",
        "delete_one_skin": "Only current skin",
        "delete_done": "Deleted {n} skin folder(s).",
        "confirm_delete": "Delete character {name}? This cannot be undone.",
        "default_set": "{name} is now the default character.",
        "settings_run": "Pet behaviour",
        "sleep_threshold": "Auto sleep (s)",
        "long_press": "Long press (ms)",
        "idle_chat": "Idle chat interval (s)",
        "action_interval": "Action interval (s)",
        "window_width": "Window width",
        "window_height": "Window height",
        "settings_walk": "Auto-walk eagerness",
        "walk_off": "Off (right-click to walk manually)",
        "walk_low": "Low (now and then)",
        "walk_normal": "Normal",
        "walk_high": "High (often strolls)",
        "walk_manual_hint": "With auto-walk off, right-click the pet → Take a walk.",
        "settings_walk_effect": "Walk effect",
        "walk_effect_dust": "Dust (default)",
        "walk_effect_star": "Starry sky (floating blue stars)",
        "settings_cross_talk": "Pet cross-talk frequency",
        "cross_talk_off": "Off",
        "cross_talk_low": "Low (~6–9 min)",
        "cross_talk_normal": "Normal (~3–5 min)",
        "cross_talk_high": "High (~1.5–2.5 min)",
        "cross_talk_hint": "Needs at least 2 pets on screen; falls back to built-in idle voice lines when AI is not configured.",
        "settings_room_persona": "Wilderness model",
        "room_persona_on": "On (idle/walk use the room model)",
        "room_persona_off": "Off (fight model only)",
        "room_persona_hint": "Characters with downloaded room assets use the wilderness model for idle, click and walking; long-pressing the skill board switches to the fight model. Each pet keeps two models loaded — turn this off on low-end machines.",
        "settings_ai": "AI chat (Z.AI / Zhipu GLM)",
        "ai_preset": "Preset",
        "ai_key": "API Key",
        "ai_base_url": "Base URL",
        "ai_model": "Model",
        "ai_history": "Memory turns",
        "ai_stream": "Streaming",
        "btn_test_ai": "🔌 Test connection",
        "btn_save_settings": "💾 Save settings",
        "btn_rerun_oobe": "🧭 Run setup guide again",
        "settings_saved": "Saved. Restart the pet to apply.",
        "settings_language": "🌐 Language",
        "ui_lang": "Interface language",
        "voice_lang": "Voice language",
        "subtitle_lang": "Subtitle language",
        "lang_zh": "中文",
        "lang_en": "English",
        "lang_both": "中英对照 / Both",
        "detail_title": "Character - {name}",
        "detail_actions": "Combat actions",
        "detail_idle": "Idle lines",
        "detail_lore": "Story & profile",
        "detail_story": "Story ({n} parts)",
        "detail_letters": "Birthday letters ({n})",
        "detail_voice_stats": "Voice lines: {n}",
        "detail_anecdotes": "Anecdotes ({n})",
        "detail_anecdote_chapter": "Chapter {n}",
        "detail_fetched": "Fetched: {time}",
        "detail_no_lore": "No story yet. Click “Fetch story” to download it.",
        "btn_fetch_lore": "📖 Fetch / update story",
        "btn_fetch_voice": "🌐 Sync bilingual voices",
        "btn_fetch_udimo": "🐾 Add udimo model",
        "btn_fetch_room": "🌿 Add wilderness model",
        "room_done": "Wilderness model added.",
        "room_failed": "Wilderness model fetch failed: {err}",
        "fetching": "Fetching…",
        "cancel_fetch": "⏹ Cancel",
        "lore_done": "Story fetched.",
        "lore_failed": "Story fetch failed: {err}",
        "voice_done": "Voices synced.",
        "voice_failed": "Voice sync failed: {err}",
        "batch_title": "📚 Fetch all stories",
        "batch_voice_title": "🌐 Sync all bilingual voices",
        "batch_running": "A batch job is already running.",
        "batch_start": "Processing {n} characters…",
        "batch_done": "Done: {ok} succeeded, {bad} failed.",
        "installer_title": "Install character",
        "installer_url": "UTTU profile URL",
        "installer_hint": "Downloads models, skins, skill icons, bilingual voices, profile and story. No browser needed.",
        "installer_placeholder": "Full URL or character tag, e.g. regulus",
        "installer_add": "➕ Add to queue",
        "installer_add_checked": "➕ Add checked to queue",
        "installer_catalog": "Characters (check, or double-click to queue)",
        "installer_search": "Search name / slug",
        "installer_refresh": "🔄 Refresh list",
        "installer_loading": "⏳ Loading…",
        "installer_installed": "Installed",
        "installer_invalid": "Invalid URL/tag. Try https://uttu.merui.net/profiles/regulus/ or regulus",
        "installer_none_checked": "No character checked yet.",
        "installer_queue": "Install queue (serial batch)",
        "installer_remove": "Remove selected",
        "installer_clear": "Clear queue",
        "installer_start_batch": "🚀 Start batch install",
        "installer_stop": "⏹ Stop",
        "installer_empty_queue": "Queue and checklist are both empty.",
        "installer_batch_start": "Installing {n} characters…",
        "installer_preparing": "Preparing…",
        "installer_stopping": "Stop requested: will stop after the current character.",
        "installer_batch_done": "Batch finished: {ok} ok, {bad} failed.",
        "installer_btn": "🚀 Fetch and install",
        "installer_running": "Installing…",
        "installer_done": "Install finished.",
        "install_start": "Installing: {url}",
        "url_required": "Please enter a profile URL first.",
        "about_title": "About & credits",
        "about_ok": "Close",
        "lang_row_zh": "中文",
        "lang_row_en": "English",
        "oobe_title": "Welcome to Reverse: 1999 Desktop Pet",
        "oobe_subtitle": "Three quick steps. Everything can be changed later in the panel.",
        "oobe_step_lang": "Language",
        "oobe_step_api": "AI chat",
        "oobe_step_char": "Character",
        "oobe_step_done": "Ready",
        "oobe_next": "Next",
        "oobe_back": "Back",
        "oobe_skip": "Skip for now",
        "oobe_finish": "Finish & launch",
        "oobe_install": "Install this character",
        "oobe_installing": "Installing…",
        "oobe_installed": "Installed. You can continue.",
        "oobe_install_failed": "Install failed. Retry later in the panel.",
        "oobe_recommend": "Pick a character to start (about 5–8 MB):",
        "oobe_char_hint": "Characters are not bundled with the installer. The first install needs internet; you can add more later.",
        "oobe_api_hint": "Paste a Zhipu / Z.AI API key to enable chat. You can skip and add it later.",
        "oobe_test": "Test connection",
        "oobe_tested": "Connection OK",
        "oobe_test_failed": "Connection failed",
        "oobe_guide_title": "Basics",
        "oobe_guide_text": "• Double-click the pet: chat\n• Long-press: skill board\n• Right-click: switch character / form / voice\n• Drag: move\n• Tray icon: open panel / show-hide / quit",
        "oobe_choose_later": "I'll install one later",
        "oobe_existing": "Characters already installed — start now",
    },
}

_current_lang = "zh"


def normalize_app_config(raw):
    """把任意读入的配置修正为合法值。"""
    cfg = dict(APP_DEFAULTS)
    if not isinstance(raw, dict):
        return cfg
    for key in ("ui_lang", "voice_lang", "subtitle_lang"):
        value = raw.get(key)
        if not isinstance(value, str):
            continue
        value = value.strip().lower()
        if key == "ui_lang" and value in UI_LANGS:
            cfg[key] = value
        elif key == "voice_lang" and value in VOICE_LANGS:
            cfg[key] = value
        elif key == "subtitle_lang" and value in SUBTITLE_LANGS:
            cfg[key] = value
    cfg["oobe_done"] = bool(raw.get("oobe_done", False))
    try:
        cfg["oobe_version"] = int(raw.get("oobe_version") or 0)
    except Exception:
        cfg["oobe_version"] = 0
    completed = raw.get("oobe_completed_at")
    cfg["oobe_completed_at"] = completed.strip() if isinstance(completed, str) else ""
    activity = raw.get("walk_activity")
    if isinstance(activity, str) and activity.strip().lower() in WALK_LEVELS:
        cfg["walk_activity"] = activity.strip().lower()
    elif "walk_enabled" in raw:
        # 兼容旧字段：关掉自动走动 → off，其余保持 normal
        cfg["walk_activity"] = "normal" if raw.get("walk_enabled") else "off"
    effect = raw.get("walk_effect")
    if isinstance(effect, str) and effect.strip().lower() in WALK_EFFECTS:
        cfg["walk_effect"] = effect.strip().lower()
    cross = raw.get("cross_talk")
    if isinstance(cross, str) and cross.strip().lower() in CROSS_TALK_LEVELS:
        cfg["cross_talk"] = cross.strip().lower()
    room = raw.get("room_persona")
    if isinstance(room, str) and room.strip().lower() in ROOM_PERSONA_LEVELS:
        cfg["room_persona"] = room.strip().lower()
    return cfg


def mark_oobe_done(base_dir=None, version=1):
    from datetime import datetime
    cfg = load_app_config(base_dir)
    cfg["oobe_done"] = True
    cfg["oobe_version"] = int(version)
    cfg["oobe_completed_at"] = datetime.now().isoformat(timespec="seconds")
    return save_app_config(base_dir, cfg)


def _config_dir(base_dir=None):
    """未指定时使用独立数据目录，避免把配置留在安装目录。"""
    return base_dir or app_paths.data_dir()


def load_app_config(base_dir=None):
    path = os.path.join(_config_dir(base_dir), APP_CONFIG_NAME)
    if not os.path.exists(path):
        return dict(APP_DEFAULTS)
    try:
        with open(path, "r", encoding="utf-8") as f:
            return normalize_app_config(json.load(f))
    except Exception:
        return dict(APP_DEFAULTS)


def save_app_config(base_dir, cfg):
    path = os.path.join(_config_dir(base_dir), APP_CONFIG_NAME)
    data = normalize_app_config(cfg)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    return data


def set_lang(code):
    global _current_lang
    _current_lang = code if code in _STRINGS else "zh"
    return _current_lang


def get_lang():
    return _current_lang


def t(key, **kwargs):
    """取当前语言文案；缺 key 回退中文，再回退 key。"""
    catalog = _STRINGS.get(_current_lang) or _STRINGS["zh"]
    text = catalog.get(key)
    if text is None:
        text = _STRINGS["zh"].get(key, key)
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text


def has(key):
    catalog = _STRINGS.get(_current_lang) or _STRINGS["zh"]
    return key in catalog


def ui_lang_label(code):
    return "English" if code == "en" else "中文"


def subtitle_is_dual(cfg):
    return (cfg or {}).get("subtitle_lang") == "both"


def reply_lang(cfg):
    cfg = cfg or {}
    lang = cfg.get("subtitle_lang")
    if lang in ("zh", "en"):
        return lang
    return cfg.get("ui_lang") or "zh"
