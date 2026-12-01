# -*- coding: utf-8 -*-
"""全局老板键：注册系统级热键，按下后回调（隐藏/恢复窗口）。

仅 Windows 有效；非 Windows 平台上 set_sequence() 直接返回 False，不影响程序。
通过 QAbstractNativeEventFilter 接收 WM_HOTKEY，窗口隐藏/最小化时依然生效。
"""
import sys
import ctypes
from ctypes import wintypes

from PySide6.QtCore import QAbstractNativeEventFilter
from PySide6.QtGui import QKeySequence, Qt

_IS_WIN = sys.platform == "win32"

WM_HOTKEY = 0x0312
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

# Qt 修饰键位值（QKeySequence 整数形式使用），用于兼容旧版 PySide6
QT_SHIFT = 0x02000000
QT_CONTROL = 0x04000000
QT_ALT = 0x08000000
QT_META = 0x10000000


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt_x", wintypes.LONG),
        ("pt_y", wintypes.LONG),
    ]


if _IS_WIN:
    _user32 = ctypes.windll.user32
    _user32.RegisterHotKey.argtypes = [wintypes.HWND, wintypes.INT, wintypes.UINT, wintypes.UINT]
    _user32.RegisterHotKey.restype = wintypes.BOOL
    _user32.UnregisterHotKey.argtypes = [wintypes.HWND, wintypes.INT]
    _user32.UnregisterHotKey.restype = wintypes.BOOL


def _qt_to_vk(key):
    """把 Qt::Key 转成 Windows 虚拟键码；不支持的键返回 0。"""
    if 0x41 <= key <= 0x5A:      # A-Z
        return key
    if 0x30 <= key <= 0x39:      # 0-9
        return key
    if Qt.Key_F1 <= key <= Qt.Key_F35:
        return 0x70 + (key - Qt.Key_F1)
    return {
        Qt.Key_Space: 0x20,
        Qt.Key_Return: 0x0D,
        Qt.Key_Enter: 0x0D,
        Qt.Key_Escape: 0x1B,
        Qt.Key_Tab: 0x09,
        Qt.Key_Backspace: 0x08,
        Qt.Key_Insert: 0x2D,
        Qt.Key_Delete: 0x2E,
        Qt.Key_Home: 0x24,
        Qt.Key_End: 0x23,
        Qt.Key_PageUp: 0x21,
        Qt.Key_PageDown: 0x22,
        Qt.Key_Left: 0x25,
        Qt.Key_Up: 0x26,
        Qt.Key_Right: 0x27,
        Qt.Key_Down: 0x28,
    }.get(key, 0)


def _parse_sequence(sequence):
    """QKeySequence/字符串 -> (vk, native_mods)；失败返回 (0, 0)。"""
    if isinstance(sequence, str):
        sequence = QKeySequence(sequence)
    if sequence is None or sequence.isEmpty():
        return 0, 0
    comb = sequence[0]
    if hasattr(comb, "key"):            # PySide6 >= 6.4
        key = int(comb.key())
        # 不同 PySide6 版本 API 名称不同：keyboardModifiers() / modifiers()
        mods = (comb.keyboardModifiers() if hasattr(comb, "keyboardModifiers")
                else comb.modifiers())
        shift = mods & Qt.ShiftModifier
        ctrl = mods & Qt.ControlModifier
        alt = mods & Qt.AltModifier
        meta = mods & Qt.MetaModifier
    else:                               # 旧版：整数位掩码
        val = int(comb)
        key = val & 0x0FFFFFF
        shift, ctrl = val & QT_SHIFT, val & QT_CONTROL
        alt, meta = val & QT_ALT, val & QT_META
    vk = _qt_to_vk(key)
    if not vk:
        return 0, 0
    native = MOD_NOREPEAT
    if shift:
        native |= MOD_SHIFT
    if ctrl:
        native |= MOD_CONTROL
    if alt:
        native |= MOD_ALT
    if meta:
        native |= MOD_WIN
    return vk, native


class BossKey(QAbstractNativeEventFilter):
    """注册全局热键，触发时调用 callback（无参数）。

    hwnd 传主窗口的 winId()；窗口隐藏后句柄依然有效，消息仍会送达。
    """

    def __init__(self, app, hwnd, callback, hotkey_id=1):
        super().__init__()
        self._callback = callback
        self._id = hotkey_id
        self._hwnd = hwnd
        self._registered = False
        if _IS_WIN:
            app.installNativeEventFilter(self)

    def set_sequence(self, sequence):
        """设置并注册热键；返回是否注册成功。"""
        if not _IS_WIN:
            return False
        vk, mods = _parse_sequence(sequence)
        if not vk:
            return False
        self.unregister()
        self._registered = bool(
            _user32.RegisterHotKey(self._hwnd, self._id, mods, vk)
        )
        return self._registered

    def unregister(self):
        if self._registered and _IS_WIN:
            _user32.UnregisterHotKey(self._hwnd, self._id)
            self._registered = False

    def nativeEventFilter(self, eventType, message):
        if _IS_WIN and eventType == "windows_generic_MSG":
            msg = ctypes.cast(int(message), ctypes.POINTER(MSG)).contents
            if msg.message == WM_HOTKEY and int(msg.wParam) == self._id:
                self._callback()
                return True, 0
        return False, 0
