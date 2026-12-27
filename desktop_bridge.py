import json
import subprocess
import threading
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
UIA_PS1 = BASE_DIR / "uia_bridge.ps1"


class DesktopUiaBridge:
    """Persistent STA PowerShell UIAutomation bridge for fast, DPI-accurate focus of Antigravity & DeepSeek Harness."""

    def __init__(self, logger=None) -> None:
        self._logger = logger or (lambda _msg: None)
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._closed = False

    def start(self) -> bool:
        with self._lock:
            return self._ensure_started_locked()

    def _ensure_started_locked(self) -> bool:
        if self._closed:
            return False
        if self._proc is not None and self._proc.poll() is None:
            return True
        self._terminate_locked()
        try:
            proc = subprocess.Popen(
                [
                    "powershell.exe",
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-STA",
                    "-File",
                    str(UIA_PS1),
                ],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=0x08000000,  # CREATE_NO_WINDOW
            )
            # Wait for {"ready": true}
            ready_line = self._readline_with_timeout(proc, timeout=6.0)
            if not ready_line:
                self._logger("DesktopUiaBridge: failed to receive ready signal")
                try:
                    proc.kill()
                except Exception:
                    pass
                return False
            data = json.loads(ready_line)
            if not data.get("ready"):
                self._logger(f"DesktopUiaBridge: unexpected startup line: {ready_line}")
                try:
                    proc.kill()
                except Exception:
                    pass
                return False
            self._proc = proc
            return True
        except Exception as e:
            self._logger(f"DesktopUiaBridge start error: {e}")
            return False

    def _readline_with_timeout(self, proc: subprocess.Popen, timeout: float) -> str:
        result: list[str] = []

        def _reader() -> None:
            try:
                if proc.stdout:
                    line = proc.stdout.readline()
                    if line:
                        result.append(line.strip())
            except Exception:
                pass

        t = threading.Thread(target=_reader, daemon=True)
        t.start()
        t.join(timeout=timeout)
        return result[0] if result else ""

    def _terminate_locked(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.poll() is None:
                    self._proc.kill()
            except Exception:
                pass
            self._proc = None

    def _call(self, payload: dict, timeout: float = 5.0) -> dict:
        with self._lock:
            for attempt in range(2):
                if not self._ensure_started_locked():
                    return {"ok": False, "reason": "bridge_unavailable"}
                assert self._proc is not None
                try:
                    line = json.dumps(payload, ensure_ascii=False)
                    assert self._proc.stdin is not None
                    self._proc.stdin.write(line + "\n")
                    self._proc.stdin.flush()
                    resp_line = self._readline_with_timeout(self._proc, timeout=timeout)
                    if resp_line:
                        return json.loads(resp_line)
                    self._logger(f"DesktopUiaBridge timeout (attempt {attempt + 1})")
                    self._terminate_locked()
                except Exception as e:
                    self._logger(f"DesktopUiaBridge call error (attempt {attempt + 1}): {e}")
                    self._terminate_locked()
            return {"ok": False, "reason": "bridge_failed"}

    def focus_composer(self, target: str, click_input: bool = True, dry_run: bool = False) -> dict:
        """
        Focus the target desktop app ('antigravity' or 'dsh') and its chat composer input.
        Returns dict with keys: ok, input_found, method, hwnd, title, reason, ...
        """
        return self._call(
            {
                "action": "focus",
                "target": target,
                "click_input": click_input,
                "dry_run": dry_run,
            },
            timeout=6.0,
        )

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._proc is not None and self._proc.poll() is None:
                try:
                    if self._proc.stdin:
                        self._proc.stdin.write('{"action":"quit"}\n')
                        self._proc.stdin.flush()
                    self._proc.wait(timeout=0.8)
                except Exception:
                    pass
            self._terminate_locked()


if __name__ == "__main__":
    bridge = DesktopUiaBridge(logger=print)
    t0 = time.time()
    print("start:", bridge.start(), f"({time.time() - t0:.2f}s)")
    for target in ("antigravity", "dsh"):
        t1 = time.time()
        res = bridge.focus_composer(target, click_input=False, dry_run=True)
        print(target, f"({(time.time() - t1)*1000:.0f}ms):", res)
    bridge.close()
