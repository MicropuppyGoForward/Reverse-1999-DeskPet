import sys
import os

def get_base_dir():
    """获取程序所在的绝对根目录（兼容打包和源码运行）"""
    if getattr(sys, 'frozen', False):
        return os.path.dirname(sys.executable)
    else:
        return os.path.dirname(os.path.abspath(__file__))

BASE_DIR = get_base_dir()
os.chdir(BASE_DIR) # 锁定工作目录

# 🎯 修复 1：拦截无控制台模式下的 print 编码崩溃
class SafeStream:
    def __init__(self, original_stream):
        self.original_stream = original_stream
    def write(self, text):
        if self.original_stream:
            try:
                # 强行把 emoji 转换成 GBK 能识别的字符，把 emoji 过滤掉
                safe_text = text.encode('gbk', errors='ignore').decode('gbk')
                self.original_stream.write(safe_text)
            except Exception:
                pass
    def flush(self):
        if self.original_stream:
            try: self.original_stream.flush()
            except Exception: pass

sys.stdout = SafeStream(sys.stdout)
sys.stderr = SafeStream(sys.stderr)

# WebGL 兜底：新版 Chromium 默认禁止软件 WebGL，全新虚拟机（无 GPU 驱动）会渲染失败。
# 这里允许 SwiftShader 软件渲染；如仍失败，可设环境变量 REVERSE1999_FORCE_SOFTWARE_GL=1 强制走软件 ANGLE。
def _setup_webgl_flags():
    try:
        existing = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
    except Exception:
        existing = ""
    wanted = ["--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"]
    if os.environ.get("REVERSE1999_FORCE_SOFTWARE_GL") == "1":
        wanted += ["--use-angle=swiftshader", "--disable-gpu-sandbox"]
    parts = existing.split()
    for flag in wanted:
        if flag not in parts:
            parts.append(flag)
    os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(parts).strip()

_setup_webgl_flags()

import threading,requests
import http.server
import socketserver
import re
import random
import json
import shutil
import time
import pygame
import app_paths
import persona
import i18n
import crosstalk
import secretbox
from datetime import datetime
from PySide6.QtCore import Qt, QUrl, QPoint, QTimer, Signal, QThread
from PySide6.QtGui import QColor, QAction, QIcon, QRegion
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtNetwork import QLocalSocket
from PySide6.QtWidgets import (QApplication, QMainWindow, QMenu, QWidget, QVBoxLayout,
                               QSystemTrayIcon, QStyle, QInputDialog, QDialog, QLineEdit, QPushButton)

PORT = 8000
SLEEP_THRESHOLD, LONG_PRESS_MS, IDLE_CHAT_INTERVAL, ACTION_INTERVAL, DEFAULT_CHAR = 120, 500, 45, 30, ""
WINDOW_WIDTH, WINDOW_HEIGHT = 200, 320 # 👈 新增：默认大小兜底
# 同屏角色总数上限（主宠 + 伙伴）：软渲染下每只都是一个 WebGL 上下文，防止内存溢出
MAX_PETS = 3
AI_API_KEY = ""

# 自动走动积极性：{level: (最短间隔秒, 最长间隔秒, 每次触发概率)}
WALK_PRESETS = {
    "low": (90, 180, 0.35),
    "normal": (35, 70, 0.55),
    "high": (12, 28, 0.80),
}
WALK_LEVELS = ("off", "low", "normal", "high")
# 走动特效 id（与 index.html 的 GAIT_EFFECTS 注册表对应；新增特效时同步 panel 下拉与 i18n）
WALK_EFFECTS = ("dust", "star")

# 语音优先级：数值越大越优先。低优先级永远不会盖掉高优先级；同级可以互相覆盖。
VOICE_PRIORITY = {
    # 闲聊垫底
    "default": 10, "morning": 10, "night": 10, "bond": 10, "idle_chat": 10,
    # 动作/状态类
    "sleep": 15,
    "born": 20,
    "freeze": 20,
    "victory": 25,
    # 打开技能面板时的战前语音
    "pre_battle": 30,
    # 技能选择
    "select_skill": 40, "select_unique": 40, "skill3": 40,
    # 受击反馈：可盖过选择/战前，但不会盖掉正在释放的技能
    "hit": 45,
    # 技能释放最高
    "skill1": 50, "skill2": 50, "unique": 50,
}
VOICE_PRIORITY_DEFAULT = 20

# 配置迁移到独立数据目录，并把明文 Key 升级为 DPAPI 密文
try:
    DATA_DIR = app_paths.ensure_ready()
except Exception as exc:
    DATA_DIR = BASE_DIR
    print(f"⚠️ 配置目录初始化失败，回退到程序目录: {exc}")

# ================= AI 对话配置（ai_config.json 优先，setting.txt 第 3 行兜底） =================
AI_PRESETS = {
    "bigmodel": {"base_url": "https://open.bigmodel.cn/api/paas/v4", "model": "glm-4-flash"},
    "zai": {"base_url": "https://api.z.ai/api/paas/v4", "model": "glm-4.5-flash"},
}
AI_DEFAULT_CONFIG = {
    "preset": "bigmodel",
    "base_url": AI_PRESETS["bigmodel"]["base_url"],
    "model": AI_PRESETS["bigmodel"]["model"],
    "api_key": "",
    "temperature": 0.8,
    "max_tokens": 1024,
    "history_turns": 8,
    "stream": True,
}

# 部分模型（deepseek flash 等）会先消耗推理额度，160 上限会让正文被截断
AI_MIN_MAX_TOKENS = 1024
AI_CROSS_TALK_MIN_TOKENS = 512


def ai_max_tokens(value, minimum=AI_MIN_MAX_TOKENS):
    try:
        tokens = int(value)
    except (TypeError, ValueError):
        tokens = 0
    return max(int(minimum), tokens)
AI_ERROR_TEXT = {
    "auth": "钥匙好像不太对…脑内的信号接不上。",
    "rate": "等一下，我这边有点忙不过来了。",
    "timeout": "信号卡住了，再说一遍好吗？",
    "network": "外面的雨太大了，听不清。",
    "empty": "嗯…我好像走神了。",
    "server": "远方的回音有点模糊，稍后再试。",
    "unknown": "信号不好...听不清呢。",
}


def load_ai_config():
    """读取 ai_config.json；缺字段时用默认值补齐，Key 自动解密。"""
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
            print(f"⚠️ 读取 ai_config.json 失败，使用默认 AI 配置: {e}")
    if cfg.get("api_key"):
        cfg["api_key"] = secretbox.decode(cfg["api_key"])
    return cfg


# 🎯 修复 2：如果 setting.txt 不存在，自动生成默认文件，防止闪退
setting_path = app_paths.setting_path()
try:
    if os.path.exists(setting_path):
        with open(setting_path, 'r', encoding='utf-8') as f:
            lines = f.readlines()
            if lines:
                arg = lines[0].strip().split(',')
                SLEEP_THRESHOLD = int(arg[0]) if len(arg) > 0 else 120
                LONG_PRESS_MS = int(arg[1]) if len(arg) > 1 else 500
                IDLE_CHAT_INTERVAL = int(arg[2]) if len(arg) > 2 else 45
                ACTION_INTERVAL = int(arg[3]) if len(arg) > 3 else 30
                DEFAULT_CHAR = arg[4].strip() if len(arg) > 4 else ""

                # 👇 新增：读取窗口大小
                if len(arg) > 5: WINDOW_WIDTH = int(arg[5])
                if len(arg) > 6: WINDOW_HEIGHT = int(arg[6])
                if len(lines) > 2:
                    AI_API_KEY = secretbox.decode(lines[2].strip())
    else:
        print("未找到 setting.txt，自动生成默认配置。")
        with open(setting_path, 'w', encoding='utf-8') as f:
            f.write("120,500,45,30,voyager,200,320\nhttps://uttu.merui.net/profiles/regulus/\n")
except Exception as e:
    print(f"读取 setting.txt 失败，使用默认配置: {e}")

# AI 配置放在 setting.txt 之后加载，这样旧用户第三行的 Key 依然有效
AI_CONFIG = load_ai_config()
if not AI_CONFIG.get("api_key"):
    AI_CONFIG["api_key"] = AI_API_KEY


WEB_ASSETS = ("index.html", "skill_ui.html", "spine-player.js")


def _bundle_root():
    """PyInstaller 单文件/单目录模式下的资源根目录。"""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return BASE_DIR


def ensure_web_assets():
    """确保网页资源在 exe 同级目录（HTTP 服务器以 BASE_DIR 为根）。

    打包后 PyInstaller 会把 datas 放进 _internal，这里在首次启动时复制到
    exe 同级目录；已经存在的文件不覆盖，方便用户自行修改。
    """
    src_root = _bundle_root()
    if os.path.abspath(src_root) == os.path.abspath(BASE_DIR):
        return
    for name in WEB_ASSETS:
        dst = os.path.join(BASE_DIR, name)
        if os.path.exists(dst):
            continue
        src = os.path.join(src_root, name)
        if os.path.exists(src):
            try:
                shutil.copy2(src, dst)
            except Exception as e:
                print(f"⚠️ 复制 {name} 失败: {e}")
    src_icons = os.path.join(src_root, "icons")
    dst_icons = os.path.join(BASE_DIR, "icons")
    if os.path.isdir(src_icons) and not os.path.isdir(dst_icons):
        try:
            shutil.copytree(src_icons, dst_icons)
        except Exception as e:
            print(f"⚠️ 复制 icons 失败: {e}")


class SafeHTTPRequestHandler(http.server.SimpleHTTPRequestHandler):
    # HTTP 只放行舞台静态资源；配置、userdata、vendor 等一律 404
    ALLOWED_FILES = {name.lower() for name in WEB_ASSETS}
    ALLOWED_DIRS = ("characters", "icons")

    def _allowed(self, target):
        try:
            real = os.path.realpath(target)
        except (OSError, ValueError):
            return False
        if not os.path.isfile(real):
            return False
        for name in self.ALLOWED_FILES:
            expected = os.path.realpath(os.path.join(self.directory, name))
            if os.path.normcase(real) == os.path.normcase(expected):
                return True
        for name in self.ALLOWED_DIRS:
            root = os.path.realpath(os.path.join(self.directory, name))
            try:
                rel = os.path.relpath(real, root)
            except ValueError:
                continue
            if rel != "." and not rel.startswith(".." + os.sep) and not os.path.isabs(rel):
                return True
        return False

    def send_head(self):
        if not self._allowed(super().translate_path(self.path)):
            self.send_error(404, "Not Found")
            return None
        return super().send_head()

    def log_message(self, format, *args):
        pass

    def end_headers(self):
        self.send_header('Cache-Control', 'no-store, no-cache, must-revalidate, max-age=0')
        self.send_header('Pragma', 'no-cache')
        self.send_header('Expires', '0')
        super().end_headers()

    def do_GET(self):
        try:
            super().do_GET()
        except Exception:
            self.send_error(500, "Internal Server Error")


class ThreadingHTTPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    """每个请求独立线程，避免某个卡住的连接阻塞整个桌宠页面加载。"""
    daemon_threads = True
    allow_reuse_address = True


def start_server():
    os.chdir(BASE_DIR) # 确保 HTTP 服务器在根目录启动
    # 仅回环：站点根目录含配置与素材，不能暴露到局域网
    with ThreadingHTTPServer(("127.0.0.1", PORT), SafeHTTPRequestHandler) as httpd:
        httpd.serve_forever()


# ================= 技能盘悬浮窗 =================
class SkillBoardWindow(QWidget):
    def __init__(self, parent):
        super().__init__()
        self.parent_pet = parent
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(420, 220)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.web_view = QWebEngineView(self)
        layout.addWidget(self.web_view)

        self.web_view.page().setBackgroundColor(Qt.transparent)
        self.web_view.page().settings().setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        self.web_view.titleChanged.connect(self.on_title_changed)
        self.web_view.load(QUrl(f"http://127.0.0.1:{PORT}/skill_ui.html"))
        self.web_view.loadFinished.connect(self.on_first_load_finished)
        self.is_loaded = False

    def on_first_load_finished(self, ok):
        if not ok:
            return
        self.is_loaded = True
        self.web_view.page().runJavaScript("""
            document.body.style.backgroundColor = 'transparent';
            document.body.style.padding = '0';
            document.body.style.alignItems = 'center';
            document.body.style.overflow = 'visible';
        """)
        pending = getattr(self, "_pending_payload", None)
        if pending:
            self._pending_payload = None
            self._render_payload(pending)

    def _max_width(self):
        """技能盘最大宽度：不超过屏幕的 62%，最多 1000px。"""
        screen = getattr(self.parent_pet, "screen", lambda: None)() or QApplication.primaryScreen()
        available = screen.availableGeometry().width() if screen else 1280
        return max(300, min(1000, int(available * 0.62)))

    def _payload_with_width(self, skills_data):
        data = dict(skills_data) if isinstance(skills_data, dict) else {"skills": skills_data or []}
        data["max_width"] = self._max_width()
        return data

    def _skill_ratios(self, skills):
        ratios = []
        for skill in skills or []:
            if skill.get("type") == "ultimate":
                ratios.append(194 / 314)
                continue
            level = min(3, max(1, skill.get("level") or skill.get("star") or 1))
            ratios.append({1: 168 / 236, 2: 180 / 260, 3: 176 / 260}[level])
        return ratios

    def _compute_board_size(self, skills):
        """按卡牌数量/星级算出悬浮窗尺寸；放不下时自动缩小卡牌并换行。"""
        max_width = self._max_width()
        count = len(skills or [])
        if count <= 0:
            return 240, 150

        gap, pad = 16, 24
        ratios = self._skill_ratios(skills)
        ratio_sum = max(sum(ratios), 0.1)
        single = (max_width - pad - gap * (count - 1)) / ratio_sum
        card_h = max(58.0, min(115.0, single))

        if single < 58:
            # 单行放不下：固定最大宽度，靠 CSS 换行
            board_w = max(200, max_width - 18)
            rows, used = 1, 0.0
            for ratio in ratios:
                card_w = ratio * card_h
                if used and used + gap + card_w > board_w:
                    rows += 1
                    used = card_w
                else:
                    used += (gap if used else 0) + card_w
            width = board_w + 16
            height = rows * card_h + max(0, rows - 1) * 14 + 5 + 6 + 29 + 16
        else:
            content = sum(ratios) * card_h + gap * (count - 1) + 16
            width = max(240, content)
            height = card_h + 56

        # 留 4px 余量，避免亚像素舍入导致网页里出现滚动条
        return min(int(width + 4.999), max_width), int(height + 4.999)

    def update_and_show(self, skills_data):
        payload = self._payload_with_width(skills_data)
        width, height = self._compute_board_size(payload.get("skills") or [])
        self.resize(width, height)
        self._place_window(width, height)
        self._render_payload(payload)
        self.show()
        self.raise_()
        self.activateWindow()
        self.show_time = time.time()

    def refresh(self, skills_data):
        payload = self._payload_with_width(skills_data)
        width, height = self._compute_board_size(payload.get("skills") or [])
        self.resize(width, height)
        if self.isVisible():
            self._place_window(width, height)
        self._render_payload(payload)

    def _render_payload(self, payload):
        if not self.is_loaded:
            self._pending_payload = payload
            return
        self.web_view.page().runJavaScript(f"window.renderSkills({json.dumps(payload)});")

    def _place_window(self, width, height):
        pet_geo = self.parent_pet.frameGeometry()
        screen = getattr(self.parent_pet, "screen", lambda: None)() or QApplication.primaryScreen()
        area = screen.availableGeometry() if screen else None
        target_x = pet_geo.center().x() - width // 2
        # 以“完整舞台”的顶边为准：桌宠收起时窗口只露底部，字幕会出现舞台上沿，
        # 若按当前窗口顶边摆放，技能盘会压在字幕上。
        pet_bottom = pet_geo.top() + pet_geo.height()
        visible = getattr(self.parent_pet, "visible_height", lambda: pet_geo.height())()
        stage_top = pet_bottom - visible
        target_y = stage_top - height - 4
        if area:
            # 屏幕上方空间不够时，改放到桌宠侧面，避免压住字幕
            if target_y < area.top() + 4:
                side_x = pet_geo.right() + 10
                if side_x + width > area.right() - 4:
                    side_x = pet_geo.left() - width - 10
                target_x = side_x
            target_x = max(area.left() + 4, min(target_x, area.right() - width - 4))
            target_y = max(area.top() + 4, min(target_y, area.bottom() - height - 4))
        else:
            target_y = max(10, target_y)
        self.move(target_x, target_y)

    def reposition(self):
        """可见区域变化后重新贴到桌宠可见区上方。"""
        if self.isVisible():
            self._place_window(self.width(), self.height())

    def flash_skill(self, skill_id, kind="cast"):
        """让对应技能卡播放释放反馈动画（cast / cast3 / ult）。"""
        if not self.is_loaded:
            return
        js = f"window.skillFeedback({json.dumps(skill_id)}, {json.dumps(kind)});"
        self.web_view.page().runJavaScript(js)

    def on_title_changed(self, title):
        if title.startswith("SKILL_HOVER:"):
            if hasattr(self, 'show_time') and (time.time() - self.show_time < 0.5): return
            parts = title.split(":")
            if len(parts) >= 2: self.parent_pet.play_select_voice(parts[1])
        elif title.startswith("SKILL_CLOSE"):
            self.hide()
        elif title.startswith("SKILL_SELECTED:"):
            parts = title.split(":")
            if len(parts) >= 2:
                self.parent_pet.execute_skill_from_board(parts[1])

    def hideEvent(self, event):
        super().hideEvent(event)
        pet = getattr(self, "parent_pet", None)
        if pet is not None:
            pet.set_skill_board_open(False)

    def mousePressEvent(self, event):
        event.accept()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape: self.hide()


class AIChatWorker(QThread):
    """处理 AI 网络请求的后台线程，支持 SSE 流式输出与取消。"""
    reply_received = Signal(str)   # 最终完整回复
    chunk_received = Signal(str)   # 流式增量（当前已累积的文本）
    failed = Signal(str)           # 失败原因：auth/rate/timeout/network/server/empty/unknown

    def __init__(self, messages, cfg):
        super().__init__()
        self.messages = messages
        self.cfg = dict(cfg or {})
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    @staticmethod
    def _describe_http(status, body=""):
        if status == 401:
            return "auth"
        if status == 429:
            return "rate"
        print(f"AI 接口返回 {status}: {(body or '')[:200]}")
        return "server"

    def _request_kwargs(self):
        base_url = (self.cfg.get("base_url") or AI_DEFAULT_CONFIG["base_url"]).rstrip("/")
        url = f"{base_url}/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.cfg.get('api_key') or AI_API_KEY}",
            "Content-Type": "application/json",
        }
        data = {
            "model": self.cfg.get("model") or AI_DEFAULT_CONFIG["model"],
            "messages": self.messages,
            "temperature": float(self.cfg.get("temperature", 0.8)),
            "max_tokens": int(self.cfg.get("max_tokens", 160)),
        }
        return url, headers, data

    def _run_stream(self, url, headers, data):
        data = dict(data, stream=True)
        text = ""
        finish = ""
        with requests.post(url, headers=headers, json=data, stream=True, timeout=(5, 30)) as resp:
            if resp.status_code != 200:
                self.failed.emit(self._describe_http(resp.status_code, resp.text))
                return None
            for raw in resp.iter_lines(decode_unicode=True):
                if self._cancelled:
                    return None
                if not raw:
                    continue
                line = raw.strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    break
                try:
                    chunk = json.loads(payload)
                except Exception:
                    continue
                choices = chunk.get("choices") or []
                choice = (choices[0] or {}) if choices else {}
                finish = choice.get("finish_reason") or finish
                delta = choice.get("delta") or {}
                piece = delta.get("content") or ""
                if piece:
                    text += piece
                    self.chunk_received.emit(text)
        if finish == "length" and text:
            print(f"⚠️ AI 回复达到 max_tokens（{data.get('max_tokens')}）上限，正文可能被截断")
        return text

    def _run_once(self, url, headers, data):
        resp = requests.post(url, headers=headers, json=data, timeout=(5, 30))
        if resp.status_code != 200:
            self.failed.emit(self._describe_http(resp.status_code, resp.text))
            return None
        choices = (resp.json() or {}).get("choices") or []
        if not choices:
            return ""
        choice = choices[0] or {}
        if choice.get("finish_reason") == "length":
            print(f"⚠️ AI 回复达到 max_tokens（{data.get('max_tokens')}）上限，正文可能被截断")
        return (choice.get("message") or {}).get("content") or ""

    def run(self):
        url, headers, data = self._request_kwargs()
        try:
            if self.cfg.get("stream", True):
                text = self._run_stream(url, headers, data)
            else:
                text = self._run_once(url, headers, data)
            if self._cancelled or text is None:
                return
            text = (text or "").strip()
            if text:
                self.reply_received.emit(text)
            else:
                self.failed.emit("empty")
        except requests.exceptions.Timeout:
            self.failed.emit("timeout")
        except requests.exceptions.ConnectionError:
            self.failed.emit("network")
        except Exception as e:
            print(f"AI 请求失败: {e}")
            self.failed.emit("unknown")


class ChatDialog(QDialog):
    """极简半透明专属输入框"""

    def __init__(self, parent_pet):
        super().__init__(parent_pet)
        self.parent_pet = parent_pet
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.resize(260, 45)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)

        # 输入框背景样式
        self.input_box = QLineEdit(self)
        self.input_box.setPlaceholderText("输入想说的话，按回车发送...")
        self.input_box.setStyleSheet("""
            QLineEdit {
                background-color: rgba(30, 30, 30, 0.9);
                color: white;
                border: 2px solid #2E8B57;
                border-radius: 20px;
                padding: 8px 15px;
                font-size: 14px;
            }
        """)
        self.input_box.returnPressed.connect(self.submit)
        layout.addWidget(self.input_box)

        # 自动定位到桌宠窗口上方
        if parent_pet:
            geo = parent_pet.frameGeometry()
            visible_top = geo.top() + geo.height() - parent_pet.visible_height()
            self.move(geo.center().x() - self.width() // 2, visible_top - self.height() - 10)

    def submit(self):
        text = self.input_box.text().strip()
        if text:
            self.parent_pet.ask_ai(text)
            self.close()

    def showEvent(self, event):
        super().showEvent(event)
        self.input_box.setFocus()

def skill_animation_sequence(skill_id, available_animations, skills_data=None):
    """普通技能的多段动画序列：skill2 / skill2_1 / skill2_2 …（排除形态变体）。"""
    for item in skills_data or []:
        if item.get("id") == skill_id:
            explicit = [name for name in (item.get("sequence") or [])
                        if name in available_animations]
            if len(explicit) > 1:
                return explicit
            break
    pattern = re.compile(rf"^{re.escape(skill_id)}(?:_(\d+))?$")
    found = []
    for anim in available_animations:
        match = pattern.match(anim)
        if match:
            found.append((int(match.group(1) or 0), anim))
    if not found:
        return [skill_id]
    found.sort()
    return [anim for _num, anim in found]


def room_action_pool(animations, move_prefixes=("walk", "run", "move", "march", "stroll")):
    """荒原单击互动候选：click 加权，其余动作（含生日组合）等概率补充。"""
    anims = [a for a in (animations or []) if isinstance(a, str)]
    clicks = [n for n in anims if n.startswith("click")]
    birthday = next((n for n in anims if n.startswith("idle_birthday")), "")
    extras = [n for n in anims
              if n not in clicks and n not in ("idle", "sleep")
              and not n.startswith(move_prefixes)
              and not n.startswith("idle_birthday")]
    pool = clicks * 6 + extras
    if birthday:
        pool.append(birthday)
    return pool


GATHER_SPEED_BONUS = 10.0
GATHER_SPEED_CAP = 70.0


def gather_walk_speed(walk_speed):
    """互聊集合用速度：比正常散步略快，但不压低用户配置的高速。"""
    try:
        base = float(walk_speed)
    except (TypeError, ValueError):
        base = 50.0
    base = max(10.0, min(120.0, base))
    return max(base, min(base + GATHER_SPEED_BONUS, GATHER_SPEED_CAP))


# ================= 桌宠主窗口 =================
class DesktopPet(QMainWindow):
    def __init__(self, manager=None, initial_char=None):
        super().__init__()
        self._manager = manager
        pygame.mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
        self.sound_cache = {}
        self.subtitle_cache = {}
        self.current_char = ""
        self.char_config = {}
        self.available_animations = []
        self.skills_data = []
        self.is_switching = False
        # 尤提姆登场：启动时先以尤提姆 born/idle 待机，首次互动后 jump 变回本体
        self.udimo_active = False
        self._page_udimo_pending = False
        self._animations_ready = False
        self._born_done = False
        self._born_finished = False
        self._switch_token = 0
        self._switch_started_at = 0.0
        self._press_was_udimo = False
        self.long_press_triggered = False
        self.chat_history = {}
        self.lore = None
        self.ai_worker = None
        self.current_ai_text = ""
        self._ai_seq = 0
        self._last_interaction_at = time.time()
        # 👇 角色形态（idle_special / channel_idle 等）与技能合卡状态
        self.char_dir = ""
        self.current_state = ""
        self.character_states = {}
        self.state_exit_at = 0
        self.skill_levels = {}
        self.ult_points = 0
        if getattr(self, "stage_extra", 0):
            self.set_stage_extra(0)
        self.ULT_MAX = 5

        # 👇 语言配置（语音/字幕/界面三层可独立切换）
        self.app_config = i18n.load_app_config(DATA_DIR)
        self.voice_lang = self.app_config.get("voice_lang") or "zh"
        self.subtitle_lang = self.app_config.get("subtitle_lang") or "zh"
        self.ui_lang = self.app_config.get("ui_lang") or "zh"
        i18n.set_lang(self.ui_lang)
        # 同一段语音的多语言版本：{name: {lang: Sound}}
        self.sound_lang_cache = {}

        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        # 舞台高度固定：平时只显示舞台底部（角色），字幕出现时窗口向上展开
        self.stage_height = max(120, int(WINDOW_HEIGHT))
        self.base_stage_height = self.stage_height
        self.stage_extra = 0
        self.subtitle_buffer = max(32, int(self.stage_height * 0.28))
        self.base_height = max(90, self.stage_height - self.subtitle_buffer)
        self._subtitle_expanded = False
        self._board_open = False
        self._expand_offset = 0
        # 窗口/网页恒定占满舞台，用遮罩控制露出范围，避免改尺寸触发重排闪屏
        self.max_stage_extra = max(0, self.stage_height - self.base_height)
        self.resize(WINDOW_WIDTH, self.stage_height)

        self.web_view = QWebEngineView(self)
        self.web_view.setGeometry(0, 0, WINDOW_WIDTH, self.stage_height)
        self.web_view.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.web_view.page().settings().setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, True)
        self.web_view.page().setBackgroundColor(QColor(Qt.transparent))
        self._apply_window_mask()

        # 👇 监听网页 READY 信号
        self.web_view.titleChanged.connect(self.on_page_ready)

        # 字幕消失后延迟收起窗口，避免淡出动画被裁掉
        self.subtitle_collapse_timer = QTimer(self)
        self.subtitle_collapse_timer.setSingleShot(True)
        self.subtitle_collapse_timer.timeout.connect(lambda: self.set_stage_expanded(False))

        # 无形态角色放大招时临时抬高舞台，结束后恢复
        self.stage_restore_timer = QTimer(self)
        self.stage_restore_timer.setSingleShot(True)
        self.stage_restore_timer.timeout.connect(self._restore_stage_after_ult)

        # 走动状态（自动频率由 app_config.walk_activity 控制：off/low/normal/high）
        self.walk_activity = self.app_config.get("walk_activity") or "normal"
        if self.walk_activity not in WALK_LEVELS:
            self.walk_activity = "normal"
        self.walk_effect = self.app_config.get("walk_effect") or "dust"
        if self.walk_effect not in WALK_EFFECTS:
            self.walk_effect = "dust"
        self.walk_speed = 50
        self.is_walking = False
        self.walk_dir = 1
        self.walk_target_x = 0
        self._walk_x_float = 0.0
        self._walk_last = 0.0
        self.walk_deadline = 0.0
        self.next_walk_at = time.time() + random.uniform(25, 50)
        self.walk_timer = QTimer(self)
        self.walk_timer.setInterval(16)
        self.walk_timer.timeout.connect(self._walk_tick)

        # 每 5 秒检查一次是否该自动散步（比动作定时器更细，保证积极性对应的间隔准确）
        self.walk_check_timer = QTimer(self)
        self.walk_check_timer.setInterval(5000)
        self.walk_check_timer.timeout.connect(self.maybe_walk)
        self.walk_check_timer.start()

        self.drag_position = QPoint()
        self.is_dragging = False
        self.press_pos = QPoint()
        self.is_sleeping = False
        self.idle_seconds = 0

        self.long_press_timer = QTimer(self)
        self.long_press_timer.setSingleShot(True)
        self.long_press_timer.timeout.connect(self.show_skill_board)

        # 荒原/战斗双形态：两个模型常驻双槽，只做交叉淡化
        self.room_info = None
        self.room_animations = []
        self._room_loaded = False
        self._room_failed = False
        self._room_loading = False
        self._persona = "fight"
        self._persona_wanted = "fight"
        self._persona_callback = None
        self._persona_ack_pending = False
        self.persona_timer = QTimer(self)
        self.persona_timer.setSingleShot(True)
        self.persona_timer.timeout.connect(self._on_peace_timer)
        self.room_load_timer = QTimer(self)
        self.room_load_timer.setSingleShot(True)
        self.room_load_timer.timeout.connect(self._room_load_timeout)

        self.tick_timer = QTimer(self)
        self.tick_timer.timeout.connect(self.update_idle_state)
        self.tick_timer.start(1000)

        self.action_timer = QTimer(self)
        self.action_timer.timeout.connect(self.random_action)
        self.action_timer.start(ACTION_INTERVAL*1000)

        self.chat_timer = QTimer(self)
        self.chat_timer.timeout.connect(self.trigger_idle_chat)
        self.chat_timer.start(IDLE_CHAT_INTERVAL * 1000)
        self.action_cooldown = 0  # 👈 新增：动作冷却倒计时（秒）
        # 👇 只创建一次悬浮窗
        self.skill_board = SkillBoardWindow(self)

        if initial_char:
            self.load_character(initial_char)
        else:
            self.scan_and_load_first_char()
        if self._manager is None:
            self.setup_tray()

        # 🎯 重力物理系统
        self.velocity_y = -20
        self.velocity_x = 0  # 👈 新增：横向速度
        self.gravity = 1.5
        self.friction = 0.98  # 👈 新增：空气阻力，让横向速度慢慢停下
        self.is_falling = True
        self.falltimes = 0

        # 👈 新增：用于计算鼠标拖拽速度的变量
        self.last_mouse_x = 0
        self.last_move_time = 0

        self.gravity_timer = QTimer(self)
        self.gravity_timer.timeout.connect(self.update_gravity)
        self.gravity_timer.start(16)
        self.max_fall_speed = 0  # 👈 新增：记录下落过程中的最大速度
        self.audio_end_time = 0  # 👈 新增：记录当前音频播放结束的时间戳
        self.audio_priority = 0  # 当前正在播放语音的优先级
        self._last_voice_name = ""
        self._last_voice_at = 0.0

    def setup_tray(self):
        """初始化系统托盘"""
        if not QSystemTrayIcon.isSystemTrayAvailable():
            print("⚠️ 当前系统不支持系统托盘")
            return

        self.tray_icon = QSystemTrayIcon(self)

        # 1. 尝试加载当前角色的头像作为托盘图标
        headicon_path = os.path.join("characters", self.current_char, "headicon.webp")
        if os.path.exists(headicon_path):
            self.tray_icon.setIcon(QIcon(headicon_path))
        else:
            # 如果没有头像，就用系统默认的电脑图标兜底
            self.tray_icon.setIcon(self.style().standardIcon(QStyle.SP_ComputerIcon))

        # 2. 设置提示文字
        self.tray_icon.setToolTip(i18n.t("tray_tooltip", name=self.current_char))

        # 3. 创建托盘右键菜单
        self.tray_menu = QMenu()
        self.tray_menu.setStyleSheet(
            "QMenu { background-color: #333; color: white; border: 1px solid #555; } QMenu::item:selected { background-color: #555; }")
        # 👇 新增：打开面板
        action_panel = QAction(i18n.t("menu_open_panel"), self)
        action_panel.triggered.connect(self.show_panel)
        self.tray_menu.addAction(action_panel)
        # 动作：显示/隐藏桌宠
        self.action_toggle_show = QAction(i18n.t("menu_toggle_pet"), self)
        self.action_toggle_show.triggered.connect(self.toggle_pet_visibility)
        self.tray_menu.addAction(self.action_toggle_show)

        self.tray_menu.addSeparator()

        # 🎯 修改：彻底退出（需要连面板一起关掉）
        self.action_quit = QAction(i18n.t("menu_quit_all"), self)
        self.action_quit.triggered.connect(self.quit_app)
        self.tray_menu.addAction(self.action_quit)

        self.tray_icon.setContextMenu(self.tray_menu)
        self.tray_icon.show()

        # 双击托盘图标也能切换显示/隐藏
        self.tray_icon.activated.connect(self.on_tray_activated)

    def show_panel(self):
        """通知 panel.py 把窗口显示出来"""
        socket = QLocalSocket()
        socket.connectToServer("Reverse1999PetPanel_IPC")
        if socket.waitForConnected(1000):
            socket.write(b"SHOW")
            socket.flush()
            socket.waitForBytesWritten(1000)
            socket.disconnectFromServer()
        else:
            print("⚠️ 找不到控制面板进程")

    def _character_key(self):
        """多皮肤共享同一角色的对话历史。"""
        return self.char_config.get("base") or self.current_char or "default"

    def _note_interaction(self):
        """记录用户互动时间，并打断正在进行的桌宠互聊。"""
        self._last_interaction_at = time.time()
        cross = getattr(self._manager, "cross_talk", None)
        if cross is not None:
            cross.cancel("user")

    def _cross_talk_busy(self):
        cross = getattr(self._manager, "cross_talk", None)
        return bool(cross and cross.busy)

    def ask_ai(self, user_message):
        user_message = (user_message or "").strip()
        if not user_message:
            return
        self._note_interaction()

        cfg = dict(AI_CONFIG or {})
        cfg["max_tokens"] = ai_max_tokens(cfg.get("max_tokens"))
        if not (cfg.get("api_key") or AI_API_KEY):
            self.play_js("window.showSubtitle('还没填 API Key 呀，我帮你打开面板~', 3.5)")
            self.show_panel()
            return

        # 连问时取消上一次请求，避免回复串台
        if self.ai_worker and self.ai_worker.isRunning():
            self.ai_worker.cancel()
            self.ai_worker.wait(800)

        # 每次提问前重读 lore：面板里刚补抓的故事不用重启就能生效
        try:
            fresh_lore = persona.load_lore(self.char_dir, self.char_config)
            if fresh_lore is not None:
                self.lore = fresh_lore
        except Exception:
            pass

        self.play_action("posture")
        self.current_ai_text = "……"
        self.play_js(f"window.showSubtitleStream({json.dumps('……')}, 0)")

        history = self.chat_history.setdefault(self._character_key(), [])
        system_prompt = persona.build_system_prompt(
            self.lore, getattr(self, "subtitle_cache", None),
            user_message=user_message, state=self.current_state,
            lang=i18n.reply_lang(self.app_config),
            char_dir=self.char_dir, char_config=self.char_config)
        messages = persona.build_messages(system_prompt, history, user_message)

        self.current_ai_text = ""
        self._ai_seq += 1
        seq = self._ai_seq
        self.ai_worker = AIChatWorker(messages, cfg)
        self.ai_worker.chunk_received.connect(lambda text, s=seq: self.on_ai_chunk(text, s))
        self.ai_worker.reply_received.connect(
            lambda reply, q=user_message, s=seq: self.on_ai_reply(reply, q, s))
        self.ai_worker.failed.connect(lambda reason, s=seq: self.on_ai_error(reason, s))
        self.ai_worker.start()

    def on_ai_chunk(self, text, seq=0):
        """流式输出：整段直接替换，避免打字机每秒重排。"""
        if seq != self._ai_seq:
            return
        self.current_ai_text = text
        self.play_js(f"window.showSubtitleStream({json.dumps(text)}, 0)")

    @staticmethod
    def _clean_ai_reply(text):
        text = (text or "").strip()
        text = text.strip('“”"\'')
        text = re.sub(r"^(我|助理|AI|角色)[：:]\s*", "", text)
        return text.strip()

    def on_ai_reply(self, reply, user_message="", seq=0):
        """接收 AI 线程发回来的完整回复，在主线程更新 UI 并记录上下文。"""
        if seq != self._ai_seq:
            return
        reply = self._clean_ai_reply(reply)
        if not reply:
            self.play_js("window.hideSubtitle()")
            return
        duration = max(4.0, min(14.0, len(reply) * 0.25))
        self.play_js(f"window.showSubtitleStream({json.dumps(reply)}, {duration})")
        self.play_action("giddy")

        history = self.chat_history.setdefault(self._character_key(), [])
        if user_message:
            history.append({"role": "user", "content": user_message})
        history.append({"role": "assistant", "content": reply})
        limit = max(1, int(AI_CONFIG.get("history_turns", 8))) * 2
        if len(history) > limit:
            del history[:len(history) - limit]

    def on_ai_error(self, reason, seq=0):
        if seq != self._ai_seq:
            return
        text = AI_ERROR_TEXT.get(reason, AI_ERROR_TEXT["unknown"])
        print(f"AI 对话失败: {reason}")
        self.play_js(f"window.showSubtitle({json.dumps(text)}, 4.0)")

    def stop_ai_speaking(self):
        """打断当前的 AI 请求并收起字幕。"""
        self._ai_seq += 1
        if self.ai_worker and self.ai_worker.isRunning():
            self.ai_worker.cancel()
        self.play_js("window.hideSubtitle()")

    def forget_ai_history(self):
        """清空当前角色的对话上下文。"""
        self.chat_history.pop(self._character_key(), None)
        self.play_js("window.showSubtitle('刚才聊的…我先忘掉啦。', 3.0)")
    def quit_app(self):
        """旧版单宠模式的整体退出：通知面板退出，随后自己也退出"""
        socket = QLocalSocket()
        socket.connectToServer("Reverse1999PetPanel_IPC")
        if socket.waitForConnected(1000):
            socket.write(b"QUIT")
            socket.flush()
            socket.waitForBytesWritten(1000)
            socket.disconnectFromServer()

        QApplication.quit()

    def toggle_pet_visibility(self):
        """切换桌宠显示/隐藏"""
        if self.isVisible():
            self.hide()
            self.action_toggle_show.setText("👁️ 显示桌宠")
        else:
            self.show()
            self.raise_()  # 强制置顶
            self.action_toggle_show.setText("👁️ 隐藏桌宠")

    def on_tray_activated(self, reason):
        """双击托盘图标时响应"""
        if reason == QSystemTrayIcon.DoubleClick:
            self.toggle_pet_visibility()

    def on_page_ready(self, title):
        if title == "READY":
            self.fetch_animations()
            self._load_room_model()
        elif title == "UDIMO_READY":
            self.udimo_active = True
            self._page_udimo_pending = True
            self.is_switching = False
        elif title == "UDIMO_FAILED":
            self.udimo_active = False
            self._page_udimo_pending = False
            self._maybe_play_born()
            self._load_room_model()
        elif title == "TRANSFORMED":
            if self.is_switching:
                # 旧角色在切换途中完成的变身回执：不能打断切换状态机
                return
            self.udimo_active = False
            self._page_udimo_pending = False
            # 变身完成，网页已切到本体：同步本体的动作列表/技能盘数据
            self.fetch_animations()
            self._load_room_model()
            # 变身的 born 动画由网页在换人瞬间起播，这里只补上 born 语音
            if not self._born_done:
                self._born_done = True
                self.play_action_voice("born")
            self.idle_seconds = 0
            self.next_walk_at = time.time() + random.uniform(20, 45)
            self._schedule_peace_after_born()
        elif title == "ROOM_READY":
            if self.is_switching:
                return
            self._room_loaded = True
            self._room_loading = False
            self.room_load_timer.stop()
            self._fetch_room_animations()
            if self._persona_wanted == "room":
                self._enter_peace_persona()
        elif title == "ROOM_FAILED":
            if self.is_switching:
                return
            self._room_loaded = False
            self._room_failed = True
            self._room_loading = False
            self.room_load_timer.stop()
            self._persona = "fight"
            self._persona_wanted = "fight"
            print("⚠️ 荒原模型加载失败，保持战斗模型")
        elif title == "BORN_DONE":
            self._on_born_finished()
        elif title.startswith("PERSONA_READY:"):
            if self.is_switching:
                return
            name = title.split(":", 1)[1].strip()
            if name not in ("room", "fight"):
                return
            self._persona = name
            if name != self._persona_wanted:
                # 过渡中又排了新的目标：只更新当前形态，等匹配的回执再执行回调
                return
            self._persona_ack_pending = False
            cb, self._persona_callback = self._persona_callback, None
            if callable(cb):
                cb()
        elif title == "PRELOAD_READY":
            token = self._switch_token
            delay = max(0, 700 - int((time.time() - self._switch_started_at) * 1000))
            QTimer.singleShot(delay, lambda t=token: self._activate_preloaded(t))
        elif title == "PRELOAD_ERROR":
            self._preload_failed()
        elif title == "SUBTITLE:1":
            self.subtitle_collapse_timer.stop()
            self.set_stage_expanded(True)
        elif title == "SUBTITLE:0":
            self.subtitle_collapse_timer.start(380)

    def visible_height(self):
        """对外暴露当前可见舞台高度（技能盘定位用）。"""
        return self._visible_height()

    def _visible_height(self):
        """当前应当露出的舞台高度（从舞台底部算起）。"""
        # 技能盘打开期间固定按“有字幕”的高度显示：悬停触发的选择语音字幕
        # 不会再让窗口忽高忽低、技能盘上下瞬移。
        if self._board_open or self._subtitle_expanded:
            return self.stage_height
        return min(self.stage_height, self.base_height + self.stage_extra)

    def _apply_window_mask(self):
        """只改窗口遮罩，不改变窗口/网页尺寸，避免重排闪屏。"""
        visible = self._visible_height()
        top = max(0, self.stage_height - visible)
        self.setMask(QRegion(0, top, WINDOW_WIDTH, visible))
        # 可见区域变了，技能盘要跟着重新贴边，否则会盖住新出现的字幕
        board = getattr(self, "skill_board", None)
        if board is not None and board.isVisible():
            board.reposition()

    def set_skill_board_open(self, opened):
        """技能盘开合时锁定/恢复可见高度。"""
        if opened == self._board_open:
            return
        self._board_open = opened
        if opened:
            self.persona_timer.stop()
            self._request_persona("fight")
        else:
            self._schedule_room_return(1.2)
        self._apply_window_mask()

    def set_stage_expanded(self, expanded):
        """字幕出现时露出完整舞台；窗口几何保持不变。"""
        if expanded == self._subtitle_expanded:
            return
        self._subtitle_expanded = expanded
        self._apply_window_mask()

    def set_stage_extra(self, extra):
        """形态/大招时额外露出一段舞台头部空间，避免角色飞出可见区域。"""
        extra = max(0, min(int(extra), self.max_stage_extra))
        if extra == self.stage_extra:
            return
        self.stage_extra = extra
        self._apply_window_mask()

    def _raise_stage_for_ult(self):
        """无形态角色放大招时短暂抬高舞台（结束或进入形态后恢复）。"""
        if self.current_state or self.stage_extra:
            return
        self.set_stage_extra(int(self.base_stage_height * 0.12))
        self.stage_restore_timer.start(8000)

    def _restore_stage_after_ult(self):
        if not self.current_state:
            self.set_stage_extra(0)

    def scan_and_load_first_char(self):
        char_root = "characters"
        if not os.path.exists(char_root): return

        # 👇 核心修改：如果指定了默认角色，且文件夹存在，就优先加载
        if DEFAULT_CHAR:
            char_dir = os.path.join(char_root, DEFAULT_CHAR)
            if os.path.exists(char_dir) and os.path.isdir(char_dir):
                print(f"⭐ 加载偏好设置中的默认角色: {DEFAULT_CHAR}")
                self.load_character(DEFAULT_CHAR)
                return
            else:
                print(f"⚠️ 偏好设置中的角色 {DEFAULT_CHAR} 不存在，将加载第一个可用角色。")

        # 否则，加载列表里的第一个角色
        dirs = [d for d in os.listdir(char_root) if os.path.isdir(os.path.join(char_root, d))]
        if dirs:
            self.load_character(dirs[0])
        else:
            print("⚠️ 还没有安装任何角色，请先在控制面板里安装。")
            QTimer.singleShot(800, self.show_panel)

    def load_character(self, char_name, reload_page=True):
        self.stop_walk("load")
        self.audio_end_time = 0
        self.audio_priority = 0
        self._last_voice_name = ""
        self._last_voice_at = 0.0
        self.current_char = char_name
        char_dir = os.path.join("characters", char_name)
        self.char_dir = char_dir
        self.current_state = ""
        self.character_states = {}
        self.state_exit_at = 0
        self.skill_levels = {}
        self.ult_points = 0
        self.stage_extra = 0
        self._subtitle_expanded = False
        if hasattr(self, "subtitle_collapse_timer"):
            self.subtitle_collapse_timer.stop()
        self._apply_window_mask()

        config_path = os.path.join(char_dir, "config.json")
        if os.path.exists(config_path):
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    self.char_config = json.load(f)
            except Exception:
                self.char_config = {}
        else:
            self.char_config = {}

        # 走动偏好（全局积极性 + 可选角色级覆盖）
        self.app_config = i18n.load_app_config(DATA_DIR)
        activity = self.app_config.get("walk_activity") or "normal"
        self.walk_activity = activity if activity in WALK_LEVELS else "normal"
        effect = self.app_config.get("walk_effect") or "dust"
        self.walk_effect = effect if effect in WALK_EFFECTS else "dust"
        self.walk_allowed = True
        walk_cfg = self.char_config.get("walk")
        if isinstance(walk_cfg, dict):
            if walk_cfg.get("enabled") is False:
                self.walk_allowed = False
            speed = walk_cfg.get("speed")
            if isinstance(speed, (int, float)) and 10 <= speed <= 120:
                self.walk_speed = float(speed)
        self.next_walk_at = time.time() + random.uniform(20, 45)

        skel_file, atlas_file = "", ""
        if os.path.exists(char_dir):
            skels, atlases = [], []
            for f in os.listdir(char_dir):
                if f.endswith(".skel"):
                    skels.append(f)
                elif f.endswith(".atlas"):
                    atlases.append(f)
            # 优先选 skel/atlas 同名的配对，避免旧 id 的孤儿文件被随机选中
            for name in skels:
                base = os.path.splitext(name)[0]
                if base + ".atlas" in atlases:
                    skel_file, atlas_file = name, base + ".atlas"
                    break
            if not skel_file and skels:
                skel_file = sorted(skels)[0]
                atlas_file = (os.path.splitext(skel_file)[0] + ".atlas"
                              if os.path.splitext(skel_file)[0] + ".atlas" in atlases
                              else (sorted(atlases)[0] if atlases else ""))

        udimo = self._resolve_udimo(char_name, char_dir)
        self.room_info = self._resolve_room(char_name, char_dir)
        self._begin_character_session(udimo)
        if skel_file and atlas_file:
            skel_url = f"characters/{char_name}/{skel_file}"
            atlas_url = f"characters/{char_name}/{atlas_file}"
            char_scale = self.char_config.get("scale", 0.45)
            if reload_page:
                self.set_stage_expanded(False)
                query = (f"skel={skel_url}&atlas={atlas_url}"
                         f"&scale={char_scale}&stage={self.stage_height}")
                if udimo:
                    query += (f"&udimo_skel={udimo['skel']}"
                              f"&udimo_atlas={udimo['atlas']}")
                self.web_view.load(
                    QUrl(f"http://127.0.0.1:{PORT}/index.html?{query}"))
            else:
                self._preload_character_page(char_scale, skel_url, atlas_url, udimo)
        else:
            self.is_switching = False
            return

        self.sound_cache.clear()
        self.sound_lang_cache = {}
        self.app_config = i18n.load_app_config(DATA_DIR)
        self.voice_lang = self.app_config.get("voice_lang") or "zh"
        self.subtitle_lang = self.app_config.get("subtitle_lang") or "zh"
        self.ui_lang = self.app_config.get("ui_lang") or "zh"
        i18n.set_lang(self.ui_lang)
        self.sound_dir = os.path.join(char_dir, "sounds")
        legacy_sounds = {}
        if os.path.exists(self.sound_dir):
            for file in os.listdir(self.sound_dir):
                if not file.endswith((".wav", ".ogg", ".mp3")):
                    continue
                path = os.path.join(self.sound_dir, file)
                if not os.path.isfile(path):
                    continue
                name = os.path.splitext(file)[0]
                try:
                    sound = pygame.mixer.Sound(path)
                    sound.set_volume(0.2)
                    legacy_sounds[name] = sound
                except Exception:
                    pass
        for lang in (self.voice_lang, "zh", "en"):
            lang_dir = os.path.join(self.sound_dir, lang)
            if not os.path.isdir(lang_dir):
                continue
            for file in os.listdir(lang_dir):
                if not file.endswith((".wav", ".ogg", ".mp3")):
                    continue
                name = os.path.splitext(file)[0]
                try:
                    sound = pygame.mixer.Sound(os.path.join(lang_dir, file))
                    sound.set_volume(0.2)
                    self.sound_lang_cache.setdefault(name, {})[lang] = sound
                except Exception:
                    pass
        for name, variants in self.sound_lang_cache.items():
            self.sound_cache[name] = (variants.get(self.voice_lang)
                                      or variants.get("zh")
                                      or variants.get("en"))
        # 旧目录结构兜底：只有根目录音频时照样能播
        for name, sound in legacy_sounds.items():
            self.sound_cache.setdefault(name, sound)
        # 👇 新增：加载字幕
        self.subtitle_cache = {}
        subtitle_path = os.path.join(char_dir, "subtitles.json")
        if os.path.exists(subtitle_path):
            try:
                with open(subtitle_path, 'r', encoding='utf-8') as f:
                    self.subtitle_cache = json.load(f)
            except Exception as e:
                print(f"⚠️ 读取字幕文件失败: {e}")
        # 皮肤共享了默认皮肤的语音文件时，字幕也可能只在默认皮肤里
        base_name = self.char_config.get("base")
        if isinstance(base_name, str) and base_name and base_name != char_name:
            base_subs_path = os.path.join("characters", base_name, "subtitles.json")
            if os.path.exists(base_subs_path):
                try:
                    with open(base_subs_path, 'r', encoding='utf-8') as f:
                        base_subs = json.load(f)
                    if isinstance(base_subs, dict):
                        for key, value in base_subs.items():
                            self.subtitle_cache.setdefault(key, value)
                except Exception:
                    pass

        # 👇 新增：加载角色故事/档案人设（没有 lore.json 时自动回退字幕）
        self.lore = persona.load_lore(char_dir, self.char_config)
        if self.lore:
            stats = persona.lore_stats(self.lore)
            print(f"📖 已加载角色人设：{self.lore.get('name_zh') or self.current_char}"
                  f"（故事 {stats['parts']} 部分，生日信 {stats['letters']} 封，台词 {stats['lines']} 条）")

        self.is_sleeping = False
        self.idle_seconds = 0
        # 👇 新增：如果托盘已经存在，动态更新它的图标和提示文字
        if hasattr(self, 'tray_icon'):
            headicon_path = os.path.join(char_dir, "headicon.webp")
            if os.path.exists(headicon_path):
                self.tray_icon.setIcon(QIcon(headicon_path))
            self.tray_icon.setToolTip(i18n.t("tray_tooltip", name=char_name))

    @staticmethod
    def _safe_udimo_id(value):
        text = str(value or "").strip()
        return text if re.fullmatch(r"[A-Za-z0-9_-]{1,32}", text) else ""

    def _resolve_udimo(self, char_name, char_dir):
        """从 config.json 的 udimo 字段解析尤提姆模型 URL；文件缺失或非法时返回 None。"""
        info = self.char_config.get("udimo")
        if not isinstance(info, dict):
            return None
        uid = self._safe_udimo_id(info.get("id"))
        if not uid:
            return None
        skel = str(info.get("skel") or f"udimo/{uid}.skel").replace("\\", "/")
        atlas = str(info.get("atlas") or f"udimo/{uid}.atlas").replace("\\", "/")
        for rel in (skel, atlas):
            norm = os.path.normpath(rel).replace("\\", "/")
            if norm.startswith("../") or os.path.isabs(norm):
                return None
        if not (os.path.isfile(os.path.join(char_dir, skel))
                and os.path.isfile(os.path.join(char_dir, atlas))):
            return None
        return {
            "id": uid,
            "skel": f"characters/{char_name}/{skel}",
            "atlas": f"characters/{char_name}/{atlas}",
        }

    def _resolve_room(self, char_name, char_dir):
        """从 config.json 的 room 字段解析荒原模型；开关关闭或文件缺失时返回 None。"""
        if str(self.app_config.get("room_persona") or "on").strip().lower() == "off":
            return None
        info = self.char_config.get("room")
        if not isinstance(info, dict) or info.get("enabled") is False:
            return None
        rid = self._safe_udimo_id(info.get("id"))
        if not rid:
            return None
        skel = str(info.get("skel") or "").replace("\\", "/")
        atlas = str(info.get("atlas") or "").replace("\\", "/")
        for rel in (skel, atlas):
            norm = os.path.normpath(rel).replace("\\", "/")
            if not norm or norm.startswith("../") or os.path.isabs(norm):
                return None
        if not (os.path.isfile(os.path.join(char_dir, skel))
                and os.path.isfile(os.path.join(char_dir, atlas))):
            return None
        try:
            time_scale = float(info.get("time_scale") or 1.0)
        except Exception:
            time_scale = 1.0
        return {
            "id": rid,
            "skel": f"characters/{char_name}/{skel}",
            "atlas": f"characters/{char_name}/{atlas}",
            "time_scale": max(0.5, min(3.0, time_scale)),
        }

    ROOM_ACTION_MAP = {
        "idle": "idle", "sleep": "sleep", "hit": "hit",
        "posture": "click", "giddy": "click",
        "born": "idle", "victory": "idle", "die": "hit", "freeze": "idle",
    }

    def _load_room_model(self):
        """请网页把荒原模型预载到另一槽（真正切换由 setPersona 完成）。"""
        if (not self.room_info or self._room_loaded or self._room_failed
                or self._room_loading or self._in_udimo_mode or self.is_switching):
            return
        payload = {
            "skel": self.room_info["skel"],
            "atlas": self.room_info["atlas"],
            "timeScale": self.room_info.get("time_scale", 1.0),
        }
        self.play_js(f"window.loadRoom({json.dumps(payload)})")
        self._room_loading = True
        self.room_load_timer.start(12000)

    def _room_load_timeout(self):
        if self._room_loaded or not self.room_info:
            return
        self._room_loading = False
        self._room_failed = True
        print("⚠️ 荒原模型加载超时，保持战斗模型")

    def _fetch_room_animations(self):
        self.web_view.page().runJavaScript(
            "JSON.stringify(window.roomAnimations || [])", self._on_room_animations)

    def _on_room_animations(self, result):
        try:
            anims = json.loads(result or "[]")
        except Exception:
            anims = []
        self.room_animations = [a for a in anims if isinstance(a, str)]
        if self._persona_wanted == "room":
            self._enter_peace_persona()

    def _request_persona(self, name, then=None):
        """请求切换形态；收到 PERSONA_READY 回执后再执行 then。"""
        if name not in ("room", "fight"):
            return
        self._persona_wanted = name
        if name == "fight":
            self.persona_timer.stop()
        if then is not None:
            self._persona_callback = then
        if name == "room" and not self._room_loaded:
            return
        if self._in_udimo_mode or self.is_switching:
            return
        if self._persona == name and not self._persona_ack_pending:
            cb, self._persona_callback = self._persona_callback, None
            if callable(cb):
                cb()
            return
        self._persona_ack_pending = True
        self.play_js(f"window.setPersona({json.dumps(name)})")
        QTimer.singleShot(1600, lambda: self._persona_timeout(name))

    def _persona_timeout(self, name):
        if self._persona_wanted != name:
            return
        if self._persona == name and not self._persona_ack_pending:
            return
        print(f"⚠️ 形态切换无回执（{name}），按当前形态继续")
        self._persona = name
        self._persona_ack_pending = False
        cb, self._persona_callback = self._persona_callback, None
        if callable(cb):
            cb()

    def _on_peace_timer(self):
        # 兜底计时器到点：即使没收到 BORN_DONE 也不再无限等待
        self._born_finished = True
        self._enter_peace_persona()

    def _enter_peace_persona(self):
        if self._persona_wanted != "room":
            return
        if self._in_udimo_mode or self.is_switching:
            return
        if self._born_done and not self._born_finished:
            # 本体 born 还没播完（尤提姆变身/首次登场），先留在战斗模型
            return
        if self.is_walking or getattr(self, "_board_open", False):
            # 走动/技能盘结束后再回荒原（stop_walk / 关盘会重新触发）
            self._persona_wanted = "room"
            return
        if not self._room_loaded:
            return
        self._request_persona("room")

    def _on_born_finished(self):
        """网页报告本体 born 播完：稍作停留再切荒原。"""
        if self.is_switching or self._in_udimo_mode:
            return
        self._born_finished = True
        if self._persona_wanted != "room" or not self._room_loaded:
            return
        if getattr(self, "_board_open", False):
            return
        self.persona_timer.start(350)

    def _schedule_room_return(self, seconds=1.2):
        if not self._room_loaded or self._in_udimo_mode:
            return
        self._persona_wanted = "room"
        if getattr(self, "_board_open", False):
            return
        self.persona_timer.start(int(max(0.2, seconds) * 1000))

    def _schedule_peace_after_born(self):
        if self.room_info:
            self._persona_wanted = "room"
            # BORN_DONE 通常先到；这个兜底值要长于任何 born 剪辑
            self.persona_timer.start(4500)

    def _begin_character_session(self, udimo):
        self.udimo_active = False
        self._page_udimo_pending = bool(udimo)
        self._animations_ready = False
        self._born_done = False
        self._born_finished = False
        self.idle_seconds = 0
        self.room_animations = []
        self._room_loaded = False
        self._room_failed = False
        self._room_loading = False
        self._persona = "fight"
        self._persona_wanted = "fight"
        self._persona_callback = None
        self._persona_ack_pending = False
        for timer in (getattr(self, "persona_timer", None),
                      getattr(self, "room_load_timer", None)):
            if timer is not None:
                timer.stop()

    @property
    def _in_udimo_mode(self):
        return self.udimo_active or self._page_udimo_pending

    def _preload_character_page(self, scale, skel_url, atlas_url, udimo):
        """切换角色时在旧页面预载新模型，避免整页重载卡顿。"""
        payload = {"skel": skel_url, "atlas": atlas_url, "scale": scale}
        if udimo:
            payload["udimoSkel"] = udimo["skel"]
            payload["udimoAtlas"] = udimo["atlas"]
        self._switch_token += 1
        token = self._switch_token
        self._switch_started_at = time.time()
        self.play_js(f"window.preloadCharacter({json.dumps(payload)})")
        QTimer.singleShot(15000, lambda t=token: self._switch_timeout(t))

    def _switch_timeout(self, token):
        if token != self._switch_token or not self.is_switching:
            return
        print("⚠️ 角色预载超时，回退到整页加载")
        self.is_switching = False
        self.load_character(self.current_char)

    def _preload_failed(self):
        if not self.is_switching:
            return
        print("⚠️ 角色预载失败，回退到整页加载")
        self.is_switching = False
        self.load_character(self.current_char)

    def _activate_preloaded(self, token=None):
        # 以切换令牌判定会话仍有效：is_switching 可能被旧的标题回执提前清掉
        if token is not None and token != self._switch_token:
            return
        if not self.is_switching:
            return
        self.play_js("window.activatePreloaded()")

    def _maybe_play_born(self):
        """本体就绪且不处于尤提姆阶段时，播放 born 动画与语音。"""
        if self._born_done or not self._animations_ready or self._in_udimo_mode:
            return
        self._born_done = True
        self.play_action("born")
        self.play_action_voice("born")
        self._schedule_peace_after_born()

    def _udimo_interact(self):
        """尤提姆阶段收到任意互动：jump 后变回本体。"""
        if not self._in_udimo_mode:
            return False
        self.play_js("window.udimoInteract()")
        return True

    def fetch_animations(self):
        token = self._switch_token
        self.web_view.page().runJavaScript("JSON.stringify(window.availableAnimations || [])",
                                           lambda result, t=token: self.on_animations_fetched(result, t))

    def on_animations_fetched(self, result, token=None):
        if token is not None and token != self._switch_token:
            # 抓取途中又发生了新的切换：这份结果已过期，交给新会话自己同步
            return
        if result:
            try:
                anims = json.loads(result)
                if anims:
                    self.available_animations = anims
                    self.analyze_states()
                    self.build_skills_data()
                    self._animations_ready = True
                    self.is_switching = False
                    if "born" not in self.available_animations:
                        # 该模型没有出生动画：不必等 BORN_DONE，可直接回荒原
                        self._born_finished = True
                        if self._persona_wanted == "room":
                            self._enter_peace_persona()
                    states = "、".join(self.character_states) or "无"
                    print(f"✅ 成功同步动作列表！共 {len(anims)} 个动作；可切换形态：{states}")
                    self._load_room_model()
                    # 尤提姆阶段先保持静默，变身完成后再补 born
                    self._maybe_play_born()
                    return
            except Exception:
                pass

        self.available_animations = ["born", "idle", "hit", "giddy", "posture", "sleep", "skill1", "die"]
        self.build_skills_data()
        self._animations_ready = True
        self.is_switching = False
        print("⚠️ 网页未返回有效动作，使用兜底动作列表")
        self._load_room_model()
        self._maybe_play_born()

    def build_skills_data(self):
        self.skills_data = []
        self.skill_levels = {}
        icon_dir = f"characters/{self.current_char}/icons/"

        if "skills" in self.char_config and isinstance(self.char_config["skills"], list):
            for s in self.char_config["skills"]:
                item = dict(s)
                if "icon" in item and not item["icon"].startswith("http"):
                    item["icon"] = icon_dir + item["icon"].split("/")[-1]
                self.skills_data.append(item)
            for s in self.skills_data:
                self.skill_levels[s["id"]] = 1
            return

        skill_groups = {}
        unique_anims = []
        for a in self.available_animations:
            if a.startswith("skill"):
                match = re.match(r'^(skill\d+)', a)
                if match: skill_groups.setdefault(match.group(1), []).append(a)
            elif a.startswith("unique"):
                unique_anims.append(a)

        for i, (sid, seq) in enumerate(skill_groups.items()):
            self.skills_data.append({
                "id": sid, "icon": f"{icon_dir}{sid}.webp", "type": "attack" if i % 2 == 0 else "debuff",
                "star": (i % 3) + 1, "sequence": seq
            })
        if unique_anims:
            self.skills_data.append({
                "id": "unique", "icon": f"{icon_dir}unique.webp", "type": "ultimate", "star": 3,
                "sequence": unique_anims
            })
        for s in self.skills_data:
            self.skill_levels[s["id"]] = 1

    ACTION_TOKENS = {"idle", "posture", "giddy", "hit", "born", "sleep", "die", "freeze", "victory", "dance"}
    STATE_TOKENS = ("special", "channel", "trans")
    STATE_LABELS = {"special": "特殊形态", "channel": "吟诵形态", "trans": "特殊形态"}

    def parse_state_anim(self, name):
        """把 idle_special / channel_idle / skill1_special 拆成 (动作, 形态)。前后缀都支持。"""
        parts = [p for p in name.split("_") if p]
        actions = [p for p in parts if p in self.ACTION_TOKENS or re.fullmatch(r"(skill|unique)\d*", p)]
        if not actions:
            return None
        state = ""
        for part in parts:
            if part in actions:
                continue
            for known in self.STATE_TOKENS:
                if part.startswith(known):
                    state = known
                    break
            if state:
                break
        if not state:
            return None
        return "_".join(actions), state

    def analyze_states(self):
        found = {}
        for anim in self.available_animations:
            parsed = self.parse_state_anim(anim)
            if not parsed:
                continue
            action, state = parsed
            found.setdefault(state, {})[action] = anim
        # rhiannon 这类角色同时有 idle_special 与 idle_trans：以 trans 为准
        if "trans" in found and "special" in found:
            found.pop("special", None)
        self.character_states = {s: m for s, m in found.items() if "idle" in m}
        self.current_state = ""
        self.state_exit_at = 0

    def _resolve_anim(self, action):
        if self.current_state:
            mapping = self.character_states.get(self.current_state) or {}
            if action in mapping:
                return mapping[action]
            # 吟唱变体：_channel / _1 是吟唱形态的施法动画（不同角色命名不同）；
            # 特殊/转化形态只认自己的 _special / _trans 后缀。
            if action in ("skill1", "skill2"):
                if self.current_state == "channel":
                    candidates = (f"{action}_channel", f"{action}_1")
                else:
                    candidates = (f"{action}_{self.current_state}",)
                for candidate in candidates:
                    if candidate in self.available_animations:
                        return candidate
        return action

    ROOM_MOVE_PREFIXES = ("walk", "run", "move", "march", "stroll")

    def _pick_room_action(self):
        pool = room_action_pool(self.room_animations, self.ROOM_MOVE_PREFIXES)
        return random.choice(pool) if pool else "idle"

    def _run_combat(self, callback):
        """在战斗形态执行一个动作（必要时先切换到战斗模型）。"""
        if self._room_loaded and self._persona != "fight":
            self._request_persona("fight", then=callback)
        else:
            callback()

    def _play_combat_action(self, name):
        def run():
            self.play_action(name)
            self._schedule_room_return(2.8)
        self._run_combat(run)

    def _play_room_action(self, name):
        def run():
            self.play_action(name)
        if self._room_loaded and self._persona != "room":
            self._request_persona("room", then=run)
        else:
            run()

    def play_action(self, action):
        if self._in_udimo_mode:
            return
        anim = self._resolve_anim(action)
        if (self._persona == "room" and self._room_loaded
                and not action.startswith(("skill", "unique"))):
            if action in self.room_animations:
                anim = action
            else:
                mapped = self.ROOM_ACTION_MAP.get(action, "idle")
                anim = mapped if mapped in self.room_animations else "idle"
        self.play_js(f"window.playAction({json.dumps(anim)})")

    def enter_state(self, state, duration=60, play_idle=True):
        if self._in_udimo_mode or state not in self.character_states:
            return False
        self.stop_walk("state")
        self.current_state = state
        self.state_exit_at = time.time() + duration
        idle_anim = self.character_states[state].get("idle", "idle")
        self.play_js(f"window.setIdleAnimation({json.dumps(idle_anim)})")
        label = i18n.t(f"state_{state}") if i18n.has(f"state_{state}") else state
        prefix = "Form: " if self.ui_lang == "en" else "形态·"
        self.play_js(f"window.showStatusBadge({json.dumps(prefix + label)})")
        if play_idle:
            self.play_action("idle")
        ratio = 0.22 if state == "channel" else 0.18
        self.set_stage_extra(int(self.base_stage_height * ratio))
        print(f"🌟 进入形态：{label}（{idle_anim}）")
        return True

    def leave_state(self):
        if self._in_udimo_mode or not self.current_state:
            return
        self.current_state = ""
        self.state_exit_at = 0
        self.play_js("window.setIdleAnimation('idle')")
        self.play_js("window.showStatusBadge('')")
        self.set_stage_extra(0)
        self.play_action("idle")

    def cast_state_for(self, skill_id):
        """判断释放某个技能后是否进入形态。

        规则：
        1. 技能描述里带“自我吟唱 / 吟诵 / channel” → 进入吟唱形态（没有则特殊形态）；
        2. 大招（unique 系列）没有这类描述时，只要角色有形态，就自动进入
           （优先 channel → special → trans）。
        """
        if not self.character_states:
            return ""
        text = ""
        for skill in self.skills_data:
            if skill.get("id") == skill_id:
                text = f"{skill.get('detail') or ''} {skill.get('desc') or ''}"
                break
        lowered = text.lower()
        channel_words = ("自我吟唱", "自我吟诵", "吟唱", "吟诵", "channel")
        if any(word in lowered for word in channel_words):
            for state in ("channel", "special", "trans"):
                if state in self.character_states:
                    return state
        if skill_id.startswith("unique"):
            for state in ("channel", "special", "trans"):
                if state in self.character_states:
                    return state
        return ""

    def _skill_payload(self):
        skills = []
        for s in self.skills_data:
            item = dict(s)
            item["level"] = self.skill_levels.get(s["id"], 1)
            if self.ui_lang == "en":
                item["name"] = s.get("name_en") or s.get("name") or ""
                item["detail"] = s.get("detail_en") or s.get("detail") or ""
                item["desc"] = s.get("desc_en") or s.get("desc") or ""
            skills.append(item)
        return {"skills": skills, "ult_points": self.ult_points,
                "ult_max": self.ULT_MAX, "lang": self.ui_lang}

    def _three_star_sound(self):
        """选择三星技能时的专属语音（站点标题 “Select 3-star”）。

        只在悬停/选择 3 星技能卡时播放；释放技能用该技能自己的 Cast 台词。
        """
        texts = set()
        for line in (self.lore or {}).get("voice_lines") or []:
            title = (line.get("title") or "").lower()
            if "3-star" in title:
                for key in ("zh", "en"):
                    text = (line.get(key) or "").strip()
                    if text:
                        texts.add(text)
        if not texts:
            return ""
        for name, value in self.subtitle_cache.items():
            if isinstance(value, dict):
                candidates = [(value.get("zh") or "").strip(), (value.get("en") or "").strip()]
            else:
                candidates = [(value or "").strip()]
            if any(text and text in texts for text in candidates):
                return os.path.splitext(name)[0]
        return ""

    def pick_idle_chat_line(self):
        """按当前时段从角色自带闲聊池挑一条（返回文件名，可能为空）。"""
        chats = self.char_config.get("idle_chats", {})
        if not chats:
            return ""
        hour = datetime.now().hour
        if 5 <= hour < 12:
            time_key = "default" if random.random() < 0.4 else "morning"
        elif 18 <= hour < 24:
            time_key = "default" if random.random() < 0.4 else "night"
        else:
            time_key = "default"
        pool = chats.get(time_key, []) or chats.get("default", [])
        if not pool:
            return ""
        return random.choice(pool)

    def trigger_idle_chat(self):
        if self._in_udimo_mode or self.is_sleeping or self.is_dragging or self.is_switching:
            return
        if self.action_cooldown > 0:  # 👈 核心：冷却中直接跳过，不许动！
            return
        if self._cross_talk_busy():
            return
        voice = self.pick_idle_chat_line()
        if voice and random.random() < 0.4:
            self.play_sound(os.path.splitext(voice)[0], priority=10)  # 闲聊最低，不抢任何语音
            self.play_action("posture")

    def show_skill_board(self):
        if self._in_udimo_mode:
            self._udimo_interact()
            self.long_press_triggered = True
            return
        if self.is_sleeping or self.is_switching: return
        self.stop_walk("skill_board")
        self._request_persona("fight")
        self.wake_up()
        self.long_press_triggered = True
        self.play_action_voice("pre_battle", force=True, priority=30) # 👈 强制打断
        # 先锁到满高再算位置，避免技能盘按收起高度摆好后又被字幕顶上去
        self.set_skill_board_open(True)
        self.skill_board.update_and_show(self._skill_payload())

    def execute_skill_from_board(self, skill_id):
        if self._in_udimo_mode:
            return
        if self._room_loaded and (self._persona != "fight"
                                  or self._persona_wanted != "fight"
                                  or self._persona_ack_pending):
            # 已切回荒原、或正处于形态过渡中：先确保战斗形态回执再播技能
            self._request_persona(
                "fight", then=lambda sid=skill_id: self.execute_skill_from_board(sid))
            return
        print(f"【UI】释放技能: {skill_id}")

        # 🎯 大招需要攒满 5 点激情
        if skill_id == "unique":
            if self.ult_points < self.ULT_MAX:
                left = self.ULT_MAX - self.ult_points
                tip = f"开大激情还不够……再攒 {left} 点吧。"
                self.play_js(f"window.showSubtitle({json.dumps(tip)}, 2.5)")
                self.play_action("posture")
                if self.skill_board.isVisible():
                    self.skill_board.refresh(self._skill_payload())
                return

            dynamic_uniques = sorted(
                [a for a in self.available_animations if a.startswith("unique")],
                key=lambda x: [int(c) if c.isdigit() else c for c in re.split(r'(\d+)', x)]
            )
            if not dynamic_uniques:
                return
            self.play_sequence(dynamic_uniques)
            self.play_action_voice("unique", priority=50)
            self.ult_points = 0
            for sid in list(self.skill_levels):
                self.skill_levels[sid] = 1
            state = self.cast_state_for("unique")
            if state:
                self.enter_state(state, play_idle=False)
            else:
                self._raise_stage_for_ult()
            if self.skill_board.isVisible():
                self.skill_board.refresh(self._skill_payload())
                self.skill_board.flash_skill("unique", "ult")
            return

        # 普通技能：合卡等级 +1，3 星时强化释放并回到 1 星
        level = self.skill_levels.get(skill_id, 1)
        enhanced = level >= 3

        # 普通技能也可能由多段动画组成（如 bkornblume 的 skill2 / skill2_1 / skill2_2）；
        # 但形态专属施法动作（skill1_channel 等）仍只播放单个。
        cast_anim = self._resolve_anim(skill_id)
        if cast_anim != skill_id and cast_anim in self.available_animations:
            self.play_sequence([cast_anim])
        else:
            self.play_sequence(
                skill_animation_sequence(skill_id, self.available_animations, self.skills_data))

        if enhanced:
            # 3 星释放只影响合卡与卡牌反馈；语音仍用该技能的 Cast 池随机一条
            self.play_action_voice(skill_id, force=True, priority=50)
            self.skill_levels[skill_id] = 1
        else:
            self.play_action_voice(skill_id, priority=50)
            self.skill_levels[skill_id] = min(3, level + 1)
        self.ult_points = min(self.ULT_MAX, self.ult_points + 1)

        state = self.cast_state_for(skill_id)
        if state and state != self.current_state:
            # 放完技能再切形态，别把施法动作顶掉
            self.enter_state(state, play_idle=False)
        elif self.current_state:
            self.state_exit_at = time.time() + 60

        if self.skill_board.isVisible():
            self.skill_board.refresh(self._skill_payload())
            self.skill_board.flash_skill(skill_id, "cast3" if enhanced else "cast")

    def play_select_voice(self, skill_id):
        """悬停技能卡时的语音：3 星卡用专属的 Select 3-star 台词。"""
        if skill_id == "unique":
            self.play_action_voice("select_unique", priority=40)
            return
        if self.skill_levels.get(skill_id, 1) >= 3:
            sound = self._three_star_sound()
            if sound:
                self.play_sound(sound, priority=40)
                return
        self.play_action_voice("select_skill", priority=40)

    def play_action_voice(self, action_name, force=False, priority=None):
        """播放动作对应的语音（priority 不传时按动作类别推断）"""
        if priority is None:
            priority = VOICE_PRIORITY.get(action_name)
        sounds_map = self.char_config.get("action_sounds", {})
        name = action_name
        pool = sounds_map.get(action_name)
        if pool:
            name = os.path.splitext(random.choice(pool))[0]
        elif self._sound_for(name) is None:
            # 旧版配置可能缺该类别键，但音频文件已按 <类别>_<序号>.ogg 落盘
            prefix = action_name + "_"
            candidates = sorted(n for n in self.sound_cache if n.startswith(prefix))
            if candidates:
                name = candidates[0]
        self.play_sound(name, force=force, priority=priority)

    def play_sequence(self, seq_list):
        if self._in_udimo_mode:
            return
        self.action_cooldown = max(3, len(seq_list) * 1.5)
        self.play_js(f"window.playComboList({json.dumps(seq_list)})")
        self._schedule_room_return(max(3, len(seq_list) * 1.5) + 0.8)

    def switch_character(self, new_char):
        if new_char == self.current_char or self.is_switching: return
        self._note_interaction()
        self.stop_walk("switch")
        self.is_switching = True
        self.persona_timer.stop()
        self.room_load_timer.stop()
        self._room_loaded = False
        self._room_failed = False
        self._room_loading = False
        self._persona = "fight"
        self._persona_wanted = "fight"
        self._persona_callback = None
        self._persona_ack_pending = False
        self.play_js("window.disposeRoom()")
        self.wake_up()
        pygame.mixer.stop()
        # 旧页面不整页重载：旧角色先道别，新模型在后台预载后淡入
        if not self._in_udimo_mode and "giddy" in self.available_animations:
            self.play_action("giddy")
        self.load_character(new_char, reload_page=False)
        if self._manager is not None:
            self._manager.save_roster()
            self._manager.refresh_tray()

    def _sound_for(self, sound_name):
        """按当前语音语言取音频，缺了回退另一种语言。"""
        variants = self.sound_lang_cache.get(sound_name) or {}
        for lang in (self.voice_lang, "zh", "en"):
            if lang in variants:
                return variants[lang]
        return self.sound_cache.get(sound_name)

    def _subtitle_text(self, sound_name):
        """按字幕语言取文本；同时支持旧的字符串格式。"""
        value = self.subtitle_cache.get(f"{sound_name}.ogg")
        if value is None:
            value = self.subtitle_cache.get(sound_name)
        if isinstance(value, dict):
            zh = (value.get("zh") or "").strip()
            en = (value.get("en") or "").strip()
            if self.subtitle_lang == "en":
                return en or zh
            if self.subtitle_lang == "both":
                return "\n".join(text for text in (zh, en) if text)
            return zh or en
        return (value or "").strip()

    _PRIORITY_CATEGORIES = ("select_skill", "select_unique", "pre_battle",
                            "skill1", "skill2", "unique", "skill3",
                            "default", "morning", "night", "bond",
                            "sleep", "born", "hit", "victory", "freeze")

    def _voice_priority_for(self, sound_name, priority=None):
        """推断一条语音的优先级；文件名为 <类别>_<序号>。"""
        if priority is not None:
            return int(priority)
        name = (sound_name or "").lower()
        if name in VOICE_PRIORITY:
            return VOICE_PRIORITY[name]
        for category in self._PRIORITY_CATEGORIES:
            if name == category or name.startswith(category + "_"):
                return VOICE_PRIORITY.get(category, VOICE_PRIORITY_DEFAULT)
        return VOICE_PRIORITY_DEFAULT

    def play_sound(self, sound_name, force=False, priority=None):
        """播放音频。

        force 只表示“可以打断同级”，不再越过优先级：
        低优先级永远不会盖掉高优先级，同级可以互相覆盖。
        """
        if self._in_udimo_mode:
            return False
        current_time = time.time()
        priority = self._voice_priority_for(sound_name, priority)

        active_priority = self.audio_priority if current_time < self.audio_end_time else 0
        if priority < active_priority:
            print(f"🔇 跳过低优先级语音 {sound_name}（当前 {active_priority} > {priority}）")
            return False
        # 同一条语音在极短时间内重复触发（快速划过技能卡）不重复播放；
        # force=True 时允许同级立刻重播（例如连续点同一张卡）。
        if (not force and priority == active_priority and sound_name == self._last_voice_name
                and current_time - self._last_voice_at < 0.25):
            return False

        sound = self._sound_for(sound_name)
        if sound is None:
            print(f"⚠️ 找不到音频: {sound_name}")
            if priority >= active_priority:
                self.play_js("window.hideSubtitle()")
            return False

        pygame.mixer.stop()
        sound.play()

        duration = sound.get_length()
        self.audio_end_time = current_time + duration
        self.audio_priority = priority
        self._last_voice_name = sound_name
        self._last_voice_at = current_time

        # 查找并显示字幕（按字幕语言设置选择中文/英文/双语）
        subtitle_text = self._subtitle_text(sound_name)
        if subtitle_text:
            safe_js_string = json.dumps(subtitle_text)
            self.play_js(f"window.showSubtitle({safe_js_string}, {duration})")
        return True

    # ================= 桌面走动 =================
    def _walk_preset(self):
        return WALK_PRESETS.get(self.walk_activity, WALK_PRESETS["normal"])

    def _walk_area(self):
        """当前屏幕的可用区域（走动范围，留 8px 边距）。"""
        screen = self.screen() or QApplication.primaryScreen()
        area = screen.availableGeometry()
        margin = 8
        left = area.left() + margin
        right = area.right() - self.width() - margin
        if right <= left:
            right = left
        return left, right, area

    def _can_walk(self, manual=False):
        if self._in_udimo_mode:
            return False
        if self.is_walking:
            return False
        if not manual and self.walk_activity == "off":
            return False
        if not getattr(self, "walk_allowed", True):
            return False
        if not self.current_char:
            return False
        if self.is_sleeping or self.is_dragging or self.is_switching or self.is_falling:
            return False
        if getattr(self, "_board_open", False):
            return False
        if self.current_state:
            return False
        return True

    def _pick_walk_target(self):
        left, right, _area = self._walk_area()
        current = self.x()
        if self.walk_activity == "high":
            span = (180, 560)
        else:
            span = (120, 480)
        for _ in range(4):
            direction = random.choice((-1, 1))
            distance = random.randint(*span)
            target = current + direction * distance
            if target < left or target > right:
                target = min(max(target, left), right)
            if abs(target - current) >= 60:
                return target
        # 站在角落时，往反方向找一个够远的点
        if current - left >= 60:
            return left
        if right - current >= 60:
            return right
        return None

    def start_walk(self, target_x=None, manual=False):
        """开始一段横向走动；manual=True 时即使积极性为 off 也允许。"""
        if not self._can_walk(manual=manual):
            return False
        if not self.isVisible():
            return False
        if target_x is None:
            target_x = self._pick_walk_target()
        if target_x is None:
            return False
        left, right, _area = self._walk_area()
        target_x = min(max(int(target_x), left), right)
        distance = target_x - self.x()
        if abs(distance) < 20:
            return False
        # 有荒原模型时只在荒原形态下散步：否则 JS 找不到 walk 剪辑，会退化成程序化假步态
        if (self._room_loaded and not self._in_udimo_mode
                and (self._persona != "room" or self._persona_wanted != "room"
                     or self._persona_ack_pending)):
            self._request_persona("room")
            return False
        self.walk_dir = 1 if distance > 0 else -1
        self.walk_target_x = target_x
        self._walk_x_float = float(self.x())
        self._walk_last = time.monotonic()
        self.walk_deadline = time.time() + 12
        self.is_walking = True
        self.idle_seconds = 0
        self.action_cooldown = max(self.action_cooldown, 2.0)
        cadence = max(2.2, min(3.2, 1.8 + self.walk_speed / 120.0))
        payload = {"direction": self.walk_dir, "speed": self.walk_speed,
                   "cadence": cadence, "effect": self.walk_effect,
                   "walkTimeScale": (self.room_info or {}).get("time_scale", 1.0)}
        self.play_js(f"if (window.startGait) window.startGait({json.dumps(payload)})")
        self.walk_timer.start()
        return True

    def face_towards(self, target_x):
        """让角色面向桌面上的某个点（只镜像朝向，不带动走路倾斜）。"""
        center = self.x() + self.width() / 2.0
        direction = 1 if target_x >= center else -1
        self.walk_dir = direction
        self.play_js(f"if (window.setFacing) window.setFacing({direction})")

    def stop_walk(self, reason=""):
        if not self.is_walking:
            return
        self.is_walking = False
        self.walk_timer.stop()
        self.play_js("if (window.stopGait) window.stopGait()")
        if self.walk_activity in WALK_PRESETS:
            lo, hi, _chance = self._walk_preset()
            self.next_walk_at = time.time() + random.uniform(lo, hi)
        else:
            self.next_walk_at = time.time() + 3600
        if reason == "edge":
            self.walk_dir = -self.walk_dir
            self.play_js(f"if (window.setGaitDirection) window.setGaitDirection({self.walk_dir})")
        if self._persona_wanted == "room":
            QTimer.singleShot(180, self._enter_peace_persona)

    def _walk_tick(self):
        if not self.is_walking:
            self.walk_timer.stop()
            return
        now = time.monotonic()
        dt = max(0.0, min(0.1, now - self._walk_last))
        self._walk_last = now
        if time.time() >= self.walk_deadline:
            self.stop_walk("timeout")
            return
        if self.is_dragging or self.is_sleeping or self.current_state or getattr(self, "_board_open", False):
            self.stop_walk("interrupt")
            return
        left, right, _area = self._walk_area()
        next_x = self._walk_x_float + self.walk_speed * dt * self.walk_dir
        clamped = min(max(next_x, left), right)
        edge_hit = abs(clamped - next_x) > 0.01
        reached = (self.walk_dir > 0 and clamped >= self.walk_target_x) or \
                  (self.walk_dir < 0 and clamped <= self.walk_target_x)
        if edge_hit:
            clamped = left if clamped <= left else right
        self._walk_x_float = clamped
        new_x = int(round(clamped))
        if new_x != self.x():
            self.move(new_x, self.y())
        if edge_hit:
            self.stop_walk("edge")
        elif reached:
            self.stop_walk("target")

    def toggle_walk(self):
        if self.is_walking:
            self.stop_walk("manual")
        else:
            self.start_walk(manual=True)

    def maybe_walk(self):
        if self._cross_talk_busy():
            return False
        if not self._can_walk():
            return False
        if time.time() < self.next_walk_at:
            return False
        _lo, _hi, chance = self._walk_preset()
        if random.random() >= chance:
            # 这次先不走，过几秒再掷一次，避免“到点必走”的机械感
            self.next_walk_at = time.time() + random.uniform(6, 14)
            return False
        return self.start_walk()

    def update_idle_state(self):
        if self._in_udimo_mode:
            return
        if self.current_state and time.time() >= self.state_exit_at:
            self.leave_state()
        if self.is_walking:
            # 走动算活动，不累积睡眠计时
            self.idle_seconds = 0
        if self.action_cooldown > 0:
            self.action_cooldown -= 1
            return
        if not self.is_sleeping and not self.is_switching and not self.is_walking:
            self.idle_seconds += 1
            if self.idle_seconds >= SLEEP_THRESHOLD: self.sleep()

    def sleep(self):
        if self._in_udimo_mode:
            return
        self.stop_walk("sleep")
        self.is_sleeping = True
        self.play_action('sleep')
        self.play_action_voice("sleep")

    def wake_up(self):
        if self.is_sleeping:
            self.is_sleeping = False
            pygame.mixer.stop()
            self.audio_end_time = 0
            self.audio_priority = 0
        self.idle_seconds = 0

    def random_action(self):
        if (self._in_udimo_mode or self.is_sleeping or self.is_dragging
                or self.is_switching or self.is_walking):
            return
        if self.action_cooldown > 0:  # 👈 核心：冷却中直接跳过，不许动！
            return
        if self._cross_talk_busy():
            return
        # 散步优先：到点了就出门溜达一圈，不再叠加 idle 动作
        if self.maybe_walk():
            return
        self.idle_seconds = self.idle_seconds // 2
        room_mode = self._persona == "room" and self._room_loaded

        # 小概率随机切换角色形态，让 idle 动作在 special/channel 间自然变化
        if self.character_states and not room_mode:
            roll = random.random()
            if not self.current_state and roll < 0.06:
                self.enter_state(random.choice(list(self.character_states)))
                return
            if self.current_state and roll < 0.10:
                self.leave_state()
                return

        # 15% 概率放个技能或大招（动作幅度大）
        if random.random() < 0.15 and self.skills_data:
            skill = random.choice(self.skills_data)
            self.execute_skill_from_board(skill["id"])
            return

        if room_mode:
            self.play_action(self._pick_room_action())
            return

        # 🎯 核心改进：动态生成安全的小动作池
        # 我们允许包含 idle, posture, giddy, victory, born 这些词根的动作（包括它们的 _special 变体）
        safe_prefixes = ["idle", "posture", "giddy", "victory", "born"]
        action_pool = []

        for anim in self.available_animations:
            # 1. 排除技能动作（已有独立逻辑）
            if anim.startswith(("skill", "unique")):
                continue

            # 2. 排除负面状态和睡眠（避免小人一直挨打或睡觉）
            if anim.startswith(("hit", "die", "freeze", "sleep")):
                continue

            # 3. 形态专属动作只在对应形态里用
            parsed = self.parse_state_anim(anim)
            if parsed:
                _action, state = parsed
                if not self.current_state or state != self.current_state:
                    continue

            # 4. 只要名字包含安全前缀（比如 idle_special, victory_special），就加入池子
            if any(anim.startswith(p) for p in safe_prefixes):
                action_pool.append(anim)

        # 5. 如果没找到（极小概率的极端模型），退回固定的 posture 兜底
        if action_pool:
            action = random.choice(action_pool)
        else:
            action = "posture"

        self.play_action(action)

    def play_js(self, js_code):
        self.web_view.page().runJavaScript(js_code)

    def update_gravity(self):
        if not self.is_falling:
            return

        try:
            # 1. 重力加速下落
            self.velocity_y += self.gravity

            # 👈 新增：记录整个下落过程中的最高速度
            if self.velocity_y > self.max_fall_speed:
                self.max_fall_speed = self.velocity_y

            new_y = self.y() + int(self.velocity_y)

            # 2. 横向惯性移动
            new_x = self.x() + int(self.velocity_x)
            self.velocity_x *= self.friction
            if abs(self.velocity_x) < 0.5:
                self.velocity_x = 0

            # 3. 屏幕边界碰撞检测
            screen = QApplication.screenAt(self.frameGeometry().center())
            if not screen: screen = QApplication.primaryScreen()
            geo = screen.availableGeometry()

            if new_x < geo.left():
                new_x = geo.left()
                self.velocity_x = -self.velocity_x * 0.6
            elif new_x + self.width() > geo.right():
                new_x = geo.right() - self.width()
                self.velocity_x = -self.velocity_x * 0.6

            # 4. Y轴落地判定（Q弹版本）
            ground_y = geo.bottom() - self.height()
            if new_y >= ground_y:
                self.move(new_x, ground_y)

                self.velocity_y = -self.velocity_y * 0.6
                self.velocity_x *= 0.7

                # 如果反弹速度太小，直接判定为彻底落地
                if abs(self.velocity_y) < 3:
                    self.is_falling = False
                    self.velocity_y = 0
                    self.velocity_x = 0
                    self.falltimes += 1 if self.falltimes <= 2 else 0

                    print(f"💥 彻底落地！本次最大下落速度: {self.max_fall_speed:.2f}")

                    # 🎯 核心修复：根据最大下落速度决定落地姿势
                    # 尤提姆阶段保持安静，落地不触发任何动作/语音
                    if self._in_udimo_mode:
                        pass
                    elif self.max_fall_speed > 42 and self.falltimes > 1:
                        # 极高高度：重重摔下（受击）
                        action = "hit"
                        self.play_action(action)
                        self.play_action_voice(action, force=True)
                        self.action_cooldown = 2.0

                    elif self.max_fall_speed > 26:
                        # 中等高度：直接摔晕/吓睡过去
                        print("😵 摔得有点晕，直接睡过去吧...")
                        if self.falltimes > 1:
                            self.sleep() # 👈 调用自带的 sleep 方法，会进入睡眠状态并播放语音

                    else:
                        # 极低高度：愣住/僵住（动静最小）
                        action = "freeze"
                        self.play_action(action)
                        self.play_action_voice(action, force=True)
                        self.action_cooldown = 1.0

                else:
                    print(f"🏀 弹跳！反弹速度: {self.velocity_y:.2f}")
            else:
                # 5. 还在空中，更新坐标
                self.move(new_x, new_y)

        except Exception as e:
            print(f"❌ 重力计算发生致命错误: {e}")
            self.is_falling = False

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.long_press_timer.stop()
            self.wake_up()
            was_udimo = self._press_was_udimo
            self._press_was_udimo = False

            if (not self.is_dragging and not self.long_press_triggered
                    and not self._in_udimo_mode and not was_udimo):
                # 普通点击（唤醒尤提姆的那次点击不追加动作）
                if self._room_loaded and self._persona == "room":
                    action = self._pick_room_action()
                    voice = "posture"
                else:
                    action = random.choice(["posture", "giddy"])
                    voice = action
                self.action_cooldown = 2.5
                self.play_action_voice(voice, force=True)  # 👈 强制打断
                self.play_action(action)
            elif self.is_dragging:
                # 拖拽松手
                screen = QApplication.screenAt(self.frameGeometry().center())
                if not screen: screen = QApplication.primaryScreen()
                ground_y = screen.availableGeometry().bottom() - self.height()

                if self.y() < ground_y - 10:
                    self.is_falling = True
                    self.velocity_y = 0
                    self.max_fall_speed = 0  # 👈 新增：每次掉落前重置记录
                    # 👈 核心：限制一下最大甩动速度，防止瞬间飞出宇宙
                    self.velocity_x = max(-30, min(30, self.velocity_x))
                else:
                    self.velocity_x = 0

            self.is_dragging = False
            event.accept()
    def closeEvent(self, event):
        """当触发退出时，确保托盘图标也一起清理掉"""
        self._note_interaction()
        if hasattr(self, 'tray_icon') and self.tray_icon.isVisible():
            self.tray_icon.hide()
        event.accept()
        if self._manager is not None:
            # 多角色：只移除这一只，由管理器决定是否整体退出
            self._manager.on_pet_closed(self)
        else:
            QApplication.quit()

    def moveEvent(self, event):
        super().moveEvent(event)
        # 桌宠被拖动/下落时，技能盘跟着走，避免压住字幕
        board = getattr(self, "skill_board", None)
        if board is not None and board.isVisible():
            board.reposition()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._note_interaction()
            self._udimo_interact()
            self._press_was_udimo = self._in_udimo_mode
            self.stop_walk("click")
            self.wake_up()
            # 🎯 新增：如果正在下落，按住了就暂停掉落
            self.is_falling = False
            self.velocity_y = 0

            self.press_pos = event.globalPosition().toPoint()
            self.drag_position = self.press_pos - self.frameGeometry().topLeft()
            self.is_dragging = False
            self.long_press_triggered = False
            self.long_press_timer.start(LONG_PRESS_MS)
            event.accept()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._note_interaction()
            self.stop_walk("chat")
            self.long_press_timer.stop()
            self.is_dragging = False
            if self._in_udimo_mode:
                # 双击同样只触发变身，聊天等变完身再说
                self._udimo_interact()
                event.accept()
                return

            # 弹出我们自定义的、定位在头顶的输入框
            dialog = ChatDialog(self)
            dialog.exec()

            event.accept()

    def mouseMoveEvent(self, event):
        if event.buttons() == Qt.LeftButton:
            if (event.globalPosition().toPoint() - self.press_pos).manhattanLength() > 5:
                self.stop_walk("drag")
                self.is_dragging = True
                self.long_press_timer.stop()

                # 👈 新增：计算鼠标横向拖拽的速度
                current_mouse_x = event.globalPosition().toPoint().x()
                self.velocity_x = (current_mouse_x - self.last_mouse_x) * 0.8  # 系数可以微调
                self.last_mouse_x = current_mouse_x

                self.move(event.globalPosition().toPoint() - self.drag_position)
            event.accept()

    def _character_groups(self, char_root="characters"):
        """按基础角色名给已安装皮肤分组（切换/添加伙伴菜单共用同一规则）。"""
        groups = {}
        if os.path.exists(char_root):
            for d in sorted(d for d in os.listdir(char_root)
                            if os.path.isdir(os.path.join(char_root, d))):
                base = re.sub(r'(_\d+)?(_insight2)?$', '', d) or d
                groups.setdefault(base, []).append(d)
        return groups

    def contextMenuEvent(self, event):
        print("【UI】触发右键菜单")
        self._note_interaction()
        self.stop_walk("menu")
        self.wake_up()
        self._udimo_interact()
        menu = QMenu(self)
        menu.setStyleSheet(
            "QMenu { background-color: #333; color: white; border: 1px solid #555; } QMenu::item:selected { background-color: #555; } QMenu::separator { height: 1px; background: #555; margin: 5px 0; }")

        groups = self._character_groups()

        # 1. 切换角色：同一角色的皮肤收进一个二级菜单
        switch_menu = menu.addMenu(i18n.t("menu_switch_char"))
        for base in sorted(groups):
            items = groups[base]
            if len(items) == 1:
                name = items[0]
                action = QAction(name, self)
                if name == self.current_char:
                    action.setCheckable(True)
                    action.setChecked(True)
                action.triggered.connect(lambda checked, n=name: self.switch_character(n))
                switch_menu.addAction(action)
                continue
            sub_menu = switch_menu.addMenu(base)
            for name in items:
                action = QAction(name, self)
                if name == self.current_char:
                    action.setCheckable(True)
                    action.setChecked(True)
                action.triggered.connect(lambda checked, n=name: self.switch_character(n))
                sub_menu.addAction(action)

        # 1.5 多角色共存：添加伙伴（同样按角色分类）/ 关闭当前角色
        if self._manager is not None:
            add_menu = menu.addMenu(i18n.t("menu_add_pet"))
            if not self._manager.can_add():
                cap_act = add_menu.addAction(i18n.t("menu_add_pet_cap", max=MAX_PETS))
                cap_act.setEnabled(False)
            else:
                for base in sorted(groups):
                    items = groups[base]
                    if len(items) == 1:
                        name = items[0]
                        act = QAction(name, self)
                        act.triggered.connect(lambda checked, n=name: self._manager.add_companion(n))
                        add_menu.addAction(act)
                        continue
                    sub_menu = add_menu.addMenu(base)
                    for name in items:
                        act = QAction(name, self)
                        act.triggered.connect(lambda checked, n=name: self._manager.add_companion(n))
                        sub_menu.addAction(act)

        menu.addSeparator()

        # 2. 播放动作（荒原/战斗分组，包含普通动作和连招）
        if self.available_animations:
            anim_menu = menu.addMenu(i18n.t("menu_actions"))

            uniques = sorted([a for a in self.available_animations if a.startswith("unique")],
                             key=lambda x: [int(c) if c.isdigit() else c for c in re.split(r'(\d+)', x)])
            other_anims = [a for a in self.available_animations if a not in uniques]
            has_room = self._room_loaded and bool(self.room_animations)

            if has_room:
                room_menu = anim_menu.addMenu(i18n.t("menu_actions_room"))
                for a in self.room_animations:
                    if a in ("walk", "sleep"):
                        continue
                    act = QAction(a, self)
                    act.triggered.connect(lambda checked, name=a: self._play_room_action(name))
                    room_menu.addAction(act)
                target = anim_menu.addMenu(i18n.t("menu_actions_fight"))
            else:
                target = anim_menu

            for a in other_anims:
                act = QAction(a, self)
                if has_room:
                    act.triggered.connect(lambda checked, name=a: self._play_combat_action(name))
                else:
                    act.triggered.connect(lambda checked, name=a: self.play_action(name))
                target.addAction(act)

            if uniques:
                target.addSeparator()
                combo_act = QAction(f"🔥 {i18n.t('menu_play')} ({len(uniques)})", self)
                if has_room:
                    combo_act.triggered.connect(lambda: self._run_combat(lambda: self.play_sequence(uniques)))
                else:
                    combo_act.triggered.connect(lambda: self.play_sequence(uniques))
                target.addAction(combo_act)

        # 2.5 切换角色形态（special / channel …）
        if self.character_states:
            state_menu = menu.addMenu(i18n.t("menu_states"))
            for state in self.character_states:
                label = self.STATE_LABELS.get(state, state)
                act = QAction(label, self)
                act.setCheckable(True)
                act.setChecked(state == self.current_state)
                act.triggered.connect(lambda checked, s=state: self._run_combat(lambda s=s: self.enter_state(s)))
                state_menu.addAction(act)
            if self.current_state:
                back_act = QAction(i18n.t("menu_state_off"), self)
                back_act.triggered.connect(lambda: self._run_combat(self.leave_state))
                state_menu.addAction(back_act)

        # 2.6 散步（手动）
        walk_label = i18n.t("menu_walk_stop") if self.is_walking else i18n.t("menu_walk")
        walk_act = QAction(walk_label, self)
        walk_act.triggered.connect(self.toggle_walk)
        menu.addAction(walk_act)

        # 3. 闲聊分类
        chats = self.char_config.get("idle_chats", {})
        if chats:
            chat_menu = menu.addMenu(i18n.t("menu_idle_chat"))
            for key, pool in chats.items():
                act = QAction(key, self)
                act.triggered.connect(lambda checked, p=pool: self.play_sound(os.path.splitext(random.choice(p))[0]))
                chat_menu.addAction(act)

        # 4. 播放所有语音
        if self.sound_cache:
            sound_menu = menu.addMenu(i18n.t("menu_sounds"))
            for s_name in sorted(self.sound_cache.keys()):
                act = QAction(s_name, self)
                act.triggered.connect(lambda checked, name=s_name: self.play_sound(name))
                sound_menu.addAction(act)

        menu.addSeparator()
        stop_action = QAction(i18n.t("menu_stop_talk"), self)
        stop_action.triggered.connect(self.stop_ai_speaking)
        menu.addAction(stop_action)

        forget_action = QAction(i18n.t("menu_forget"), self)
        forget_action.triggered.connect(self.forget_ai_history)
        menu.addAction(forget_action)

        # 多宠模式：关闭小人固定放在最底部（只关这一只，真正退出由面板负责）；
        # 旧版单宠模式保留下方的整体退出。
        if self._manager is not None:
            close_act = QAction(i18n.t("menu_close_pet"), self)
            close_act.triggered.connect(self.close)
            menu.addAction(close_act)
        else:
            exit_action = QAction(i18n.t("menu_quit"), self)
            exit_action.triggered.connect(self.quit_app)
            menu.addAction(exit_action)

        menu.exec(event.globalPos())


def _sanitize_roster(entries, char_root="characters", limit=MAX_PETS - 1):
    """过滤伙伴名单：只保留已安装且路径安全的角色目录，去重并限量。"""
    result = []
    if not isinstance(entries, list) or limit <= 0:
        return result
    for name in entries:
        if not isinstance(name, str) or not name or os.path.basename(name) != name:
            continue
        if name in result:
            continue
        if not os.path.isdir(os.path.join(char_root, name)):
            continue
        if len(result) >= limit:
            break
        result.append(name)
    return result


# ================= 桌宠互聊 =================
class CrossTalkManager:
    """多只桌宠之间的自发闲聊：先走到一起，再随机 2~4 句；AI 优先，失败回退本地台词。"""

    AI_TIMEOUT_MS = 12000
    SESSION_MAX_SEC = 90.0
    GATHER_MAX_SEC = 12.0

    def __init__(self, manager):
        self.manager = manager
        self.busy = False
        self.level = crosstalk.DEFAULT_LEVEL
        self.wait_scale = 1.0  # 测试用：缩放字幕/语音之间的等待
        self.rng = random
        self._token = 0
        self._timer = QTimer()
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timer)
        self._session_deadline = 0.0
        self._gather_deadline = 0.0
        self._participants = []
        self._line_speakers = []
        self._transcript = []  # [(name, line)]
        self._workers = []
        self._line_dur = 4.0
        self._walk_backup = {}

    # ---- 调度 ----
    def start(self):
        self.level = self._current_level()
        restored = len(getattr(self.manager, "pets", [])) > 1
        self._schedule(crosstalk.first_delay(self.level, self.rng, restored=restored))

    def _current_level(self):
        try:
            cfg = i18n.load_app_config(DATA_DIR)
        except Exception:
            cfg = {}
        return crosstalk.normalize_level(cfg.get("cross_talk"))

    def _schedule(self, delay):
        # off 时保留 60s 低频轮询：面板改回开启后无需重启桌宠
        self._timer.start(int(max(1.0, delay if delay is not None else 60.0) * 1000))

    def _on_timer(self):
        if self.busy:
            return
        self.level = self._current_level()
        if self.level == "off":
            self._schedule(None)
            return
        now = time.time()
        eligible = [pet for pet in getattr(self.manager, "pets", [])
                    if crosstalk.is_eligible(pet, now)]
        if len(eligible) < 2:
            self._schedule(crosstalk.next_delay(self.level, self.rng))
            return
        self._begin(crosstalk.pick_participants(eligible, self.rng))

    def _begin(self, participants):
        self.busy = True
        self._token += 1
        self._participants = list(participants)
        self._line_speakers = [participants[i]
                               for i in crosstalk.plan_lines(participants, self.rng)]
        self._transcript = []
        self._session_deadline = time.time() + self.GATHER_MAX_SEC + self.SESSION_MAX_SEC
        self._gather_deadline = time.time() + self.GATHER_MAX_SEC
        print(f"【互聊】集合：{len(participants)} 只，{len(self._line_speakers)} 句")
        self._gather(participants, self._token)

    # ---- 集合 ----
    def _gather(self, participants, token):
        """参与者先走向彼此中点两侧；已经够近时保持原位，不把大家拆开。"""
        if not participants:
            self._start_lines(token)
            return
        ordered = sorted(participants, key=lambda pet: pet.x() + pet.width() / 2)
        centers = [pet.x() + pet.width() / 2 for pet in ordered]
        anchor = sum(centers) / len(centers)
        spacing = max(90, int(min(pet.width() for pet in ordered) * 0.55))
        desired_spread = spacing * (len(ordered) - 1)
        moving = 0
        if centers[-1] - centers[0] > desired_spread:
            for i, pet in enumerate(ordered):
                target = int(round(anchor - pet.width() / 2
                                   + (i - (len(ordered) - 1) / 2) * spacing))
                try:
                    left, right, _area = pet._walk_area()
                    target = min(max(target, left), right)
                except Exception:
                    pass
                speed = getattr(pet, "walk_speed", 55)
                self._walk_backup[id(pet)] = speed
                pet.walk_speed = gather_walk_speed(speed)
                started = False
                try:
                    started = pet.start_walk(target_x=target, manual=True)
                except Exception:
                    started = False
                if started:
                    moving += 1
                else:
                    self._restore_speed(pet)
        if moving == 0:
            self._start_lines(token)
            return
        QTimer.singleShot(80, lambda: self._gather_tick(token))

    def _gather_tick(self, token):
        if token != self._token or not self.busy:
            return
        walking = [pet for pet in self._participants if getattr(pet, "is_walking", False)]
        if walking and time.time() < self._gather_deadline:
            QTimer.singleShot(80, lambda: self._gather_tick(token))
            return
        for pet in self._participants:
            try:
                if getattr(pet, "is_walking", False):
                    pet.stop_walk("cross_talk")
            except Exception:
                pass
        self._restore_speeds()
        QTimer.singleShot(int(350 * self.wait_scale), lambda: self._start_lines(token))

    def _start_lines(self, token):
        if token != self._token or not self.busy:
            return
        centers = [pet.x() + pet.width() / 2 for pet in self._participants]
        anchor = sum(centers) / len(centers) if centers else 0
        for pet in self._participants:
            try:
                pet.face_towards(anchor)
            except Exception:
                pass
        self._next_line(token, 0)

    def _restore_speed(self, pet):
        speed = self._walk_backup.pop(id(pet), None)
        if speed is not None:
            pet.walk_speed = speed

    def _restore_speeds(self):
        for pet in self._participants:
            self._restore_speed(pet)

    def _next_line(self, token, index):
        if token != self._token or not self.busy:
            return
        if time.time() > self._session_deadline:
            self._finish("timeout")
            return
        while index < len(self._line_speakers) and not self._still_valid(self._line_speakers[index]):
            index += 1
        if index >= len(self._line_speakers):
            self._finish("done")
            return
        if len([pet for pet in self._participants if self._still_valid(pet)]) < 2:
            self._finish("participants")
            return
        speaker = self._line_speakers[index]
        if self._ai_ready():
            self._speak_ai(token, index, speaker)
        else:
            self._speak_canned_from(token, index)

    def _ai_ready(self):
        cfg = AI_CONFIG or {}
        return bool(cfg.get("api_key") or AI_API_KEY)

    def _still_valid(self, pet):
        if pet not in getattr(self.manager, "pets", []):
            return False
        for attr in ("is_sleeping", "is_dragging", "is_switching", "is_walking", "_in_udimo_mode"):
            if getattr(pet, attr, False):
                return False
        visible = getattr(pet, "isVisible", None)
        return not (callable(visible) and not visible())

    @staticmethod
    def _display_name(pet, lang):
        return persona.display_name(
            getattr(pet, "lore", None), lang, getattr(pet, "current_char", "") or "")

    def _speak_ai(self, token, index, speaker):
        cfg = dict(AI_CONFIG or {})
        cfg["max_tokens"] = ai_max_tokens(cfg.get("max_tokens"), AI_CROSS_TALK_MIN_TOKENS)
        lang = i18n.reply_lang(getattr(speaker, "app_config", None))
        speaker_name = self._display_name(speaker, lang)
        partners = [self._display_name(pet, lang) for pet in self._participants
                    if pet is not speaker and self._still_valid(pet)]
        fresh_lore = getattr(speaker, "lore", None)
        try:
            fresh = persona.load_lore(speaker.char_dir, speaker.char_config)
            if fresh is not None:
                fresh_lore = fresh
                speaker.lore = fresh
        except Exception:
            pass
        messages = persona.build_cross_talk_messages(
            speaker_name, partners, crosstalk.transcript_text(self._transcript),
            lore=fresh_lore, subtitles=getattr(speaker, "subtitle_cache", None),
            state=getattr(speaker, "current_state", ""), lang=lang,
            char_dir=getattr(speaker, "char_dir", None),
            char_config=getattr(speaker, "char_config", None))
        done = []

        def settle():
            if done:
                return False
            done.append(True)
            return token == self._token and self.busy

        def on_reply(reply):
            if not settle():
                return
            text = crosstalk.clean_line(reply, names=[speaker_name] + partners)
            if not text:
                self._speak_canned_from(token, index)
                return
            self._transcript.append((speaker_name, text))
            self._deliver(speaker, text)
            self._advance(token, index)

        def on_failed(reason):
            if not settle():
                return
            print(f"【互聊】AI 失败({reason})，回退本地台词")
            self._speak_canned_from(token, index)

        worker = AIChatWorker(messages, cfg)
        worker.reply_received.connect(on_reply)
        worker.failed.connect(on_failed)
        self._workers.append(worker)
        QTimer.singleShot(self.AI_TIMEOUT_MS, lambda: on_failed("timeout"))
        worker.start()

    def _deliver(self, speaker, text):
        self._line_dur = crosstalk.line_duration(text)
        gesture = "giddy" if self.rng.random() < 0.5 else "posture"
        try:
            speaker.play_js(f"window.showSubtitleStream({json.dumps(text)}, {self._line_dur})")
            speaker.play_action(gesture)
        except Exception:
            pass

    def _advance(self, token, index):
        gap = self._line_dur + self.rng.uniform(1.0, 1.8)
        delay = max(0.0, gap * self.wait_scale)
        QTimer.singleShot(int(delay * 1000), lambda: self._next_line(token, index + 1))

    def _speak_canned_from(self, token, index):
        """从第 index 句起全部改播本地台词（无 AI / AI 失败 / 空回复）。"""
        if token != self._token or not self.busy:
            return
        while index < len(self._line_speakers) and not self._still_valid(self._line_speakers[index]):
            index += 1
        if index >= len(self._line_speakers):
            self._finish("done")
            return
        speaker = self._line_speakers[index]
        played = False
        try:
            line = speaker.pick_idle_chat_line()
            if line:
                played = speaker.play_sound(os.path.splitext(line)[0], priority=10)
                if played:
                    speaker.play_action("posture")
        except Exception:
            played = False
        if played:
            wait = max(1.5, getattr(speaker, "audio_end_time", 0.0) - time.time())
        else:
            wait = 0.3
        delay = (wait + self.rng.uniform(1.0, 1.8)) * self.wait_scale
        QTimer.singleShot(int(max(0.0, delay) * 1000),
                          lambda: self._speak_canned_from(token, index + 1))

    def cancel(self, reason="user"):
        if not self.busy:
            return
        self._token += 1
        for pet in self._participants:
            try:
                pet.play_js("window.hideSubtitle()")
            except Exception:
                pass
        self._finish(reason)

    def _finish(self, reason):
        for pet in self._participants:
            try:
                if getattr(pet, "is_walking", False):
                    pet.stop_walk("cross_talk")
            except Exception:
                pass
        self._restore_speeds()
        for pet in self._participants:
            try:
                pet.play_js("window.hideSubtitle()")
            except Exception:
                pass
        for worker in self._workers:
            try:
                if worker.isRunning():
                    worker.cancel()
            except Exception:
                pass
        self._workers = []
        self.busy = False
        self._participants = []
        self._line_speakers = []
        self._transcript = []
        self.level = self._current_level()
        print(f"【互聊】结束({reason})")
        self._schedule(crosstalk.next_delay(self.level, self.rng, after_talk=True))


# ================= 多角色管理 =================
class PetManager:
    """单进程内多窗口共存：共享 HTTP 服务器，伙伴名录持久化，托盘统一管理。"""

    def __init__(self, app):
        self.app = app
        self.pets = []
        self.cross_talk = CrossTalkManager(self)
        self.tray_icon = None
        self.tray_menu = None
        self._tray_refresh_pending = False
        self.roster_path = os.path.join(DATA_DIR, "pets_roster.json")

    # ---- 生命周期 ----
    def start(self):
        self.create_pet()
        for name in self._load_roster():
            if not self.can_add():
                break
            self.create_pet(initial_char=name)
        self.refresh_tray()
        self.cross_talk.start()

    def can_add(self):
        return len(self.pets) < MAX_PETS

    def create_pet(self, initial_char=None):
        if not self.can_add():
            return None
        pet = DesktopPet(manager=self, initial_char=initial_char)
        self.pets.append(pet)
        if len(self.pets) > 1:
            self._cascade_position(pet)
        pet.show()
        return pet

    def add_companion(self, char_name):
        if not self.can_add():
            return None
        if not os.path.isdir(os.path.join("characters", char_name)):
            return None
        pet = self.create_pet(initial_char=char_name)
        if pet is not None:
            self.save_roster()
            self.refresh_tray()
        return pet

    def on_pet_closed(self, pet):
        self.cross_talk.cancel("closed")
        if pet in self.pets:
            self.pets.remove(pet)
        pet.deleteLater()
        self.save_roster()
        # 面板才是真正的退出入口：关小人只把（可能隐藏的）面板呼出
        self._notify_panel_show()
        if not self.pets:
            QApplication.quit()
            return
        self.refresh_tray()

    def close_all(self):
        self.cross_talk.cancel("closed")
        for pet in list(self.pets):
            pet.close()

    def _notify_panel_show(self):
        socket = QLocalSocket()
        socket.connectToServer("Reverse1999PetPanel_IPC")
        if socket.waitForConnected(1000):
            socket.write(b"SHOW")
            socket.flush()
            socket.waitForBytesWritten(1000)
            socket.disconnectFromServer()

    # ---- 伙伴名录（userdata/pets_roster.json；第一只为主宠，不记录）----
    def _load_roster(self):
        try:
            with open(self.roster_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return []
        entries = data.get("companions") if isinstance(data, dict) else data
        return _sanitize_roster(entries)

    def save_roster(self):
        companions = [p.current_char for p in self.pets[1:] if p.current_char]
        try:
            os.makedirs(DATA_DIR, exist_ok=True)
            with open(self.roster_path, "w", encoding="utf-8") as f:
                json.dump({"companions": _sanitize_roster(companions)},
                          f, ensure_ascii=False, indent=2)
        except OSError as e:
            print(f"⚠️ 保存伙伴名单失败: {e}")

    # ---- 摆放与托盘 ----
    def _cascade_position(self, pet):
        anchor = self.pets[0]
        n = len(self.pets) - 1
        x = anchor.x() + 60 * n
        y = max(anchor.y() - 40 * n, 0)
        screen = QApplication.screenAt(anchor.frameGeometry().center()) or QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = min(max(x, geo.left()), max(geo.left(), geo.right() - pet.width()))
            y = min(max(y, geo.top()), max(geo.top(), geo.bottom() - pet.height()))
        pet.move(x, y)

    def refresh_tray(self):
        # 延迟重建：可能正从托盘菜单的动作回调进来，不能当场销毁正在使用的 QMenu
        if self._tray_refresh_pending:
            return
        self._tray_refresh_pending = True
        QTimer.singleShot(0, self._refresh_tray_now)

    def _refresh_tray_now(self):
        self._tray_refresh_pending = False
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        if self.tray_icon is None:
            self.tray_icon = QSystemTrayIcon()
            self.tray_icon.activated.connect(self._on_tray_activated)
        icon = None
        if self.pets:
            headicon = os.path.join("characters", self.pets[0].current_char, "headicon.webp")
            if os.path.exists(headicon):
                icon = QIcon(headicon)
        if icon is None:
            icon = QApplication.instance().style().standardIcon(QStyle.SP_ComputerIcon)
        self.tray_icon.setIcon(icon)
        names = "、".join(p.current_char for p in self.pets if p.current_char)
        self.tray_icon.setToolTip(i18n.t("tray_tooltip", name=names))
        # 托盘不接管菜单所有权：必须保留 Python 引用，防止被 GC 后悬空
        self.tray_menu = self._build_tray_menu()
        self.tray_icon.setContextMenu(self.tray_menu)
        self.tray_icon.show()

    def _build_tray_menu(self):
        menu = QMenu()
        menu.setStyleSheet(
            "QMenu { background-color: #333; color: white; border: 1px solid #555; } QMenu::item:selected { background-color: #555; } QMenu::separator { height: 1px; background: #555; margin: 5px 0; }")
        act_panel = QAction(i18n.t("menu_open_panel"), menu)
        act_panel.triggered.connect(self._show_panel)
        menu.addAction(act_panel)
        menu.addSeparator()
        for i, pet in enumerate(self.pets):
            name = pet.current_char or f"#{i + 1}"
            act = QAction(name, menu)
            act.setCheckable(True)
            act.setChecked(pet.isVisible())
            act.triggered.connect(lambda checked, p=pet: self._set_pet_visible(p, checked))
            menu.addAction(act)
        menu.addSeparator()
        close_act = QAction(i18n.t("menu_close_all"), menu)
        close_act.triggered.connect(self.close_all)
        menu.addAction(close_act)
        return menu

    def _show_panel(self):
        if self.pets:
            self.pets[0].show_panel()

    def _set_pet_visible(self, pet, visible):
        if pet.isVisible() != bool(visible):
            if not visible:
                self.cross_talk.cancel("hidden")
            pet.setVisible(bool(visible))
            self.refresh_tray()

    def _on_tray_activated(self, reason):
        if reason == QSystemTrayIcon.DoubleClick:
            any_visible = any(p.isVisible() for p in self.pets)
            for p in self.pets:
                p.setVisible(not any_visible)
            self.refresh_tray()


def start_pet():
    ensure_web_assets()
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    server_thread = threading.Thread(target=start_server, daemon=True)
    server_thread.start()

    app = QApplication(sys.argv)
    # 多角色同屏：最后一个窗口关闭时由 PetManager 决定是否退出
    app.setQuitOnLastWindowClosed(False)
    manager = PetManager(app)
    manager.start()
    app.exec()

if __name__ == '__main__':
    start_pet()