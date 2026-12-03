"""Windows DPAPI 包装：用当前用户/当前机器的密钥加密敏感字符串。

存储格式：``dpapi:v1:<base64>``。
- 只能在同一台机器、同一个 Windows 用户下解密；这是桌面应用的合理边界。
- 明文值（旧配置）仍可被 :func:`decode` 原样读出，便于平滑迁移。
"""

from __future__ import annotations

import base64
import ctypes
from ctypes import wintypes

MAGIC = "dpapi:v1:"
ENTROPY = b"Reverse1999Pet:api_key"
CRYPTPROTECT_UI_FORBIDDEN = 0x1


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> _DATA_BLOB:
    buf = ctypes.create_string_buffer(data, len(data))
    return _DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _entropy_blob() -> _DATA_BLOB:
    return _blob(ENTROPY)


def _free(blob: _DATA_BLOB) -> None:
    if blob.pbData:
        try:
            ctypes.windll.kernel32.LocalFree(blob.pbData)
        except Exception:
            pass


def available() -> bool:
    """DPAPI 是否可用（理论上 Windows 全版本可用）。"""
    try:
        return unprotect(protect("ping")) == "ping"
    except Exception:
        return False


def protect(text: str) -> str:
    """加密字符串；空串返回空串。"""
    if not text:
        return ""
    data = text.encode("utf-8")
    blob_in = _blob(data)
    entropy = _entropy_blob()
    blob_out = _DATA_BLOB()
    ok = ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(blob_in),
        None,
        ctypes.byref(entropy),
        None,
        None,
        CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(blob_out),
    )
    if not ok:
        raise OSError("CryptProtectData 失败")
    try:
        raw = ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        _free(blob_out)
    return MAGIC + base64.b64encode(raw).decode("ascii")


def unprotect(token: str) -> str | None:
    """解密；失败（被篡改/换用户/换机器）返回 None。"""
    if not token or not token.startswith(MAGIC):
        return None
    try:
        raw = base64.b64decode(token[len(MAGIC):], validate=True)
    except Exception:
        return None
    blob_in = _blob(raw)
    entropy = _entropy_blob()
    blob_out = _DATA_BLOB()
    try:
        ok = ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(blob_in),
            None,
            ctypes.byref(entropy),
            None,
            None,
            CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(blob_out),
        )
    except Exception:
        return None
    if not ok:
        return None
    try:
        data = ctypes.string_at(blob_out.pbData, blob_out.cbData)
    finally:
        _free(blob_out)
    try:
        return data.decode("utf-8")
    except Exception:
        return None


def is_encrypted(value: str | None) -> bool:
    return isinstance(value, str) and value.startswith(MAGIC)


def needs_encrypt(value: str | None) -> bool:
    return bool(value) and isinstance(value, str) and not value.startswith(MAGIC)


def decode(value: str | None) -> str:
    """兼容读取：None→""，密文→明文（失败→""），旧明文→原样。"""
    if not value:
        return ""
    if is_encrypted(value):
        return unprotect(value) or ""
    return value
