"""清理 Setup Factory 留下的历史「程序和功能」条目。

Setup Factory 用「产品名 + 版本号」作为卸载注册表键名（实测：
``...\\Uninstall\\重返未来1999桌宠2.1.0``），升级时不会删除旧键，于是控制面板
会累积多条。本模块在安装完成后枚举并删除旧键，只保留当前版本。
"""

from __future__ import annotations

import os
import tempfile
import winreg

from version import APP_VERSION, PRODUCT_NAME

UNINSTALL_PATH = r"Software\Microsoft\Windows\CurrentVersion\Uninstall"
LOG_PATH = os.path.join(tempfile.gettempdir(), "Reverse1999Pet_uninstall_cleanup.log")


def _log_line(message: str) -> None:
    try:
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(message + "\n")
    except Exception:
        pass


def _version_tuple(text: str):
    parts = []
    for token in str(text or "").replace("-", ".").split("."):
        digits = "".join(ch for ch in token if ch.isdigit())
        if digits:
            parts.append(int(digits))
    return tuple(parts)


def _roots():
    return [
        ("HKCU", winreg.HKEY_CURRENT_USER, 0),
        ("HKLM64", winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_64KEY),
        ("HKLM32", winreg.HKEY_LOCAL_MACHINE, winreg.KEY_WOW64_32KEY),
    ]


def _read_values(hive, flag, subkey: str):
    access = winreg.KEY_READ | flag
    try:
        with winreg.OpenKey(hive, subkey, 0, access) as key:
            def value(name):
                try:
                    return winreg.QueryValueEx(key, name)[0]
                except OSError:
                    return ""
            return value("DisplayName"), value("DisplayVersion"), value("InstallLocation")
    except OSError:
        return None


def _matches(display_name: str, install_location: str, product: str) -> bool:
    name = (display_name or "").strip()
    if not name:
        return False
    if name != product and not name.startswith(product):
        return False
    loc = (install_location or "").strip().lower()
    if not loc:
        return True
    return "reverse1999" in loc or loc.rstrip("\\").endswith("program")


def _delete_key_tree(hive, flag, subkey: str) -> bool:
    access = winreg.KEY_READ | winreg.KEY_WRITE | flag
    children = []
    try:
        with winreg.OpenKey(hive, subkey, 0, access) as key:
            index = 0
            while True:
                try:
                    children.append(winreg.EnumKey(key, index))
                    index += 1
                except OSError:
                    break
    except OSError:
        return False
    ok = True
    for child in children:
        child_ok = _delete_key_tree(hive, flag, subkey + "\\" + child)
        ok = child_ok and ok
    try:
        winreg.DeleteKey(hive, subkey)
        return True
    except OSError as e:
        _log_line(f"failed to delete {subkey}: {e}")
        return False


def _list_entries(product: str):
    entries = []
    for hive_name, hive, flag in _roots():
        try:
            with winreg.OpenKey(hive, UNINSTALL_PATH, 0, winreg.KEY_READ | flag) as root:
                index = 0
                while True:
                    try:
                        name = winreg.EnumKey(root, index)
                        index += 1
                    except OSError:
                        break
                    full = UNINSTALL_PATH + "\\" + name
                    values = _read_values(hive, flag, full)
                    if not values:
                        continue
                    display_name, display_version, install_location = values
                    if not _matches(display_name, install_location, product):
                        continue
                    entries.append(
                        {
                            "hive_name": hive_name,
                            "hive": hive,
                            "flag": flag,
                            "key": full,
                            "name": name,
                            "display_name": display_name,
                            "version": str(display_version),
                            "install_location": install_location,
                        }
                    )
        except OSError:
            continue
    return entries


def clean_uninstall_entries(
    product: str = PRODUCT_NAME,
    version: str = APP_VERSION,
    dry_run: bool = False,
    log=print,
) -> int:
    """删除其它版本的卸载条目，返回删除数量。"""
    entries = _list_entries(product)
    if not entries:
        log("未找到匹配的「程序和功能」条目。")
        _log_line(f"[{version}] no matching entries")
        return 0

    # 安装完成后应只保留与本次安装版本一致的键。若该键尚未写入（Setup Factory
    # 可能在 Post Install 之后才注册），则旧键全部删除，避免控制面板继续残留。
    keep_keys = [e for e in entries if e["version"] == version]
    keep_ids = {id(e) for e in keep_keys}
    if keep_keys:
        log("保留：" + "、".join(f"{e['name']}（版本 {e['version']}）" for e in keep_keys))
    else:
        log(f"未找到版本 {version} 的条目（可能由安装器稍后写入），将清理全部旧条目。")

    deleted = 0
    for entry in entries:
        if id(entry) in keep_ids:
            continue
        if dry_run:
            log(f"[DRY-RUN] 将删除：{entry['hive_name']}\\{entry['key']}（版本 {entry['version'] or '未知'}）")
            _log_line(f"[{version}] dry-run delete {entry['hive_name']}\\{entry['key']}")
            continue
        if _delete_key_tree(entry["hive"], entry["flag"], entry["key"]):
            log(f"已删除：{entry['hive_name']}\\{entry['key']}（版本 {entry['version'] or '未知'}）")
            _log_line(f"[{version}] deleted {entry['hive_name']}\\{entry['key']}")
            deleted += 1
        else:
            log(f"⚠️ 无权限或删除失败：{entry['hive_name']}\\{entry['key']}")
            _log_line(f"[{version}] FAILED delete {entry['hive_name']}\\{entry['key']}")
    if dry_run:
        log("预览完成，未做任何修改。")
    return deleted
