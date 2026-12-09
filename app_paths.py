"""统一的数据目录与配置文件路径。

目标：
- 用户配置不再存放在安装目录（升级/卸载容易丢失）；
- 旧版本（exe 同级、%APPDATA%\\Program）的配置自动迁移；
- API Key 在迁移时从明文升级为 DPAPI 密文。
"""

from __future__ import annotations

import json
import os
import shutil
import sys

import secretbox

APP_DIR_NAME = "Reverse1999Pet"
DATA_ENV = "REVERSE1999_DATA_DIR"
CONFIG_FILES = ("setting.txt", "ai_config.json", "app_config.json")


def install_dir() -> str:
    """程序所在目录（frozen 为 exe 目录）。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _local_appdata() -> str:
    return os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")


def _roaming_appdata() -> str:
    return os.environ.get("APPDATA") or os.path.expanduser("~")


def default_data_dir() -> str:
    return os.path.join(_local_appdata(), APP_DIR_NAME, "userdata")


def data_dir() -> str:
    """数据目录；测试/绿色版可用 REVERSE1999_DATA_DIR 覆盖。"""
    return os.environ.get(DATA_ENV) or default_data_dir()


def setting_path() -> str:
    return os.path.join(data_dir(), "setting.txt")


def ai_config_path() -> str:
    return os.path.join(data_dir(), "ai_config.json")


def app_config_path() -> str:
    return os.path.join(data_dir(), "app_config.json")


def legacy_dirs() -> list[str]:
    """按优先级排列的旧配置目录（去重、去自身）。"""
    candidates = [
        install_dir(),
        os.path.join(_roaming_appdata(), "Program"),
        os.path.join(_local_appdata(), APP_DIR_NAME),
    ]
    result = []
    seen = {os.path.abspath(data_dir())}
    for d in candidates:
        key = os.path.abspath(d)
        if key in seen:
            continue
        seen.add(key)
        result.append(d)
    return result


def read_text(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return ""


def write_text(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def read_setting_lines() -> list[str]:
    text = read_text(setting_path())
    return text.splitlines() if text else []


def write_setting_lines(lines: list[str]) -> None:
    write_text(setting_path(), "\n".join(lines) + "\n")


def read_json(path: str, default=None):
    if not os.path.exists(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def _safe_protect(value: str, log) -> str:
    try:
        return secretbox.protect(value)
    except Exception as e:
        log(f"⚠️ API Key 加密失败（将保留明文）: {e}")
        return value


def migrate_legacy(log=print) -> list[str]:
    """把旧目录里的配置文件复制到数据目录（目标已存在则不覆盖）。"""
    copied = []
    for name in CONFIG_FILES:
        target = os.path.join(data_dir(), name)
        if os.path.exists(target):
            continue
        for src_dir in legacy_dirs():
            src = os.path.join(src_dir, name)
            if not os.path.isfile(src):
                continue
            try:
                os.makedirs(data_dir(), exist_ok=True)
                shutil.copy2(src, target)
                copied.append(target)
                log(f"📦 已迁移配置：{src} -> {target}")
            except Exception as e:
                log(f"⚠️ 迁移 {src} 失败: {e}")
            break
    return copied


def encrypt_in_place(log=print) -> None:
    """把数据目录（以及旧目录副本）中的明文 Key 升级为 DPAPI 密文。"""
    # ai_config.json
    for path in [ai_config_path()] + [os.path.join(d, "ai_config.json") for d in legacy_dirs()]:
        cfg = read_json(path, None)
        if not isinstance(cfg, dict):
            continue
        key = cfg.get("api_key")
        if isinstance(key, str) and secretbox.needs_encrypt(key):
            cfg["api_key"] = _safe_protect(key, log)
            try:
                write_json(path, cfg)
            except Exception as e:
                log(f"⚠️ 写入 {path} 失败: {e}")
                continue
            if path == ai_config_path():
                log("🔒 已加密 ai_config.json 中的 API Key")

    # setting.txt 第三行
    for path in [setting_path()] + [os.path.join(d, "setting.txt") for d in legacy_dirs()]:
        if not os.path.isfile(path):
            continue
        try:
            with open(path, "r", encoding="utf-8") as f:
                lines = f.read().splitlines()
        except Exception:
            continue
        if len(lines) < 3:
            continue
        if not secretbox.needs_encrypt(lines[2]):
            continue
        lines[2] = _safe_protect(lines[2].strip(), log)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(lines) + "\n")
        except Exception as e:
            log(f"⚠️ 写入 {path} 失败: {e}")
            continue
        if path == setting_path():
            log("🔒 已加密 setting.txt 中的 API Key")


def ensure_ready(log=print) -> str:
    """建目录、迁移旧配置、加密明文 Key；返回数据目录。"""
    target = data_dir()
    try:
        os.makedirs(target, exist_ok=True)
    except Exception as e:
        log(f"⚠️ 无法创建数据目录 {target}: {e}（回退到程序目录）")
        os.environ[DATA_ENV] = install_dir()
        target = data_dir()
        os.makedirs(target, exist_ok=True)
    migrate_legacy(log)
    encrypt_in_place(log)
    return target
