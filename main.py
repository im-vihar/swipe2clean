import os, hashlib, threading, webview
from pathlib import Path

class Api:
    def __init__(self):
        self._dupe_state = {"running": False, "done": 0, "total": 0, "groups": []}
    def pick_folder(self):
        r = webview.windows[0].create_file_dialog(webview.FOLDER_DIALOG)
        return r[0] if r else None

    def scan(self, folder):
        files = []
        for root, dirs, names in os.walk(folder):
            dirs[:] = [d for d in dirs if not d.startswith('.')]
            for n in names:
                p = Path(root) / n
                try:
                    st = p.stat()
                except OSError:
                    continue
                files.append({"path": str(p), "name": n, "size": st.st_size,
                              "mtime": st.st_mtime, "ext": p.suffix.lower()})
        files.sort(key=lambda f: -f["size"])
        return files

    def duplicates(self, folder):
        # start scan in a thread, frontend polls duplicates_status()
        # so groups appear as they're found
        if self._dupe_state["running"]:
            return False
        self._dupe_state = {"running": True, "done": 0, "total": 0, "groups": []}
        threading.Thread(target=self._scan_dupes, args=(folder,), daemon=True).start()
        return True

    def duplicates_status(self):
        s = self._dupe_state
        return {"running": s["running"], "done": s["done"],
                "total": s["total"], "groups": list(s["groups"])}

    def _scan_dupes(self, folder):
        by_size = {}
        for f in self.scan(folder):
            by_size.setdefault(f["size"], []).append(f)
        # biggest wasted space first, so useful groups show early
        candidates = [(size, fs) for size, fs in by_size.items()
                      if len(fs) > 1 and size > 0]
        candidates.sort(key=lambda x: -x[0] * (len(x[1]) - 1))
        self._dupe_state["total"] = sum(len(fs) for _, fs in candidates)
        finished = []
        for size, fs in candidates:
            by_hash = {}
            for f in fs:
                try:
                    h = hashlib.sha256()
                    with open(f["path"], "rb") as fh:
                        for chunk in iter(lambda: fh.read(1 << 20), b""):
                            h.update(chunk)
                    by_hash.setdefault(h.hexdigest(), []).append(f)
                except OSError:
                    pass
                self._dupe_state["done"] += 1
                # publish groups as soon as a second copy is confirmed
                live = [g for g in by_hash.values() if len(g) > 1]
                self._dupe_state["groups"] = finished + live
            finished += [g for g in by_hash.values() if len(g) > 1]
        self._dupe_state["groups"] = finished
        self._dupe_state["running"] = False

    def read_text(self, path):
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                return fh.read(1200)
        except OSError:
            return ""

    def reveal(self, path):
        import subprocess
        subprocess.Popen(["explorer", "/select,", path])
        return True

    def open_file(self, path):
        os.startfile(path)
        return True

    def trash(self, path):
        # send to recycle bin via shell, never hard delete
        import subprocess
        ps = ("Add-Type -AssemblyName Microsoft.VisualBasic;"
              "[Microsoft.VisualBasic.FileIO.FileSystem]::DeleteFile($env:S2C_PATH,"
              "'OnlyErrorDialogs','SendToRecycleBin')")
        env = {**os.environ, "S2C_PATH": path}
        subprocess.run(["powershell", "-Command", ps], env=env,
                       creationflags=subprocess.CREATE_NO_WINDOW)
        return not os.path.exists(path)

if __name__ == "__main__":
    html = Path(__file__).parent / "index.html"
    webview.create_window("swipe2clean", str(html), js_api=Api(),
                          width=1100, height=820, min_size=(860, 640),
                          background_color="#161616")
    webview.start()
