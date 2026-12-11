import os,sys
import re
import json
import html as _html
import time
import requests
import urllib3
import shutil
from urllib.parse import quote, unquote, urljoin, urlsplit
from concurrent.futures import ThreadPoolExecutor

import persona
import app_paths
def get_base_dir():
    """获取程序所在的绝对根目录（兼容打包和源码运行）"""
    if getattr(sys, 'frozen', False):
        # 如果被打包成了 exe，返回 exe 所在的目录
        return os.path.dirname(sys.executable)
    else:
        # 如果是源码运行，返回当前脚本所在目录
        return os.path.dirname(os.path.abspath(__file__))

BASE_DIR = get_base_dir()
# 默认校验 TLS；仅显式设置 REVERSE1999_SPIDER_INSECURE=1 时才关闭（自签代理调试）
VERIFY_TLS = os.environ.get("REVERSE1999_SPIDER_INSECURE", "").strip().lower() not in (
    "1", "true", "yes", "on",
)
if not VERIFY_TLS:
    urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# ================= 配置区 =================
# 首次启动（打包后尤其）可能还没有 setting.txt：不能因为读配置失败就崩掉整个进程
CHAR_URL_BASE = ""
CHAR_NAME = "unknown"
try:
    with open(app_paths.setting_path(), 'r', encoding='utf-8') as f:
        lines = f.readlines()
    if len(lines) >= 2:
        # 🎯 核心：取第二行作为 URL
        CHAR_URL_BASE = lines[1].strip()
        match = re.search(r'/profiles/([^/?]+)', CHAR_URL_BASE)
        CHAR_NAME = match.group(1).replace('.', '_') if match else "unknown"
except FileNotFoundError:
    pass
except Exception as e:
    print(f"⚠️ 读取 setting.txt 失败，使用默认空配置: {e}")
# ==========================================

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Referer": "https://uttu.merui.net/"
}

_WINDOWS_RESERVED_NAMES = (
    {"con", "prn", "aux", "nul"}
    | {f"com{i}" for i in range(1, 10)}
    | {f"lpt{i}" for i in range(1, 10)}
)


def _is_windows_reserved(name):
    stem = str(name or "").split(".", 1)[0].strip().lower()
    return stem in _WINDOWS_RESERVED_NAMES


def _safe_https_url(url, base="https://uttu.merui.net/"):
    """只允许 merui 域名的 https 地址，挡住 HTML 注入的任意下载目标。"""
    text = str(url or "").strip()
    if not text:
        return ""
    try:
        parts = urlsplit(urljoin(base, text))
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return ""
    if parts.scheme != "https" or port not in (None, 443):
        return ""
    if parts.username or parts.password:
        return ""
    if host != "merui.net" and not host.endswith(".merui.net"):
        return ""
    return parts.geturl()


def _safe_profile_slug(value):
    """校验 UTTU slug；返回 (url_slug, dir_slug) 或 ("", "")。"""
    text = str(value or "").strip().replace(" ", "_")
    text = text.replace("\u2019", "").replace("'", "").strip("/")
    if not text or text in (".", "..") or len(text) > 128:
        return "", ""
    if re.search(r'[\\/:*?"<>|\x00-\x1f%#?]', text):
        return "", ""
    dir_slug = text.replace(".", "_")
    if not dir_slug or _is_windows_reserved(dir_slug):
        return "", ""
    return text, dir_slug


def _safe_asset_id(value):
    text = str(value or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", text):
        return ""
    if _is_windows_reserved(text):
        return ""
    return text


def _safe_rel_path(value):
    """校验远程相对路径：拒绝 ..、反斜杠、空段和 Windows 非法字符。"""
    text = unquote(str(value or "").strip()).lstrip("/")
    if not text or len(text) > 512 or "\\" in text:
        return ""
    parts = text.split("/")
    if any(part in ("", ".", "..") for part in parts):
        return ""
    if any(re.search(r'[\x00-\x1f<>:"|?*]', part) for part in parts):
        return ""
    return text


def _safe_file_name(value):
    text = unquote(str(value or "").strip())
    if not text or text in (".", "..") or len(text) > 200:
        return ""
    if text != os.path.basename(text) or text.rstrip(" .") != text:
        return ""
    if re.search(r'[\\/:*?"<>|\x00-\x1f]', text):
        return ""
    if _is_windows_reserved(text):
        return ""
    return text


def _is_under_characters(path):
    try:
        root = os.path.realpath(os.path.join(BASE_DIR, "characters"))
        real = os.path.realpath(path)
        common = os.path.commonpath([root, real])
    except (OSError, ValueError):
        return False
    norm_root = os.path.normcase(root)
    return os.path.normcase(common) == norm_root and os.path.normcase(real) != norm_root


def _udimo_atlas_ok(uid, session=None):
    """探测某个衣装 id 是否存在对应的尤提姆（udimo）模型。"""
    uid = _safe_asset_id(uid)
    if not uid:
        return False
    url = _safe_https_url(f"https://model.merui.net/udimo/{uid}/{uid}.atlas")
    if not url:
        return False
    getter = session.get if session is not None else requests.get
    try:
        resp = getter(url, headers=HEADERS, timeout=(5, 20), verify=VERIFY_TLS, stream=True)
    except Exception:
        return False
    try:
        if resp.status_code != 200:
            return False
        text = resp.raw.read(4096, decode_content=True).decode('utf-8', 'ignore')
        return _atlas_ok(text)
    except Exception:
        return False
    finally:
        resp.close()


def _udimo_missing(folder, uid):
    """返回尤提姆模型缺失或为空的文件后缀列表。"""
    uid = _safe_asset_id(uid)
    if not uid:
        return ['skel', 'atlas', 'webp']
    missing = []
    for ext in ('skel', 'atlas', 'webp'):
        path = os.path.join(folder, 'udimo', f"{uid}.{ext}")
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            missing.append(ext)
    return missing


def _download_udimo(uid, folder, force=False, log=None):
    """下载尤提姆模型到 <皮肤目录>/udimo/；返回是否完整。"""
    uid = _safe_asset_id(uid)
    if not uid:
        return False
    base_url = f"https://model.merui.net/udimo/{uid}/{uid}"
    dest_dir = os.path.join(folder, 'udimo')
    for ext in ('skel', 'atlas', 'webp'):
        dest = os.path.join(dest_dir, f"{uid}.{ext}")
        if not force and os.path.exists(dest) and os.path.getsize(dest) > 0:
            continue
        if not download_file(f"{base_url}.{ext}", dest, retries=3):
            _say(log, f"[INSTALL]   ⚠️ 尤提姆下载失败：{uid}.{ext}")
    return not _udimo_missing(folder, uid)


# ================= 荒原（room）模型：社区解包仓库 =================
# 仅本机个人使用：资源写入 git-ignored 的 characters/，不随程序分发。
ROOM_REPO = "myssal/Reverse-1999-CN-Asset"
ROOM_BRANCHES = ("master", "main")
ROOM_HOSTS = {"raw.githubusercontent.com", "api.github.com"}
ROOM_TIMEOUT = (3, 10)
ROOM_INDEX_TTL = 7 * 24 * 3600
# 连续失败后的冷却；调试时可用 REVERSE1999_ROOM_RETRY_SEC 覆盖（秒）
try:
    ROOM_RETRY_SEC = int(os.environ.get("REVERSE1999_ROOM_RETRY_SEC", "60"))
except ValueError:
    ROOM_RETRY_SEC = 60
ROOM_RETRY_SEC = max(1, min(ROOM_RETRY_SEC, 3600))
_ROOM_INDEX_RETRY_AT = 0.0
_ROOM_DL_FAILS = 0
_ROOM_DL_RETRY_AT = 0.0


def room_retry_label():
    seconds = int(ROOM_RETRY_SEC)
    if seconds < 120:
        return f"{seconds} 秒"
    return f"{max(1, round(seconds / 60))} 分钟"
ROOM_INDEX_NAME = ".room_index.json"
ROOM_HEADERS = {
    "User-Agent": HEADERS["User-Agent"],
    "Accept": "application/vnd.github+json",
}


def _safe_room_url(url):
    """只允许社区资源仓库的 https 地址（独立于 merui 白名单）。"""
    text = str(url or "").strip()
    if not text:
        return ""
    try:
        parts = urlsplit(text)
        host = (parts.hostname or "").lower()
        port = parts.port
    except ValueError:
        return ""
    if parts.scheme != "https" or port not in (None, 443):
        return ""
    if parts.username or parts.password:
        return ""
    if host not in ROOM_HOSTS:
        return ""
    return parts.geturl()


def _room_raw(path, branch="master"):
    return _safe_room_url(
        f"https://raw.githubusercontent.com/{ROOM_REPO}/{branch}/"
        f"{quote(str(path or '').lstrip('/'), safe='/')}")


def _room_api(path):
    return _safe_room_url(f"https://api.github.com/repos/{ROOM_REPO}/{str(path or '').lstrip('/')}")


def _room_get_text(url):
    url = _safe_room_url(url)
    if not url:
        return None
    try:
        resp = requests.get(url, headers=ROOM_HEADERS, timeout=ROOM_TIMEOUT, verify=VERIFY_TLS)
        if resp.status_code == 200 and resp.text:
            return resp.text
    except Exception:
        pass
    return None


def _room_get_json(url):
    text = _room_get_text(url)
    if not text:
        return None
    try:
        return json.loads(text)
    except Exception:
        return None


def _room_download(url, save_path):
    """下载单个荒原文件（.part + replace），失败返回 False。"""
    url = _safe_room_url(url)
    if not url or not _is_under_characters(save_path):
        return False
    tmp_path = save_path + ".part"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=ROOM_TIMEOUT,
                            verify=VERIFY_TLS, stream=True)
        resp.raise_for_status()
        os.makedirs(os.path.dirname(save_path), exist_ok=True)
        with open(tmp_path, "wb") as f:
            for chunk in resp.iter_content(chunk_size=16384):
                if chunk:
                    f.write(chunk)
        resp.close()
        if not os.path.exists(tmp_path) or os.path.getsize(tmp_path) <= 0:
            return False
        os.replace(tmp_path, save_path)
        return True
    except Exception:
        return False
    finally:
        if os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass


def _room_basename(dir_name):
    """roles 目录去掉 v<ver>_ 前缀后，就是模型文件 basename。"""
    return re.sub(r"^v\d+a\d+_", "", str(dir_name or "").strip())


def _room_page_names(atlas_text):
    """从 atlas 文本提取贴图页名（形如 302001.png）。"""
    pages = []
    for line in (atlas_text or "").splitlines():
        name = line.strip()
        if not name or ":" in name:
            continue
        if name.lower().endswith((".png", ".webp", ".jpg", ".jpeg")):
            if name not in pages:
                pages.append(name)
    return pages


def _room_parse_arcanist(data, branch):
    """ArcanistMap.json → {model_id: {"dir": "roles/...", "branch": ...}}。"""
    entries = {}
    if not isinstance(data, list):
        return entries
    for char in data:
        if not isinstance(char, dict):
            continue
        for skin in char.get("live2d") or []:
            if not isinstance(skin, dict):
                continue
            sid = _safe_asset_id(skin.get("id"))
            spine_url = str(skin.get("spine") or "")
            match = re.search(r"/(?:tree|blob)/[^/]+/(roles/[^/?#]+)", spine_url)
            if sid and match:
                entries.setdefault(sid, {"dir": match.group(1), "branch": branch})
    return entries


def _room_fetch_index():
    """映射文件优先（一次 raw 下载）；失败时退回 git tree 目录扫描。"""
    for branch in ROOM_BRANCHES:
        entries = _room_parse_arcanist(
            _room_get_json(_room_raw("mappings/ArcanistMap.json", branch)), branch)
        if entries:
            return {"fetched_at": time.time(), "source": "arcanist",
                    "branch": branch, "entries": entries}
    for branch in ROOM_BRANCHES:
        root = _room_get_json(_room_api(f"git/trees/{branch}"))
        roles_sha = ""
        for item in (root or {}).get("tree") or []:
            if item.get("path") == "roles" and item.get("type") == "tree":
                roles_sha = item.get("sha") or ""
                break
        if not roles_sha:
            continue
        roles = _room_get_json(_room_api(f"git/trees/{roles_sha}"))
        entries = {}
        for item in (roles or {}).get("tree") or []:
            if item.get("type") != "tree":
                continue
            name = str(item.get("path") or "")
            match = re.search(r"(?<!\d)(\d{6})(?!\d)", name)
            if match:
                entries.setdefault(match.group(1), {"dir": f"roles/{name}", "branch": branch})
        if entries:
            return {"fetched_at": time.time(), "source": "tree",
                    "branch": branch, "entries": entries}
    return {}


def _room_index_entries(char_root, refresh=False, log=None):
    global _ROOM_INDEX_RETRY_AT
    data = _load_json(os.path.join(char_root, ROOM_INDEX_NAME), {})
    if not isinstance(data, dict):
        data = {}
    entries = data.get("entries") if isinstance(data.get("entries"), dict) else {}
    fresh = (time.time() - float(data.get("fetched_at") or 0)) < ROOM_INDEX_TTL
    if entries and fresh and not refresh:
        return entries
    if not entries and time.time() < _ROOM_INDEX_RETRY_AT:
        return entries
    new_data = _room_fetch_index()
    new_entries = new_data.get("entries") or {}
    if new_entries:
        _ROOM_INDEX_RETRY_AT = 0.0
        try:
            os.makedirs(char_root, exist_ok=True)
            with open(os.path.join(char_root, ROOM_INDEX_NAME), "w", encoding="utf-8") as f:
                json.dump(new_data, f, ensure_ascii=False, indent=2)
        except Exception:
            pass
        return new_entries
    _ROOM_INDEX_RETRY_AT = time.time() + ROOM_RETRY_SEC
    if not entries:
        _say(log, "[ROOM] ⚠️ 无法获取荒原资源索引（网络不可用或被限流）")
    return entries


def _room_dir_listing(entry):
    branch = entry.get("branch") or ROOM_BRANCHES[0]
    data = _room_get_json(_room_api(
        f"contents/{entry.get('dir')}?ref={quote(branch, safe='')}"))
    if not isinstance(data, list):
        return []
    return [str(item.get("name") or "") for item in data if isinstance(item, dict)]


def _room_pick_assets(names, basename):
    skel = f"{basename}_room.skel"
    atlas = f"{basename}.atlas"
    if skel not in names:
        skel = next((n for n in names if n.endswith("_room.skel")), "")
    if atlas not in names:
        atlases = [n for n in names if n.endswith(".atlas") and "_fight" not in n]
        atlas = atlases[0] if atlases else ""
    return skel, atlas


def _room_missing(folder, entry):
    """荒原条目是否缺文件（含 atlas 引用的贴图页）。"""
    if not isinstance(entry, dict):
        return True
    rels = []
    for key in ("skel", "atlas"):
        rel = str(entry.get(key) or "").replace("\\", "/")
        norm = os.path.normpath(rel).replace("\\", "/")
        if not norm or norm.startswith("../") or os.path.isabs(norm):
            return True
        rels.append(rel)
    for rel in rels:
        path = os.path.join(folder, rel)
        if not os.path.isfile(path) or os.path.getsize(path) == 0:
            return True
    atlas_path = os.path.join(folder, rels[1])
    try:
        with open(atlas_path, "r", encoding="utf-8", errors="replace") as f:
            atlas_text = f.read()
    except Exception:
        return True
    pages = _room_page_names(atlas_text)
    if not pages:
        return True
    page_dir = os.path.dirname(atlas_path)
    for page in pages:
        page_name = _safe_file_name(page)
        path = os.path.join(page_dir, page_name) if page_name else ""
        if not page_name or not os.path.isfile(path) or os.path.getsize(path) == 0:
            return True
    return False


def _download_room(model_id, folder, entry, log=None, should_stop=None):
    """下载荒原模型到 <角色目录>/room/；校验通过后返回 config.room 条目。"""
    mid = _safe_asset_id(model_id)
    if not mid or not isinstance(entry, dict) or not entry.get("dir"):
        return None
    branch = entry.get("branch") or ROOM_BRANCHES[0]
    dir_path = str(entry.get("dir") or "").strip("/")
    if not dir_path.startswith("roles/") or ".." in dir_path:
        return None
    base_name = _room_basename(os.path.basename(dir_path))
    if not _safe_file_name(base_name):
        return None
    room_dir = os.path.join(folder, "room")
    try:
        os.makedirs(room_dir, exist_ok=True)
    except Exception:
        return None

    tmp_skel = os.path.join(room_dir, ".tmp_room.skel")
    tmp_atlas = os.path.join(room_dir, ".tmp_room.atlas")
    tmp_pages = []

    def cleanup():
        for path in [tmp_skel, tmp_atlas] + tmp_pages:
            try:
                if os.path.exists(path):
                    os.remove(path)
            except Exception:
                pass

    skel_name = f"{base_name}_room.skel"
    atlas_name = f"{base_name}.atlas"
    if not _room_download(_room_raw(f"{dir_path}/{skel_name}", branch), tmp_skel):
        skel_name, atlas_name = _room_pick_assets(_room_dir_listing(entry), base_name)
        if not skel_name or not atlas_name:
            cleanup()
            return None
        if not _room_download(_room_raw(f"{dir_path}/{skel_name}", branch), tmp_skel):
            cleanup()
            return None
    if should_stop is not None and should_stop():
        cleanup()
        return None
    if not _room_download(_room_raw(f"{dir_path}/{atlas_name}", branch), tmp_atlas):
        cleanup()
        return None

    try:
        with open(tmp_skel, "rb") as f:
            skel_bytes = f.read()
    except Exception:
        cleanup()
        return None
    if (len(skel_bytes) < 1024 or b"4.2." not in skel_bytes[:64]
            or not any(tag in skel_bytes for tag in
                       (b"walk", b"run", b"move", b"march", b"stroll"))):
        _say(log, f"[ROOM] ⚠️ {mid} 骨骼版本或行走动画校验失败")
        cleanup()
        return None

    try:
        with open(tmp_atlas, "r", encoding="utf-8", errors="replace") as f:
            atlas_text = f.read()
    except Exception:
        cleanup()
        return None
    pages = _room_page_names(atlas_text)
    if not pages:
        cleanup()
        return None

    commits = []
    for page in pages:
        page_name = _safe_file_name(page)
        if not page_name:
            cleanup()
            return None
        tmp_page = os.path.join(room_dir, ".tmp_room_" + page_name)
        if not _room_download(_room_raw(f"{dir_path}/{page}", branch), tmp_page):
            cleanup()
            return None
        tmp_pages.append(tmp_page)
        commits.append((tmp_page, os.path.join(room_dir, page_name)))
    if should_stop is not None and should_stop():
        cleanup()
        return None

    try:
        os.replace(tmp_skel, os.path.join(room_dir, f"{base_name}_room.skel"))
        os.replace(tmp_atlas, os.path.join(room_dir, f"{base_name}.atlas"))
        for tmp_page, final_page in commits:
            os.replace(tmp_page, final_page)
    except Exception:
        cleanup()
        return None
    return {
        "id": mid,
        "skel": f"room/{base_name}_room.skel",
        "atlas": f"room/{base_name}.atlas",
    }


def _voice_url(lang, path):
    if lang not in ("zh", "en"):
        return ""
    safe_path = _safe_rel_path(path)
    if not safe_path:
        return ""
    return f"https://voice.merui.net/{lang}/{quote(safe_path, safe='/')}.ogg"


def download_file(url, save_path, retries=1, overwrite=False):
    """下载文件；overwrite=True 时强制覆盖旧文件（用于语言迁移）。

    先写 .part 临时文件，确认非空后再替换，避免中断留下 0 字节的“假文件”。
    """
    url = _safe_https_url(url)
    if not url or not _is_under_characters(save_path):
        return False
    if not overwrite and os.path.exists(save_path) and os.path.getsize(save_path) > 0:
        return True
    tmp_path = save_path + '.part'
    for _attempt in range(max(1, int(retries))):
        try:
            response = requests.get(url, stream=True, timeout=10, headers=HEADERS, verify=VERIFY_TLS)
            response.raise_for_status()
            os.makedirs(os.path.dirname(save_path), exist_ok=True)
            with open(tmp_path, 'wb') as f:
                for chunk in response.iter_content(chunk_size=8192):
                    if chunk:
                        f.write(chunk)
            if not os.path.exists(tmp_path) or os.path.getsize(tmp_path) <= 0:
                continue
            os.replace(tmp_path, save_path)
            return True
        except Exception:
            pass
        finally:
            if os.path.exists(tmp_path):
                try:
                    os.remove(tmp_path)
                except Exception:
                    pass
    return False

# ================= 角色故事 / 档案抓取（纯 requests，不需要 Playwright） =================
def _say(log, message):
    """统一的日志出口：无控制台（打包 windowed）时静默，面板传入回调时走回调。"""
    if log is not None:
        try:
            log(message)
            return
        except Exception:
            pass
    if not sys.stdout:
        return
    try:
        print(message)
    except Exception:
        pass


def _attr(text, name):
    """读取 HTML 属性，兼容带引号 / 不带引号两种写法。"""
    match = re.search(re.escape(name) + r'=(?:"([^"]*)"|([^\s>]+))', text or '')
    if not match:
        return None
    value = match.group(1) if match.group(1) is not None else match.group(2)
    return _html.unescape(value)


def http_get(url, timeout=(5, 40), retries=3, log=None):
    """带重试的 GET，返回文本或 None。"""
    url = _safe_https_url(url)
    if not url:
        _say(log, "[LORE] 拒绝非 merui https 请求")
        return None
    last_error = ''
    for attempt in range(retries):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=timeout, verify=VERIFY_TLS)
            if resp.status_code == 200 and resp.text:
                return resp.text
            last_error = f"请求返回 {resp.status_code}"
        except Exception as e:
            last_error = f"请求失败({attempt + 1}/{retries}): {e}"
        time.sleep(0.5 * (attempt + 1))
    _say(log, f"[LORE] {last_error}: {url}")
    return None


def _strip_tags(text):
    return re.sub(r'<[^>]+>', '', text or '')


def html_to_text(content):
    """把故事章节的 HTML 转成适合喂给模型的纯文本，保留“名字：台词”对白。"""
    text = content or ''
    text = re.sub(r'<br\s*/?>', '\n', text, flags=re.I)
    text = re.sub(r'<div[^>]*class="[^"]*music-cue[^"]*"[^>]*>.*?</div>', '', text, flags=re.S)
    text = re.sub(r'<div[^>]*class="[^"]*location-label[^"]*"[^>]*>(.*?)</div>',
                  lambda m: '\n【' + _strip_tags(m.group(1)).strip() + '】\n', text, flags=re.S)
    text = re.sub(r'<img[^>]*>', '', text, flags=re.I)
    text = re.sub(r'<b[^>]*>(.*?)</b>', lambda m: _strip_tags(m.group(1)), text, flags=re.S)
    text = re.sub(r'<[^>]+>', '', text)
    text = _html.unescape(text)
    text = re.sub(r'[ \t\u3000]+', ' ', text)
    text = re.sub(r'\n[ ]+', '\n', text)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def parse_profile(html):
    """从角色主页解析档案属性、简介与生日信。"""
    profile = {'tags': [], 'birthday_letters': []}

    profile['id'] = int(_attr(html, 'data-profile-id') or 0) or None
    profile['name_en'] = _attr(html, 'data-profile-name') or ''
    profile['rarity'] = int(_attr(html, 'data-profile-rarity') or 0) or None
    profile['race'] = _attr(html, 'data-race') or ''

    tags_raw = _attr(html, 'data-character-tags')
    if tags_raw:
        try:
            profile['tags'] = json.loads(tags_raw)
        except Exception:
            profile['tags'] = []

    desc = ''
    match = re.search(r'<meta[^>]+(?:property|name)="(?:og:)?description"[^>]+content="([^"]*)"', html or '', re.I)
    if match:
        desc = _html.unescape(match.group(1)).strip()
    profile['description'] = desc

    for index, tag in enumerate(re.findall(r'<p[^>]*birthday-letter-text[^>]*>', html or ''), 1):
        text = (_attr(tag, 'data-zh') or '').strip()
        text_en = (_attr(tag, 'data-en') or '').strip()
        if text or text_en:
            profile['birthday_letters'].append({'index': index, 'zh': text, 'en': text_en})
    return profile


def parse_garments(html):
    """解析角色主页里的衣装/形态列表。"""
    raw = _attr(html, 'data-garments-data')
    if not raw:
        return []
    try:
        items = json.loads(raw)
    except Exception:
        return []
    garments = []
    for item in items or []:
        if not isinstance(item, dict):
            continue
        try:
            gid = str(int(item.get('id')))
        except Exception:
            gid = str(item.get('id') or '')
        gid = _safe_asset_id(gid)
        if not gid:
            continue
        name = item.get('name') or {}
        if isinstance(name, str):
            name = {'zh': name}
        garments.append({
            'id': gid,
            'category': str(item.get('category') or ''),
            'name_zh': (name.get('zh') or name.get('en') or gid),
            'name_en': (name.get('en') or gid),
            'description': item.get('description') or {},
        })
    return garments


SKILL_ALT_MAP = [
    ("ultimate", "unique"),
    ("extra skill", "skill4"),
    ("pursuit", "pursuit"),
]


def _skill_id_from_alt(alt):
    alt_l = (alt or '').lower()
    for key, sid in SKILL_ALT_MAP:
        if key in alt_l:
            return sid
    match = re.search(r'skill\s*(\d+)', alt_l)
    if match:
        return f"skill{match.group(1)}"
    return None


def _clean_game_text(text):
    """清理游戏文本中的富文本标记，例如 <id:0>、<color=#fff>。"""
    text = text or ''
    text = re.sub(r'<[^>]*>', '', text)
    text = re.sub(r'\s+', ' ', text).strip()
    return text


def _json_field(block, attr_name):
    raw = _attr(block, attr_name)
    if not raw:
        return ''
    try:
        data = json.loads(raw)
    except Exception:
        return _clean_game_text(raw)
    if isinstance(data, dict):
        return _clean_game_text(data.get('zh') or data.get('en') or '')
    return _clean_game_text(str(data))


def _json_field_lang(block, attr_name, lang):
    """取多语言 JSON 字段里的指定语言。"""
    raw = _attr(block, attr_name)
    if not raw:
        return ''
    try:
        data = json.loads(raw)
    except Exception:
        return ''
    if isinstance(data, dict):
        return _clean_game_text(data.get(lang) or '')
    return ''


def parse_skill_cards(html):
    """解析技能卡：名称/属性/机制/风味/图标。"""
    cards = []
    if not html:
        return cards
    starts = [m.start() for m in re.finditer(r'class="[^"]*skill-card[^"]*"', html)]
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else min(len(html), start + 6000)
        block = html[start:end]
        name_zh = _json_field(block, 'data-skill-name')
        if not name_zh:
            continue
        attr = (_attr(block, 'data-skill-attribute') or '').strip().lower()
        detail = _json_field(block, 'data-skill-detail')
        desc = _json_field(block, 'data-skill-desc')

        icon_url, skill_id = '', None
        for img in re.findall(r'<img[^>]*>', block):
            alt = _attr(img, 'alt') or ''
            src = _attr(img, 'src') or ''
            candidate = _skill_id_from_alt(alt)
            if candidate and src:
                skill_id = candidate
                icon_url = src
                break
        if not skill_id:
            continue

        cards.append({
            'id': skill_id,
            'name': name_zh,
            'name_en': _json_field_lang(block, 'data-skill-name', 'en'),
            'type': 'ultimate' if skill_id == 'unique' else (attr or 'attack'),
            'detail': detail,
            'detail_en': _json_field_lang(block, 'data-skill-detail', 'en'),
            'desc': desc,
            'desc_en': _json_field_lang(block, 'data-skill-desc', 'en'),
            'icon_url': icon_url,
        })
    # 同一 id 只保留第一张
    unique, seen = [], set()
    for card in cards:
        if card['id'] in seen:
            continue
        seen.add(card['id'])
        unique.append(card)
    return unique


VOICE_CATEGORY_RULES = [
    ("first encounter", "born"),
    ("deployment", "pre_battle"),
    ("select ultimate", "select_unique"),
    ("select 3-star", "skill3"),
    ("select incantation", "select_skill"),
    ("cast ultimate", "unique"),
    ("cast arcane skill ii", "skill2"),
    ("cast arcane skill i", "skill1"),
    ("attacked", "hit"),
    ("battle victory", "victory"),
    ("morning", "morning"),
    ("night", "night"),
]


def _voice_category(title):
    title_l = (title or '').lower()
    for keyword, category in VOICE_CATEGORY_RULES:
        if keyword in title_l:
            return category
    return "default"


def parse_voice_panels(html):
    """解析语音页：按衣装面板分组，返回 {panel_index: [rows]}。"""
    panels = {}
    if not html:
        return panels
    starts = [m.start() for m in re.finditer(r'class="[^"]*voice-garment-panel[^"]*"', html)]
    if not starts:
        starts = [0]
        chunks = [html]
    else:
        chunks = []
        for index, start in enumerate(starts):
            end = starts[index + 1] if index + 1 < len(starts) else len(html)
            chunks.append(html[start:end])

    for index, chunk in enumerate(chunks):
        panel_index_raw = _attr(chunk, 'data-garment-index')
        try:
            panel_index = int(panel_index_raw) if panel_index_raw is not None else index
        except Exception:
            panel_index = index
        rows = []
        row_starts = [m.start() for m in re.finditer(r'class="[^"]*voice-line-row[^"]*"', chunk)]
        if not row_starts:
            continue
        for r_index, r_start in enumerate(row_starts):
            r_end = row_starts[r_index + 1] if r_index + 1 < len(row_starts) else min(len(chunk), r_start + 4000)
            row = chunk[r_start:r_end]
            audio = _safe_rel_path(_attr(row, 'data-audio-path'))
            zh = _attr(row, 'data-zh')
            en = _attr(row, 'data-en')
            if not audio or not (zh or en):
                continue
            title = ''
            match = re.search(r'<span[^>]*>(.*?)</span>', row, re.S)
            if match:
                title = _strip_tags(match.group(1)).strip()
            rows.append({
                'title': title or 'Untitled',
                'audio_path': audio,
                'zh': (zh or '').strip(),
                'en': (en or '').strip(),
                'category': _voice_category(title),
            })
        if rows:
            panels[panel_index] = rows
    return panels


def parse_voice_garment_names(html):
    """返回 {panel_index: 衣装名}，用于把语音面板对应到皮肤目录。

    名字挂在语音页的 tab 按钮上（voice-garment-tab），而不是面板容器上。
    """
    names = {}
    if not html:
        return names
    starts = [m.start() for m in re.finditer(r'class="[^"]*voice-garment-tab[^"]*"', html)]
    for index, start in enumerate(starts):
        end = starts[index + 1] if index + 1 < len(starts) else min(len(html), start + 3000)
        chunk = html[start:end]
        pidx_raw = _attr(chunk, 'data-garment-index')
        try:
            pidx = int(pidx_raw) if pidx_raw is not None else index
        except Exception:
            pidx = index
        names[pidx] = _attr(chunk, 'data-voice-garment-name') or ''
    return names


def _garment_folder(slug, garment):
    """决定皮肤目录名：默认 -> slug，洞悉 -> slug_insight2，其余 -> slug_<id>。"""
    gid = _safe_asset_id(garment.get('id'))
    category = (garment.get('category') or '').lower()
    if category == 'insight' or gid.endswith('02'):
        return f"{slug}_insight2"
    if category == 'default' or gid.endswith('01'):
        return slug
    return f"{slug}_{gid}" if gid else f"{slug}_extra"



def parse_story_index(html):
    """解析故事详情页，返回 (中文标题, [部分编号...])。"""
    parts = sorted({int(n) for n in re.findall(r'part=(\d+)', html or '')})
    title = ''
    match = re.search(r'<h1[^>]*>(.*?)</h1>', html or '', re.S)
    if match:
        title = _strip_tags(match.group(1)).strip()
    return title, parts


def parse_story_part(html):
    """故事正文在 <script> 内嵌 JSON 里，找到含 chapters 的那块并解析。"""
    if not html:
        return None
    for block in re.findall(r'<script[^>]*>(.*?)</script>', html, re.S):
        text = block.strip()
        if not text.startswith('{') or '"chapters"' not in text[:400]:
            continue
        try:
            data = json.loads(text)
        except Exception:
            continue
        if isinstance(data, dict) and isinstance(data.get('chapters'), list):
            return data
    return None


def _find_base_dir(char_root, dir_slug):
    """确定共享 lore 的基准目录（如 marsha，而不是 marsha_312703）。"""
    if os.path.isdir(os.path.join(char_root, dir_slug)):
        return dir_slug
    if os.path.isdir(char_root):
        candidates = [d for d in os.listdir(char_root)
                      if re.match(r'^%s(_\d+)?$' % re.escape(dir_slug), d)]
        if candidates:
            return sorted(candidates, key=len)[0]
    return dir_slug


def _collect_voice_lines(char_root, base_dir_name, profile_url, log=None):
    """优先解析语音页（含类别与标题），失败时回退到已下载的 subtitles.json。"""
    lines = []
    voice_url = (profile_url or '').split('?')[0] + '?page=info&tab=voice'
    html = http_get(voice_url, log=log)
    panels = parse_voice_panels(html) if html else {}
    for rows in panels.values():
        for row in rows:
            path = _safe_rel_path(row.get('audio_path') or '')
            if not path:
                continue
            filename = _safe_file_name(path.rsplit('/', 1)[-1] + '.ogg')
            if not filename:
                continue
            lines.append({
                'category': row.get('category') or 'default',
                'title': row.get('title') or '',
                'file': filename,
                'zh': row.get('zh') or '',
                'en': row.get('en') or '',
                'url': _voice_url('zh', path),
                'url_en': _voice_url('en', path),
            })
    if lines:
        return lines

    subs_path = os.path.join(char_root, base_dir_name, 'subtitles.json')
    if os.path.exists(subs_path):
        try:
            with open(subs_path, 'r', encoding='utf-8') as f:
                subtitles = json.load(f)
            for fname, value in subtitles.items():
                if isinstance(value, dict):
                    zh = (value.get('zh') or '').strip()
                    en = (value.get('en') or '').strip()
                else:
                    zh = (value or '').strip()
                    en = ''
                if not zh and not en:
                    continue
                safe_name = _safe_file_name(fname)
                if not safe_name:
                    continue
                category = re.split(r'[_.]', safe_name)[0] or 'default'
                lines.append({'category': category, 'title': '', 'file': safe_name,
                              'zh': zh, 'en': en, 'url': '', 'url_en': ''})
        except Exception as e:
            _say(log, f"[LORE] 读取 subtitles.json 失败: {e}")
    return lines


def _update_config_bases(char_root, dir_slug, base_dir_name, log=None):
    """给所有同角色皮肤目录的 config.json 补 base 字段，让它们共享 lore。"""
    if not os.path.isdir(char_root):
        return
    pattern = re.compile(r'^%s(_\d+)?(_insight2)?$' % re.escape(dir_slug))
    for folder in os.listdir(char_root):
        if not pattern.match(folder):
            continue
        config_path = os.path.join(char_root, folder, 'config.json')
        if not os.path.exists(config_path):
            continue
        try:
            with open(config_path, 'r', encoding='utf-8') as f:
                config = json.load(f)
            config['base'] = base_dir_name
            with open(config_path, 'w', encoding='utf-8') as f:
                json.dump(config, f, indent=4, ensure_ascii=False)
        except Exception as e:
            _say(log, f"[LORE] 更新 {folder}/config.json 失败: {e}")


def slug_from_name(name):
    """把角色显示名转成 UTTU profile slug（与站点前端一致）。"""
    text = re.sub(r"<[^>]+>", "", str(name or "")).strip()
    text = text.lower().replace(" ", "_")
    text = text.replace("\u2019", "").replace("'", "")
    return text


def _js_array_to_json(text):
    """把形如 [{ID:1,Name:"x",...}] 的 JS 对象数组转成 JSON 文本。"""
    return re.sub(r"([{,])([A-Za-z_][A-Za-z0-9_]*):", r'\1"\2":', text)


def _extract_js_array(html, marker):
    """从 html 里找 marker（如 'const T=['）后的 [...]，按方括号配对截取。"""
    index = html.find(marker)
    if index < 0:
        return ""
    start = html.find("[", index)
    if start < 0:
        return ""
    depth, in_string, escaped = 0, False, False
    for pos in range(start, len(html)):
        ch = html[pos]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "[":
            depth += 1
        elif ch == "]":
            depth -= 1
            if depth == 0:
                return html[start:pos + 1]
    return ""


def fetch_character_list(log=None):
    """从 /profiles/ 的 inline script 解析全部角色，返回列表（按中文名排序）。"""
    html = http_get("https://uttu.merui.net/profiles/", log=log)
    if not html:
        _say(log, "[LIST] ❌ 角色列表页抓取失败")
        return []
    raw = _extract_js_array(html, "const T=[")
    if not raw:
        _say(log, "[LIST] ❌ 页面里没有找到角色数组（站点结构可能已变）")
        return []
    try:
        data = json.loads(_js_array_to_json(raw))
    except Exception as e:
        _say(log, f"[LIST] ❌ 角色数组解析失败: {e}")
        return []

    items = []
    for entry in data:
        try:
            profile_id = int(entry.get("ID") or 0)
        except Exception:
            profile_id = 0
        name = entry.get("Name") or ""
        locale = entry.get("LocaleName") or {}
        name_en = str(locale.get("en") or name or "")
        name_zh = str(locale.get("zh") or name_en or "")
        slug, _dir_slug = _safe_profile_slug(slug_from_name(name))
        if not slug:
            continue
        items.append({
            "slug": slug,
            "profile_id": profile_id,
            "name_en": name_en,
            "name_zh": name_zh,
            "rarity": entry.get("Rarity"),
            "tags": entry.get("Tags") or [],
            "headicon_id": profile_id * 100 + 1 if profile_id else 0,
        })
    items.sort(key=lambda item: (item.get("name_zh") or item.get("slug") or ""))
    _say(log, f"[LIST] ✅ 获取到 {len(items)} 个角色")
    return items


ANECDOTE_INDEX_URL = "https://uttu.merui.net/story/anecdote/"
ANECDOTE_CACHE = os.path.join(BASE_DIR, "characters", ".anecdote_cache.json")


def fetch_anecdote_index(log=None, force=False):
    """返回有轶事的 slug 集合；结果缓存 7 天，失败时回退旧缓存。"""
    cache = None
    try:
        if os.path.exists(ANECDOTE_CACHE):
            with open(ANECDOTE_CACHE, "r", encoding="utf-8") as f:
                cache = json.load(f)
    except Exception:
        cache = None
    if cache and not force and time.time() - float(cache.get("fetched_at") or 0) < 7 * 86400:
        return set(cache.get("slugs") or [])

    html = http_get(ANECDOTE_INDEX_URL, log=log)
    if not html:
        if cache:
            _say(log, "[ANECDOTE] ⚠️ 索引抓取失败，使用本地缓存")
            return set(cache.get("slugs") or [])
        return set()
    slugs = sorted(set(re.findall(r"anecdote/([a-z0-9_\-]+)", html)))
    try:
        os.makedirs(os.path.dirname(ANECDOTE_CACHE), exist_ok=True)
        with open(ANECDOTE_CACHE, "w", encoding="utf-8") as f:
            json.dump({"slugs": slugs, "fetched_at": time.time()}, f, ensure_ascii=False)
    except Exception:
        pass
    _say(log, f"[ANECDOTE] 索引：{len(slugs)} 个角色有轶事")
    return set(slugs)


def parse_anecdote_page(html):
    """解析轶事阅读页内嵌 JSON，要求 type == anecdote。"""
    if not html:
        return None
    for block in re.findall(r"<script[^>]*>(.*?)</script>", html, re.S):
        text = block.strip()
        if not text.startswith("{") or '"chapters"' not in text:
            continue
        try:
            data = json.loads(text)
        except Exception:
            continue
        if isinstance(data, dict) and data.get("type") == "anecdote":
            return data
    return None


def fetch_anecdote(base_slug, log=None):
    """抓取角色轶事（中文页 + 英文页），返回 [{...}]；没有则返回 []。"""
    slug = (base_slug or "").strip()
    if not re.fullmatch(r"[a-z0-9_-]{1,128}", slug):
        return []
    index = fetch_anecdote_index(log=log)
    if slug not in index:
        return []

    base = f"https://uttu.merui.net/story/anecdote/{quote(slug, safe='')}/"
    zh_html = http_get(f"{base}chs?part=1", log=log)
    en_html = http_get(f"{base}en?part=1", log=log)
    zh_data = parse_anecdote_page(zh_html)
    en_data = parse_anecdote_page(en_html)
    if not zh_data:
        _say(log, f"[ANECDOTE] ⚠️ {slug} 的正文解析失败")
        return []

    en_by_number = {}
    for chapter in (en_data or {}).get("chapters") or []:
        number = str(chapter.get("number") or "")
        if number:
            en_by_number[number] = {
                "title": (chapter.get("title") or "").strip(),
                "text": html_to_text(chapter.get("content") or ""),
            }
    en_front = (en_data or {}).get("frontmatter") or {}

    chapters = []
    for chapter in zh_data.get("chapters") or []:
        body = html_to_text(chapter.get("content") or "")
        if not body:
            continue
        number = str(chapter.get("number") or len(chapters) + 1)
        info = en_by_number.get(number) or {}
        chapters.append({
            "title": (chapter.get("title") or "").strip(),
            "title_en": info.get("title") or "",
            "text": body,
            "text_en": info.get("text") or "",
        })
    if not chapters:
        _say(log, f"[ANECDOTE] ⚠️ {slug} 没有解析到正文")
        return []

    front = zh_data.get("frontmatter") or {}
    entry = {
        "slug": slug,
        "title_zh": front.get("localeTitle") or front.get("title") or "",
        "title_en": en_front.get("title") or front.get("title") or "",
        "label": front.get("label") or "",
        "description": front.get("description") or "",
        "description_en": en_front.get("description") or "",
        "url": f"{base}chs?part=1",
        "chapters": chapters,
    }
    _say(log, f"[ANECDOTE] ✅ {entry['title_zh'] or slug}（{len(chapters)} 章）")
    return [entry]


def fetch_lore(target=None, force=False, log=None, should_stop=None):
    """抓取角色档案 + 故事 + 生日信 + 语音台词，写入 characters/<base>/lore.json。"""
    target = (target or CHAR_URL_BASE or '').strip()
    if not target:
        _say(log, "[LORE] ❌ 没有可用的角色地址")
        return False

    match = re.search(r'/profiles/([^/?#]+)', target)
    raw_slug = match.group(1) if match else target.strip('/').split('/')[-1]
    raw_slug, dir_slug = _safe_profile_slug(raw_slug)
    if not raw_slug:
        _say(log, "[LORE] ❌ 非法或无法识别角色 slug")
        return False
    quoted = quote(raw_slug, safe='')
    char_root = os.path.join(BASE_DIR, 'characters')
    base_dir_name = _find_base_dir(char_root, dir_slug)
    base_dir = os.path.join(char_root, base_dir_name)
    lore_path = os.path.join(base_dir, 'lore.json')

    if not os.path.isdir(base_dir):
        _say(log, f"[LORE] ❌ 角色目录还不存在：characters/{base_dir_name}，请先运行 --install")
        return False

    if os.path.exists(lore_path) and not force:
        _say(log, f"[LORE] 已存在，跳过：{os.path.relpath(lore_path, BASE_DIR)}（--force 可覆盖）")
        return True

    profile_url = f"https://uttu.merui.net/profiles/{quoted}/"
    story_url = f"https://uttu.merui.net/story/character/{quoted}/"
    _say(log, f"[LORE] 开始抓取 {raw_slug} 的档案与故事...")

    profile = {'tags': [], 'birthday_letters': []}
    garments = []
    profile_html = http_get(profile_url, log=log)
    if profile_html:
        profile = parse_profile(profile_html)
        garments = parse_garments(profile_html)
        _say(log, f"[LORE] 档案：{profile.get('name_en') or raw_slug}，稀有度 {profile.get('rarity')}，"
                  f"标签 {profile.get('tags')}，生日信 {len(profile.get('birthday_letters') or [])} 封，"
                  f"衣装 {len(garments)} 件")
    else:
        _say(log, "[LORE] ⚠️ 档案页抓取失败，继续尝试故事")

    story = None
    title_en = ''
    title_zh = ''
    index_html = http_get(story_url, log=log)
    if not index_html:
        _say(log, "[LORE] ⚠️ 该角色没有角色故事（可能是未实装故事的角色）")
    else:
        title_zh, part_numbers = parse_story_index(index_html)
        first_part = part_numbers[0] if part_numbers else 1
        # 故事阅读器的 ?part=N 只是锚点：一页里就内嵌了全部章节，逐个 part 请求会拿到同一份 JSON。
        story_html = http_get(f"{story_url}chs?part={first_part}", log=log)
        en_by_number = {}
        en_front = {}
        en_html = http_get(f"{story_url}en?part={first_part}", log=log)
        if en_html:
            en_data = parse_story_part(en_html)
            if en_data:
                en_front = en_data.get('frontmatter') or {}
                for chapter in en_data.get('chapters') or []:
                    number = str(chapter.get('number') or '')
                    en_text = html_to_text(chapter.get('content') or '')
                    if number and en_text:
                        en_by_number[number] = {
                            'title': (chapter.get('title') or '').strip(),
                            'text': en_text,
                        }
        if story_html:
            data = parse_story_part(story_html or '')
            front = (data or {}).get('frontmatter') or {}
            part_items = []
            for chapter in (data or {}).get('chapters') or []:
                body = html_to_text(chapter.get('content') or '')
                if not body:
                    continue
                number = str(chapter.get('number') or len(part_items) + 1)
                title = (chapter.get('title') or '').strip()
                en_info = en_by_number.get(number) or {}
                part_items.append({
                    'number': number,
                    'title': title,
                    'title_en': en_info.get('title') or '',
                    'chapters': [{
                        'title': title,
                        'title_en': en_info.get('title') or '',
                        'text': body,
                        'text_en': en_info.get('text') or '',
                    }],
                })
                _say(log, f"[LORE] 第 {number} 部分：{title or '（未命名）'}")
            if part_items:
                title_zh = front.get('localeTitle') or title_zh
                title_en = en_front.get('title') or front.get('title') or ''
                story = {
                    'title_zh': title_zh,
                    'title_en': title_en,
                    'url': f"{story_url}chs?part={part_items[0]['number']}",
                    'description': front.get('description') or '',
                    'description_en': en_front.get('description') or '',
                    'parts': part_items,
                }
            else:
                _say(log, "[LORE] ⚠️ 故事页里没有解析到正文")
        else:
            _say(log, "[LORE] ⚠️ 故事页抓取失败")

    voice_lines = _collect_voice_lines(char_root, base_dir_name, profile_url, log=log)
    _say(log, f"[LORE] 语音台词：{len(voice_lines)} 条")

    anecdotes = []
    try:
        anecdotes = fetch_anecdote(dir_slug, log=log)
    except Exception as e:
        _say(log, f"[ANECDOTE] ⚠️ 轶事抓取异常（不影响角色故事）: {e}")

    name_zh = ''
    if story:
        try:
            _own, name_zh = persona.extract_character_lines({'story': story, 'name_zh': ''})
        except Exception:
            name_zh = ''

    lore = {
        'schema': 3,
        'slug': dir_slug,
        'name_en': profile.get('name_en') or raw_slug,
        'name_zh': name_zh or '',
        'profile': {
            'id': profile.get('id'),
            'rarity': profile.get('rarity'),
            'race': profile.get('race') or '',
            'tags': profile.get('tags') or [],
            'description': profile.get('description') or '',
        },
        'garments': garments,
        'story': story,
        'anecdotes': anecdotes,
        'birthday_letters': profile.get('birthday_letters') or [],
        'voice_lines': voice_lines,
        'source_url': profile_url,
        'fetched_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
    }

    try:
        with open(lore_path, 'w', encoding='utf-8') as f:
            json.dump(lore, f, ensure_ascii=False, indent=1)
        _say(log, f"[LORE] ✅ 已写入 {os.path.relpath(lore_path, BASE_DIR)}"
                  f"（故事 {len(story['parts']) if story else 0} 部分，"
                  f"轶事 {len(anecdotes)} 篇，生日信 {len(lore['birthday_letters'])} 封，"
                  f"台词 {len(voice_lines)} 条）")
    except Exception as e:
        _say(log, f"[LORE] ❌ 写入失败: {e}")
        return False

    _update_config_bases(char_root, dir_slug, base_dir_name, log=log)
    return True


def _download_voice_panel(rows, folder, langs=("zh", "en"), force=False, log=None):
    """下载一组语音（可多语言）并返回 (action_sounds, idle_chats, subtitles)。

    - 文件放 sounds/<lang>/<category>_<n>.ogg，config 里只记录文件名；
    - subtitles 为 {filename: {"zh": ..., "en": ...}}；
    - 某语言 404 时跳过，不影响其它语言。
    """
    langs = tuple(lang for lang in langs if lang in ("zh", "en")) or ("zh", "en")
    action_sounds, idle_chats, subtitles = {}, {}, {}
    counters = {}
    for row in rows:
        path = _safe_rel_path(row.get('audio_path') or '')
        if not path:
            continue
        category = re.sub(r'[^a-z0-9]+', '_', str(row.get('category') or 'default').lower()).strip('_') or 'default'
        counters[category] = counters.get(category, 0) + 1
        filename = f"{category}_{counters[category]}.ogg"
        got = {}
        missing_langs = []
        for lang in langs:
            url = _voice_url(lang, path)
            if not url:
                missing_langs.append(lang)
                continue
            dest = os.path.join(folder, 'sounds', lang, filename)
            if download_file(url, dest, overwrite=force, retries=2):
                got[lang] = True
            else:
                missing_langs.append(lang)
        if missing_langs:
            # 第二遍：换更长超时再试一次，网络抖动时经常能成功
            still_missing = []
            for lang in missing_langs:
                url = _voice_url(lang, path)
                if not url:
                    still_missing.append(lang)
                    continue
                dest = os.path.join(folder, 'sounds', lang, filename)
                if download_file(url, dest, overwrite=True, retries=3):
                    got[lang] = True
                else:
                    still_missing.append(lang)
            missing_langs = still_missing
        if not got:
            _say(log, f"[VOICE] ⚠️ 下载失败：{filename}（{path}）")
            continue
        if missing_langs:
            _say(log, f"[VOICE] ⚠️ {filename} 缺少 {','.join(missing_langs)} 音频，稍后可重试补全")
        text = {}
        if row.get('zh'):
            text['zh'] = (row.get('zh') or '').strip()
        if row.get('en'):
            text['en'] = (row.get('en') or '').strip()
        if text:
            subtitles[filename] = text
        bucket = idle_chats if category in ('default', 'morning', 'night') else action_sounds
        bucket.setdefault(category, []).append(filename)
    return action_sounds, idle_chats, subtitles


def _load_json(path, default):
    try:
        with open(path, 'r', encoding='utf-8') as f:
            return json.load(f) or default
    except Exception:
        return default


def _merge_subtitles(default_folder, skin_folder, filenames):
    """把默认皮肤里这些文件的字幕复制到皮肤（保持中英双语结构）。"""
    if not filenames:
        return
    default_subs = _load_json(os.path.join(default_folder, 'subtitles.json'), {})
    skin_subs = _load_json(os.path.join(skin_folder, 'subtitles.json'), {})
    changed = False
    for fname in filenames:
        if fname in default_subs and fname not in skin_subs:
            skin_subs[fname] = default_subs[fname]
            changed = True
    if changed:
        try:
            with open(os.path.join(skin_folder, 'subtitles.json'), 'w', encoding='utf-8') as f:
                json.dump(skin_subs, f, ensure_ascii=False, indent=4)
        except Exception:
            pass


def _copy_idle_from_default(default_folder, skin_folder, skin_idle,
                            langs=("zh", "en"), log=None):
    """皮肤缺少日常台词时，用默认皮肤的语音补齐，返回复制过的文件名。"""
    langs = tuple(lang for lang in langs if lang in ("zh", "en")) or ("zh", "en")
    default_subs = _load_json(os.path.join(default_folder, 'subtitles.json'), {})
    copied = []

    wanted = [c for c in ('default', 'morning', 'night') if not skin_idle.get(c)]
    used = set()
    def _copy_lang_file(fname):
        fname = _safe_file_name(fname)
        if not fname:
            return False
        copied_one = False
        for lang in langs:
            src = os.path.join(default_folder, 'sounds', lang, fname)
            dest = os.path.join(skin_folder, 'sounds', lang, fname)
            if not os.path.exists(src) or os.path.getsize(src) <= 0:
                continue
            if os.path.exists(dest) and os.path.getsize(dest) > 0:
                continue
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            shutil.copy2(src, dest)
            copied_one = True
        if copied_one and fname not in copied:
            copied.append(fname)
        return copied_one

    # 先逐文件补齐缺失语言（皮肤自己已有该类别，但某语言缺文件）
    for _category, files in skin_idle.items():
        for fname in files or []:
            fname = _safe_file_name(fname)
            if fname:
                _copy_lang_file(fname)

    for category in wanted:
        if category == 'default':
            candidates = [f for f in sorted(default_subs)
                          if re.match(r'^(default|chitchat|monologue|greetings|insight)_', f)]
        else:
            candidates = [f for f in sorted(default_subs) if f.startswith(category + '_')]
        for fname in candidates:
            fname = _safe_file_name(fname)
            if not fname or fname in used:
                continue
            ok = _copy_lang_file(fname)
            if not ok:
                # 旧目录结构兜底
                src = os.path.join(default_folder, 'sounds', fname)
                if os.path.exists(src):
                    os.makedirs(os.path.join(skin_folder, 'sounds'), exist_ok=True)
                    shutil.copy2(src, os.path.join(skin_folder, 'sounds', fname))
                    ok = True
            if not ok:
                continue
            skin_idle.setdefault(category, []).append(fname)
            used.add(fname)
            copied.append(fname)
            break
        # 日常台词最多补 3 条，够闲聊用
        if category == 'default' and skin_idle.get(category):
            extra = [f for f in sorted(default_subs)
                     if f.startswith('default_') and f not in used][:2]
            for fname in extra:
                fname = _safe_file_name(fname)
                if not fname:
                    continue
                did = False
                for lang in langs:
                    src = os.path.join(default_folder, 'sounds', lang, fname)
                    if os.path.exists(src):
                        dest = os.path.join(skin_folder, 'sounds', lang, fname)
                        os.makedirs(os.path.dirname(dest), exist_ok=True)
                        shutil.copy2(src, dest)
                        did = True
                if did:
                    skin_idle['default'].append(fname)
                    used.add(fname)
                    copied.append(fname)
    return copied


def _share_default_audio(default_folder, skin_folder, skin_cfg, default_cfg,
                         langs=("zh", "en"), log=None):
    """让皮肤共享默认皮肤的战斗/闲聊语音。

    - 皮肤完全没有某类作战语音（如专属页签里只有闲聊）→ 整类用默认补齐；
    - 皮肤闲聊条目比默认少 → 补到默认的数量；
    - 已存在但某语言缺失/0 字节的文件也会顺手修复。
    """
    langs = tuple(lang for lang in langs if lang in ("zh", "en")) or ("zh", "en")
    copied = []
    ensured = set()

    def copy_file(fname):
        fname = _safe_file_name(fname)
        if not fname:
            return False
        ensured.add(fname)
        did = False
        for lang in langs:
            src = os.path.join(default_folder, 'sounds', lang, fname)
            dst = os.path.join(skin_folder, 'sounds', lang, fname)
            if not os.path.exists(src) or os.path.getsize(src) <= 0:
                continue
            if os.path.exists(dst) and os.path.getsize(dst) > 0:
                continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            did = True
        if did and fname not in copied:
            copied.append(fname)
        return did

    base_actions = default_cfg.get('action_sounds') or {}
    skin_actions = skin_cfg.setdefault('action_sounds', {})
    for category, files in base_actions.items():
        have = skin_actions.get(category) or []
        if have:
            for fname in have:
                fname = _safe_file_name(fname)
                if fname:
                    copy_file(fname)
            continue
        for fname in files:
            fname = _safe_file_name(fname)
            if not fname:
                continue
            copy_file(fname)
            skin_actions.setdefault(category, []).append(fname)

    base_idle = default_cfg.get('idle_chats') or {}
    skin_idle = skin_cfg.setdefault('idle_chats', {})
    for category, files in base_idle.items():
        have = skin_idle.get(category) or []
        if len(have) >= len(files):
            for fname in have:
                fname = _safe_file_name(fname)
                if fname:
                    copy_file(fname)
            continue
        for fname in files:
            fname = _safe_file_name(fname)
            if not fname:
                continue
            if fname in have:
                copy_file(fname)
                continue
            copy_file(fname)
            skin_idle.setdefault(category, []).append(fname)

    if ensured:
        # 音频可能早已存在（本次未复制），字幕仍可能缺失，统一补一遍
        _merge_subtitles(default_folder, skin_folder, sorted(ensured))
    if copied:
        _say(log, f"[VOICE] {os.path.basename(skin_folder)} 共享默认语音：{len(copied)} 个文件")
    return copied


def _chibi_id_candidates(gid):
    """衣装 id 与模型 id 不完全一致时的候选列表（沿用旧 Playwright 脚本的猜法）。"""
    gid = _safe_asset_id(gid)
    if not gid:
        return []
    candidates = [gid]
    if len(gid) == 6:
        if gid.startswith('3025'):
            candidates.extend(['5005' + gid[-2:], '3005' + gid[-2:]])
        else:
            candidates.extend(['500' + gid[-3:], '300' + gid[-3:], '501' + gid[-3:]])
    seen, result = set(), []
    for cid in candidates:
        if cid and cid not in seen:
            seen.add(cid)
            result.append(cid)
    return result


def _atlas_ok(text):
    return bool(text) and 'size:' in text and 'bounds:' in text


def _resolve_chibi_id(gid, log=None):
    """探测真实 chibi 模型 id：先试衣装 id，再按旧脚本规则猜 500/300/501 前缀。"""
    gid = _safe_asset_id(gid)
    if not gid:
        return ""
    session = requests.Session()
    for cid in _chibi_id_candidates(gid):
        url = _safe_https_url(f"https://model.merui.net/chibi/{cid}/{cid}.atlas")
        if not url:
            continue
        try:
            resp = session.get(url, headers=HEADERS, timeout=(5, 20), verify=VERIFY_TLS, stream=True)
            if resp.status_code != 200:
                resp.close()
                continue
            text = resp.raw.read(4096, decode_content=True).decode('utf-8', 'ignore')
            resp.close()
            if _atlas_ok(text):
                if cid != str(gid):
                    _say(log, f"[INSTALL] 🔍 衣装 id {gid} 对应模型 id {cid}（已自动纠正）")
                return cid
        except Exception:
            continue
    _say(log, f"[INSTALL] ⚠️ 无法探测 {gid} 的真实模型 id，按原 id 尝试")
    return str(gid)


def _model_missing(folder, gid):
    """返回缺失或为空的模型文件后缀列表。"""
    gid = _safe_asset_id(gid)
    if not gid:
        return ['skel', 'atlas', 'webp']
    missing = []
    for ext in ('skel', 'atlas', 'webp'):
        path = os.path.join(folder, f"{gid}.{ext}")
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            missing.append(ext)
    return missing


def install_character(target=None, force=False, skip_voice=False, voice_langs=("zh", "en"),
                      log=None, should_stop=None, progress=None):
    """纯 requests 安装一个角色：模型/皮肤/技能图标/中英语音 + 档案故事。

    已存在的角色目录会检查模型文件，缺失时自动补全（无需 --force）。
    progress(fraction, label)：0~1 的进度回调，供面板显示进度条。
    返回 True 表示所有皮肤模型文件完整。
    """
    def _report(fraction, label):
        if progress is None:
            return
        try:
            progress(max(0.0, min(1.0, fraction)), label)
        except Exception:
            pass

    target = (target or '').strip()
    if not target:
        _say(log, "[INSTALL] ❌ 缺少角色主页 URL 或 slug")
        return False

    match = re.search(r'/profiles/([^/?#]+)', target)
    raw_slug = match.group(1) if match else target.strip('/').split('/')[-1]
    raw_slug, slug = _safe_profile_slug(raw_slug)
    if not raw_slug:
        _say(log, "[INSTALL] ❌ 非法或无法识别角色 slug")
        return False
    quoted = quote(raw_slug, safe='')
    char_root = os.path.join(BASE_DIR, 'characters')
    profile_url = f"https://uttu.merui.net/profiles/{quoted}/"

    _say(log, f"[INSTALL] 开始安装 {raw_slug} ...")
    profile_html = http_get(profile_url, log=log)
    if not profile_html:
        _say(log, "[INSTALL] ❌ 角色主页抓取失败，请检查 URL 是否正确")
        return False

    profile = parse_profile(profile_html)
    garments = parse_garments(profile_html)
    if not garments:
        gid = f"{(profile.get('id') or 0) * 100 + 1}"
        garments = [{'id': gid, 'category': 'default', 'name_zh': '默认', 'name_en': 'Default'}]
        _say(log, "[INSTALL] ⚠️ 未解析到衣装列表，按默认皮肤安装")
    _say(log, f"[INSTALL] 角色：{profile.get('name_en') or raw_slug}，衣装 {len(garments)} 件")
    _report(0.04, "解析角色主页")

    # 技能卡（图标 + 名称/机制）
    skills = []
    skill_html = http_get(profile_url + '?page=info&tab=skill', log=log)
    if skill_html:
        cards = parse_skill_cards(skill_html)
        _say(log, f"[INSTALL] 技能卡：{len(cards)} 张")
        for card in cards:
            skills.append({
                'id': card['id'],
                'name': card['name'],
                'name_en': card.get('name_en') or '',
                'icon': f"icons/{card['id']}.webp",
                'type': card['type'],
                'detail': card.get('detail') or '',
                'detail_en': card.get('detail_en') or '',
                'desc': card.get('desc') or '',
                'desc_en': card.get('desc_en') or '',
                'sequence': [card['id']],
                'star': 3 if card['id'] == 'unique' else 1,
            })
    else:
        _say(log, "[INSTALL] ⚠️ 技能页抓取失败，将使用动画名兜底")

    # 皮肤目录：已存在也检查模型文件，缺失/为空则补全
    folders = []
    for garment in garments:
        gid = _safe_asset_id(garment.get('id'))
        if not gid:
            _say(log, f"[INSTALL] ⚠️ 跳过非法衣装 id：{garment.get('id')!r}")
            continue
        garment['id'] = gid
        folder_name = _garment_folder(slug, garment)
        folder = os.path.join(char_root, folder_name)
        existed = os.path.isdir(folder)
        known_id = ''
        if existed:
            try:
                with open(os.path.join(folder, 'config.json'), 'r', encoding='utf-8') as f:
                    known_id = _safe_asset_id(json.load(f).get('model_id'))
            except Exception:
                known_id = ''
        if known_id:
            real_id = known_id
            missing = _model_missing(folder, real_id)
        else:
            missing = _model_missing(folder, gid) if existed else ['skel', 'atlas', 'webp']
            real_id = gid
            if force or not existed or missing:
                real_id = _resolve_chibi_id(gid, log=log) or gid
                missing = _model_missing(folder, real_id) if existed else ['skel', 'atlas', 'webp']
        garment['model_id'] = real_id
        # 旧 id 猜错时可能留下同名孤儿模型文件，清掉以免 main 随机选中
        if existed and real_id != gid:
            for ext in ('skel', 'atlas', 'webp'):
                stale = os.path.join(folder, f"{gid}.{ext}")
                if os.path.exists(stale):
                    try:
                        os.remove(stale)
                    except Exception:
                        pass
        need_model = force or not existed or bool(missing)
        if existed and not need_model:
            _say(log, f"[INSTALL] ⏭ 已存在且模型完整，跳过模型下载：characters/{folder_name}")
        elif existed and missing:
            _say(log, f"[INSTALL] 🔧 发现模型不完整（{folder_name} 缺 {', '.join(missing)}），尝试补全")
        os.makedirs(os.path.join(folder, 'sounds'), exist_ok=True)
        os.makedirs(os.path.join(folder, 'icons'), exist_ok=True)
        folders.append((garment, folder, need_model))

    if not folders:
        _say(log, "[INSTALL] ❌ 没有可用的衣装 id")
        return False

    # 模型文件 + 头像
    broken = []
    for index, (garment, folder, need_model) in enumerate(folders):
        if not need_model:
            continue
        gid = _safe_asset_id(garment.get('model_id')) or garment['id']
        base_url = f"https://model.merui.net/chibi/{gid}/{gid}"
        if should_stop is not None and should_stop():
            _say(log, "[INSTALL] ⏹ 已取消")
            return False
        _report(0.06 + 0.54 * index / max(len(folders), 1), f"下载模型 {gid}")
        for ext in ('skel', 'atlas', 'webp'):
            dest = os.path.join(folder, f"{gid}.{ext}")
            if not force and os.path.exists(dest) and os.path.getsize(dest) > 0:
                continue
            if download_file(f"{base_url}.{ext}", dest, retries=3):
                _say(log, f"[INSTALL]   ✓ {gid}.{ext}")
            else:
                _say(log, f"[INSTALL]   ⚠️ 下载失败：{gid}.{ext}")
        if should_stop is not None and should_stop():
            _say(log, "[INSTALL] ⏹ 已取消")
            return False
        download_file(f"https://assets.merui.net/headicon_small/{garment['id']}.webp",
                      os.path.join(folder, 'headicon.webp'), retries=3)
        still_missing = _model_missing(folder, str(gid))
        if still_missing:
            broken.append((os.path.basename(folder), still_missing))
            _say(log, f"[INSTALL] ❌ {os.path.basename(folder)} 模型仍不完整：缺 {', '.join(still_missing)}")

    _report(0.62, "模型下载完成" if not broken else "部分模型失败")

    # 尤提姆：id 与衣装同号；没有专属尤提姆的皮肤回退到默认皮肤的尤提姆
    udimo_by_folder = {}
    probe_session = requests.Session()
    try:
        default_gid = ""
        for garment, _folder, _need in folders:
            if garment.get("category") == "default":
                default_gid = _safe_asset_id(garment.get("id"))
                break
        if not default_gid:
            default_gid = _safe_asset_id(folders[0][0].get("id"))
        default_udimo = default_gid if default_gid and _udimo_atlas_ok(default_gid, probe_session) else ""
        _report(0.63, "匹配尤提姆")
        for garment, folder, _need in folders:
            if should_stop is not None and should_stop():
                _say(log, "[INSTALL] ⏹ 已取消")
                return False
            gid = _safe_asset_id(garment.get("id"))
            uid = ""
            if gid and _udimo_atlas_ok(gid, probe_session):
                uid = gid
            elif default_udimo:
                uid = default_udimo
            if not uid:
                _say(log, f"[INSTALL] 🐾 {os.path.basename(folder)} 没有可用尤提姆")
                udimo_by_folder[folder] = ""
                continue
            missing = _udimo_missing(folder, uid)
            if force or missing:
                if missing and os.path.isdir(folder):
                    _say(log, f"[INSTALL] 🔧 补充尤提姆 {uid}（{os.path.basename(folder)} 缺 {', '.join(missing)}）")
                _download_udimo(uid, folder, force=force, log=log)
            if _udimo_missing(folder, uid):
                _say(log, f"[INSTALL] ⚠️ {os.path.basename(folder)} 的尤提姆 {uid} 不完整，已禁用")
                uid = ""
            else:
                suffix = "" if uid == gid else "（默认皮肤）"
                _say(log, f"[INSTALL] 🐾 尤提姆 {uid}{suffix} → {os.path.basename(folder)}")
            udimo_by_folder[folder] = uid
    finally:
        probe_session.close()

    # 技能图标：先下到默认皮肤，再复制给其他皮肤
    base_folder = folders[0][1]
    base_icons = os.path.join(base_folder, 'icons')
    for skill in skills:
        icon_url = ''
        for card in (cards if skill_html else []):
            if card['id'] == skill['id']:
                icon_url = card.get('icon_url') or ''
                break
        if not icon_url:
            continue
        dest_icon = os.path.join(base_icons, f"{skill['id']}.webp")
        if force or not os.path.exists(dest_icon) or os.path.getsize(dest_icon) == 0:
            download_file(icon_url, dest_icon, retries=3)
    for _garment, folder, _fresh in folders[1:]:
        for skill in skills:
            src = os.path.join(base_icons, f"{skill['id']}.webp")
            if os.path.exists(src):
                dest = os.path.join(folder, 'icons', f"{skill['id']}.webp")
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.copy2(src, dest)

    _report(0.66, "技能图标完成")

    # 语音
    voice_panels = {}
    voice_by_folder = {}
    if not skip_voice:
        voice_html = http_get(profile_url + '?page=info&tab=voice', log=log)
        if voice_html:
            voice_panels = parse_voice_panels(voice_html)
            panel_names = parse_voice_garment_names(voice_html)
            _say(log, f"[INSTALL] 语音面板：{len(voice_panels)} 组，"
                      f"共 {sum(len(v) for v in voice_panels.values())} 条")

            def _norm(value):
                return re.sub(r'[^a-z0-9]+', '_', str(value or '').lower()).strip('_')

            garment_norms = {}
            for garment, folder, _fresh in folders:
                garment_norms[folder] = {_norm(garment.get('name_en')), _norm(garment.get('name_zh'))}
            for pindex, rows in voice_panels.items():
                pname = _norm(panel_names.get(pindex, ''))
                target = None
                if pname:
                    for _garment, folder, _fresh in folders:
                        if pname in garment_norms[folder]:
                            target = folder
                            break
                if target is None:
                    target = folders[pindex][1] if pindex < len(folders) else folders[0][1]
                    _say(log, f"[INSTALL] ⚠️ 语音面板 {pindex} 未匹配到衣装名，归入 {os.path.basename(target)}")
                voice_by_folder[target] = rows
        else:
            _say(log, "[INSTALL] ⚠️ 语音页抓取失败，跳过语音")

    default_idle = {}
    default_folder = base_folder
    for index, (garment, folder, fresh) in enumerate(folders):
        config_path = os.path.join(folder, 'config.json')
        config = {}
        if os.path.exists(config_path):
            try:
                with open(config_path, 'r', encoding='utf-8') as f:
                    config = json.load(f)
            except Exception:
                config = {}
        config['scale'] = config.get('scale', 1.0)
        config['base'] = slug
        config['model_id'] = garment.get('model_id') or garment['id']
        config['skills'] = skills or config.get('skills') or []
        uid = udimo_by_folder.get(folder, "")
        config['udimo'] = ({
            'id': uid,
            'skel': f"udimo/{uid}.skel",
            'atlas': f"udimo/{uid}.atlas",
        } if uid else None)

        _report(0.68 + 0.26 * index / max(len(folders), 1), f"处理语音 {os.path.basename(folder)}")
        rows = voice_by_folder.get(folder)
        if rows and not skip_voice:
            action_sounds, idle_chats, subtitles = _download_voice_panel(
                rows, folder, langs=voice_langs, force=force, log=log)
            config['action_sounds'] = action_sounds
            config['idle_chats'] = idle_chats
            if index == 0:
                default_idle = idle_chats
            try:
                with open(os.path.join(folder, 'subtitles.json'), 'w', encoding='utf-8') as f:
                    json.dump(subtitles, f, ensure_ascii=False, indent=4)
            except Exception as e:
                _say(log, f"[INSTALL] ⚠️ 写入字幕失败: {e}")
        elif not config.get('action_sounds') and not config.get('idle_chats'):
            config.setdefault('action_sounds', {})
            config.setdefault('idle_chats', {})

        try:
            with open(config_path, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=4)
        except Exception as e:
            _say(log, f"[INSTALL] ⚠️ 写入 config.json 失败: {e}")

    # 皮肤没有专属语音/只有作战语音时，共享默认皮肤的完整语音
    if not skip_voice:
        base_cfg = _load_json(os.path.join(base_folder, 'config.json'), {})
        for _garment, folder, _need in folders[1:]:
            if folder == base_folder or not os.path.isdir(folder):
                continue
            skin_cfg = _load_json(os.path.join(folder, 'config.json'), {})
            copied = _share_default_audio(base_folder, folder, skin_cfg, base_cfg,
                                          langs=voice_langs, log=log)
            if copied:
                try:
                    with open(os.path.join(folder, 'config.json'), 'w', encoding='utf-8') as f:
                        json.dump(skin_cfg, f, ensure_ascii=False, indent=4)
                except Exception:
                    pass

    _report(0.94, "写入配置")

    # 荒原模型：社区资源，尽力而为；失败只记日志，不影响安装结果
    _report(0.945, "尝试获取荒原动作")
    try:
        supplement_room(slug, log=log, should_stop=should_stop)
    except Exception as e:
        _say(log, f"[ROOM] ⚠️ 荒原模型补充失败，已跳过：{e}")

    # 档案 / 故事 / 生日信
    _report(0.95, "抓取角色故事与档案")
    lore_ok = fetch_lore(raw_slug, force=True, log=log, should_stop=should_stop)
    if not lore_ok:
        _say(log, "[INSTALL] ⚠️ 故事/档案抓取失败，模型与语音仍可用；稍后可点“补全角色故事”重试")

    if broken:
        names = '、'.join(name for name, _missing in broken)
        _say(log, f"[INSTALL] ⚠️ 安装完成，但 {len(broken)} 个皮肤模型不完整：{names}")
        _say(log, "[INSTALL] 💡 网络恢复后重新点一次安装即可自动补全缺失模型（无需删除目录）")
        _report(1.0, "完成（部分模型缺失）")
        return False

    _say(log, f"[INSTALL] ✅ 模型与配置完成（{len(folders)} 个皮肤目录）")
    _say(log, "[INSTALL] 🎉 角色安装完成")
    _report(1.0, "安装完成")
    return True


def supplement_udimo(base_name, force=False, log=None, should_stop=None):
    """为已安装角色（含全部皮肤目录）补齐尤提姆模型并更新 config.udimo。

    配对规则与安装一致：皮肤有专属尤提姆则用之，否则回退默认皮肤的尤提姆。
    只写入已验证完整的条目；网络探测失败时保留现有配置。
    """
    base = (base_name or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", base):
        _say(log, "[UDIMO] ❌ 角色目录名不合法")
        return False
    char_root = os.path.join(BASE_DIR, "characters")
    if not os.path.isdir(char_root):
        _say(log, "[UDIMO] ❌ characters 目录不存在")
        return False

    folders = []
    for name in sorted(os.listdir(char_root)):
        folder = os.path.join(char_root, name)
        cfg_path = os.path.join(folder, "config.json")
        if not os.path.isdir(folder) or not os.path.isfile(cfg_path):
            continue
        cfg = _load_json(cfg_path, {})
        if isinstance(cfg, dict) and (cfg.get("base") or name) == base:
            folders.append((folder, cfg))
    if not folders:
        _say(log, f"[UDIMO] ❌ 没有找到 {base} 的已安装角色")
        return False

    default_folder = os.path.join(char_root, base)
    default_cfg = next((cfg for folder, cfg in folders if folder == default_folder),
                       folders[0][1])
    default_uid = _safe_asset_id(default_cfg.get("model_id"))
    _say(log, f"[UDIMO] 🐾 检查 {base} 的 {len(folders)} 个皮肤目录……")

    probe_cache = {}

    def probe(uid):
        if not uid:
            return False
        if uid not in probe_cache:
            probe_cache[uid] = _udimo_atlas_ok(uid)
        return probe_cache[uid]

    updated = already = skipped = 0
    for folder, cfg in folders:
        if should_stop is not None and should_stop():
            _say(log, "[UDIMO] ⏹ 已取消")
            return False
        folder_name = os.path.basename(folder)
        cur = cfg.get("udimo")
        cur_uid = _safe_asset_id(cur.get("id")) if isinstance(cur, dict) else ""
        cur_ok = bool(cur_uid) and not _udimo_missing(folder, cur_uid)
        if cur_ok and not force:
            _say(log, f"[UDIMO] ✓ {folder_name} 已有尤提姆 {cur_uid}")
            already += 1
            continue
        own_uid = _safe_asset_id(cfg.get("model_id"))
        target = ""
        if probe(own_uid):
            target = own_uid
        elif probe(default_uid):
            target = default_uid
        if not target:
            if cur_ok:
                _say(log, f"[UDIMO] ✓ {folder_name} 保留现有尤提姆 {cur_uid}（探测失败）")
                already += 1
            else:
                _say(log, f"[UDIMO] ⚠️ {folder_name} 没有可用尤提姆")
                skipped += 1
            continue
        suffix = "" if target == own_uid else "（默认皮肤）"
        _say(log, f"[UDIMO] 🐾 下载尤提姆 {target}{suffix} → {folder_name}")
        _download_udimo(target, folder, force=force, log=log)
        if _udimo_missing(folder, target):
            _say(log, f"[UDIMO] ⚠️ {folder_name} 的尤提姆 {target} 不完整，已跳过")
            skipped += 1
            continue
        cfg["udimo"] = {
            "id": target,
            "skel": f"udimo/{target}.skel",
            "atlas": f"udimo/{target}.atlas",
        }
        try:
            with open(os.path.join(folder, "config.json"), "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=4)
        except Exception as e:
            _say(log, f"[UDIMO] ⚠️ 写入 {folder_name}/config.json 失败：{e}")
            skipped += 1
            continue
        updated += 1

    _say(log, f"[UDIMO] 完成：新增/更新 {updated} 个，已存在 {already} 个，跳过 {skipped} 个")
    return (updated + already) > 0


def supplement_room(base_name, force=False, log=None, should_stop=None):
    """为已安装角色（含全部皮肤目录）补拉荒原模型并更新 config.room。

    资源来自社区解包仓库（只写本地 characters/）。网络失败时保留现有配置，
    连续 3 次失败即中止；任何情况下都不影响角色本身可用性。
    """
    global _ROOM_DL_FAILS, _ROOM_DL_RETRY_AT
    base = (base_name or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", base):
        _say(log, "[ROOM] ❌ 角色目录名不合法")
        return False
    if time.time() < _ROOM_DL_RETRY_AT:
        _say(log, f"[ROOM] ⏸ 最近下载连续失败，{room_retry_label()}后再试")
        return False
    char_root = os.path.join(BASE_DIR, "characters")
    if not os.path.isdir(char_root):
        _say(log, "[ROOM] ❌ characters 目录不存在")
        return False

    folders = []
    for name in sorted(os.listdir(char_root)):
        folder = os.path.join(char_root, name)
        cfg_path = os.path.join(folder, "config.json")
        if not os.path.isdir(folder) or not os.path.isfile(cfg_path):
            continue
        cfg = _load_json(cfg_path, {})
        if isinstance(cfg, dict) and (cfg.get("base") or name) == base:
            folders.append((folder, cfg))
    if not folders:
        _say(log, f"[ROOM] ❌ 没有找到 {base} 的已安装角色")
        return False

    _say(log, f"[ROOM] 🌿 检查 {base} 的 {len(folders)} 个皮肤目录……")
    entries = _room_index_entries(char_root, log=log)
    if not entries:
        return False

    updated = already = skipped = 0
    failures = 0
    for folder, cfg in folders:
        if should_stop is not None and should_stop():
            _say(log, "[ROOM] ⏹ 已取消")
            return False
        folder_name = os.path.basename(folder)
        cur = cfg.get("room")
        if isinstance(cur, dict) and not _room_missing(folder, cur) and not force:
            _say(log, f"[ROOM] ✓ {folder_name} 已有荒原模型")
            already += 1
            continue
        model_id = _safe_asset_id(cfg.get("model_id"))
        entry = entries.get(model_id)
        if not entry:
            entries = _room_index_entries(char_root, refresh=True, log=log) or entries
            entry = entries.get(model_id)
        if not entry or not entry.get("dir"):
            _say(log, f"[ROOM] ⚠️ {folder_name} 的模型 id {model_id or '?'} 不在资源索引中")
            skipped += 1
            continue
        _say(log, f"[ROOM] 🌿 下载荒原模型 {model_id} → {folder_name}")
        info = _download_room(model_id, folder, entry, log=log, should_stop=should_stop)
        if not info:
            _ROOM_DL_FAILS += 1
            failures += 1
            skipped += 1
            _say(log, f"[ROOM] ⚠️ {folder_name} 荒原模型下载或校验失败")
            if failures >= 3 or _ROOM_DL_FAILS >= 3:
                _ROOM_DL_RETRY_AT = time.time() + ROOM_RETRY_SEC
                _say(log, f"[ROOM] ⏹ 连续失败过多，{room_retry_label()}内不再尝试下载")
                break
            continue
        _ROOM_DL_FAILS = 0
        failures = 0
        cfg["room"] = info
        try:
            with open(os.path.join(folder, "config.json"), "w", encoding="utf-8") as f:
                json.dump(cfg, f, ensure_ascii=False, indent=4)
        except Exception as e:
            _say(log, f"[ROOM] ⚠️ 写入 {folder_name}/config.json 失败：{e}")
            skipped += 1
            continue
        updated += 1

    _say(log, f"[ROOM] 完成：新增/更新 {updated} 个，已存在 {already} 个，跳过 {skipped} 个")
    return (updated + already) > 0




def sync_voices(target=None, force=False, langs=("zh", "en"), log=None, should_stop=None):
    """为已安装角色补齐/更新多语言语音与字幕（不动模型与故事）。"""
    target = (target or CHAR_URL_BASE or '').strip()
    if not target:
        _say(log, "[VOICE] ❌ 缺少角色主页 URL 或 slug")
        return False
    match = re.search(r'/profiles/([^/?#]+)', target)
    raw_slug = match.group(1) if match else target.strip('/').split('/')[-1]
    raw_slug, dir_slug = _safe_profile_slug(raw_slug)
    if not raw_slug:
        _say(log, "[VOICE] ❌ 非法或无法识别角色 slug")
        return False
    quoted = quote(raw_slug, safe='')
    char_root = os.path.join(BASE_DIR, 'characters')
    base_dir_name = _find_base_dir(char_root, dir_slug)
    if not os.path.isdir(os.path.join(char_root, base_dir_name)):
        _say(log, f"[VOICE] ❌ 角色目录不存在：characters/{base_dir_name}")
        return False

    profile_url = f"https://uttu.merui.net/profiles/{quoted}/"
    profile_html = http_get(profile_url, log=log)
    garments = parse_garments(profile_html) if profile_html else []
    voice_html = http_get(profile_url + '?page=info&tab=voice', log=log)
    if not voice_html:
        _say(log, "[VOICE] ❌ 语音页抓取失败")
        return False
    panels = parse_voice_panels(voice_html)
    panel_names = parse_voice_garment_names(voice_html)
    if not panels:
        _say(log, "[VOICE] ❌ 没解析到语音面板")
        return False

    folders = []
    for garment in garments:
        folders.append((garment, os.path.join(char_root, _garment_folder(dir_slug, garment))))
    if not folders:
        _say(log, "[VOICE] ⚠️ 没有衣装信息，按默认目录处理")
        folders = [({'id': '', 'name_en': 'Default', 'name_zh': '默认'},
                    os.path.join(char_root, base_dir_name))]

    def _norm(value):
        return re.sub(r'[^a-z0-9]+', '_', str(value or '').lower()).strip('_')

    by_folder = {}
    for pindex, rows in panels.items():
        pname = _norm(panel_names.get(pindex, ''))
        target_folder = None
        for garment, folder in folders:
            names = {_norm(garment.get('name_en')), _norm(garment.get('name_zh'))}
            if pname and pname in names:
                target_folder = folder
                break
        if target_folder is None:
            target_folder = folders[min(pindex, len(folders) - 1)][1]
        by_folder[target_folder] = rows

    total = 0
    for folder, rows in by_folder.items():
        if should_stop is not None and should_stop():
            _say(log, "[VOICE] ⏹ 已取消")
            return False
        action_sounds, idle_chats, subtitles = _download_voice_panel(
            rows, folder, langs=langs, force=force, log=log)
        config_path = os.path.join(folder, 'config.json')
        config = _load_json(config_path, {})
        config.setdefault('scale', 1.0)
        config['base'] = base_dir_name
        if action_sounds:
            config['action_sounds'] = action_sounds
        if idle_chats:
            config['idle_chats'] = idle_chats
        try:
            with open(config_path, 'w', encoding='utf-8') as f:
                json.dump(config, f, ensure_ascii=False, indent=4)
        except Exception as e:
            _say(log, f"[VOICE] ⚠️ 写入 {os.path.basename(folder)}/config.json 失败: {e}")
        subs_path = os.path.join(folder, 'subtitles.json')
        merged = _load_json(subs_path, {})
        merged.update(subtitles)
        try:
            with open(subs_path, 'w', encoding='utf-8') as f:
                json.dump(merged, f, ensure_ascii=False, indent=4)
        except Exception:
            pass
        total += len(subtitles)
        _say(log, f"[VOICE]   ✓ {os.path.basename(folder)}：{len(subtitles)} 条")

    # 默认皮肤有、皮肤缺的日常台词补上（含字幕）
    base_folder = folders[0][1]
    base_cfg = _load_json(os.path.join(base_folder, 'config.json'), {})
    for garment, folder in folders[1:]:
        if folder == base_folder or not os.path.isdir(folder):
            continue
        cfg = _load_json(os.path.join(folder, 'config.json'), {})
        copied = _share_default_audio(base_folder, folder, cfg, base_cfg,
                                      langs=langs, log=log)
        if copied:
            try:
                with open(os.path.join(folder, 'config.json'), 'w', encoding='utf-8') as f:
                    json.dump(cfg, f, ensure_ascii=False, indent=4)
            except Exception:
                pass

    _say(log, f"[VOICE] ✅ 语音同步完成：{total} 条（{', '.join(langs)}）")
    return True


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)

    # ---- 快速安装模式：纯 requests 下载模型/皮肤/技能/语音 + 档案故事 ----
    if '--install' in argv:
        target = ''
        index = argv.index('--install')
        if index + 1 < len(argv) and not argv[index + 1].startswith('--'):
            target = argv[index + 1]
        ok = install_character(target, force='--force' in argv,
                               skip_voice='--skip-voice' in argv)
        print("[DONE]" if ok else "[FAILED]")
        return

    # ---- 只补荒原动作：为已安装角色拉取社区解包资源 ----
    if '--room-only' in argv:
        target = ''
        index = argv.index('--room-only')
        if index + 1 < len(argv) and not argv[index + 1].startswith('--'):
            target = argv[index + 1]
        if not target:
            print("请提供角色目录名：python spider.py --room-only <base>")
            print("[FAILED]")
            return
        ok = supplement_room(target, force='--force' in argv)
        print("[DONE]" if ok else "[FAILED]")
        return

    # ---- 只同步语音：为已安装角色补齐中英语音 ----
    if '--voice-only' in argv or '--sync-voices' in argv:
        target = CHAR_URL_BASE
        for flag in ('--voice-only', '--sync-voices'):
            if flag in argv:
                index = argv.index(flag)
                if index + 1 < len(argv) and not argv[index + 1].startswith('--'):
                    target = argv[index + 1]
        langs = ('en',) if '--en-only' in argv else ('zh', 'en')
        ok = sync_voices(target, force='--force' in argv, langs=langs)
        print("[DONE]" if ok else "[FAILED]")
        return

    # ---- 纯 lore 模式：不启动浏览器，只抓角色故事/档案 ----
    if '--lore' in argv or '--lore-only' in argv:
        target = CHAR_URL_BASE
        if '--lore' in argv:
            index = argv.index('--lore')
            if index + 1 < len(argv) and not argv[index + 1].startswith('--'):
                target = argv[index + 1]
        fetch_lore(target, force='--force' in argv)
        print("[DONE]")
        return

    # 旧版 Playwright 流程已移除：默认用纯 requests 安装目标角色
    target = CHAR_URL_BASE
    if not target:
        print("请提供角色主页 URL 或 slug：python spider.py --install <slug|url>")
        return
    print(f"[DEPRECATED] 浏览器抓取流程已移除，改用快速安装：{target}")
    ok = install_character(target, force='--force' in argv,
                           skip_voice='--skip-voice' in argv)
    print("[DONE]" if ok else "[FAILED]")


if __name__ == '__main__':
    main()
