import sys
import os
import re
import shutil
import json
import persona
import i18n
import tone
import app_paths
import secretbox
from version import APP_VERSION
from PySide6.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                               QHBoxLayout, QTabWidget, QListWidget, QListWidgetItem,
                               QLabel, QPushButton, QSpinBox, QDoubleSpinBox, QFormLayout,
                               QLineEdit, QTextEdit, QMessageBox, QGroupBox, QDialog,
                               QTreeWidget, QTreeWidgetItem, QComboBox, QCheckBox,
                               QTextBrowser, QPlainTextEdit, QRadioButton, QProgressBar, QStackedWidget,
                               QScrollArea, QFrame)
from PySide6.QtGui import QPixmap, QIcon
from PySide6.QtCore import Qt, QProcess, QUrl, QTimer, Signal, QThread
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
from PySide6.QtNetwork import QLocalServer, QLocalSocket
def get_base_dir():
    """获取程序所在的绝对根目录（兼容打包和源码运行）"""
    if getattr(sys, 'frozen', False):
        # 如果被打包成了 exe，返回 exe 所在的目录
        return os.path.dirname(sys.executable)
    else:
        # 如果是源码运行，返回当前脚本所在目录
        return os.path.dirname(os.path.abspath(__file__))

BASE_DIR = get_base_dir()
os.chdir(BASE_DIR) # 👈 新增：强制把工作目录锁定在程序根目录
# 🎯 修复 1：拦截无控制台模式下的 print 编码崩溃
class SafeStream:
    def __init__(self, original_stream):
        self.original_stream = original_stream
    def write(self, text):
        if self.original_stream:
            try:
                safe_text = text.encode('gbk', errors='ignore').decode('gbk')
                self.original_stream.write(safe_text)
                self.original_stream.flush() # 👈 核心修复：强制立刻冲刷输出
            except Exception:
                pass
    def flush(self):
        if self.original_stream:
            try: self.original_stream.flush()
            except Exception: pass
sys.stdout = SafeStream(sys.stdout)
sys.stderr = SafeStream(sys.stderr)
# 屏蔽 Chromium 报错
PREF_FILE = "preference.txt"
CHAR_DIR = "characters"

# 配置统一放在数据目录：升级/卸载不丢，Key 用 DPAPI 加密
try:
    DATA_DIR = app_paths.ensure_ready()
except Exception as _e:
    DATA_DIR = BASE_DIR
    print(f"⚠️ 配置目录初始化失败，回退到程序目录: {_e}")

# 首次启动时 spider / main 都依赖 setting.txt，这里先兜底创建一份默认配置
if not os.path.exists(app_paths.setting_path()):
    try:
        app_paths.write_setting_lines([
            "120,500,45,30,,210,260",
            "https://uttu.merui.net/profiles/regulus/",
            "",
        ])
    except Exception as _e:
        print(f"⚠️ 创建 setting.txt 失败: {_e}")

# ================= AI 对话配置 =================
AI_PRESETS = {
    "bigmodel": {"label": "智谱 BigModel（国内，glm-4-flash）",
                 "base_url": "https://open.bigmodel.cn/api/paas/v4", "model": "glm-4-flash"},
    "zai": {"label": "Z.AI / z.ai（海外，glm-4.5-flash 免费）",
            "base_url": "https://api.z.ai/api/paas/v4", "model": "glm-4.5-flash"},
}
AI_DEFAULT_CONFIG = {
    "preset": "bigmodel",
    "base_url": AI_PRESETS["bigmodel"]["base_url"],
    "model": AI_PRESETS["bigmodel"]["model"],
    "api_key": "",
    "temperature": 0.6,
    "max_tokens": 1024,
    "history_turns": 8,
    "stream": True,
}


def load_ai_config():
    """读取 ai_config.json，缺失字段用默认值补齐，Key 自动解密。"""
    cfg = dict(AI_DEFAULT_CONFIG)
    path = app_paths.ai_config_path()
    if os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                saved = json.load(f)
            for key in cfg:
                if key in saved and saved[key] not in (None, ""):
                    cfg[key] = saved[key]
        except Exception as e:
            print(f"⚠️ 读取 ai_config.json 失败: {e}")
    if cfg.get("api_key"):
        cfg["api_key"] = secretbox.decode(cfg["api_key"])
    return cfg


def save_ai_config(cfg):
    """写入 ai_config.json；API Key 用 DPAPI 加密后落盘。"""
    data = dict(cfg)
    try:
        if data.get("api_key"):
            data["api_key"] = secretbox.protect(data["api_key"])
    except Exception as e:
        print(f"⚠️ API Key 加密失败，已取消保存: {e}")
        return False
    try:
        with open(app_paths.ai_config_path(), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=4)
        return True
    except Exception as e:
        print(f"⚠️ 写入 ai_config.json 失败: {e}")
        return False


class AIConnectTester(QThread):
    """后台测试 AI 接口连通性，避免卡住界面。"""
    result_ready = Signal(bool, str)

    def __init__(self, cfg):
        super().__init__()
        self.cfg = dict(cfg)

    def run(self):
        import requests
        base_url = (self.cfg.get("base_url") or "").rstrip("/")
        api_key = self.cfg.get("api_key") or ""
        try:
            resp = requests.post(
                f"{base_url}/chat/completions",
                headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                json={"model": self.cfg.get("model"), "messages": [{"role": "user", "content": "你好"}],
                      "max_tokens": 8, "stream": False},
                timeout=(5, 20),
            )
            if resp.status_code == 200:
                self.result_ready.emit(True, f"连接成功！{self.cfg.get('model')} 已就绪。")
            elif resp.status_code == 401:
                self.result_ready.emit(False, "API Key 无效（401），请检查 Key 是否填对。")
            else:
                self.result_ready.emit(False, f"接口返回 {resp.status_code}：{resp.text[:200]}")
        except Exception as e:
            self.result_ready.emit(False, f"连接失败：{e}")


# ================= 后台任务：补故事 / 快速安装 =================
class LoreJob(QThread):
    log_line = Signal(str)
    done = Signal(bool, str)

    def __init__(self, target, force=True, parent=None):
        super().__init__(parent)
        self.target = target
        self.force = force
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            import spider
            ok = spider.fetch_lore(self.target, force=self.force,
                                   log=self.log_line.emit,
                                   should_stop=lambda: self._stop)
            self.done.emit(bool(ok), "" if ok else "抓取未完成")
        except Exception as e:
            self.done.emit(False, str(e))


class InstallJob(QThread):
    log_line = Signal(str)
    progress = Signal(int, str)
    done = Signal(bool, str)

    def __init__(self, target, force=False, skip_voice=False, parent=None):
        super().__init__(parent)
        self.target = target
        self.force = force
        self.skip_voice = skip_voice
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            import spider
            ok = spider.install_character(
                self.target, force=self.force, skip_voice=self.skip_voice,
                log=self.log_line.emit, should_stop=lambda: self._stop,
                progress=lambda fraction, label: self.progress.emit(
                    int(round(max(0.0, min(1.0, fraction)) * 100)), label))
            self.done.emit(bool(ok), "" if ok else "安装未完成")
        except Exception as e:
            self.done.emit(False, str(e))


class ListJob(QThread):
    log_line = Signal(str)
    done = Signal(list)

    def run(self):
        try:
            import spider
            items = spider.fetch_character_list(log=self.log_line.emit)
        except Exception as e:
            self.log_line.emit(f"[LIST] ❌ {e}")
            items = []
        self.done.emit(items or [])


class BatchInstallJob(QThread):
    log_line = Signal(str)
    progress = Signal(int, str)
    done = Signal(int, int)

    def __init__(self, targets, force=False, parent=None):
        super().__init__(parent)
        self.targets = list(targets)
        self.force = force
        self._stop = False
        self._current = 0

    def stop(self):
        self._stop = True

    def run(self):
        import spider
        total = max(1, len(self.targets))
        ok = bad = 0
        for index, target in enumerate(self.targets):
            if self._stop:
                break
            self._current = index
            self.log_line.emit(f"===== [{index + 1}/{total}] {target} =====")

            def _progress(fraction, label, index=index):
                overall = int(round(((index + max(0.0, min(1.0, fraction))) / total) * 100))
                self.progress.emit(overall, f"[{index + 1}/{total}] {label}")

            try:
                success = spider.install_character(
                    target, force=self.force,
                    log=self.log_line.emit, should_stop=lambda: self._stop,
                    progress=_progress)
            except Exception as e:
                self.log_line.emit(f"[ERROR] {target}: {e}")
                success = False
            if success:
                ok += 1
            else:
                bad += 1
        self.done.emit(ok, bad)


class BatchLoreJob(QThread):
    log_line = Signal(str)
    done = Signal(int, int)

    def __init__(self, targets, force=True, parent=None):
        super().__init__(parent)
        self.targets = list(targets)
        self.force = force
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        import spider
        ok = fail = 0
        for target in self.targets:
            if self._stop:
                break
            self.log_line.emit(f"===== {target} =====")
            try:
                success = spider.fetch_lore(target, force=self.force,
                                            log=self.log_line.emit,
                                            should_stop=lambda: self._stop)
            except Exception as e:
                self.log_line.emit(f"[ERROR] {target}: {e}")
                success = False
            if success:
                ok += 1
            else:
                fail += 1
        self.done.emit(ok, fail)


class VoiceJob(QThread):
    log_line = Signal(str)
    done = Signal(bool, str)

    def __init__(self, target, force=True, parent=None):
        super().__init__(parent)
        self.target = target
        self.force = force
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            import spider
            ok = spider.sync_voices(self.target, force=self.force,
                                    log=self.log_line.emit,
                                    should_stop=lambda: self._stop)
            self.done.emit(bool(ok), "" if ok else "语音同步未完成")
        except Exception as e:
            self.done.emit(False, str(e))


class UdimoJob(QThread):
    log_line = Signal(str)
    done = Signal(bool, str)

    def __init__(self, target, force=False, parent=None):
        super().__init__(parent)
        self.target = target
        self.force = force
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            import spider
            ok = spider.supplement_udimo(self.target, force=self.force,
                                         log=self.log_line.emit,
                                         should_stop=lambda: self._stop)
            self.done.emit(bool(ok), "" if ok else "尤提姆补充未完成")
        except Exception as e:
            self.done.emit(False, str(e))


class RoomJob(QThread):
    log_line = Signal(str)
    done = Signal(bool, str)

    def __init__(self, target, force=False, parent=None):
        super().__init__(parent)
        self.target = target
        self.force = force
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            import spider
            ok = spider.supplement_room(self.target, force=self.force,
                                        log=self.log_line.emit,
                                        should_stop=lambda: self._stop)
            self.done.emit(bool(ok), "" if ok else "荒原动作补充未完成")
        except Exception as e:
            self.done.emit(False, str(e))


class BatchVoiceJob(QThread):
    log_line = Signal(str)
    done = Signal(int, int)

    def __init__(self, targets, force=True, parent=None):
        super().__init__(parent)
        self.targets = list(targets)
        self.force = force
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        import spider
        ok = fail = 0
        for target in self.targets:
            if self._stop:
                break
            self.log_line.emit(f"===== {target} =====")
            try:
                success = spider.sync_voices(target, force=self.force,
                                             log=self.log_line.emit,
                                             should_stop=lambda: self._stop)
            except Exception as e:
                self.log_line.emit(f"[ERROR] {target}: {e}")
                success = False
            if success:
                ok += 1
            else:
                fail += 1
        self.done.emit(ok, fail)


class BatchUdimoJob(QThread):
    log_line = Signal(str)
    done = Signal(int, int)

    def __init__(self, targets, force=False, parent=None):
        super().__init__(parent)
        self.targets = list(targets)
        self.force = force
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        import spider
        ok = fail = 0
        for target in self.targets:
            if self._stop:
                break
            self.log_line.emit(f"===== {target} =====")
            try:
                success = spider.supplement_udimo(target, force=self.force,
                                                  log=self.log_line.emit,
                                                  should_stop=lambda: self._stop)
            except Exception as e:
                self.log_line.emit(f"[ERROR] {target}: {e}")
                success = False
            if success:
                ok += 1
            else:
                fail += 1
        self.done.emit(ok, fail)


class BatchRoomJob(QThread):
    log_line = Signal(str)
    done = Signal(int, int)

    def __init__(self, targets, force=False, parent=None):
        super().__init__(parent)
        self.targets = list(targets)
        self.force = force
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        import spider
        ok = fail = 0
        for target in self.targets:
            if self._stop:
                break
            self.log_line.emit(f"===== {target} =====")
            try:
                success = spider.supplement_room(target, force=self.force,
                                                 log=self.log_line.emit,
                                                 should_stop=lambda: self._stop)
            except Exception as e:
                self.log_line.emit(f"[ERROR] {target}: {e}")
                success = False
            if success:
                ok += 1
            else:
                fail += 1
        self.done.emit(ok, fail)


class ToneJob(QThread):
    log_line = Signal(str)
    done = Signal(bool, str)

    def __init__(self, target, parent=None):
        super().__init__(parent)
        self.target = target
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            import persona
            base_dir = os.path.join(CHAR_DIR, self.target)
            if not os.path.isdir(base_dir):
                self.done.emit(False, f"角色目录不存在：{self.target}")
                return
            lore = persona.load_lore(base_dir, {"base": self.target})
            if not lore:
                self.done.emit(False, "没有故事/语音数据，先补全角色故事与语音")
                return

            cfg = load_ai_config()
            if not cfg.get("api_key") and os.path.exists(app_paths.setting_path()):
                try:
                    with open(app_paths.setting_path(), "r", encoding="utf-8") as f:
                        lines = f.readlines()
                    if len(lines) > 2:
                        cfg["api_key"] = secretbox.decode(lines[2].strip())
                except Exception:
                    pass

            profile = None
            if cfg.get("api_key"):
                self.log_line.emit("正在调用模型归纳语气，通常需要 10–30 秒……")
                profile = tone.llm_profile(lore, cfg)
            if not profile:
                self.log_line.emit("未调用模型或返回异常，改用本地启发式归纳。")
                profile = tone.heuristic_profile(lore)
            if not profile or not profile.get("summary"):
                self.done.emit(False, "台词样本不足，无法归纳语气")
                return
            tone.save_profile(base_dir, profile)
            self.done.emit(True, profile.get("summary") or "")
        except Exception as e:
            self.done.emit(False, str(e))


# ================= 独立弹窗：查看语音与动作 =================
class DetailDialog(QDialog):
    def __init__(self, char_name, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{char_name} - 语音与动作详情")
        self.resize(500, 600)
        self.char_dir = os.path.join(CHAR_DIR, char_name)
        self.char_name = char_name
        self.config = {}
        self.lore_job = None
        self.lore_output = []

        # 音频播放器
        self.player = QMediaPlayer()
        self.audio_output = QAudioOutput()
        self.player.setAudioOutput(self.audio_output)
        self.audio_output.setVolume(0.8)

        layout = QVBoxLayout(self)

        # 树状列表
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["类别 / 文件", "操作"])
        layout.addWidget(self.tree)

        # 播放控制
        self.lbl_playing = QLabel("未播放任何音频")
        self.lbl_playing.setStyleSheet("color: #00FF00;")
        layout.addWidget(self.lbl_playing)

        # 👇 新增：角色故事/档案阅读区
        self.viewer = QTextBrowser()
        self.viewer.setPlaceholderText("双击故事章节或生日信，正文会显示在这里。")
        self.viewer.setMinimumHeight(160)
        layout.addWidget(self.viewer)

        self.btn_fetch_lore = QPushButton(i18n.t("btn_fetch_lore"))
        self.btn_fetch_lore.clicked.connect(self.fetch_lore)
        layout.addWidget(self.btn_fetch_lore)

        self.btn_fetch_voice = QPushButton(i18n.t("btn_fetch_voice"))
        self.btn_fetch_voice.clicked.connect(self.fetch_voice)
        layout.addWidget(self.btn_fetch_voice)

        self.btn_fetch_udimo = QPushButton(i18n.t("btn_fetch_udimo"))
        self.btn_fetch_udimo.clicked.connect(self.fetch_udimo)
        layout.addWidget(self.btn_fetch_udimo)

        self.btn_fetch_room = QPushButton(i18n.t("btn_fetch_room"))
        self.btn_fetch_room.clicked.connect(self.fetch_room)
        layout.addWidget(self.btn_fetch_room)

        self.btn_refine_tone = QPushButton("🎭 提炼说话语气")
        self.btn_refine_tone.clicked.connect(self.refine_tone)
        layout.addWidget(self.btn_refine_tone)

        self.lore_log = QPlainTextEdit()
        self.lore_log.setReadOnly(True)
        self.lore_log.setMaximumHeight(120)
        self.lore_log.setPlaceholderText("抓取日志会实时显示在这里……")
        layout.addWidget(self.lore_log)

        self.load_details()
        self.tree.itemDoubleClicked.connect(self.on_item_double_clicked)

    def load_details(self):
        self.tree.clear()
        config_path = os.path.join(self.char_dir, "config.json")
        if not os.path.exists(config_path):
            return

        with open(config_path, 'r', encoding='utf-8') as f:
            config = json.load(f)
        self.config = config

        # 1. 加载作战动作
        actions_root = QTreeWidgetItem(self.tree, [i18n.t("detail_actions"), ""])
        action_sounds = config.get("action_sounds", {})
        for action, sounds in action_sounds.items():
            act_item = QTreeWidgetItem(actions_root, [action, ""])
            for snd in sounds:
                QTreeWidgetItem(act_item, [snd, "双击播放"])

        # 2. 加载闲聊
        chats_root = QTreeWidgetItem(self.tree, [i18n.t("detail_idle"), ""])
        idle_chats = config.get("idle_chats", {})
        for time_key, sounds in idle_chats.items():
            time_item = QTreeWidgetItem(chats_root, [time_key, ""])
            for snd in sounds:
                QTreeWidgetItem(time_item, [snd, "双击播放"])

        # 3. 加载角色故事与档案
        self.load_lore(config)

        self.tree.expandAll()

    def load_lore(self, config):
        """把 lore.json 里的故事章节、生日信、台词统计挂到树上。"""
        lore = persona.load_lore(self.char_dir, config)
        root = QTreeWidgetItem(self.tree, [i18n.t("detail_lore"), ""])
        if not lore:
            QTreeWidgetItem(root, ["(No story yet — use the button below)" if i18n.get_lang() == "en" else "（还没有故事数据，点下方按钮抓取）", ""])
            return

        en = i18n.get_lang() == "en"
        story = lore.get("story") or {}
        parts = story.get("parts") or []
        if parts:
            title = (story.get("title_en") if en else story.get("title_zh")) or story.get("title_zh") or "Story"
            story_item = QTreeWidgetItem(root, [f"{title} ({len(parts)} parts)" if en else f"{title}（{len(parts)} 部分）", ""])
            for part in parts:
                part_title = (part.get("title_en") if en else part.get("title")) or part.get("title") or ""
                number = part.get("number")
                if not part_title or part_title == title:
                    label = f"Part {number}"
                else:
                    label = f"Part {number}: {part_title}" if en else f"Part {number}：{part_title}"
                part_item = QTreeWidgetItem(story_item, [label, ""])
                for index, chapter in enumerate(part.get("chapters") or [], 1):
                    name = (chapter.get("title_en") if en else chapter.get("title")) or chapter.get("title") or f"Chapter {index}"
                    item = QTreeWidgetItem(part_item, [name, ""])
                    text = (chapter.get("text_en") if en else chapter.get("text")) or chapter.get("text") or ""
                    item.setData(0, Qt.UserRole, text)

        anecdotes = lore.get("anecdotes") or []
        if anecdotes:
            anecdote_root = QTreeWidgetItem(
                root, [i18n.t("detail_anecdotes", n=len(anecdotes)), ""])
            for anecdote in anecdotes:
                title = (anecdote.get("title_en") if en else anecdote.get("title_zh")) \
                    or anecdote.get("title_zh") or anecdote.get("title_en") or "Anecdote"
                label = title + (f" · {anecdote.get('label')}" if anecdote.get("label") else "")
                anecdote_item = QTreeWidgetItem(anecdote_root, [label, ""])
                for index, chapter in enumerate(anecdote.get("chapters") or [], 1):
                    chapter_title = (chapter.get("title_en") if en else chapter.get("title")) \
                        or chapter.get("title") or i18n.t("detail_anecdote_chapter", n=index)
                    item = QTreeWidgetItem(anecdote_item, [chapter_title, ""])
                    text = (chapter.get("text_en") if en else chapter.get("text")) \
                        or chapter.get("text") or ""
                    item.setData(0, Qt.UserRole, text)

        letters = lore.get("birthday_letters") or []
        if letters:
            letter_root = QTreeWidgetItem(root, [f"Birthday letters ({len(letters)})" if en else f"生日信（{len(letters)} 封）", ""])
            for letter in letters:
                item = QTreeWidgetItem(letter_root, [f"Letter {letter.get('index')}" if en else f"第 {letter.get('index')} 封", ""])
                item.setData(0, Qt.UserRole, (letter.get("en") if en else letter.get("zh")) or letter.get("zh") or "")

        stats = persona.lore_stats(lore)
        profile = tone.load_profile(self.char_dir, config)
        if profile:
            source = "LLM" if profile.get("source") == "llm" else ("自动" if not en else "auto")
            text = (profile.get("summary") or "")[:80]
            label = f"Tone profile ({source}): {text}" if en else f"语气档案（{source}）：{text}"
            QTreeWidgetItem(root, [label, ""])
        else:
            QTreeWidgetItem(root, ["Tone profile: not generated yet" if en else "语气档案：尚未生成（点下方“提炼说话语气”）", ""])
        QTreeWidgetItem(root, [f"Voice lines: {stats['lines']}" if en else f"语音台词：{stats['lines']} 条", ""])
        QTreeWidgetItem(root, [f"Fetched: {lore.get('fetched_at', 'unknown')}" if en else f"抓取时间：{lore.get('fetched_at', '未知')}", ""])

    def on_item_double_clicked(self, item, column):
        # 故事/生日信：正文存在 Qt.UserRole 里
        lore_text = item.data(0, Qt.UserRole)
        if lore_text:
            self.viewer.setPlainText(lore_text)
            self.lbl_playing.setText(f"正在阅读：{item.text(0)}")
            return

        # 如果双击的是音频文件节点
        if item.parent() and item.text(1) == "双击播放":
            audio_file = item.text(0)
            audio_path = os.path.join(self.char_dir, "sounds", audio_file)
            if os.path.exists(audio_path):
                self.player.setSource(QUrl.fromLocalFile(os.path.abspath(audio_path)))
                self.player.play()
                self.lbl_playing.setText(f"正在播放: {audio_file}")
            else:
                self.lbl_playing.setText(f"❌ 找不到文件: {audio_file}")

    # ---------------- 补抓角色故事 ----------------
    def fetch_lore(self):
        if self.lore_job and self.lore_job.isRunning():
            self.lore_job.stop()
            self.btn_fetch_lore.setText("⏳ 正在停止……")
            return

        base_name = (self.config or {}).get("base") or re.sub(r"(_\d+)?(_insight2)?$", "", self.char_name) or self.char_name
        self.lore_output = []
        self.lore_log.clear()
        self.lore_log.appendPlainText(f"开始抓取 {base_name} 的档案与故事……")
        self.btn_fetch_lore.setText("⏹ 取消抓取")
        self.viewer.setPlainText("正在从 UTTU 抓取角色档案、故事、生日信与语音台词，日志见下方。")

        self.lore_job = LoreJob(base_name, force=True, parent=self)
        self.lore_job.log_line.connect(self.append_lore_log)
        self.lore_job.done.connect(self.on_lore_finished)
        self.lore_job.start()

    def append_lore_log(self, line):
        self.lore_output.append(line)
        self.lore_log.appendPlainText(line)
        try:
            self.lore_log.verticalScrollBar().setValue(self.lore_log.verticalScrollBar().maximum())
        except Exception:
            pass

    def on_lore_finished(self, ok, error):
        self.btn_fetch_lore.setEnabled(True)
        self.btn_fetch_lore.setText(i18n.t("btn_fetch_lore"))
        if ok:
            self.lore_log.appendPlainText("✅ 故事补全完成，正在刷新列表……")
        else:
            self.lore_log.appendPlainText(f"❌ 抓取失败：{error or '未知原因'}")
        self.load_details()

    def fetch_voice(self):
        if getattr(self, "voice_job", None) and self.voice_job.isRunning():
            self.voice_job.stop()
            self.btn_fetch_voice.setText("⏳ 正在停止……")
            return
        base_name = (self.config or {}).get("base") or re.sub(r"(_\d+)?(_insight2)?$", "", self.char_name) or self.char_name
        self.lore_log.clear()
        self.lore_log.appendPlainText(f"开始为 {base_name} 补齐中英语音与字幕……")
        self.btn_fetch_voice.setText("⏹ 取消补齐")
        self.voice_job = VoiceJob(base_name, force=True, parent=self)
        self.voice_job.log_line.connect(self.append_lore_log)
        self.voice_job.done.connect(self.on_voice_finished)
        self.voice_job.start()

    def on_voice_finished(self, ok, error):
        self.btn_fetch_voice.setEnabled(True)
        self.btn_fetch_voice.setText(i18n.t("btn_fetch_voice"))
        if ok:
            self.lore_log.appendPlainText("✅ 语音补齐完成。")
        else:
            self.lore_log.appendPlainText(f"❌ 语音补齐失败：{error or '未知原因'}")
        self.load_details()

    def fetch_udimo(self):
        if getattr(self, "udimo_job", None) and self.udimo_job.isRunning():
            self.udimo_job.stop()
            self.btn_fetch_udimo.setText("⏳ 正在停止……")
            return
        base_name = (self.config or {}).get("base") or re.sub(r"(_\d+)?(_insight2)?$", "", self.char_name) or self.char_name
        self.lore_log.clear()
        self.lore_log.appendPlainText(f"开始为 {base_name} 检查并补充尤提姆模型……")
        self.btn_fetch_udimo.setText("⏹ 取消补充")
        self.udimo_job = UdimoJob(base_name, parent=self)
        self.udimo_job.log_line.connect(self.append_lore_log)
        self.udimo_job.done.connect(self.on_udimo_finished)
        self.udimo_job.start()

    def on_udimo_finished(self, ok, error):
        self.btn_fetch_udimo.setEnabled(True)
        self.btn_fetch_udimo.setText(i18n.t("btn_fetch_udimo"))
        if ok:
            self.lore_log.appendPlainText("✅ 尤提姆补充完成（重启桌宠后生效）。")
        else:
            self.lore_log.appendPlainText(f"❌ 尤提姆补充未完成：{error or '未知原因'}")
        self.load_details()

    def fetch_room(self):
        if getattr(self, "room_job", None) and self.room_job.isRunning():
            self.room_job.stop()
            self.btn_fetch_room.setText("⏳ 正在停止……")
            return
        base_name = (self.config or {}).get("base") or re.sub(r"(_\d+)?(_insight2)?$", "", self.char_name) or self.char_name
        self.lore_log.clear()
        self.lore_log.appendPlainText(f"开始为 {base_name} 检查并补充荒原动作……")
        self.btn_fetch_room.setText("⏹ 取消补充")
        self.room_job = RoomJob(base_name, parent=self)
        self.room_job.log_line.connect(self.append_lore_log)
        self.room_job.done.connect(self.on_room_finished)
        self.room_job.start()

    def on_room_finished(self, ok, error):
        self.btn_fetch_room.setEnabled(True)
        self.btn_fetch_room.setText(i18n.t("btn_fetch_room"))
        if ok:
            self.lore_log.appendPlainText(i18n.t("room_done") + " 重启桌宠后生效。")
        else:
            self.lore_log.appendPlainText(i18n.t("room_failed", err=error or "未知原因"))
        self.load_details()

    def refine_tone(self):
        if getattr(self, "tone_job", None) and self.tone_job.isRunning():
            self.lore_log.appendPlainText("语气提炼正在进行中……")
            return
        base_name = (self.config or {}).get("base") or re.sub(r"(_\d+)?(_insight2)?$", "", self.char_name) or self.char_name
        self.lore_log.clear()
        self.lore_log.appendPlainText(f"开始为 {base_name} 提炼说话语气……")
        self.btn_refine_tone.setEnabled(False)
        self.btn_refine_tone.setText("⏳ 提炼中……")
        self.tone_job = ToneJob(base_name, parent=self)
        self.tone_job.log_line.connect(self.append_lore_log)
        self.tone_job.done.connect(self.on_tone_finished)
        self.tone_job.start()

    def on_tone_finished(self, ok, message):
        self.btn_refine_tone.setEnabled(True)
        self.btn_refine_tone.setText("🎭 提炼说话语气")
        if ok:
            self.lore_log.appendPlainText(f"✅ 语气档案已更新：{message}")
        else:
            self.lore_log.appendPlainText(f"❌ 提炼失败：{message}")
        self.load_details()

    def closeEvent(self, event):
        if getattr(self, "tone_job", None) and self.tone_job.isRunning():
            self.tone_job.wait(3000)
        if self.lore_job and self.lore_job.isRunning():
            self.lore_job.stop()
            self.lore_job.wait(3000)
        if getattr(self, "voice_job", None) and self.voice_job.isRunning():
            self.voice_job.stop()
            self.voice_job.wait(3000)
        super().closeEvent(event)

def normalize_target(text):
    """把完整 URL 或裸 tag 统一成角色主页 URL；非法返回空串。"""
    raw = (text or "").strip().strip('"').strip("'")
    if not raw:
        return ""
    match = re.search(r"/profiles/([^/?#]+)", raw)
    if match:
        slug = match.group(1)
    elif "/" not in raw and " " not in raw:
        slug = raw
    else:
        slug = raw.rstrip("/").split("/")[-1]
    slug = slug.strip().lower().replace(" ", "_")
    if not re.fullmatch(r"[a-z0-9_.\-]+", slug or ""):
        return ""
    return f"https://uttu.merui.net/profiles/{slug}/"


# ================= 开箱引导（OOBE） =================
RECOMMENDED_CHARACTERS = [
    ("marsha", "玛尔纱 / Marsha", "https://uttu.merui.net/profiles/marsha/"),
    ("flutterpage", "纸信圈儿 / Flutterpage", "https://uttu.merui.net/profiles/flutterpage/"),
    ("regulus", "星锑 / Regulus", "https://uttu.merui.net/profiles/regulus/"),
    ("beryl", "贝丽尔 / Beryl", "https://uttu.merui.net/profiles/beryl/"),
    ("rhiannon", "小瑞安侬 / Rhiannon", "https://uttu.merui.net/profiles/rhiannon/"),
]


def has_installed_characters():
    if not os.path.isdir(CHAR_DIR):
        return False
    return any(os.path.isdir(os.path.join(CHAR_DIR, name)) for name in os.listdir(CHAR_DIR))


def needs_oobe():
    cfg = i18n.load_app_config(DATA_DIR)
    return not bool(cfg.get("oobe_done"))


class OobeWizard(QDialog):
    """首次启动引导：语言 → API → 角色 → 基本操作。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(i18n.t("oobe_title"))
        self.resize(620, 520)
        self.app_config = i18n.load_app_config(DATA_DIR)
        i18n.set_lang(self.app_config.get("ui_lang") or "zh")
        self.install_job = None
        self.installed_any = False
        self.step = 0

        layout = QVBoxLayout(self)
        title = QLabel(i18n.t("oobe_title"))
        title.setStyleSheet("font-size: 20px; font-weight: bold;")
        layout.addWidget(title)
        subtitle = QLabel(i18n.t("oobe_subtitle"))
        subtitle.setStyleSheet("color: #aaa;")
        layout.addWidget(subtitle)

        self.stack = QStackedWidget()
        layout.addWidget(self.stack, 1)
        self.stack.addWidget(self._build_language_page())
        self.stack.addWidget(self._build_api_page())
        self.stack.addWidget(self._build_character_page())
        self.stack.addWidget(self._build_guide_page())

        row = QHBoxLayout()
        self.btn_back = QPushButton(i18n.t("oobe_back"))
        self.btn_back.clicked.connect(self.go_back)
        row.addWidget(self.btn_back)
        row.addStretch()
        self.btn_skip = QPushButton(i18n.t("oobe_skip"))
        self.btn_skip.clicked.connect(self.skip_step)
        row.addWidget(self.btn_skip)
        self.btn_next = QPushButton(i18n.t("oobe_next"))
        self.btn_next.clicked.connect(self.go_next)
        row.addWidget(self.btn_next)
        layout.addLayout(row)
        self._refresh_nav()

    def _build_language_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        lay.addWidget(QLabel(i18n.t("settings_language")))
        form = QFormLayout()
        self.combo_ui_lang = QComboBox()
        self.combo_ui_lang.addItem(i18n.t("lang_zh"), "zh")
        self.combo_ui_lang.addItem(i18n.t("lang_en"), "en")
        form.addRow(i18n.t("ui_lang"), self.combo_ui_lang)
        self.combo_voice_lang = QComboBox()
        self.combo_voice_lang.addItem(i18n.t("lang_zh"), "zh")
        self.combo_voice_lang.addItem(i18n.t("lang_en"), "en")
        form.addRow(i18n.t("voice_lang"), self.combo_voice_lang)
        self.combo_subtitle_lang = QComboBox()
        self.combo_subtitle_lang.addItem(i18n.t("lang_zh"), "zh")
        self.combo_subtitle_lang.addItem(i18n.t("lang_en"), "en")
        self.combo_subtitle_lang.addItem(i18n.t("lang_both"), "both")
        form.addRow(i18n.t("subtitle_lang"), self.combo_subtitle_lang)
        lay.addLayout(form)
        for combo, key in ((self.combo_ui_lang, "ui_lang"),
                           (self.combo_voice_lang, "voice_lang"),
                           (self.combo_subtitle_lang, "subtitle_lang")):
            index = combo.findData(self.app_config.get(key) or "zh")
            if index >= 0:
                combo.setCurrentIndex(index)
        lay.addStretch()
        return page

    def _build_api_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        hint = QLabel(i18n.t("oobe_api_hint"))
        hint.setWordWrap(True)
        lay.addWidget(hint)
        form = QFormLayout()
        self.combo_preset = QComboBox()
        for key, preset in AI_PRESETS.items():
            self.combo_preset.addItem(preset["label"], key)
        self.combo_preset.addItem("自定义接口", "custom")
        self.combo_preset.currentIndexChanged.connect(self.on_preset_changed)
        form.addRow(i18n.t("ai_preset"), self.combo_preset)
        self.input_key = QLineEdit()
        self.input_key.setEchoMode(QLineEdit.Password)
        self.input_key.setPlaceholderText("xxxxxxxx.xxxxxxxx")
        form.addRow(i18n.t("ai_key"), self.input_key)
        self.input_base = QLineEdit()
        form.addRow(i18n.t("ai_base_url"), self.input_base)
        self.input_model = QLineEdit()
        form.addRow(i18n.t("ai_model"), self.input_model)
        lay.addLayout(form)
        row = QHBoxLayout()
        self.btn_test = QPushButton(i18n.t("oobe_test"))
        self.btn_test.clicked.connect(self.test_connection)
        row.addWidget(self.btn_test)
        self.lbl_test = QLabel("")
        row.addWidget(self.lbl_test, 1)
        lay.addLayout(row)
        lay.addStretch()
        cfg = load_ai_config()
        index = self.combo_preset.findData(cfg.get("preset") or "bigmodel")
        if index >= 0:
            self.combo_preset.setCurrentIndex(index)
        self.input_key.setText(cfg.get("api_key") or "")
        self.input_base.setText(cfg.get("base_url") or AI_PRESETS["bigmodel"]["base_url"])
        self.input_model.setText(cfg.get("model") or AI_PRESETS["bigmodel"]["model"])
        return page

    def _build_character_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        hint = QLabel(i18n.t("oobe_char_hint"))
        hint.setWordWrap(True)
        lay.addWidget(hint)
        if has_installed_characters():
            self.btn_existing = QPushButton(i18n.t("oobe_existing"))
            self.btn_existing.clicked.connect(self.goto_guide)
            lay.addWidget(self.btn_existing)
        lay.addWidget(QLabel(i18n.t("oobe_recommend")))
        self.combo_char = QComboBox()
        for slug, label, url in RECOMMENDED_CHARACTERS:
            self.combo_char.addItem(label, url)
        lay.addWidget(self.combo_char)
        self.btn_install_char = QPushButton(i18n.t("oobe_install"))
        self.btn_install_char.clicked.connect(self.install_character)
        lay.addWidget(self.btn_install_char)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        lay.addWidget(self.progress)
        self.lbl_install = QLabel("")
        lay.addWidget(self.lbl_install)
        self.btn_later = QPushButton(i18n.t("oobe_choose_later"))
        self.btn_later.clicked.connect(self.goto_guide)
        lay.addWidget(self.btn_later)
        lay.addStretch()
        return page

    def _build_guide_page(self):
        page = QWidget()
        lay = QVBoxLayout(page)
        title = QLabel(i18n.t("oobe_guide_title"))
        title.setStyleSheet("font-size: 16px; font-weight: bold;")
        lay.addWidget(title)
        text = QLabel(i18n.t("oobe_guide_text"))
        text.setWordWrap(True)
        text.setStyleSheet("font-size: 14px;")
        lay.addWidget(text)
        lay.addStretch()
        return page

    def _refresh_nav(self):
        last = self.stack.count() - 1
        self.btn_back.setEnabled(self.step > 0)
        self.btn_skip.setVisible(self.step in (1, 2))
        self.btn_next.setText(i18n.t("oobe_finish") if self.step == last else i18n.t("oobe_next"))

    def go_next(self):
        if self.step >= self.stack.count() - 1:
            self.finish()
            return
        self.step += 1
        self.stack.setCurrentIndex(self.step)
        self._refresh_nav()

    def go_back(self):
        if self.step > 0:
            self.step -= 1
            self.stack.setCurrentIndex(self.step)
            self._refresh_nav()

    def goto_guide(self):
        last = self.stack.count() - 1
        self.stack.setCurrentIndex(last)
        self.step = last
        self._refresh_nav()

    def skip_step(self):
        self.step = self.stack.count() - 1
        self.stack.setCurrentIndex(self.step)
        self._refresh_nav()

    def on_preset_changed(self, index):
        preset = AI_PRESETS.get(self.combo_preset.currentData())
        if preset:
            self.input_base.setText(preset["base_url"])
            self.input_model.setText(preset["model"])

    def _ai_cfg(self):
        return {
            "preset": self.combo_preset.currentData(),
            "base_url": self.input_base.text().strip(),
            "model": self.input_model.text().strip(),
            "api_key": self.input_key.text().strip(),
            "temperature": 0.8,
            "max_tokens": 1024,
            "history_turns": 6,
            "stream": True,
        }

    def test_connection(self):
        cfg = self._ai_cfg()
        if not (cfg["base_url"] and cfg["model"] and cfg["api_key"]):
            self.lbl_test.setText("请先填写接口、模型与 Key")
            return
        self.btn_test.setEnabled(False)
        self.tester = AIConnectTester(cfg)
        self.tester.result_ready.connect(self.on_tested)
        self.tester.start()

    def on_tested(self, ok, message):
        self.btn_test.setEnabled(True)
        self.lbl_test.setText(i18n.t("oobe_tested") if ok else f"{i18n.t('oobe_test_failed')}: {message}")

    def install_character(self):
        if self.install_job and self.install_job.isRunning():
            return
        url = self.combo_char.currentData()
        self.btn_install_char.setEnabled(False)
        self.lbl_install.setText(i18n.t("oobe_installing"))
        self.progress.setValue(0)
        self.install_job = InstallJob(url, force=False, parent=self)
        self.install_job.progress.connect(self.on_install_progress)
        self.install_job.done.connect(self.on_install_done)
        self.install_job.start()

    def on_install_progress(self, value, label):
        self.progress.setValue(value)
        self.lbl_install.setText(f"{label}（{value}%）")

    def on_install_done(self, ok, error):
        self.btn_install_char.setEnabled(True)
        if ok:
            self.installed_any = True
            self.lbl_install.setText(i18n.t("oobe_installed"))
            self.progress.setValue(100)
        else:
            self.lbl_install.setText(f"{i18n.t('oobe_install_failed')} {error or ''}")

    def finish(self):
        if self.install_job and self.install_job.isRunning():
            self.install_job.wait(1500)
        self.app_config["ui_lang"] = self.combo_ui_lang.currentData() or "zh"
        self.app_config["voice_lang"] = self.combo_voice_lang.currentData() or "zh"
        self.app_config["subtitle_lang"] = self.combo_subtitle_lang.currentData() or "zh"
        i18n.save_app_config(DATA_DIR, self.app_config)
        i18n.set_lang(self.app_config["ui_lang"])
        cfg = self._ai_cfg()
        if cfg["api_key"]:
            if not save_ai_config(cfg):
                QMessageBox.critical(self, i18n.t("error"), i18n.t("key_save_failed"))
                return
            try:
                token = secretbox.protect(cfg["api_key"])
            except Exception:
                QMessageBox.critical(self, i18n.t("error"), i18n.t("key_save_failed"))
                return
            try:
                with open(app_paths.setting_path(), "r", encoding="utf-8") as f:
                    lines = f.readlines()
            except Exception:
                lines = []
            while len(lines) < 3:
                lines.append("\n")
            lines[2] = token + "\n"
            with open(app_paths.setting_path(), "w", encoding="utf-8") as f:
                f.writelines(lines)
        i18n.mark_oobe_done(DATA_DIR, 1)
        self.accept()

    def closeEvent(self, event):
        if self.install_job and self.install_job.isRunning():
            self.install_job.wait(1500)
        super().closeEvent(event)


# ================= 主面板 =================
class PanelWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        # 🎯 核心：动态加载图标
        icon_path = os.path.join(BASE_DIR, "icon.png")
        if os.path.exists(icon_path):
            self.setWindowIcon(QIcon(icon_path))
            print("✅ 窗口图标加载成功")
        else:
            print("⚠️ 找不到图标文件 icon.png")
        self.app_config = i18n.load_app_config(DATA_DIR)
        i18n.set_lang(self.app_config.get("ui_lang") or "zh")
        self.setWindowTitle(i18n.t("app_title"))
        self.resize(800, 600)

        self.tabs = QTabWidget()

        # 🎯 新增：顶部布局，左边是启动按钮，右边是致谢按钮
        top_layout = QHBoxLayout()

        self.btn_launch = QPushButton(i18n.t("panel_launch"))
        self.btn_launch.setFixedHeight(50)
        self.btn_launch.setStyleSheet("background-color: #2E8B57; color: white; font-size: 18px; font-weight: bold;")
        self.btn_launch.clicked.connect(self.launch_pet)
        top_layout.addWidget(self.btn_launch)

        # 🎯 新增的关于按钮
        self.btn_about = QPushButton(i18n.t("panel_about"))
        self.btn_about.setFixedHeight(50)
        self.btn_about.setFixedWidth(120)
        self.btn_about.setStyleSheet("background-color: #444; color: white; font-size: 14px;")
        self.btn_about.clicked.connect(self.show_about_dialog)
        top_layout.addWidget(self.btn_about)

        # 把原来的 main_layout 改成加入 top_layout
        main_widget = QWidget()
        main_layout = QVBoxLayout(main_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addLayout(top_layout)  # 👈 这里替换
        main_layout.addWidget(self.tabs)
        self.setCentralWidget(main_widget)

        self.init_character_tab()
        self.init_settings_tab()
        self.init_installer_tab()

        self.load_settings_to_ui()
        self.refresh_character_list()
        self.setStyleSheet("""
            QWidget { background-color: #2b2b2b; color: #eee; }
            QListWidget, QTreeWidget { background-color: #1e1e1e; border: 1px solid #444; }
            QListWidget::item:selected { background-color: #555; }
            QPushButton { background-color: #444; border: 1px solid #666; padding: 5px; border-radius: 3px; }
            QPushButton:hover { background-color: #555; }
            QTabBar::tab { background: #333; padding: 10px; }
            QTabBar::tab:selected { background: #555; }
        """)

        self.setup_ipc_server()  # 👈 启动本地通讯服务

    def setup_ipc_server(self):
        """监听来自桌宠进程的信号"""
        # 如果已经有一个实例在运行了，发个信号让它显示，然后自己退出
        socket = QLocalSocket()
        socket.connectToServer("Reverse1999PetPanel_IPC")
        if socket.waitForConnected(500):
            socket.write(b"SHOW")
            socket.flush()
            socket.waitForBytesWritten(500)
            socket.disconnectFromServer()
            sys.exit(0)  # 当前进程自杀，防止多开

        # 作为第一个实例，启动服务端
        self.server = QLocalServer(self)
        self.server.removeServer("Reverse1999PetPanel_IPC")  # 清理可能残留的僵尸服务
        self.server.listen("Reverse1999PetPanel_IPC")
        self.server.newConnection.connect(self.handle_ipc_connection)

    def handle_ipc_connection(self):
        """处理来自桌宠的指令"""
        client = self.server.nextPendingConnection()
        client.readyRead.connect(lambda: self.process_ipc_msg(client))

    def process_ipc_msg(self, client):
        data = client.readAll().data()
        if data == b"SHOW":
            self.showNormal()
            self.raise_()
            self.activateWindow()
        elif data == b"QUIT":
            self.quit_application()
        client.disconnectFromServer()

    def quit_application(self):
        """彻底退出程序"""
        QApplication.quit()

    def closeEvent(self, event):
        """拦截右上角的 X 按钮，智能判断是否彻底退出"""
        # 检查桌宠是否在运行状态
        if hasattr(self, 'pet_process') and self.pet_process and self.pet_process.state() == QProcess.Running:
            # 桌宠正在运行，拦截关闭，隐藏自己
            event.ignore()
            self.hide()
            # 可选：在右下角弹个提示（如果你没加过托盘，可以删掉这行）
            print("面板已缩回后台，可通过桌宠托盘唤出。")
        else:
            # 桌宠没运行，直接关闭整个程序
            event.accept()
            QApplication.quit()

    def show_about_dialog(self):
        about_text = f"""
        <h2>🦋 重返未来 1999 - 桌面宠物</h2>
        <p><b>制作人：</b> Micropuppy （GitHub主页：https://github.com/MicropuppyGoForward/）</p>
        <p><b>版本：</b> v{APP_VERSION}</p>

        <h3>💡 项目简介</h3>
        <p>这是一个基于 PySide6 + Spine Runtimes 开发的开源同人桌宠项目。</p>
        <p>支持自动抓取资源、Live2D/Spine 动画渲染、智能技能盘交互、语音及智能字幕同步等功能。</p>

        <h3>🙏 特别致谢</h3>
        <ul>
            <li><b>游戏原厂：</b> 深蓝互动 (Bluepoch) 《重返未来：1999》</li>
            <li><b>数据资源支持：</b> UTTU 资料站 (uttu.merui.net)</li>
            <li><b>开源引擎：</b> PySide6, Pygame, Spine Runtimes</li>
        </ul>

        <h3>⚠️ 免责声明</h3>
        <p style="color: #ff6b6b;"><b>本软件为个人学习与交流使用的非盈利同人作品，严禁用于任何商业用途。</b></p>
        <p>软件中涉及的所有游戏模型、语音、图片、文本等版权均归 <b>深蓝互动 (Bluepoch)</b> 所有。</p>
        <p>请于下载后 24 小时内删除，若喜欢本游戏，请支持官方正版。</p>
        """

        msg_box = QMessageBox(self)
        msg_box.setWindowTitle(i18n.t("panel_about"))
        msg_box.setTextFormat(Qt.RichText)
        msg_box.setText(about_text)

        # 🎯 核心修改：加载自定义 webp 图标
        icon_path = os.path.join(BASE_DIR, "about_icon.webp")  # 替换成你的图片文件名
        if os.path.exists(icon_path):
            pixmap = QPixmap(icon_path)
            # 建议缩放一下，因为 QMessageBox 左侧的图标区域比较小，太大的图会显示得很挤
            # 这里设为 128x128 像素，保持比例，平滑缩放
            pixmap = pixmap.scaled(404, 404, Qt.KeepAspectRatio, Qt.SmoothTransformation)
            msg_box.setIconPixmap(pixmap)
        else:
            # 如果找不到图片，用系统默认的兜底
            msg_box.setIcon(QMessageBox.Information)
            print(f"⚠️ 找不到自定义图标: {icon_path}")

        # 设置一个好看点的样式
        msg_box.setStyleSheet("""
                    QMessageBox { background-color: #2b2b2b; }
                    QLabel { color: #eee; min-width: 500px; }
                """)
        msg_box.exec()
    # ================= 1. 角色库 =================
    def init_character_tab(self):
        self.tab_char = QWidget()
        layout = QHBoxLayout(self.tab_char)

        self.list_chars = QTreeWidget()
        self.list_chars.setHeaderHidden(True)
        self.list_chars.setIndentation(16)
        self.list_chars.setFixedWidth(250)
        self.list_chars.currentItemChanged.connect(self.on_char_selected)
        self.list_chars.itemClicked.connect(self.on_char_item_clicked)
        layout.addWidget(self.list_chars)

        # 右侧布局
        detail_layout = QVBoxLayout()

        # 头像缩小为 150x150
        self.lbl_avatar = QLabel("请选择角色")
        self.lbl_avatar.setAlignment(Qt.AlignCenter)
        self.lbl_avatar.setFixedSize(150, 150)
        self.lbl_avatar.setStyleSheet("border: 1px solid #555; background: #222;")
        detail_layout.addWidget(self.lbl_avatar, alignment=Qt.AlignCenter)

        # 角色名称
        self.lbl_char_name = QLabel("未选择")
        self.lbl_char_name.setStyleSheet("font-size: 20px; font-weight: bold; color: white;")
        self.lbl_char_name.setAlignment(Qt.AlignCenter)
        detail_layout.addWidget(self.lbl_char_name)

        # 👇 新增：中间空出来的缩放调节区域
        scale_layout = QHBoxLayout()
        scale_layout.addWidget(QLabel("模型缩放比例:"))
        self.spin_scale = QDoubleSpinBox()
        self.spin_scale.setRange(0.1, 2.0)
        self.spin_scale.setSingleStep(0.05)
        self.spin_scale.setEnabled(False)
        scale_layout.addWidget(self.spin_scale)

        self.btn_save_scale = QPushButton(i18n.t("btn_save_scale"))
        self.btn_save_scale.clicked.connect(self.save_scale)
        self.btn_save_scale.setEnabled(False)
        scale_layout.addWidget(self.btn_save_scale)

        scale_container = QWidget()
        scale_container.setLayout(scale_layout)
        detail_layout.addWidget(scale_container)

        # 👇 新增：查看动作与语音
        self.btn_view_details = QPushButton(i18n.t("btn_details"))
        self.btn_view_details.clicked.connect(self.show_details)
        self.btn_view_details.setEnabled(False)
        detail_layout.addWidget(self.btn_view_details)

        self.btn_fetch_all_lore = QPushButton(i18n.t("btn_fetch_all_lore"))
        self.btn_fetch_all_lore.clicked.connect(self.fetch_all_lore)
        detail_layout.addWidget(self.btn_fetch_all_lore)

        self.btn_fetch_all_voice = QPushButton(i18n.t("btn_fetch_all_voice"))
        self.btn_fetch_all_voice.clicked.connect(self.fetch_all_voice)
        detail_layout.addWidget(self.btn_fetch_all_voice)

        self.btn_fetch_all_udimo = QPushButton(i18n.t("btn_fetch_all_udimo"))
        self.btn_fetch_all_udimo.clicked.connect(self.fetch_all_udimo)
        detail_layout.addWidget(self.btn_fetch_all_udimo)

        self.btn_fetch_all_room = QPushButton(i18n.t("btn_fetch_all_room"))
        self.btn_fetch_all_room.clicked.connect(self.fetch_all_room)
        detail_layout.addWidget(self.btn_fetch_all_room)

        detail_layout.addStretch()

        # 底部按钮
        btn_layout = QHBoxLayout()
        self.btn_set_default = QPushButton(i18n.t("btn_set_default"))
        self.btn_set_default.clicked.connect(self.set_default_character)
        self.btn_set_default.setEnabled(False)

        self.btn_delete_char = QPushButton(i18n.t("btn_delete"))
        self.btn_delete_char.setStyleSheet("background-color: #8B0000; color: white;")
        self.btn_delete_char.clicked.connect(self.delete_character)
        self.btn_delete_char.setEnabled(False)

        btn_layout.addWidget(self.btn_set_default)
        btn_layout.addWidget(self.btn_delete_char)
        detail_layout.addLayout(btn_layout)

        layout.addLayout(detail_layout)
        self.tabs.addTab(self.tab_char, i18n.t("tab_characters"))

    def _read_default_character(self):
        """读取 setting.txt 第一行第 5 个字段（默认启动角色）。"""
        try:
            if os.path.exists(app_paths.setting_path()):
                with open(app_paths.setting_path(), 'r', encoding='utf-8') as f:
                    lines = f.readlines()
                if lines:
                    arg = lines[0].strip().split(',')
                    if len(arg) > 4:
                        return arg[4].strip()
        except Exception:
            pass
        return ""

    def _marked(self, name, default):
        if default and name == default:
            return f"{name}  {i18n.t('default_badge')}"
        return name

    def refresh_character_list(self):
        """按角色基准名分组；多皮肤角色折叠成二级菜单。"""
        previous = self._current_char_name() if hasattr(self, "list_chars") else ""
        default = self._read_default_character()
        self.list_chars.clear()
        if not os.path.exists(CHAR_DIR):
            return
        dirs = sorted(d for d in os.listdir(CHAR_DIR) if os.path.isdir(os.path.join(CHAR_DIR, d)))
        groups = {}
        for name in dirs:
            base = re.sub(r'(_\d+)?(_insight2)?$', '', name) or name
            groups.setdefault(base, []).append(name)

        for base in sorted(groups):
            members = groups[base]
            if len(members) == 1 and members[0] == base:
                item = QTreeWidgetItem([self._marked(base, default)])
                item.setData(0, Qt.UserRole, base)
                self.list_chars.addTopLevelItem(item)
                continue
            top = QTreeWidgetItem([base])
            top.setData(0, Qt.UserRole, "")
            for name in members:
                child = QTreeWidgetItem([self._marked(name, default)])
                child.setData(0, Qt.UserRole, name)
                top.addChild(child)
            top.setExpanded(False)
            self.list_chars.addTopLevelItem(top)

        if previous:
            self._select_char(previous)

    def _select_char(self, char_name):
        """在分组树里找到并选中指定角色（必要时展开父节点）。"""
        for index in range(self.list_chars.topLevelItemCount()):
            item = self.list_chars.topLevelItem(index)
            if item.data(0, Qt.UserRole) == char_name:
                self.list_chars.setCurrentItem(item)
                return
            for child_index in range(item.childCount()):
                child = item.child(child_index)
                if child.data(0, Qt.UserRole) == char_name:
                    item.setExpanded(True)
                    self.list_chars.setCurrentItem(child)
                    return

    def on_char_item_clicked(self, item, column):
        """点分组标题展开/收起；点具体皮肤才选中。"""
        if item is not None and item.childCount() and item.data(0, Qt.UserRole) == "":
            item.setExpanded(not item.isExpanded())

    def _current_char_name(self):
        item = self.list_chars.currentItem()
        if item is None:
            return ""
        return item.data(0, Qt.UserRole) or ""

    def on_char_selected(self, current, previous):
        if not current: return
        char_name = current.data(0, Qt.UserRole) or ""
        if not char_name:
            return
        default = self._read_default_character()
        self.lbl_char_name.setText(char_name + ("　" + i18n.t("default_badge") if char_name == default else ""))

        # 启用按钮
        self.btn_set_default.setEnabled(True)
        self.btn_delete_char.setEnabled(True)
        self.spin_scale.setEnabled(True)
        self.btn_save_scale.setEnabled(True)
        self.btn_view_details.setEnabled(True)

        # 加载头像
        icon_path = os.path.join(CHAR_DIR, char_name, "headicon.webp")
        if os.path.exists(icon_path):
            pixmap = QPixmap(icon_path)
            self.lbl_avatar.setPixmap(pixmap.scaled(150, 150, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.lbl_avatar.setText("无头像")
            self.lbl_avatar.setPixmap(QPixmap())

        # 加载缩放
        config_path = os.path.join(CHAR_DIR, char_name, "config.json")
        if os.path.exists(config_path):
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                    self.spin_scale.setValue(config.get("scale", 0.45))
            except Exception:
                pass

    def save_scale(self):
        char_name = self._current_char_name()
        if not char_name: return
        config_path = os.path.join(CHAR_DIR, char_name, "config.json")

        if os.path.exists(config_path):
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                config["scale"] = self.spin_scale.value()
                with open(config_path, 'w', encoding='utf-8') as f:
                    json.dump(config, f, indent=4, ensure_ascii=False)
                QMessageBox.information(self, "成功", f"{char_name} 的缩放已保存！\n重启桌宠后生效。")
            except Exception as e:
                QMessageBox.critical(self, "错误", f"保存失败: {e}")

    def _character_bases(self):
        """列出角色库中所有角色基准目录（去掉数字皮肤与 _insight2 后缀）。"""
        bases = set()
        if not os.path.isdir(CHAR_DIR):
            return []
        for name in os.listdir(CHAR_DIR):
            path = os.path.join(CHAR_DIR, name)
            if not os.path.isdir(path):
                continue
            base = re.sub(r'(_\d+)?(_insight2)?$', '', name)
            if base:
                bases.add(base)
        return sorted(bases)

    def fetch_all_lore(self):
        if getattr(self, "batch_job", None) and self.batch_job.isRunning():
            QMessageBox.information(self, "提示", "批量补全已经在进行中了。")
            return
        bases = [b for b in self._character_bases() if os.path.isdir(os.path.join(CHAR_DIR, b))]
        if not bases:
            QMessageBox.warning(self, "提示", "角色库里还没有角色。")
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("📚 批量补全角色故事")
        dialog.resize(640, 440)
        lay = QVBoxLayout(dialog)
        log = QPlainTextEdit()
        log.setReadOnly(True)
        lay.addWidget(log)
        row = QHBoxLayout()
        row.addStretch()
        btn_cancel = QPushButton(i18n.t("close") if False else i18n.t("cancel_fetch"))
        row.addWidget(btn_cancel)
        lay.addLayout(row)

        self.batch_dialog = dialog
        self.batch_log = log
        log.appendPlainText(f"准备补全 {len(bases)} 个角色的故事：{', '.join(bases)}")

        job = BatchLoreJob(bases, parent=self)
        self.batch_job = job
        job.log_line.connect(self.append_batch_log)
        job.done.connect(self.on_batch_lore_done)
        btn_cancel.clicked.connect(job.stop)
        dialog.finished.connect(lambda _result: job.stop())
        self.btn_fetch_all_lore.setEnabled(False)
        dialog.show()
        job.start()

    def append_batch_log(self, line):
        if getattr(self, "batch_log", None) is None:
            return
        self.batch_log.appendPlainText(line)
        try:
            bar = self.batch_log.verticalScrollBar()
            bar.setValue(bar.maximum())
        except Exception:
            pass

    def on_batch_lore_done(self, ok, fail):
        self.btn_fetch_all_lore.setEnabled(True)
        self.append_batch_log(f"\n批量补全结束：成功 {ok} 个，失败 {fail} 个。")
        self.refresh_character_list()

    def fetch_all_voice(self):
        if getattr(self, "batch_voice_job", None) and self.batch_voice_job.isRunning():
            QMessageBox.information(self, "提示", "批量补齐语音已经在进行中了。")
            return
        bases = [b for b in self._character_bases() if os.path.isdir(os.path.join(CHAR_DIR, b))]
        if not bases:
            QMessageBox.warning(self, "提示", "角色库里还没有角色。")
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("🌐 批量补齐双语语音")
        dialog.resize(640, 440)
        lay = QVBoxLayout(dialog)
        log = QPlainTextEdit()
        log.setReadOnly(True)
        lay.addWidget(log)
        row = QHBoxLayout()
        row.addStretch()
        btn_cancel = QPushButton(i18n.t("close") if False else i18n.t("cancel_fetch"))
        row.addWidget(btn_cancel)
        lay.addLayout(row)

        self.batch_log = log
        log.appendPlainText(f"准备为 {len(bases)} 个角色补齐中英语音：{', '.join(bases)}")

        job = BatchVoiceJob(bases, parent=self)
        self.batch_voice_job = job
        job.log_line.connect(self.append_batch_log)
        job.done.connect(lambda ok, fail: self.append_batch_log(f"\n语音补齐结束：成功 {ok} 个，失败 {fail} 个。"))
        btn_cancel.clicked.connect(job.stop)
        dialog.finished.connect(lambda _result: job.stop())
        self.btn_fetch_all_voice.setEnabled(False)
        job.done.connect(lambda *_: self.btn_fetch_all_voice.setEnabled(True))
        dialog.show()
        job.start()

    def fetch_all_udimo(self):
        if getattr(self, "batch_udimo_job", None) and self.batch_udimo_job.isRunning():
            QMessageBox.information(self, "提示", "批量补充尤提姆已经在进行中了。")
            return
        bases = [b for b in self._character_bases() if os.path.isdir(os.path.join(CHAR_DIR, b))]
        if not bases:
            QMessageBox.warning(self, "提示", "角色库里还没有角色。")
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("🐾 批量补充尤提姆模型")
        dialog.resize(640, 440)
        lay = QVBoxLayout(dialog)
        log = QPlainTextEdit()
        log.setReadOnly(True)
        lay.addWidget(log)
        row = QHBoxLayout()
        row.addStretch()
        btn_cancel = QPushButton(i18n.t("cancel_fetch"))
        row.addWidget(btn_cancel)
        lay.addLayout(row)

        self.batch_log = log
        log.appendPlainText(f"准备为 {len(bases)} 个角色补充尤提姆模型：{', '.join(bases)}")

        job = BatchUdimoJob(bases, parent=self)
        self.batch_udimo_job = job
        job.log_line.connect(self.append_batch_log)
        job.done.connect(lambda ok, fail: self.append_batch_log(f"\n尤提姆补充结束：成功 {ok} 个，失败 {fail} 个。"))
        btn_cancel.clicked.connect(job.stop)
        dialog.finished.connect(lambda _result: job.stop())
        self.btn_fetch_all_udimo.setEnabled(False)
        job.done.connect(lambda *_: self.btn_fetch_all_udimo.setEnabled(True))
        dialog.show()
        job.start()

    def fetch_all_room(self):
        if getattr(self, "batch_room_job", None) and self.batch_room_job.isRunning():
            QMessageBox.information(self, "提示", "批量补充荒原模型已经在进行中了。")
            return
        bases = [b for b in self._character_bases() if os.path.isdir(os.path.join(CHAR_DIR, b))]
        if not bases:
            QMessageBox.warning(self, "提示", "角色库里还没有角色。")
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("🌿 批量补充荒原模型")
        dialog.resize(640, 440)
        lay = QVBoxLayout(dialog)
        log = QPlainTextEdit()
        log.setReadOnly(True)
        lay.addWidget(log)
        row = QHBoxLayout()
        row.addStretch()
        btn_cancel = QPushButton(i18n.t("cancel_fetch"))
        row.addWidget(btn_cancel)
        lay.addLayout(row)

        self.batch_log = log
        log.appendPlainText(f"准备为 {len(bases)} 个角色补充荒原模型：{', '.join(bases)}")

        job = BatchRoomJob(bases, parent=self)
        self.batch_room_job = job
        job.log_line.connect(self.append_batch_log)
        job.done.connect(lambda ok, fail: self.append_batch_log(f"\n荒原模型补充结束：成功 {ok} 个，失败 {fail} 个。"))
        btn_cancel.clicked.connect(job.stop)
        dialog.finished.connect(lambda _result: job.stop())
        self.btn_fetch_all_room.setEnabled(False)
        job.done.connect(lambda *_: self.btn_fetch_all_room.setEnabled(True))
        dialog.show()
        job.start()

    def show_details(self):
        char_name = self._current_char_name()
        if not char_name: return
        dialog = DetailDialog(char_name, self)
        dialog.exec()

    def set_default_character(self):
        char_name = self._current_char_name()
        if not char_name: return

        url_line = ""
        api_key = ""
        if os.path.exists(app_paths.setting_path()):
            with open(app_paths.setting_path(), 'r', encoding='utf-8') as f:
                lines = f.readlines()
                if len(lines) > 1: url_line = lines[1].strip()
                if len(lines) > 2: api_key = lines[2].strip()  # 👈 取出
                arg = lines[0].strip().split(',') if lines else []
        else:
            arg = []

        # 补齐参数并替换第5个
        while len(arg) < 4: arg.append("30")
        if len(arg) >= 5:
            arg[4] = char_name
        else:
            arg.append(char_name)
        while len(arg) < 7:
            # 如果老版本只有 5 个参数，补上默认的宽高
            arg.append("200" if len(arg) == 5 else "320")

        arg[4] = char_name  # 替换角色名
        with open(app_paths.setting_path(), 'w', encoding='utf-8') as f:
            f.write(f"{','.join(arg)}\n{url_line}\n{api_key}\n") # 👈 写入三行

        self.refresh_character_list()
        self._select_char(char_name)
        self.on_char_selected(self.list_chars.currentItem(), None)
        QMessageBox.information(self, i18n.t("success"),
                                i18n.t("default_set", name=char_name) if i18n.has("default_set")
                                else f"已将 {char_name} 设为默认角色。\n重启桌宠后生效！")
    def _clear_default_character(self):
        """默认角色被删除时清空 setting.txt 第 5 字段，避免桌宠启动找不到角色。"""
        try:
            if not os.path.exists(app_paths.setting_path()):
                return
            with open(app_paths.setting_path(), 'r', encoding='utf-8') as f:
                lines = f.readlines()
            if not lines:
                return
            arg = lines[0].strip().split(',')
            if len(arg) > 4:
                arg[4] = ""
            url_line = lines[1].strip() if len(lines) > 1 else ""
            api_key = lines[2].strip() if len(lines) > 2 else ""
            with open(app_paths.setting_path(), 'w', encoding='utf-8') as f:
                f.write(f"{','.join(arg)}\n{url_line}\n{api_key}\n")
        except Exception:
            pass

    def _skin_dirs_for(self, base):
        if not os.path.isdir(CHAR_DIR) or not base:
            return []
        pattern = re.compile(r"^" + re.escape(base) + r"(_\d+)?(_insight2)?$")
        return sorted(name for name in os.listdir(CHAR_DIR)
                      if os.path.isdir(os.path.join(CHAR_DIR, name)) and pattern.match(name))

    def delete_character(self):
        char_name = self._current_char_name()
        if not char_name:
            return
        base = re.sub(r"(_\d+)?(_insight2)?$", "", char_name) or char_name
        skins = self._skin_dirs_for(base) or [char_name]

        box = QMessageBox(self)
        box.setWindowTitle(i18n.t("delete_title"))
        box.setText(i18n.t("delete_confirm_all", name=base, n=len(skins)))
        box.setDetailedText("\n".join(skins))
        btn_all = box.addButton(i18n.t("delete_all_skins"), QMessageBox.AcceptRole)
        btn_one = box.addButton(i18n.t("delete_one_skin"), QMessageBox.ActionRole)
        box.addButton(QMessageBox.Cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked not in (btn_all, btn_one):
            return

        targets = skins if clicked is btn_all else [char_name]
        default_name = self._read_default_character()
        removed = 0
        for name in targets:
            try:
                shutil.rmtree(os.path.join(CHAR_DIR, name))
                removed += 1
                if default_name == name:
                    self._clear_default_character()
            except Exception as e:
                QMessageBox.critical(self, i18n.t("error"), f"{name}: {e}")

        self.refresh_character_list()
        self.lbl_avatar.clear()
        self.lbl_char_name.setText(i18n.t("no_characters"))
        self.spin_scale.setEnabled(False)
        self.btn_save_scale.setEnabled(False)
        self.btn_view_details.setEnabled(False)
        self.btn_set_default.setEnabled(False)
        self.btn_delete_char.setEnabled(False)
        QMessageBox.information(self, i18n.t("success"), i18n.t("delete_done", n=removed))

    # ================= 2. 偏好设置 =================
    def init_settings_tab(self):
        content = QWidget()
        layout = QVBoxLayout(content)
        group = QGroupBox(i18n.t("settings_run"))
        form_layout = QFormLayout()

        self.spin_sleep = QSpinBox()
        self.spin_sleep.setRange(10, 3600)
        self.spin_sleep.setSuffix(" 秒")
        form_layout.addRow(i18n.t("sleep_threshold") + ":", self.spin_sleep)

        self.spin_longpress = QSpinBox()
        self.spin_longpress.setRange(200, 2000)
        self.spin_longpress.setSuffix(" 毫秒")
        form_layout.addRow(i18n.t("long_press") + ":", self.spin_longpress)

        self.spin_chat = QSpinBox()
        self.spin_chat.setRange(5, 300)
        self.spin_chat.setSuffix(" 秒")
        form_layout.addRow(i18n.t("idle_chat") + ":", self.spin_chat)

        self.spin_action = QSpinBox()
        self.spin_action.setRange(5, 300)
        self.spin_action.setSuffix(" 秒")
        form_layout.addRow(i18n.t("action_interval") + ":", self.spin_action)

        # 自动走动积极性：off / low / normal / high
        self.combo_walk = QComboBox()
        self.combo_walk.addItem(i18n.t("walk_off"), "off")
        self.combo_walk.addItem(i18n.t("walk_low"), "low")
        self.combo_walk.addItem(i18n.t("walk_normal"), "normal")
        self.combo_walk.addItem(i18n.t("walk_high"), "high")
        form_layout.addRow(i18n.t("settings_walk") + ":", self.combo_walk)
        walk_hint = QLabel(i18n.t("walk_manual_hint"))
        walk_hint.setWordWrap(True)
        walk_hint.setStyleSheet("color: #888; font-size: 11px;")
        form_layout.addRow("", walk_hint)

        # 走动特效：dust（扬尘）/ star（星空），对应 index.html 的 GAIT_EFFECTS 注册表
        self.combo_walk_effect = QComboBox()
        self.combo_walk_effect.addItem(i18n.t("walk_effect_dust"), "dust")
        self.combo_walk_effect.addItem(i18n.t("walk_effect_star"), "star")
        form_layout.addRow(i18n.t("settings_walk_effect") + ":", self.combo_walk_effect)

        # 桌宠互聊：off / low / normal / high，同屏 ≥2 只时触发
        self.combo_cross_talk = QComboBox()
        self.combo_cross_talk.addItem(i18n.t("cross_talk_off"), "off")
        self.combo_cross_talk.addItem(i18n.t("cross_talk_low"), "low")
        self.combo_cross_talk.addItem(i18n.t("cross_talk_normal"), "normal")
        self.combo_cross_talk.addItem(i18n.t("cross_talk_high"), "high")
        form_layout.addRow(i18n.t("settings_cross_talk") + ":", self.combo_cross_talk)
        cross_talk_hint = QLabel(i18n.t("cross_talk_hint"))
        cross_talk_hint.setWordWrap(True)
        cross_talk_hint.setStyleSheet("color: #888; font-size: 11px;")
        form_layout.addRow("", cross_talk_hint)

        # 荒原动作形态：on / off（每个角色需已有 room 资源）
        self.combo_room_persona = QComboBox()
        self.combo_room_persona.addItem(i18n.t("room_persona_on"), "on")
        self.combo_room_persona.addItem(i18n.t("room_persona_off"), "off")
        form_layout.addRow(i18n.t("settings_room_persona") + ":", self.combo_room_persona)
        room_hint = QLabel(i18n.t("room_persona_hint"))
        room_hint.setWordWrap(True)
        room_hint.setStyleSheet("color: #888; font-size: 11px;")
        form_layout.addRow("", room_hint)

        # 👇 新增：窗口大小设置
        self.spin_width = QSpinBox()
        self.spin_width.setRange(100, 1000)
        self.spin_width.setSuffix(" px")
        form_layout.addRow(i18n.t("window_width") + ":", self.spin_width)

        self.spin_height = QSpinBox()
        self.spin_height.setRange(100, 1000)
        self.spin_height.setSuffix(" px")
        form_layout.addRow(i18n.t("window_height") + ":", self.spin_height)

        group.setLayout(form_layout)
        layout.addWidget(group)

        # ================= 语言设置 =================
        lang_group = QGroupBox(i18n.t("settings_language"))
        lang_form = QFormLayout()
        self.combo_ui_lang = QComboBox()
        self.combo_ui_lang.addItem(i18n.t("lang_zh"), "zh")
        self.combo_ui_lang.addItem(i18n.t("lang_en"), "en")
        lang_form.addRow(i18n.t("ui_lang"), self.combo_ui_lang)

        self.combo_voice_lang = QComboBox()
        self.combo_voice_lang.addItem(i18n.t("lang_zh"), "zh")
        self.combo_voice_lang.addItem(i18n.t("lang_en"), "en")
        lang_form.addRow(i18n.t("voice_lang"), self.combo_voice_lang)

        self.combo_subtitle_lang = QComboBox()
        self.combo_subtitle_lang.addItem(i18n.t("lang_zh"), "zh")
        self.combo_subtitle_lang.addItem(i18n.t("lang_en"), "en")
        self.combo_subtitle_lang.addItem(i18n.t("lang_both"), "both")
        lang_form.addRow(i18n.t("subtitle_lang"), self.combo_subtitle_lang)

        lang_group.setLayout(lang_form)
        layout.addWidget(lang_group)

        # ================= AI 对话设置 =================
        ai_group = QGroupBox(i18n.t("settings_ai"))
        ai_form = QFormLayout()

        self.combo_preset = QComboBox()
        for key, preset in AI_PRESETS.items():
            self.combo_preset.addItem(preset["label"], key)
        self.combo_preset.addItem("自定义接口", "custom")
        self.combo_preset.currentIndexChanged.connect(self.on_preset_changed)
        ai_form.addRow(i18n.t("ai_preset") + ":", self.combo_preset)

        self.input_ai_key = QLineEdit()
        self.input_ai_key.setEchoMode(QLineEdit.Password)
        self.input_ai_key.setPlaceholderText("形如 xxxxxxxx.xxxxxxxx")
        ai_form.addRow(i18n.t("ai_key") + ":", self.input_ai_key)

        self.input_base_url = QLineEdit()
        self.input_base_url.setPlaceholderText("https://api.z.ai/api/paas/v4")
        ai_form.addRow(i18n.t("ai_base_url") + ":", self.input_base_url)

        self.input_model = QLineEdit()
        self.input_model.setPlaceholderText("glm-4.5-flash")
        ai_form.addRow(i18n.t("ai_model") + ":", self.input_model)

        self.spin_history = QSpinBox()
        self.spin_history.setRange(1, 30)
        self.spin_history.setSuffix(" 轮")
        ai_form.addRow(i18n.t("ai_history") + ":", self.spin_history)

        self.check_stream = QCheckBox("流式输出（边想边说）")
        self.check_stream.setChecked(True)
        ai_form.addRow("", self.check_stream)

        ai_group.setLayout(ai_form)
        layout.addWidget(ai_group)

        lbl_data_dir = QLabel(i18n.t("data_dir_hint", path=app_paths.data_dir()))
        lbl_data_dir.setWordWrap(True)
        lbl_data_dir.setStyleSheet("color:#888; font-size:11px;")
        layout.addWidget(lbl_data_dir)

        ai_btn_layout = QHBoxLayout()
        self.btn_test_ai = QPushButton(i18n.t("btn_test_ai"))
        self.btn_test_ai.clicked.connect(self.test_ai_connection)
        ai_btn_layout.addWidget(self.btn_test_ai)
        layout.addLayout(ai_btn_layout)

        self.btn_rerun_oobe = QPushButton(i18n.t("btn_rerun_oobe"))
        self.btn_rerun_oobe.clicked.connect(self.rerun_oobe)
        layout.addWidget(self.btn_rerun_oobe)

        self.btn_save_settings = QPushButton(i18n.t("btn_save_settings"))
        self.btn_save_settings.setFixedHeight(40)
        self.btn_save_settings.clicked.connect(self.save_settings_from_ui)
        layout.addWidget(self.btn_save_settings)
        layout.addStretch()
        # 设置项较多，小屏幕窗口变矮时内容可能放不下：整体包一层滚动区
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(content)
        self.tab_settings = scroll
        self.tabs.addTab(self.tab_settings, i18n.t("tab_settings"))

    def rerun_oobe(self):
        wizard = OobeWizard(self)
        wizard.exec()
        self.app_config = i18n.load_app_config(DATA_DIR)
        self.load_settings_to_ui()
        self.refresh_character_list()

    def on_preset_changed(self, index):
        key = self.combo_preset.currentData()
        preset = AI_PRESETS.get(key)
        if preset:
            self.input_base_url.setText(preset["base_url"])
            self.input_model.setText(preset["model"])

    def test_ai_connection(self):
        cfg = {
            "base_url": self.input_base_url.text().strip(),
            "model": self.input_model.text().strip(),
            "api_key": self.input_ai_key.text().strip(),
        }
        if not (cfg["base_url"] and cfg["model"] and cfg["api_key"]):
            QMessageBox.warning(self, "提示", "请先填好接口地址、模型名称和 API Key。")
            return
        self.btn_test_ai.setEnabled(False)
        self.btn_test_ai.setText("⏳ 测试中...")
        self.ai_tester = AIConnectTester(cfg)
        self.ai_tester.result_ready.connect(self.on_ai_test_done)
        self.ai_tester.start()

    def on_ai_test_done(self, ok, message):
        self.btn_test_ai.setEnabled(True)
        self.btn_test_ai.setText(i18n.t("btn_test_ai"))
        (QMessageBox.information if ok else QMessageBox.warning)(self, "测试结果", message)

    def load_settings_to_ui(self):
        if not os.path.exists(app_paths.setting_path()): return
        with open(app_paths.setting_path(), 'r', encoding='utf-8') as f:
            lines = f.readlines()
            if lines:
                arg = lines[0].strip().split(',')
                try:
                    if len(arg) > 0: self.spin_sleep.setValue(int(arg[0]))
                    if len(arg) > 1: self.spin_longpress.setValue(int(arg[1]))
                    if len(arg) > 2: self.spin_chat.setValue(int(arg[2]))
                    if len(arg) > 3: self.spin_action.setValue(int(arg[3]))
                    # 👇 新增：加载宽高
                    if len(arg) > 5: self.spin_width.setValue(int(arg[5]))
                    if len(arg) > 6: self.spin_height.setValue(int(arg[6]))
                except Exception: pass

        # AI 配置（旧用户 Key 仍在 setting.txt 第三行）
        cfg = load_ai_config()
        if not cfg.get("api_key") and os.path.exists(app_paths.setting_path()):
            try:
                with open(app_paths.setting_path(), 'r', encoding='utf-8') as f:
                    lines = f.readlines()
                if len(lines) > 2:
                    cfg["api_key"] = secretbox.decode(lines[2].strip())
            except Exception:
                pass

        self.combo_preset.blockSignals(True)
        index = self.combo_preset.findData(cfg.get("preset"))
        if index >= 0:
            self.combo_preset.setCurrentIndex(index)
        self.combo_preset.blockSignals(False)
        raw_ai = app_paths.read_json(app_paths.ai_config_path(), {}) or {}
        stored_key = raw_ai.get("api_key") if isinstance(raw_ai, dict) else ""
        if stored_key and secretbox.is_encrypted(stored_key) and not cfg.get("api_key"):
            self.input_ai_key.setPlaceholderText(i18n.t("key_decrypt_failed"))
        else:
            self.input_ai_key.setPlaceholderText(i18n.t("ai_key_placeholder") if i18n.has("ai_key_placeholder") else "")
        self.input_ai_key.setText(cfg.get("api_key") or "")
        self.input_base_url.setText(cfg.get("base_url") or "")
        self.input_model.setText(cfg.get("model") or "")
        self.spin_history.setValue(max(1, int(cfg.get("history_turns", 8))))
        self.check_stream.setChecked(bool(cfg.get("stream", True)))

        app = i18n.load_app_config(DATA_DIR)
        combo_defaults = {"walk_activity": "normal", "walk_effect": "dust",
                          "cross_talk": "low", "room_persona": "on"}
        for combo, key in ((self.combo_ui_lang, "ui_lang"),
                           (self.combo_voice_lang, "voice_lang"),
                           (self.combo_subtitle_lang, "subtitle_lang"),
                           (self.combo_walk, "walk_activity"),
                           (self.combo_walk_effect, "walk_effect"),
                           (self.combo_cross_talk, "cross_talk"),
                           (self.combo_room_persona, "room_persona")):
            index = combo.findData(app.get(key) or combo_defaults.get(key, "zh"))
            if index >= 0:
                combo.setCurrentIndex(index)

    def save_settings_from_ui(self):
        default_char = ""
        url_line = "https://uttu.merui.net/profiles/regulus/"
        api_key = ""  # 👈 新增

        if os.path.exists(app_paths.setting_path()):
            with open(app_paths.setting_path(), 'r', encoding='utf-8') as f:
                lines = f.readlines()
                if len(lines) > 0:
                    arg = lines[0].strip().split(',')
                    if len(arg) > 4: default_char = arg[4]
                if len(lines) > 1:
                    url_line = lines[1].strip()
                if len(lines) > 2:
                    api_key = lines[2].strip()  # 👈 取出第三行

        w = str(self.spin_width.value())
        h = str(self.spin_height.value())
        new_args = [str(self.spin_sleep.value()), str(self.spin_longpress.value()),
                    str(self.spin_chat.value()), str(self.spin_action.value()),
                    default_char, w, h]
        line1 = ','.join(new_args)

        ai_cfg = {
            "preset": self.combo_preset.currentData(),
            "base_url": self.input_base_url.text().strip(),
            "model": self.input_model.text().strip(),
            "api_key": self.input_ai_key.text().strip(),
            "temperature": 0.6,
            "max_tokens": 1024,
            "history_turns": self.spin_history.value(),
            "stream": self.check_stream.isChecked(),
        }
        if not save_ai_config(ai_cfg):
            QMessageBox.critical(self, i18n.t("error"), i18n.t("key_save_failed"))
            return
        app_cfg = i18n.load_app_config(DATA_DIR)
        app_cfg.update({
            "ui_lang": self.combo_ui_lang.currentData() or "zh",
            "voice_lang": self.combo_voice_lang.currentData() or "zh",
            "subtitle_lang": self.combo_subtitle_lang.currentData() or "zh",
            "walk_activity": self.combo_walk.currentData() or "normal",
            "walk_effect": self.combo_walk_effect.currentData() or "dust",
            "cross_talk": self.combo_cross_talk.currentData() or "low",
            "room_persona": self.combo_room_persona.currentData() or "on",
        })
        i18n.save_app_config(DATA_DIR, app_cfg)
        api_key = ""
        if ai_cfg["api_key"]:
            try:
                api_key = secretbox.protect(ai_cfg["api_key"])
            except Exception as exc:
                print(f"⚠️ API Key 加密失败: {exc}")
                api_key = ""

        with open(app_paths.setting_path(), 'w', encoding='utf-8') as f:
            f.write(f"{line1}\n{url_line}\n{api_key}\n")  # 👈 写入三行
        QMessageBox.information(self, i18n.t("success"), i18n.t("settings_saved"))
    # ================= 3. 安装向导 =================
    def init_installer_tab(self):
        self.tab_installer = QWidget()
        layout = QVBoxLayout(self.tab_installer)

        form_layout = QFormLayout()
        self.input_url = QLineEdit()
        self.input_url.setPlaceholderText(i18n.t("installer_placeholder"))
        self.input_url.returnPressed.connect(self.add_target_clicked)
        form_layout.addRow(i18n.t("installer_url") + ":", self.input_url)
        layout.addLayout(form_layout)

        add_row = QHBoxLayout()
        self.btn_add_queue = QPushButton(i18n.t("installer_add"))
        self.btn_add_queue.clicked.connect(self.add_target_clicked)
        self.btn_add_checked = QPushButton(i18n.t("installer_add_checked"))
        self.btn_add_checked.clicked.connect(self.add_checked_to_queue)
        add_row.addWidget(self.btn_add_queue)
        add_row.addWidget(self.btn_add_checked)
        add_row.addStretch()
        layout.addLayout(add_row)

        hint = QLabel(i18n.t("installer_hint"))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #aaa;")
        layout.addWidget(hint)

        layout.addWidget(QLabel(i18n.t("installer_catalog")))
        search_row = QHBoxLayout()
        self.input_search = QLineEdit()
        self.input_search.setPlaceholderText(i18n.t("installer_search"))
        self.input_search.textChanged.connect(self._filter_catalog)
        self.btn_refresh_catalog = QPushButton(i18n.t("installer_refresh"))
        self.btn_refresh_catalog.clicked.connect(self.refresh_catalog)
        search_row.addWidget(self.input_search, 1)
        search_row.addWidget(self.btn_refresh_catalog)
        layout.addLayout(search_row)

        self.list_catalog = QListWidget()
        self.list_catalog.setMaximumHeight(190)
        self.list_catalog.itemDoubleClicked.connect(
            lambda item, _col: self.add_to_queue(item.data(Qt.UserRole)))
        layout.addWidget(self.list_catalog)

        layout.addWidget(QLabel(i18n.t("installer_queue")))
        self.list_queue = QListWidget()
        self.list_queue.setMaximumHeight(85)
        layout.addWidget(self.list_queue)
        queue_row = QHBoxLayout()
        self.btn_remove_queue = QPushButton(i18n.t("installer_remove"))
        self.btn_remove_queue.clicked.connect(self.remove_queue_selected)
        self.btn_clear_queue = QPushButton(i18n.t("installer_clear"))
        self.btn_clear_queue.clicked.connect(self.list_queue.clear)
        queue_row.addWidget(self.btn_remove_queue)
        queue_row.addWidget(self.btn_clear_queue)
        queue_row.addStretch()
        layout.addLayout(queue_row)

        action_row = QHBoxLayout()
        self.btn_batch_install = QPushButton(i18n.t("installer_start_batch"))
        self.btn_batch_install.setFixedHeight(40)
        self.btn_batch_install.setStyleSheet("background-color: #005A9E; color: white; font-weight: bold;")
        self.btn_batch_install.clicked.connect(self.start_batch_install)
        self.btn_stop_install = QPushButton(i18n.t("installer_stop"))
        self.btn_stop_install.setEnabled(False)
        self.btn_stop_install.clicked.connect(self.stop_batch_install)
        action_row.addWidget(self.btn_batch_install, 1)
        action_row.addWidget(self.btn_stop_install)
        layout.addLayout(action_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setRange(0, 100)
        self.progress_bar.setValue(0)
        self.progress_bar.setTextVisible(True)
        layout.addWidget(self.progress_bar)
        self.lbl_progress = QLabel("")
        self.lbl_progress.setStyleSheet("color: #aaa;")
        layout.addWidget(self.lbl_progress)

        self.log_output = QTextEdit()
        self.log_output.setReadOnly(True)
        self.log_output.setStyleSheet("background-color: #1e1e1e; color: #00FF00; font-family: Consolas;")
        layout.addWidget(self.log_output)

        self.tabs.addTab(self.tab_installer, i18n.t("tab_installer"))
        self.catalog_items = []
        self.list_job = None
        self.batch_job = None
        QTimer.singleShot(400, self.refresh_catalog)

    # ---------------- 角色列表 ----------------
    def refresh_catalog(self):
        if self.list_job and self.list_job.isRunning():
            return
        self.btn_refresh_catalog.setEnabled(False)
        self.btn_refresh_catalog.setText(i18n.t("installer_loading"))
        self.list_job = ListJob(parent=self)
        self.list_job.log_line.connect(self.append_install_log)
        self.list_job.done.connect(self.on_catalog_loaded)
        self.list_job.start()

    def on_catalog_loaded(self, items):
        self.btn_refresh_catalog.setEnabled(True)
        self.btn_refresh_catalog.setText(i18n.t("installer_refresh"))
        self.catalog_items = items or []
        self._filter_catalog()

    def _filter_catalog(self, *_args):
        query = (getattr(self, "input_search", None).text() if getattr(self, "input_search", None) else "").strip().lower()
        self.list_catalog.clear()
        for entry in self.catalog_items or []:
            slug = entry.get("slug") or ""
            haystack = f"{entry.get('name_zh') or ''} {entry.get('name_en') or ''} {slug}".lower()
            if query and query not in haystack:
                continue
            installed = os.path.isdir(os.path.join(CHAR_DIR, slug)) or any(
                name.startswith(slug + "_") for name in
                (os.listdir(CHAR_DIR) if os.path.isdir(CHAR_DIR) else []))
            label = f"{'✅ ' if installed else ''}{entry.get('name_zh') or slug} · {slug}"
            if entry.get("name_en") and entry.get("name_en") != entry.get("name_zh"):
                label += f"  ({entry['name_en']})"
            item = QListWidgetItem(label)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Unchecked)
            item.setData(Qt.UserRole, normalize_target(slug))
            item.setToolTip(i18n.t("installer_installed") if installed else slug)
            self.list_catalog.addItem(item)

    # ---------------- 队列 ----------------
    def add_target_clicked(self):
        url = normalize_target(self.input_url.text())
        if not url:
            QMessageBox.warning(self, i18n.t("warning"), i18n.t("installer_invalid"))
            return
        self.add_to_queue(url)
        self.input_url.clear()

    def add_checked_to_queue(self):
        count = 0
        for row in range(self.list_catalog.count()):
            item = self.list_catalog.item(row)
            if item.checkState() == Qt.Checked:
                self.add_to_queue(item.data(Qt.UserRole))
                count += 1
        if count == 0:
            QMessageBox.information(self, i18n.t("notice"), i18n.t("installer_none_checked"))

    def add_to_queue(self, url):
        url = normalize_target(url)
        if not url:
            return
        for row in range(self.list_queue.count()):
            if self.list_queue.item(row).data(Qt.UserRole) == url:
                return
        slug = url.rstrip("/").split("/")[-1]
        item = QListWidgetItem(slug)
        item.setData(Qt.UserRole, url)
        self.list_queue.addItem(item)

    def remove_queue_selected(self):
        for item in self.list_queue.selectedItems():
            self.list_queue.takeItem(self.list_queue.row(item))

    def _queue_targets(self):
        return [self.list_queue.item(row).data(Qt.UserRole)
                for row in range(self.list_queue.count())]

    def _checked_targets(self):
        return [self.list_catalog.item(row).data(Qt.UserRole)
                for row in range(self.list_catalog.count())
                if self.list_catalog.item(row).checkState() == Qt.Checked]

    # ---------------- 批量安装 ----------------
    def start_batch_install(self):
        targets = self._queue_targets()
        if not targets:
            targets = self._checked_targets()
        if not targets:
            QMessageBox.warning(self, i18n.t("warning"), i18n.t("installer_empty_queue"))
            return
        if self.batch_job and self.batch_job.isRunning():
            return
        self.log_output.clear()
        self.log_output.append(i18n.t("installer_batch_start", n=len(targets)) + "\n")
        self.progress_bar.setValue(0)
        self.lbl_progress.setText(i18n.t("installer_preparing"))
        self.btn_batch_install.setEnabled(False)
        self.btn_stop_install.setEnabled(True)

        self.batch_job = BatchInstallJob(targets, force=False, parent=self)
        self.batch_job.log_line.connect(self.append_install_log)
        self.batch_job.progress.connect(self.on_batch_progress)
        self.batch_job.done.connect(self.on_batch_done)
        self.batch_job.start()

    def stop_batch_install(self):
        if self.batch_job and self.batch_job.isRunning():
            self.batch_job.stop()
            self.btn_stop_install.setEnabled(False)
            self.lbl_progress.setText(i18n.t("installer_stopping"))
            self.log_output.append("\n" + i18n.t("installer_stopping") + "\n")

    def on_batch_progress(self, value, label):
        self.progress_bar.setValue(value)
        if label:
            self.lbl_progress.setText(f"{label}（{value}%）")

    def on_batch_done(self, ok, bad):
        self.btn_batch_install.setEnabled(True)
        self.btn_stop_install.setEnabled(False)
        if ok and not bad:
            self.progress_bar.setValue(100)
            self.lbl_progress.setText(i18n.t("installer_batch_done", ok=ok, bad=bad))
        else:
            self.lbl_progress.setText(i18n.t("installer_batch_done", ok=ok, bad=bad))
        self.log_output.append("\n" + i18n.t("installer_batch_done", ok=ok, bad=bad))
        self.refresh_character_list()

    def append_install_log(self, line):
        self.log_output.append(line)
        try:
            bar = self.log_output.verticalScrollBar()
            bar.setValue(bar.maximum())
        except Exception:
            pass

    # ================= 启动桌宠 =================
    def launch_pet(self):
        self.btn_launch.setEnabled(False)
        self.btn_launch.setText("⏳ 桌宠正在运行中...")
        self.pet_process = QProcess()
        self.pet_process.finished.connect(self.on_pet_closed)
        self.pet_process.errorOccurred.connect(self.on_pet_error)
        # 🎯 修改：如果是 exe 运行，直接启动自己；如果是源码，启动 python main.py
        if getattr(sys, 'frozen', False):
            self.pet_process.start(sys.executable, ["--run-pet"])
        else:
            self.pet_process.start(sys.executable, [os.path.join(BASE_DIR, "main.py")])

    def on_pet_closed(self):
        self.btn_launch.setEnabled(True)
        self.btn_launch.setText(i18n.t("panel_launch"))
        # 🎯 新增：如果桌宠被关了（无论是托盘退出还是崩溃），自动把面板弹出来
        if not self.isVisible():
            self.showNormal()
            self.raise_()
            self.activateWindow()
            QMessageBox.warning(self, "提示", "桌宠已退出。")

    def on_pet_error(self, error):
        """桌宠进程发生崩溃时触发"""
        print(f"桌宠进程发生错误: {error}")
if __name__ == '__main__':
    if "--cleanup-uninstall" in sys.argv:
        import uninstall_cleanup

        version_arg = APP_VERSION
        if "--version" in sys.argv:
            try:
                version_arg = sys.argv[sys.argv.index("--version") + 1]
            except Exception:
                pass
        dry_run = "--dry-run" in sys.argv
        log_lines = []
        deleted = uninstall_cleanup.clean_uninstall_entries(
            version=version_arg,
            dry_run=dry_run,
            log=lambda msg: (log_lines.append(msg), print(msg)),
        )
        try:
            uninstall_cleanup._log_line(f"[{version_arg}] finished, deleted={deleted}, dry_run={dry_run}")
        except Exception:
            pass
        sys.exit(0)

    if len(sys.argv) > 1 and sys.argv[1] == "--run-pet":
        import main

        main.start_pet()
        sys.exit(0)

    elif len(sys.argv) > 1 and sys.argv[1] == "--run-spider":
        import spider

        spider.main(sys.argv[2:])
        sys.exit(0)

    elif len(sys.argv) > 1 and sys.argv[1] == "--oobe":
        app = QApplication(sys.argv)
        app.setQuitOnLastWindowClosed(False)
        wizard = OobeWizard()
        wizard.exec()
        window = PanelWindow()
        window.show()
        sys.exit(app.exec())

    # 正常启动面板
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    if needs_oobe():
        wizard = OobeWizard()
        wizard.exec()
    window = PanelWindow()
    window.show()
    sys.exit(app.exec())