import hashlib
import json
import os
import re
import struct
import subprocess
import threading
import time
import webbrowser
from pathlib import Path

import webview

from winshell import bin_index, bin_limit, exe_about, recycle, shell_image

HERE = Path(__file__).parent
STATE = Path(os.environ.get("APPDATA", Path.home())) / "swipe2clean" / "state.json"

# system stuff
SKIP_DIRS = {"node_modules", "__pycache__", "$recycle.bin", "system volume information",
             "windows", "program files", "program files (x86)", "programdata", "appdata"}
ATTR_SYSTEM = 0x4
ATTR_CLOUD = 0x1000 | 0x40000 | 0x400000  # onedrive online-only, opening these downloads them
COPY_NAME = re.compile(r"( \(\d+\)| - copy( \(\d+\))?)$", re.I)


def walk(folder):
    todo = [folder]
    while todo:
        try:
            entries = list(os.scandir(todo.pop()))
        except OSError:
            continue
        for e in entries:
            try:
                if e.is_symlink() or e.is_junction():
                    continue
                if e.is_dir():
                    if not e.name.startswith(".") and e.name.lower() not in SKIP_DIRS:
                        todo.append(e.path)
                    continue
                st = e.stat()
            except OSError:
                continue
            if st.st_file_attributes & ATTR_SYSTEM:
                continue
            yield {"path": e.path, "name": e.name, "size": st.st_size, "mtime": st.st_mtime,
                   "ext": os.path.splitext(e.name)[1].lower(),
                   "cloud": bool(st.st_file_attributes & ATTR_CLOUD)}


def digest(path, limit=None):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        if limit:
            h.update(fh.read(limit))
        else:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
    return h.hexdigest()


class Api:
    def __init__(self):
        self._lock = threading.Lock()
        self._dupes = {"running": False, "done": 0, "total": 0, "groups": []}
        try:
            self._state = json.loads(STATE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._state = {}
        self._kept = set(self._state.get("kept", []))
        # files we deleted, path -> [size, time, $I file]
        self._binned = dict(self._state.get("binned", {}))
        # delete list, path -> [copy to keep or None, size, mtime]
        self._marked = dict(self._state.get("marked", {}))

    def _save(self):
        with self._lock:
            self._state["kept"] = sorted(self._kept)
            self._state["marked"] = dict(self._marked)
            self._state["binned"] = dict(self._binned)
            try:
                STATE.parent.mkdir(parents=True, exist_ok=True)
                tmp = STATE.with_suffix(".tmp")
                tmp.write_text(json.dumps(self._state), encoding="utf-8")
                os.replace(tmp, STATE)
            except OSError:
                pass

    def start_info(self):
        last = self._state.get("folder")
        downloads = str(Path.home() / "Downloads")
        return {"last": last if last and os.path.isdir(last) else None,
                "downloads": downloads if os.path.isdir(downloads) else None,
                "freed": self._state.get("freed", 0)}

    def pick_folder(self):
        r = webview.windows[0].create_file_dialog(webview.FileDialog.FOLDER)
        return r[0] if r else None

    def scan(self, folder, include_kept=False):
        os.scandir(folder).close()  # raises if there's no access
        self._dupes = {"running": False, "done": 0, "total": 0, "groups": []}
        self._state["folder"] = folder
        self._save()
        files = list(walk(folder))
        for f in files:
            m = self._marked.get(f["path"])
            if m and m[1:] != [f["size"], f["mtime"]]:
                del self._marked[f["path"]]  # same name but a different file now
        fresh = files if include_kept else [f for f in files if f["path"] not in self._kept or f["path"] in self._marked]
        return {"files": fresh, "skipped": len(files) - len(fresh),
                "marked": {f["path"]: self._marked[f["path"]][0] for f in fresh if f["path"] in self._marked}}

    def keep(self, path):
        self._kept.add(path)
        self._save()

    def unkeep(self, path):
        self._kept.discard(path)
        self._save()

    def mark(self, items):
        for path, keeper in items.items():
            try:
                st = os.stat(path)
            except OSError:
                continue
            self._marked[path] = [keeper, st.st_size, st.st_mtime]
        self._save()

    def unmark(self, paths):
        for p in paths:
            self._marked.pop(p, None)
        self._save()

    def _why_not(self, path, keeper):
        try:
            st = os.stat(path)
        except OSError:
            self._marked.pop(path, None)
            return "file not found"
        size, m = st.st_size, self._marked.get(path)
        if m and m[1:] != [size, st.st_mtime]:
            return "the file changed since you added it"
        if keeper:
            try:
                if os.path.samefile(path, keeper) or os.path.getsize(keeper) != size:
                    return "the other copy changed, scan again"
            except OSError:
                return "the other copy is gone"
        drive = os.path.splitdrive(os.path.abspath(path))[0] + "\\"
        limit = bin_limit(drive)
        if limit == 0:
            return "this drive has no recycle bin"
        if limit and size > limit:
            return "it's too big for the recycle bin"
        return None

    def trash(self, items):
        # items: path -> copy to keep or None
        # result: path -> None if ok, else the error
        result = {p: self._why_not(p, k) for p, k in items.items()}
        go = {p: os.path.getsize(p) for p, why in result.items() if not why}
        start, stopped = time.time(), bool(go) and recycle(list(go))
        left = [p for p in go if os.path.exists(p)]
        if left and not stopped:  # preview might still have it open, try again
            time.sleep(.3)
            for p in left:
                stopped = stopped or recycle([p])
        binned = {}
        for drive in {os.path.splitdrive(p)[0] for p in go}:
            binned.update(bin_index(drive, start - 5))
        forever = []
        for p, size in go.items():
            if os.path.exists(p):
                result[p] = "cancelled" if stopped else "it's open in another app"
                continue
            pair = binned.get(os.path.normcase(os.path.normpath(p)))
            if pair:
                self._binned[p] = [size, start, str(pair[0])]
            else:
                forever.append(p)
            self._marked.pop(p, None)
            self._state["freed"] = self._state.get("freed", 0) + size
        self._save()
        return {"result": result, "forever": forever, "total": self._state.get("freed", 0)}

    def restore(self, paths):
        result, indexes = {}, {}
        for path in paths:
            drive = os.path.splitdrive(path)[0]
            if drive not in indexes:
                indexes[drive] = bin_index(drive)
            pair = indexes[drive].get(os.path.normcase(os.path.normpath(path)))
            if os.path.exists(path):
                result[path] = "a file with that name already exists"
                continue
            if not pair:
                result[path] = "not in the recycle bin"
                continue
            info, data = pair
            try:
                os.makedirs(os.path.dirname(path), exist_ok=True)
                os.rename(data, path)
            except OSError:
                result[path] = "windows blocked it"
                continue
            try:
                info.unlink()
            except OSError:
                pass
            result[path] = None
            self._binned.pop(path, None)
            self._state["freed"] = max(0, self._state.get("freed", 0) - os.path.getsize(path))
        self._save()
        return {"result": result, "total": self._state.get("freed", 0)}

    def purge(self, paths):
        # permanent delete, only for files this app put in the bin
        result = {}
        for path in paths:
            info = Path(self._binned[path][2]) if path in self._binned else None
            if not info or not info.exists():
                result[path] = "not in the recycle bin"
                continue
            data = info.with_name("$R" + info.name[2:])
            try:
                if data.exists():
                    os.chmod(data, 0o666)  # read-only files fail without this
                    data.unlink()
                info.unlink(missing_ok=True)
            except OSError:
                result[path] = "windows blocked it"
                continue
            del self._binned[path]
            result[path] = None
        self._save()
        return {"result": result}

    def binned(self):
        for path, (_, _, info) in list(self._binned.items()):
            if not os.path.exists(info):  # bin was emptied or file restored
                del self._binned[path]
        self._save()
        return [{"path": p, "name": os.path.basename(p), "size": size, "when": when}
                for p, (size, when, _) in sorted(self._binned.items(), key=lambda x: -x[1][1])]

    def duplicates(self, folder):
        # frontend polls duplicates_status()
        # starting a new scan replaces self._dupes and the old thread stops
        s = self._dupes = {"running": True, "done": 0, "total": 0, "groups": []}
        threading.Thread(target=self._scan_dupes, args=(folder, s), daemon=True).start()

    def duplicates_status(self):
        s = self._dupes
        return {**s, "groups": list(s["groups"])}

    def _scan_dupes(self, folder, s):
        by_size = {}
        for f in walk(folder):
            if f["size"] and not f["cloud"]:
                by_size.setdefault(f["size"], []).append(f)
        sets = [fs for fs in by_size.values() if len(fs) > 1]
        # biggest first
        sets.sort(key=lambda fs: -fs[0]["size"] * (len(fs) - 1))
        s["total"] = sum(len(fs) for fs in sets)
        for fs in sets:
            # hash the first 64kb, then the whole file if that matches
            for limit in (65536, None):
                buckets = {}
                for f in fs:
                    if self._dupes is not s:
                        return
                    try:
                        key = (f.get("head"), digest(f["path"], limit))
                    except OSError:
                        continue
                    if limit:
                        f["head"] = key[1]
                    buckets.setdefault(key, []).append(f)
                fs = [f for b in buckets.values() if len(b) > 1 for f in b]
                if limit:
                    s["done"] += sum(len(b) for b in buckets.values())
            # put "file (1).zip" and "file - copy.zip" after the original
            for b in buckets.values():
                if len(b) > 1:
                    b.sort(key=lambda f: (f["path"] not in self._kept, bool(COPY_NAME.search(os.path.splitext(f["name"])[0])),
                                          len(f["path"])))
                    s["groups"].append(b)
        s["done"] = s["total"]
        s["running"] = False

    def look(self, path, icon):
        try:
            about = exe_about(path) if path.lower().endswith(".exe") else ""
        except (OSError, ValueError, struct.error):
            about = ""
        return {"src": shell_image(path, icon), "about": about}

    def read_text(self, path):
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                return fh.read(1200)
        except OSError:
            return ""

    def reveal(self, path):
        subprocess.Popen(f'explorer /select,"{path}"')

    def open_site(self):
        webbrowser.open("https://vihar.cc")

    def open_bin(self):
        subprocess.Popen("explorer shell:RecycleBinFolder")

    def open_file(self, path):
        try:
            os.startfile(path)
            return True
        except OSError:
            return False


if __name__ == "__main__":
    # has to be a file:// url or local images don't load
    webview.create_window("swipe2clean", (HERE / "index.html").as_uri(), js_api=Api(),
                          width=1100, height=820, min_size=(860, 640),
                          background_color="#171717")
    webview.start()
