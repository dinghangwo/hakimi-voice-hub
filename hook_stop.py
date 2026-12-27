import json
import os
import subprocess
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
SPEAK_SCRIPT = BASE_DIR / "speak_intang.py"
STATE_FILE = BASE_DIR / "state.json"
STOP_FLAG = BASE_DIR / "stop_intang.flag"
PYTHONW = Path(sys.executable).with_name("pythonw.exe")
if not PYTHONW.exists():
    PYTHONW = Path(sys.executable)

DETACHED_FLAGS = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW


def load_enabled() -> bool:
    try:
        if STATE_FILE.exists():
            data = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            return bool(data.get("enabled", True))
    except Exception:
        pass
    return True


def main() -> None:
    try:
        raw = sys.stdin.read()
        payload = json.loads(raw) if raw.strip() else {}
    except Exception:
        payload = {}

    event = payload.get("hookEventName", "")

    if event == "PreInvocation":
        # When a new user turn begins, immediately silence any leftover speech from the previous turn
        if payload.get("invocationNum", 0) == 0:
            try:
                STOP_FLAG.write_text("stop", encoding="utf-8")
            except Exception:
                pass
        print("{}")
        return

    if event == "Stop":
        reason = payload.get("terminationReason", "")
        if load_enabled() and reason in ("", "NO_TOOL_CALL", "INJECTED_RESPONSE"):
            transcript_path = payload.get("transcriptPath", "")
            conv_id = payload.get("conversationId", "")
            if transcript_path:
                try:
                    subprocess.Popen(
                        [
                            str(PYTHONW),
                            str(SPEAK_SCRIPT),
                            "--from-transcript",
                            transcript_path,
                            "--conversation-id",
                            conv_id,
                        ],
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        creationflags=DETACHED_FLAGS,
                        close_fds=True,
                    )
                except Exception:
                    pass
        print("{}")
        return

    print("{}")


if __name__ == "__main__":
    main()
