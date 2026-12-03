"""Small, pointer-size-safe Win32 bindings used by the app."""
import ctypes as C
from ctypes import wintypes as W

user = C.WinDLL("user32", use_last_error=True)
kernel = C.WinDLL("kernel32", use_last_error=True)
gdi = C.WinDLL("gdi32", use_last_error=True)
P, U, I, D, B = C.c_void_p, W.UINT, C.c_int, W.DWORD, W.BOOL
WP, LP, LRESULT = C.c_size_t, C.c_ssize_t, C.c_ssize_t
PROC = C.WINFUNCTYPE(LRESULT, P, U, WP, LP)
HOOK = C.WINFUNCTYPE(LRESULT, I, WP, LP)


def api(lib, name, result, *args):
    func = getattr(lib, name)
    func.argtypes = args
    func.restype = result
    return func


class WindowClass(C.Structure):
    _fields_ = [("style", U), ("proc", PROC), ("cls_extra", I), ("wnd_extra", I),
                ("instance", P), ("icon", P), ("cursor", P), ("background", P),
                ("menu", W.LPCWSTR), ("name", W.LPCWSTR)]


class Paint(C.Structure):
    _fields_ = [("hdc", P), ("erase", B), ("rect", W.RECT), ("restore", B),
                ("inc_update", B), ("reserved", C.c_byte * 32)]


class KeyEvent(C.Structure):
    _fields_ = [("vk", D), ("scan", D), ("flags", D), ("time", D), ("extra", WP)]


class MouseTracking(C.Structure):
    _fields_ = [("size", D), ("flags", D), ("hwnd", P), ("hover_time", D)]


class MouseInput(C.Structure):
    _fields_ = [("x", W.LONG), ("y", W.LONG), ("data", D), ("flags", D),
                ("time", D), ("extra", WP)]


class Input(C.Structure):
    _fields_ = [("kind", D), ("mouse", MouseInput)]


instance = api(kernel, "GetModuleHandleW", P, W.LPCWSTR)(None)
RegisterClass = api(user, "RegisterClassW", W.ATOM, C.POINTER(WindowClass))
CreateWindow = api(user, "CreateWindowExW", P, D, W.LPCWSTR, W.LPCWSTR, D,
                   I, I, I, I, P, P, P, P)
DefWindowProc = api(user, "DefWindowProcW", LRESULT, P, U, WP, LP)
BeginPaint = api(user, "BeginPaint", P, P, C.POINTER(Paint))
EndPaint = api(user, "EndPaint", B, P, C.POINTER(Paint))
Invalidate = api(user, "InvalidateRect", B, P, P, B)
GetClientRect = api(user, "GetClientRect", B, P, C.POINTER(W.RECT))
GetWindowRect = api(user, "GetWindowRect", B, P, C.POINTER(W.RECT))
AdjustRect = api(user, "AdjustWindowRectExForDpi", B, C.POINTER(W.RECT), D, B, D, U)
GetDpi = api(user, "GetDpiForWindow", U, P)
SetWindowPos = api(user, "SetWindowPos", B, P, P, I, I, I, I, U)
ShowWindow = api(user, "ShowWindow", B, P, I)
SetFocus = api(user, "SetFocus", P, P)
SetCapture = api(user, "SetCapture", P, P)
ReleaseCapture = api(user, "ReleaseCapture", B)
LoadCursor = api(user, "LoadCursorW", P, P, P)
SetCursor = api(user, "SetCursor", P, P)
TrackMouse = api(user, "TrackMouseEvent", B, C.POINTER(MouseTracking))
SetWindowText = api(user, "SetWindowTextW", B, P, W.LPCWSTR)
GetWindowText = api(user, "GetWindowTextW", I, P, W.LPWSTR, I)
SendMessage = api(user, "SendMessageW", LRESULT, P, U, WP, LP)
PostMessage = api(user, "PostMessageW", B, P, U, WP, LP)
GetMessage = api(user, "GetMessageW", I, C.POINTER(W.MSG), P, U, U)
Translate = api(user, "TranslateMessage", B, C.POINTER(W.MSG))
Dispatch = api(user, "DispatchMessageW", LRESULT, C.POINTER(W.MSG))
PostQuit = api(user, "PostQuitMessage", None, I)
GetCursorPos = api(user, "GetCursorPos", B, C.POINTER(W.POINT))
WindowFromPoint = api(user, "WindowFromPoint", P, W.POINT)
GetAncestor = api(user, "GetAncestor", P, P, U)
SetHook = api(user, "SetWindowsHookExW", P, I, HOOK, P, D)
Unhook = api(user, "UnhookWindowsHookEx", B, P)
NextHook = api(user, "CallNextHookEx", LRESULT, P, I, WP, LP)
GetKeyName = api(user, "GetKeyNameTextW", I, W.LONG, W.LPWSTR, I)
SendInput = api(user, "SendInput", U, U, C.POINTER(Input), I)
SetTimer = api(user, "SetTimer", WP, P, WP, U, P)
KillTimer = api(user, "KillTimer", B, P, WP)
MsgBox = api(user, "MessageBoxW", I, P, W.LPCWSTR, W.LPCWSTR, U)
CreateMemDC = api(gdi, "CreateCompatibleDC", P, P)
CreateBitmap = api(gdi, "CreateCompatibleBitmap", P, P, I, I)
Select = api(gdi, "SelectObject", P, P, P)
DeleteObj = api(gdi, "DeleteObject", B, P)
DeleteDC = api(gdi, "DeleteDC", B, P)
BitBlt = api(gdi, "BitBlt", B, P, I, I, I, I, P, I, I, D)
SolidBrush = api(gdi, "CreateSolidBrush", P, D)
SetTextColor = api(gdi, "SetTextColor", D, P, D)
SetBkColor = api(gdi, "SetBkColor", D, P, D)
CreateFont = api(gdi, "CreateFontW", P, I, I, I, I, I, D, D, D, D, D, D, D, D, W.LPCWSTR)
CreateEvent = api(kernel, "CreateEventW", P, P, B, B, W.LPCWSTR)
SetEvent = api(kernel, "SetEvent", B, P)
CreateTimer = api(kernel, "CreateWaitableTimerExW", P, P, W.LPCWSTR, D, D)
ArmTimer = api(kernel, "SetWaitableTimer", B, P, C.POINTER(C.c_longlong), W.LONG, P, P, B)
Wait = api(kernel, "WaitForMultipleObjects", D, D, C.POINTER(P), B, D)
CloseHandle = api(kernel, "CloseHandle", B, P)


def require(value):
    if not value:
        raise C.WinError(C.get_last_error())
    return value
