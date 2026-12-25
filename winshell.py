# recycle bin, icons and exe details, all through the windows api
import base64
import ctypes
import os
import struct
import winreg
import zlib
from ctypes import wintypes
from pathlib import Path


class SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT),
                ("pFrom", ctypes.c_void_p), ("pTo", ctypes.c_void_p),
                ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
                ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR)]


def recycle(paths):
    # 3 = FO_DELETE, flags: ALLOWUNDO, NOCONFIRMATION, SILENT, NOERRORUI, WANTNUKEWARNING
    buf = ctypes.create_unicode_buffer("\0".join(paths) + "\0")
    op = SHFILEOPSTRUCTW(None, 3, ctypes.addressof(buf), None,
                         0x40 | 0x10 | 0x4 | 0x400 | 0x4000, False, None, None)
    ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    return bool(op.fAnyOperationsAborted)


def bin_limit(drive):
    # max recycle bin size, 0 = no bin, None = unknown
    # windows permanently deletes anything bigger than this
    if ctypes.windll.kernel32.GetDriveTypeW(drive) != 3:
        return 0
    guid = ctypes.create_unicode_buffer(64)
    ctypes.windll.kernel32.GetVolumeNameForVolumeMountPointW(drive, guid, 64)
    key = (r"Software\Microsoft\Windows\CurrentVersion\Explorer\BitBucket\Volume" +
           guid.value.replace("\\\\?\\Volume", "\\").rstrip("\\"))
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            if winreg.QueryValueEx(k, "NukeOnDelete")[0]:
                return 0
            return winreg.QueryValueEx(k, "MaxCapacity")[0] * 1024 * 1024
    except OSError:
        return None


def special_folders():
    # desktop, documents, appdata etc, plus the system ones. never deleted as a whole
    found = [str(Path.home())]
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                found.append(os.path.expandvars(str(winreg.EnumValue(k, i)[1])))
    except OSError:
        pass
    found += [os.environ.get("OneDrive", ""), str(Path.home() / "AppData")]
    return {os.path.normcase(os.path.normpath(p)) for p in found if p}


def system_folders():
    names = ("SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "ProgramData")
    return {os.path.normcase(os.path.normpath(os.environ[n])) for n in names if os.environ.get(n)}


def bin_index(drive, since=0):
    # original path -> ($I, $R). $I has the original path, $R is the actual file
    found = []
    for i in Path(drive + "\\$Recycle.Bin").glob("*/$I*"):
        try:
            if i.stat().st_mtime < since:
                continue
            data = i.read_bytes()
            start = 28 if struct.unpack_from("<q", data)[0] == 2 else 24
            original = data[start:].decode("utf-16-le", "ignore").split("\0")[0]
            found.append((i.stat().st_mtime, os.path.normcase(original), i))
        except (OSError, struct.error):
            continue
    index = {}
    for _, original, i in sorted(found, key=lambda x: x[0]):
        r = i.with_name("$R" + i.name[2:])
        if r.exists():
            index[original] = (i, r)
    return index


def shell_image(path, icon):
    # icon or thumbnail from explorer as a data url
    ole, shell, gdi = ctypes.OleDLL("ole32"), ctypes.OleDLL("shell32"), ctypes.WinDLL("gdi32")
    iid = (ctypes.c_byte * 16)()
    ole.CLSIDFromString("{bcc18b79-ba16-442f-80c4-8a59c30c463b}", iid)  # IShellItemImageFactory
    ctypes.windll.ole32.CoInitializeEx(None, 2)
    item, bmp = ctypes.c_void_p(), wintypes.HBITMAP()
    try:
        shell.SHCreateItemFromParsingName(ctypes.c_wchar_p(path), None, iid, ctypes.byref(item))
        table = ctypes.cast(ctypes.cast(item, ctypes.POINTER(ctypes.c_void_p))[0], ctypes.POINTER(ctypes.c_void_p))
        size = 256 if icon else 512
        get = ctypes.WINFUNCTYPE(ctypes.HRESULT, ctypes.c_void_p, wintypes.SIZE, ctypes.c_int, ctypes.c_void_p)(table[3])
        get(item, wintypes.SIZE(size, size), 4 if icon else 8, ctypes.byref(bmp))
        return to_png(gdi, bmp)
    except OSError:
        return None
    finally:
        if bmp:
            gdi.DeleteObject(bmp)
        if item:
            ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(table[2])(item)
        ole.CoUninitialize()


def to_png(gdi, bmp):
    gdi.CreateCompatibleDC.restype = wintypes.HDC
    gdi.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
                              ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
    dc = gdi.CreateCompatibleDC(None)
    try:
        head = ctypes.create_string_buffer(struct.pack("<IiiHHIIiiII", 40, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0) + bytes(16))
        gdi.GetDIBits(dc, bmp, 0, 0, None, head, 0)
        w, h = struct.unpack_from("<ii", head, 4)
        h = abs(h)
        struct.pack_into("<IiiHHI", head, 0, 40, w, -h, 1, 32, 0)
        raw = ctypes.create_string_buffer(w * h * 4)
        if not w or not gdi.GetDIBits(dc, bmp, 0, h, raw, head, 0):
            return None
    finally:
        gdi.DeleteDC(wintypes.HDC(dc))
    px = bytearray(raw.raw)
    px[0::4], px[2::4] = px[2::4], px[0::4]
    alpha = px[3::4]
    if not any(alpha):  # no alpha channel
        px[3::4] = b"\xff" * (w * h)
    else:  # undo premultiplied alpha
        for i, a in enumerate(alpha):
            if 0 < a < 255:
                for c in range(i * 4, i * 4 + 3):
                    px[c] = min(255, px[c] * 255 // a)
    # crop, small icons come with a lot of empty space
    alpha = px[3::4]
    rows = [y for y in range(h) if any(alpha[y * w:(y + 1) * w])]
    cols = [x for x in range(w) if any(alpha[x::w])]
    x0, x1, y0, y1 = cols[0], cols[-1] + 1, rows[0], rows[-1] + 1
    body = b"".join(b"\0" + px[(y * w + x0) * 4:(y * w + x1) * 4] for y in range(y0, y1))
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", x1 - x0, y1 - y0, 8, 6, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(body, 3)) + chunk(b"IEND", b""))
    return "data:image/png;base64," + base64.b64encode(png).decode()


def exe_about(path):
    # product name and company from the exe details
    ver = ctypes.WinDLL("version")
    size = ver.GetFileVersionInfoSizeW(path, None)
    buf = ctypes.create_string_buffer(size or 1)
    if not size or not ver.GetFileVersionInfoW(path, 0, size, buf):
        return ""
    def ask(key):
        out, n = ctypes.c_void_p(), wintypes.UINT()
        return (out, n.value) if ver.VerQueryValueW(buf, key, ctypes.byref(out), ctypes.byref(n)) and n.value else None
    lang = ask("\\VarFileInfo\\Translation")
    code = "%04x%04x" % struct.unpack("<HH", ctypes.string_at(lang[0], 4)) if lang else "040904b0"
    def text(name):
        got = ask(f"\\StringFileInfo\\{code}\\{name}")
        return ctypes.wstring_at(got[0]).strip() if got else ""
    name, maker = text("ProductName") or text("FileDescription"), text("CompanyName")
    return name + (" by " + maker if name and maker else "")
