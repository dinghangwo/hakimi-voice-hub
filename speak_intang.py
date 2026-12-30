import argparse
import ctypes
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
import wave
from ctypes import wintypes
from pathlib import Path
from queue import Queue

import numpy as np

BASE_DIR = Path(__file__).resolve().parent
STATE_FILE = BASE_DIR / "state.json"
PID_FILE = BASE_DIR / "speaker.pid"
STOP_FLAG = BASE_DIR / "stop.flag"
USER_SPEAKING_FLAG = BASE_DIR / "user_speaking.flag"
LAST_SPOKEN_FILE = BASE_DIR / "last_spoken.json"
LOG_FILE = BASE_DIR / "voice_chat.log"

USER_HOME = Path(os.environ.get("USERPROFILE", ""))
DSH_CRED_FILE = USER_HOME / ".dsh" / ".credentials.yaml"
MSEDGE_CJS = USER_HOME / ".dsh" / "profiles" / "desktop" / "node_modules" / "dsh-voice-mode" / "lib" / "msedge-tts.cjs"

COSYVOICE_MODEL = "FunAudioLLM/CosyVoice2-0.5B"
COSYVOICE_VOICES = {"anna", "bella", "claire", "diana", "alex", "benjamin", "charles", "david"}
VITS2890_BASE_URL = "http://127.0.0.1:23456"
VITS2890_DIR = Path(r"E:\VoicePack_2890")
VITS2890_PYTHONW = VITS2890_DIR / ".venv" / "Scripts" / "pythonw.exe"
VITS2890_PYTHON = VITS2890_DIR / ".venv" / "Scripts" / "python.exe"
VITS2890_SERVER_PY = VITS2890_DIR / "tts_server.py"
VITS2890_CONFIG = VITS2890_DIR / "models" / "voistock_2890" / "config.json"
BV2_ZH_CONFIG = VITS2890_DIR / "models" / "bv2_mihoyo_zh" / "config.json"
BV2_SID_OFFSET = 10000
VITS2890_START_LOCK = VITS2890_DIR / "starting.lock"
_VITS2890_SPEAKERS_CACHE: list[str] | None = None
_BV2_ZH_SPEAKERS_CACHE: dict[int, str] | None = None
LEGACY_TO_COSY = {
    "zh-CN-XiaoxiaoNeural": "bella",
    "zh-CN-XiaoyiNeural": "claire",
    "zh-CN-YunxiNeural": "alex",
    "zh-CN-YunyangNeural": "benjamin",
}
COSY_TO_EDGE = {
    "bella": "zh-CN-XiaoxiaoNeural",
    "anna": "zh-CN-XiaoxiaoNeural",
    "claire": "zh-CN-XiaoyiNeural",
    "diana": "zh-CN-XiaoyiNeural",
    "alex": "zh-CN-YunxiNeural",
    "david": "zh-CN-YunxiNeural",
    "benjamin": "zh-CN-YunyangNeural",
    "charles": "zh-CN-YunyangNeural",
}

DEFAULT_STATE = {
    "enabled": True,
    "voice": "bella",
    "dsh_voice": "claire",
    "codex_voice": "vits2890:10031",
    "speed": 1.12,
    "volume": 1.45,
    "dsh_volume": 0.45,
    "codex_volume": 0.45,
    "device_keyword": "IN糖",
    "dsh_device_keyword": "S6",
    "mic_keyword": "WL24A",
    "auto_send": True,
    "wake_word_enabled": True,
    "route_mode": "smart",  # smart | background | agent
    "dsh_s6_tts": True,
    "active_window_sec": 12,
    "voiceprint_enabled": False,
    "voiceprint_threshold": 0.50,
    "vits2890_ja_dub": True,
    "dsh_vits2890_ja_dub": False,
    "codex_vits2890_ja_dub": False,
    "dub_lang": "ja",       # ja | zh | en | ko | auto
    "dsh_dub_lang": "zh",   # ja | zh | en | ko | auto
    "codex_dub_lang": "zh", # ja | zh | en | ko | auto
}

DUB_LANG_VALID = {"auto", "zh", "ja", "en", "ko"}


def resolve_dub_lang(
    state: dict,
    is_s6: bool = False,
    dub_lang_override: str | None = None,
    ja_dub_override: bool | None = None,
    agent: str = "",
) -> str:
    if dub_lang_override:
        cand = str(dub_lang_override).strip().lower()
        if cand in DUB_LANG_VALID:
            return cand
    if ja_dub_override is not None:
        return "ja" if ja_dub_override else "auto"
    a = str(agent or "").strip().lower()
    if a in ("fangyulong", "codex", "gpt"):
        raw = str(state.get("codex_dub_lang", "") or "").strip().lower()
        if raw in DUB_LANG_VALID:
            return raw
        return "ja" if bool(state.get("codex_vits2890_ja_dub", False)) else "zh"
    key = "dsh_dub_lang" if is_s6 else "dub_lang"
    raw = str(state.get(key, "") or "").strip().lower()
    if raw in DUB_LANG_VALID:
        return raw
    # Backwards-compatible fallback to boolean flags
    if is_s6:
        return "ja" if bool(state.get("dsh_vits2890_ja_dub", False)) else "zh"
    return "ja" if bool(state.get("vits2890_ja_dub", True)) else "zh"


def log(msg: str) -> None:
    try:
        ts = time.strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{ts}] {msg}\n")
    except Exception:
        pass


def load_state() -> dict:
    data = dict(DEFAULT_STATE)
    try:
        if STATE_FILE.exists():
            loaded = json.loads(STATE_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                data.update(loaded)
    except Exception as e:
        log(f"load_state error: {e}")
    return data


def save_state(state: dict) -> None:
    try:
        BASE_DIR.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as e:
        log(f"save_state error: {e}")


def load_siliconflow_key() -> str:
    env_key = os.environ.get("SILICONFLOW_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        if DSH_CRED_FILE.exists():
            txt = DSH_CRED_FILE.read_text(encoding="utf-8", errors="ignore")
            m = re.search(r'SILICONFLOW_API_KEY:\s*"?([^\s"\n]+)"?', txt)
            if m:
                return m.group(1).strip()
    except Exception:
        pass
    return ""


def load_deepseek_key() -> str:
    env_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if env_key:
        return env_key
    try:
        if DSH_CRED_FILE.exists():
            txt = DSH_CRED_FILE.read_text(encoding="utf-8", errors="ignore")
            m = re.search(r'DEEPSEEK_API_KEY:\s*"?([^\s"\n]+)"?', txt)
            if m:
                return m.group(1).strip()
    except Exception:
        pass
    return ""


_DUB_QUICK_CACHE = {
    "ja": {
        "在呢，你说！": "はい、なんでしょう？",
        "在呢，你说": "はい、なんでしょう？",
        "好嘞，直接交给桌面代理动手处理！": "わかりました、すぐに対応しますね！",
        "大肥鱼在呢，你说！": "はい、デカサカナだよ、なあに？",
        "收到，转给大肥鱼代理去干活！": "りょうかい、すぐに取りかかるね！",
        "哈基米试音，这个声音和语种怎么样？": "ハキミの音声テストだよ！この声と言語はどうかな？",
        "大肥鱼试音，这个声音和语种怎么样？": "デカサカナの音声テストだよ！この声と言語はどう？",
        "白龙娘在呢，请讲！": "はい、バイロンニャンここにいるよ！どうぞ！",
        "收到，白龙娘马上动手处理！": "りょうかい、バイロンニャンがすぐに対応するね！",
        "白龙娘试音，这个声音和语种怎么样？": "バイロンニャンの音声テストだよ！この声と言語はどうかな？",
    },
    "en": {
        "在呢，你说！": "I'm here! Go ahead!",
        "在呢，你说": "I'm here! Go ahead!",
        "好嘞，直接交给桌面代理动手处理！": "Got it! Handing it right over to the desktop agent!",
        "大肥鱼在呢，你说！": "Fatfish here! What's up?",
        "收到，转给大肥鱼代理去干活！": "Copy that! Passing it to the Fatfish agent right now!",
        "哈基米试音，这个声音和语种怎么样？": "Hakimi voice check! How do this voice and language sound?",
        "大肥鱼试音，这个声音和语种怎么样？": "Fatfish voice check! How do this voice and language sound?",
        "白龙娘在呢，请讲！": "Bailongniang here! Go ahead!",
        "收到，白龙娘马上动手处理！": "Copy that! Bailongniang is on it right now!",
        "白龙娘试音，这个声音和语种怎么样？": "Bailongniang voice check! How do this voice and language sound?",
    },
    "ko": {
        "在呢，你说！": "네, 여기 있어요! 말씀하세요!",
        "在呢，你说": "네, 여기 있어요! 말씀하세요!",
        "好嘞，直接交给桌面代理动手处理！": "알겠어요, 바로 데스크톱 에이전트에게 넘길게요!",
        "大肥鱼在呢，你说！": "네, 큰물고기 여기 있어요! 말해봐요!",
        "收到，转给大肥鱼代理去干活！": "알겠어요, 바로 처리하도록 넘길게요!",
        "哈基米试音，这个声音和语种怎么样？": "하키미 음성 테스트예요! 이 목소리와 언어 어때요?",
        "大肥鱼试音，这个声音和语种怎么样？": "큰물고기 음성 테스트야! 이 목소리랑 언어 어때?",
        "白龙娘在呢，请讲！": "네, 바이룽냥 여기 있어요! 말씀하세요!",
        "收到，白龙娘马上动手处理！": "알겠어요, 바이룽냥이 바로 처리할게요!",
        "白龙娘试音，这个声音和语种怎么样？": "바이룽냥 음성 테스트예요! 이 목소리와 언어 어때요?",
    },
}

_DUB_PROMPTS = {
    "ja": (
        "你是动漫配音台词翻译。把用户的中文口语自然地翻译成地道、口语化、生动的日语配音台词。"
        "严格要求：只输出纯日语台词本身，绝不夹杂中文，绝不输出解释、括号注释或罗马音；"
        "把“哈基米”音译为“ハキミ”，“大肥鱼”音译为“デカサカナ”，“白龙娘”音译为“バイロンニャン”，“小爱”音译为“シャオアイ”，“IN糖”音译为“インタン”。"
    ),
    "en": (
        "You are an anime voice-acting dubbing translator. Translate the user's Chinese conversational line into natural, lively, spoken English."
        "Strictly output ONLY the spoken English line itself — no Chinese characters, no explanations, no brackets or notes. "
        "Render '哈基米' as 'Hakimi', '大肥鱼' as 'Fatfish', and '白龙娘' as 'Bailongniang'."
    ),
    "ko": (
        "你是动漫配音台词翻译。把用户的中文口语自然地翻译成地道、口语化、生动的韩语配音台词。"
        "严格要求：只输出纯韩语谚文台词本身，绝不夹杂中文汉字，绝不输出解释、括号注释或罗马音；"
        "把“哈基米”音译为“하키미”，“大肥鱼”音译为“큰물고기”，“白龙娘”音译为“바이룽냥”。"
    ),
}


def translate_for_dub(text: str, target_lang: str) -> str | None:
    """Translate Chinese conversational text into natural spoken JA / EN / KO (~0.6-0.9s via DeepSeek)."""
    t = (text or "").strip()
    lang = (target_lang or "").strip().lower()
    if not t or lang not in _DUB_PROMPTS:
        return None
    cache = _DUB_QUICK_CACHE.get(lang, {})
    if t in cache:
        return cache[t]

    # Skip translation if already in target script
    if lang == "ja" and re.search(r"[\u3040-\u30ff\u31f0-\u31ff]", t):
        return t
    if lang == "ko" and re.search(r"[\uac00-\ud7af]", t) and not re.search(r"[\u4e00-\u9fff]", t):
        return t
    if lang == "en" and not re.search(r"[\u4e00-\u9fff\u3040-\u30ff\uac00-\ud7af]", t):
        return t

    key = load_deepseek_key()
    if not key:
        return None

    payload = json.dumps(
        {
            "model": "deepseek-chat",
            "messages": [
                {"role": "system", "content": _DUB_PROMPTS[lang]},
                {"role": "user", "content": t},
            ],
            "temperature": 0.3,
            "max_tokens": 360,
        },
        ensure_ascii=False,
    ).encode("utf-8")

    for attempt in range(2):
        try:
            req = urllib.request.Request(
                "https://api.deepseek.com/chat/completions",
                data=payload,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            out = (data["choices"][0]["message"]["content"] or "").strip()
            out = re.sub(r"[「」『』\"“”]", "", out)
            out = re.sub(r"\s+", " ", out).strip()
            if not out:
                continue
            if lang == "ja" and re.search(r"[\u3040-\u30ff]", out):
                return out
            if lang == "ko" and re.search(r"[\uac00-\ud7af]", out):
                return out
            if lang == "en" and re.search(r"[A-Za-z]", out):
                return out
        except Exception as e:
            log(f"dub({lang}) translate attempt {attempt} error: {e}")
            time.sleep(0.2)
    return None


def translate_zh_to_anime_ja(text: str) -> str | None:
    return translate_for_dub(text, "ja")


def channel_files(channel: str) -> tuple[Path, Path]:
    ch = "s6" if str(channel).strip().lower() in ("s6", "dafeiyu", "dsh") else "intang"
    return BASE_DIR / f"speaker_{ch}.pid", BASE_DIR / f"stop_{ch}.flag"


def _kill_pid_file(pid_path: Path) -> None:
    try:
        if pid_path.exists():
            old_pid = int(pid_path.read_text(encoding="utf-8").strip())
            if old_pid != os.getpid():
                time.sleep(0.10)
                subprocess.run(
                    ["taskkill", "/F", "/PID", str(old_pid)],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=0x08000000,
                )
    except Exception:
        pass


def stop_speaking(channel: str | None = None) -> None:
    """Signal running speaker(s) to stop immediately. Pass channel='intang'|'s6' to stop only one speaker."""
    if channel:
        pid_p, stop_p = channel_files(channel)
        try:
            stop_p.write_text(str(time.time()), encoding="utf-8")
        except Exception:
            pass
        _kill_pid_file(pid_p)
        return

    # Stop ALL channels
    try:
        STOP_FLAG.write_text(str(time.time()), encoding="utf-8")
    except Exception:
        pass
    for ch in ("intang", "s6"):
        pid_p, stop_p = channel_files(ch)
        try:
            stop_p.write_text(str(time.time()), encoding="utf-8")
        except Exception:
            pass
        _kill_pid_file(pid_p)
    _kill_pid_file(PID_FILE)


# ---------------- WinMM 64-bit safe API ----------------
winmm = ctypes.WinDLL("winmm")


class WAVEOUTCAPSW(ctypes.Structure):
    _fields_ = [
        ("wMid", wintypes.WORD),
        ("wPid", wintypes.WORD),
        ("vDriverVersion", wintypes.UINT),
        ("szPname", wintypes.WCHAR * 32),
        ("dwFormats", wintypes.DWORD),
        ("wChannels", wintypes.WORD),
        ("wReserved1", wintypes.WORD),
        ("dwSupport", wintypes.DWORD),
    ]


class WAVEFORMATEX(ctypes.Structure):
    _fields_ = [
        ("wFormatTag", wintypes.WORD),
        ("nChannels", wintypes.WORD),
        ("nSamplesPerSec", wintypes.DWORD),
        ("nAvgBytesPerSec", wintypes.DWORD),
        ("nBlockAlign", wintypes.WORD),
        ("wBitsPerSample", wintypes.WORD),
        ("cbSize", wintypes.WORD),
    ]


class WAVEHDR(ctypes.Structure):
    _fields_ = [
        ("lpData", ctypes.c_void_p),
        ("dwBufferLength", wintypes.DWORD),
        ("dwBytesRecorded", wintypes.DWORD),
        ("dwUser", ctypes.c_size_t),
        ("dwFlags", wintypes.DWORD),
        ("dwLoops", wintypes.DWORD),
        ("lpNext", ctypes.c_void_p),
        ("reserved", ctypes.c_size_t),
    ]


winmm.waveOutGetNumDevs.argtypes = []
winmm.waveOutGetNumDevs.restype = wintypes.UINT
winmm.waveOutGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(WAVEOUTCAPSW), wintypes.UINT]
winmm.waveOutGetDevCapsW.restype = wintypes.UINT
winmm.waveOutOpen.argtypes = [
    ctypes.POINTER(ctypes.c_void_p),
    wintypes.UINT,
    ctypes.POINTER(WAVEFORMATEX),
    ctypes.c_size_t,
    ctypes.c_size_t,
    wintypes.DWORD,
]
winmm.waveOutOpen.restype = wintypes.UINT
winmm.waveOutPrepareHeader.argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR), wintypes.UINT]
winmm.waveOutPrepareHeader.restype = wintypes.UINT
winmm.waveOutWrite.argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR), wintypes.UINT]
winmm.waveOutWrite.restype = wintypes.UINT
winmm.waveOutUnprepareHeader.argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR), wintypes.UINT]
winmm.waveOutUnprepareHeader.restype = wintypes.UINT
winmm.waveOutReset.argtypes = [ctypes.c_void_p]
winmm.waveOutReset.restype = wintypes.UINT
winmm.waveOutClose.argtypes = [ctypes.c_void_p]
winmm.waveOutClose.restype = wintypes.UINT
winmm.waveOutSetVolume.argtypes = [ctypes.c_void_p, wintypes.DWORD]
winmm.waveOutSetVolume.restype = wintypes.UINT

WHDR_DONE = 0x00000001


def boost_pcm_loudness(pcm: bytes, volume_scale: float = 1.45, sample_rate: int = 24000) -> bytes:
    """
    Adaptive voice loudness processor:
    - volume_scale <= 1.0: gentle linear scaling + safe peak guard (<= 0.65) so compact
      battery-powered Bluetooth speakers (e.g. JieLi S6) never trigger amp UVLO/OCP shutdown.
    - volume_scale > 1.0: broadcast-grade loudness maximizer with soft-knee limiter for high-headroom speakers (e.g. IN糖).
    """
    if not pcm or len(pcm) < 4:
        return pcm
    if len(pcm) % 2 == 1:
        pcm = pcm[:-1]
    scale = max(0.15, min(2.2, float(volume_scale)))
    samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    samples = samples - float(np.mean(samples))

    abs_s = np.abs(samples)
    peak = float(np.max(abs_s)) if len(abs_s) else 0.0
    if peak < 0.004:
        return pcm

    if scale <= 1.0:
        # Gentle mode: preserve natural dynamics without boosting RMS into amp overload
        y = samples * scale
        max_peak = 0.65
        cur_p = float(np.max(np.abs(y)))
        if cur_p > max_peak:
            y = y * (max_peak / cur_p)
    else:
        # High-loudness broadcast mode for speakers that need stronger drive (e.g. IN糖)
        active = abs_s[abs_s > 0.012]
        active_rms = float(np.sqrt(np.mean(active * active))) if len(active) > 120 else float(np.sqrt(np.mean(samples * samples)))
        if active_rms < 1e-4:
            return pcm
        target_rms = 0.24 * scale
        gain = min(6.5, max(1.0, target_rms / active_rms))
        y = samples * gain

        # Soft-knee limiter above knee=0.68, ceiling=0.97
        knee = 0.68
        headroom = 0.29
        ay = np.abs(y)
        over = ay > knee
        if np.any(over):
            y[over] = np.sign(y[over]) * (knee + headroom * np.tanh((ay[over] - knee) / headroom))

    # Brief 12ms fade-in/out to eliminate pop / inrush current spike on Bluetooth amps
    fade_n = min(int(sample_rate * 0.012), len(y) // 4)
    if fade_n > 8:
        ramp = np.linspace(0.0, 1.0, fade_n, dtype=np.float32)
        y[:fade_n] *= ramp
        y[-fade_n:] *= ramp[::-1]

    out = np.clip(y * 32767.0, -32767.0, 32767.0).astype(np.int16)
    return out.tobytes()


def find_output_device(keyword: str = "IN糖") -> tuple[int | None, str]:
    n = winmm.waveOutGetNumDevs()
    kw_lower = keyword.lower()
    for i in range(n):
        caps = WAVEOUTCAPSW()
        if winmm.waveOutGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
            if kw_lower in caps.szPname.lower():
                return i, caps.szPname
    return None, ""


def list_output_devices() -> list[tuple[int, str]]:
    devices = []
    n = winmm.waveOutGetNumDevs()
    for i in range(n):
        caps = WAVEOUTCAPSW()
        if winmm.waveOutGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
            devices.append((i, caps.szPname))
    return devices


class ContinuousWaveOut:
    """Single continuous 24kHz 16-bit mono WinMM stream so Bluetooth speakers never pop or clip between chunks."""

    def __init__(self, dev_id: int, sample_rate: int = 24000, volume_scale: float = 1.45, stop_flag: Path | None = None) -> None:
        self.dev_id = dev_id
        self.sample_rate = sample_rate
        self.volume_scale = volume_scale
        self.stop_flag = stop_flag
        self.hwo = ctypes.c_void_p()
        self._opened = False
        self._first = True

    def _is_stopped(self) -> bool:
        return STOP_FLAG.exists() or (self.stop_flag is not None and self.stop_flag.exists())

    def open(self) -> bool:
        wfx = WAVEFORMATEX(1, 1, self.sample_rate, self.sample_rate * 2, 2, 16, 0)
        res = winmm.waveOutOpen(ctypes.byref(self.hwo), self.dev_id, ctypes.byref(wfx), 0, 0, 0)
        if res != 0:
            log(f"waveOutOpen failed on dev {self.dev_id}: code {res}")
            return False
        self._opened = True
        return True

    def write_pcm(self, pcm: bytes) -> bool:
        if not self._opened or not pcm:
            return True
        # Ensure even byte count (16-bit samples)
        if len(pcm) % 2 == 1:
            pcm = pcm[:-1]
        if not pcm:
            return True
        pcm = boost_pcm_loudness(pcm, self.volume_scale, sample_rate=self.sample_rate)
        if self._first:
            # Prepend 140ms digital silence so Bluetooth A2DP wakes up before the first syllable
            pad_bytes = int(self.sample_rate * 0.14) * 2
            pcm = (b"\x00" * pad_bytes) + pcm
            self._first = False

        buf = ctypes.create_string_buffer(pcm)
        hdr = WAVEHDR()
        hdr.lpData = ctypes.addressof(buf)
        hdr.dwBufferLength = len(pcm)

        if winmm.waveOutPrepareHeader(self.hwo, ctypes.byref(hdr), ctypes.sizeof(hdr)) != 0:
            return False
        if winmm.waveOutWrite(self.hwo, ctypes.byref(hdr), ctypes.sizeof(hdr)) != 0:
            winmm.waveOutUnprepareHeader(self.hwo, ctypes.byref(hdr), ctypes.sizeof(hdr))
            return False

        interrupted = False
        while not (hdr.dwFlags & WHDR_DONE):
            if self._is_stopped():
                interrupted = True
                winmm.waveOutReset(self.hwo)
                break
            time.sleep(0.025)

        winmm.waveOutUnprepareHeader(self.hwo, ctypes.byref(hdr), ctypes.sizeof(hdr))
        return not interrupted

    def close(self) -> None:
        if self._opened:
            try:
                # Brief tail silence so Bluetooth doesn't cut off the final consonant
                if not self._is_stopped():
                    time.sleep(0.08)
                winmm.waveOutClose(self.hwo)
            except Exception:
                pass
            self._opened = False


def play_wav_to_device(wav_path: str, dev_id: int, volume_scale: float | None = None, stop_flag: Path | None = None) -> bool:
    """Play a PCM WAV file directly to the specified WinMM device ID with Bluetooth wake pad."""
    with wave.open(wav_path, "rb") as wf:
        sr = wf.getframerate()
        pcm = wf.readframes(wf.getnframes())
    if not pcm:
        return True
    vol = float(volume_scale) if volume_scale is not None else float(load_state().get("volume", 1.45))
    player = ContinuousWaveOut(dev_id, sample_rate=sr, volume_scale=vol, stop_flag=stop_flag)
    if not player.open():
        return False
    try:
        return player.write_pcm(pcm)
    finally:
        player.close()


def clean_markdown_for_speech(text: str) -> str:
    if not text:
        return ""
    has_code = bool(re.search(r"```[\s\S]*?```", text))
    text = re.sub(r"```[\s\S]*?```", "。代码部分请看屏幕。", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+|file:///\S+", "", text)
    text = text.replace("`", "")
    text = re.sub(r"[#*_~>|]+", " ", text)
    text = re.sub(r"^\s*[-:| ]+\s*$", "", text, flags=re.MULTILINE)
    text = re.sub(r"\n+", "。", text)
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"[。\.]{2,}", "。", text)
    text = text.strip(" 。，,;:：")
    if not text and has_code:
        text = "已经输出代码，请看屏幕。"
    return text


def split_chunks(text: str, max_len: int = 180) -> list[str]:
    if len(text) <= max_len:
        return [text] if text else []
    parts = re.split(r"(?<=[。！？!?；;])", text)
    chunks: list[str] = []
    cur = ""
    for p in parts:
        p = p.strip()
        if not p:
            continue
        if len(cur) + len(p) <= max_len:
            cur += p
        else:
            if cur:
                chunks.append(cur)
            if len(p) > max_len:
                subparts = re.split(r"(?<=[，,])", p)
                subcur = ""
                for sp in subparts:
                    if len(subcur) + len(sp) <= max_len:
                        subcur += sp
                    else:
                        if subcur:
                            chunks.append(subcur)
                        subcur = sp
                cur = subcur
            else:
                cur = p
    if cur:
        chunks.append(cur)
    return chunks


def resolve_cosy_voice(voice_name: str) -> str:
    v = (voice_name or "bella").strip()
    if ":" in v:
        short = v.split(":")[-1].strip().lower()
        if short in COSYVOICE_VOICES:
            return short
    if v.lower() in COSYVOICE_VOICES:
        return v.lower()
    return LEGACY_TO_COSY.get(v, "bella")


def is_vits2890_voice(voice_name: str) -> bool:
    s = str(voice_name or "").strip().lower()
    return s.startswith("vits2890:") or s.startswith("bv2zh:")


def parse_vits2890_speaker(voice_name: str) -> int | None:
    if not is_vits2890_voice(voice_name):
        return None
    try:
        raw = str(voice_name).strip()
        prefix, val = raw.split(":", 1)
        sid = int(val.strip())
        if prefix.strip().lower() == "bv2zh":
            return BV2_SID_OFFSET + max(0, min(999, sid))
        if sid >= BV2_SID_OFFSET:
            return min(BV2_SID_OFFSET + 999, sid)
        return max(0, min(2889, sid))
    except Exception:
        return None


def resolve_voice(voice_name: str) -> str:
    sid = parse_vits2890_speaker(voice_name)
    if sid is not None:
        return f"vits2890:{sid}"
    return resolve_cosy_voice(voice_name)


def load_bv2_zh_speakers() -> dict[int, str]:
    """Load 44.1kHz Studio-HD Chinese Bert-VITS2 v2.4 speaker map: {10000+lid: '芙宁娜 · 44K超清'}."""
    global _BV2_ZH_SPEAKERS_CACHE
    if _BV2_ZH_SPEAKERS_CACHE is not None:
        return _BV2_ZH_SPEAKERS_CACHE
    out: dict[int, str] = {}
    try:
        if BV2_ZH_CONFIG.exists():
            data = json.loads(BV2_ZH_CONFIG.read_text(encoding="utf-8"))
            spk2id = data.get("data", {}).get("spk2id", {})
            if isinstance(spk2id, dict):
                for name, lid in spk2id.items():
                    clean = str(name).replace("_ZH", "")
                    out[BV2_SID_OFFSET + int(lid)] = f"{clean} · 44K超清"
    except Exception as e:
        log(f"load_bv2_zh_speakers error: {e}")
    _BV2_ZH_SPEAKERS_CACHE = out
    return _BV2_ZH_SPEAKERS_CACHE


def load_vits2890_speakers() -> list[str]:
    global _VITS2890_SPEAKERS_CACHE
    if _VITS2890_SPEAKERS_CACHE is not None:
        return _VITS2890_SPEAKERS_CACHE
    try:
        if VITS2890_CONFIG.exists():
            data = json.loads(VITS2890_CONFIG.read_text(encoding="utf-8"))
            spks = data.get("speakers", [])
            if isinstance(spks, list):
                _VITS2890_SPEAKERS_CACHE = [str(s) for s in spks]
                return _VITS2890_SPEAKERS_CACHE
    except Exception as e:
        log(f"load_vits2890_speakers error: {e}")
    return []


def get_vits2890_speaker_name(speaker_id: int) -> str:
    if speaker_id >= BV2_SID_OFFSET:
        bv2 = load_bv2_zh_speakers()
        if speaker_id in bv2:
            return bv2[speaker_id]
        return f"44K中文角色 #{speaker_id - BV2_SID_OFFSET}"
    spks = load_vits2890_speakers()
    if 0 <= speaker_id < len(spks):
        return spks[speaker_id]
    return f"角色 #{speaker_id}"


_LOCAL_HTTP_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _vits2890_health(timeout: float = 0.8) -> dict | None:
    try:
        req = urllib.request.Request(f"{VITS2890_BASE_URL}/health", method="GET")
        with _LOCAL_HTTP_OPENER.open(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def ensure_vits2890_server(timeout: float = 42.0) -> bool:
    info = _vits2890_health(timeout=0.7)
    if info and info.get("ready"):
        return True
    if not VITS2890_SERVER_PY.exists():
        log(f"vits2890 server script missing: {VITS2890_SERVER_PY}")
        return False

    py_exe = VITS2890_PYTHONW if VITS2890_PYTHONW.exists() else VITS2890_PYTHON
    if not py_exe.exists():
        log(f"vits2890 python missing: {py_exe}")
        return False

    # Avoid double-spawning if another process started launching within the last 20s
    should_spawn = True
    try:
        if VITS2890_START_LOCK.exists():
            age = time.time() - VITS2890_START_LOCK.stat().st_mtime
            if age < 20.0:
                should_spawn = False
    except Exception:
        pass

    if should_spawn:
        try:
            VITS2890_START_LOCK.write_text(str(os.getpid()), encoding="utf-8")
            detached = 0x00000008 | 0x00000200 | 0x08000000
            subprocess.Popen(
                [str(py_exe), str(VITS2890_SERVER_PY)],
                cwd=str(VITS2890_DIR),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=detached,
                close_fds=True,
            )
            log("Auto-launched local E:\\VoicePack_2890\\tts_server.py")
        except Exception as e:
            log(f"Failed to launch vits2890 server: {e}")
            return False

    deadline = time.time() + max(3.0, float(timeout))
    while time.time() < deadline:
        info = _vits2890_health(timeout=0.8)
        if info and info.get("ready"):
            return True
        time.sleep(0.35)
    log("Timed out waiting for vits2890 TTS server")
    return False


def synth_vits2890_pcm(text: str, speaker_id: int, speed: float = 1.05, lang: str = "auto") -> bytes | None:
    """Synthesize 24kHz 16-bit mono PCM via local E:\\VoicePack_2890 GPU VITS server."""
    if not ensure_vits2890_server():
        return None
    payload = json.dumps(
        {
            "text": text,
            "speaker_id": int(speaker_id),
            "speed": max(0.7, min(1.5, float(speed))),
            "sample_rate": 24000,
            "format": "pcm",
            "lang": lang,
        },
        ensure_ascii=False,
    ).encode("utf-8")
    for attempt in range(2):
        try:
            req = urllib.request.Request(
                f"{VITS2890_BASE_URL}/tts",
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with _LOCAL_HTTP_OPENER.open(req, timeout=30) as resp:
                pcm = resp.read()
                if len(pcm) > 400:
                    return pcm
        except Exception as e:
            log(f"vits2890 attempt {attempt} error: {e}")
            time.sleep(0.25)
    return None


def synth_cosyvoice_pcm(text: str, voice_short: str, speed: float = 1.12) -> bytes | None:
    """Synthesize natural 24kHz 16-bit mono PCM via SiliconFlow CosyVoice2 (~0.7-0.9s, zero ffmpeg)."""
    key = load_siliconflow_key()
    if not key:
        return None
    payload = json.dumps(
        {
            "model": COSYVOICE_MODEL,
            "input": text,
            "voice": f"{COSYVOICE_MODEL}:{voice_short}",
            "response_format": "pcm",
            "sample_rate": 24000,
            "speed": max(0.7, min(1.8, float(speed))),
        }
    ).encode("utf-8")

    for attempt in range(2):
        try:
            req = urllib.request.Request(
                "https://api.siliconflow.cn/v1/audio/speech",
                data=payload,
                headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=14) as resp:
                pcm = resp.read()
                if len(pcm) > 400:
                    return pcm
        except Exception as e:
            log(f"cosyvoice attempt {attempt} error: {e}")
            time.sleep(0.25)
    return None


def synth_msedge_node_pcm(text: str, edge_voice: str) -> bytes | None:
    """Reliable secondary fallback via dsh-voice-mode's Node msedge-tts.cjs -> 24kHz PCM."""
    if not MSEDGE_CJS.exists():
        return None
    tmp_mp3 = os.path.join(tempfile.gettempdir(), f"msedge_{os.getpid()}_{time.time_ns()}.mp3")
    js = (
        "const fs = require('fs');"
        f"const {{ MsEdgeTTS, OUTPUT_FORMAT }} = require({json.dumps(str(MSEDGE_CJS))});"
        "(async () => {"
        "  const tts = new MsEdgeTTS();"
        f"  await tts.setMetadata({json.dumps(edge_voice)}, OUTPUT_FORMAT.AUDIO_24KHZ_48KBITRATE_MONO_MP3);"
        f"  const {{ audioStream }} = tts.toStream({json.dumps(text)});"
        "  const chunks = [];"
        "  await new Promise((res, rej) => {"
        "    audioStream.on('data', d => chunks.push(d));"
        "    audioStream.on('end', res);"
        "    audioStream.on('error', rej);"
        "  });"
        f"  fs.writeFileSync({json.dumps(tmp_mp3)}, Buffer.concat(chunks));"
        "})().catch(e => { console.error(e); process.exit(1); });"
    )
    try:
        r = subprocess.run(
            ["node", "-e", js],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=12,
            creationflags=0x08000000,
        )
        if r.returncode != 0 or not os.path.exists(tmp_mp3) or os.path.getsize(tmp_mp3) < 200:
            return None
        r2 = subprocess.run(
            ["ffmpeg", "-y", "-i", tmp_mp3, "-ac", "1", "-ar", "24000", "-f", "s16le", "pipe:1"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=10,
            creationflags=0x08000000,
        )
        if r2.returncode == 0 and len(r2.stdout) > 400:
            return r2.stdout
    except Exception as e:
        log(f"msedge_node error: {e}")
    finally:
        try:
            if os.path.exists(tmp_mp3):
                os.remove(tmp_mp3)
        except Exception:
            pass
    return None


def synth_sapi_pcm(text: str) -> bytes | None:
    """Last-resort offline fallback using Windows System.Speech resampled to 24kHz PCM."""
    tmp_wav = os.path.join(tempfile.gettempdir(), f"sapi_{os.getpid()}_{time.time_ns()}.wav")
    try:
        safe_text = text.replace("'", "''")
        ps_cmd = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$v = $s.GetInstalledVoices() | Where-Object { $_.VoiceInfo.Culture.Name -like 'zh*' } | Select-Object -First 1; "
            "if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; "
            "$s.Rate = 1; "
            f"$s.SetOutputToWaveFile('{tmp_wav}'); "
            f"$s.Speak('{safe_text}'); "
            "$s.Dispose()"
        )
        r = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps_cmd],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=12,
            creationflags=0x08000000,
        )
        if r.returncode != 0 or not os.path.exists(tmp_wav):
            return None
        r2 = subprocess.run(
            ["ffmpeg", "-y", "-i", tmp_wav, "-ac", "1", "-ar", "24000", "-f", "s16le", "pipe:1"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=8,
            creationflags=0x08000000,
        )
        return r2.stdout if r2.returncode == 0 and len(r2.stdout) > 400 else None
    except Exception as e:
        log(f"sapi fallback error: {e}")
        return None
    finally:
        try:
            if os.path.exists(tmp_wav):
                os.remove(tmp_wav)
        except Exception:
            pass


def save_pcm_to_wav(pcm: bytes, wav_path: str, sample_rate: int = 24000) -> None:
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm)


def set_user_speaking_flag(active: bool) -> None:
    try:
        if active:
            USER_SPEAKING_FLAG.write_text(f"{time.time():.3f}", encoding="utf-8")
        else:
            USER_SPEAKING_FLAG.unlink(missing_ok=True)
    except Exception:
        pass


def is_user_speaking(max_age_sec: float = 6.0) -> bool:
    try:
        if not USER_SPEAKING_FLAG.exists():
            return False
        ts = float(USER_SPEAKING_FLAG.read_text(encoding="utf-8").strip())
        return (time.time() - ts) < max_age_sec
    except Exception:
        return False


def wait_while_user_speaking(max_wait_sec: float = 180.0, stop_flag: Path | None = None) -> bool:
    """Wait politely while the user is speaking so background TTS never interrupts or wipes mic input."""
    if not is_user_speaking():
        return True
    log("TTS yielding: user is currently speaking, waiting to finish...")
    deadline = time.time() + max_wait_sec
    while time.time() < deadline and is_user_speaking():
        if STOP_FLAG.exists() or (stop_flag is not None and stop_flag.exists()):
            return False
        time.sleep(0.25)
    if STOP_FLAG.exists() or (stop_flag is not None and stop_flag.exists()):
        return False
    return True


def speak_text(
    text: str,
    force: bool = False,
    device_keyword: str | None = None,
    voice_override: str | None = None,
    fallback_device_keyword: str | None = None,
    volume_override: float | None = None,
    ja_dub_override: bool | None = None,
    dub_lang_override: str | None = None,
) -> None:
    state = load_state()
    if not force and not state.get("enabled", True):
        return

    cleaned = clean_markdown_for_speech(text)
    if not cleaned:
        return

    if len(cleaned) > 1000:
        cleaned = cleaned[:950] + "。后面内容较长，请看屏幕。"

    keyword = device_keyword if device_keyword else state.get("device_keyword", "IN糖")
    dev_id, dev_name = find_output_device(keyword)
    if dev_id is None and fallback_device_keyword:
        dev_id, dev_name = find_output_device(fallback_device_keyword)
    if dev_id is None:
        log(f"Target output device matching '{keyword}' not found! Available: {list_output_devices()}")
        return

    is_s6 = keyword.lower() == str(state.get("dsh_device_keyword", "S6")).lower()
    ch_name = "s6" if is_s6 else "intang"
    ch_pid_file, ch_stop_flag = channel_files(ch_name)

    if not force and not wait_while_user_speaking(stop_flag=ch_stop_flag):
        return

    stop_speaking(ch_name)
    try:
        if ch_stop_flag.exists():
            ch_stop_flag.unlink()
        if STOP_FLAG.exists():
            STOP_FLAG.unlink()
    except Exception:
        pass
    ch_pid_file.write_text(str(os.getpid()), encoding="utf-8")

    active_voice = resolve_voice(voice_override if voice_override else (state.get("dsh_voice", "claire") if is_s6 else state.get("voice", "bella")))
    vits_sid = parse_vits2890_speaker(active_voice)
    dub_lang = resolve_dub_lang(state, is_s6=is_s6, dub_lang_override=dub_lang_override, ja_dub_override=ja_dub_override)
    need_translate = dub_lang in ("ja", "en", "ko")
    cosy_voice = ("claire" if is_s6 else "diana") if vits_sid is not None else resolve_cosy_voice(active_voice)
    edge_voice = COSY_TO_EDGE.get(cosy_voice, "zh-CN-XiaoxiaoNeural")
    speed = float(state.get("speed", 1.12))
    if volume_override is not None:
        vol_scale = float(volume_override)
    elif is_s6:
        vol_scale = float(state.get("dsh_volume", 0.45))
    else:
        vol_scale = float(state.get("volume", 1.35))
    # For translated dubbing (JA/EN/KO), translate coherent ~160-char Chinese blocks, then split into crisp utterances
    chunk_max = 160 if need_translate else (75 if vits_sid is not None else 180)
    chunks = split_chunks(cleaned, max_len=chunk_max)
    if vits_sid is not None:
        spk_label = get_vits2890_speaker_name(vits_sid)
        log(f"Speaking {len(chunks)} block(s) to [{dev_id}] {dev_name} (VITS2890:{vits_sid} lang={dub_lang} {spk_label}, vol={vol_scale:.2f})")
    else:
        log(f"Speaking {len(chunks)} chunk(s) to [{dev_id}] {dev_name} (CosyVoice2:{cosy_voice} lang={dub_lang}, vol={vol_scale:.2f})")

    q: Queue[bytes | None] = Queue(maxsize=4)

    def _stopped() -> bool:
        return STOP_FLAG.exists() or ch_stop_flag.exists()

    def _synth_one(seg: str, lang_hint: str) -> bytes | None:
        if vits_sid is not None and vits_sid >= BV2_SID_OFFSET and lang_hint in ("zh", "auto"):
            vits_spd = min(1.12, max(0.88, speed * 0.94))
        elif lang_hint in ("ja", "en", "ko"):
            vits_spd = min(1.06, max(0.88, speed * 0.92))
        else:
            vits_spd = speed
        pcm = None
        if vits_sid is not None:
            pcm = synth_vits2890_pcm(seg, vits_sid, speed=vits_spd, lang=lang_hint)
        if not pcm and not _stopped():
            pcm = synth_cosyvoice_pcm(seg, cosy_voice, speed=speed)
        if not pcm and not _stopped():
            pcm = synth_msedge_node_pcm(seg, edge_voice)
        if not pcm and not _stopped():
            pcm = synth_sapi_pcm(seg)
        return pcm

    def producer() -> None:
        try:
            for chunk in chunks:
                if _stopped():
                    break
                if need_translate:
                    trans = translate_for_dub(chunk, dub_lang)
                    if trans and not _stopped():
                        sub_max = 115 if dub_lang == "en" else 65
                        if dub_lang == "en":
                            parts = [p.strip() for p in re.split(r"(?<=[.!?])\s+", trans) if p.strip()] or [trans]
                        else:
                            parts = split_chunks(trans, max_len=sub_max) or [trans]
                        for part in parts:
                            if _stopped():
                                break
                            pcm = _synth_one(part, dub_lang)
                            if pcm and not _stopped():
                                q.put(pcm)
                        continue
                lang_hint = dub_lang if dub_lang in ("zh", "ja", "en", "ko") else "auto"
                pcm = _synth_one(chunk, lang_hint)
                if pcm and not _stopped():
                    q.put(pcm)
        finally:
            q.put(None)

    t = threading.Thread(target=producer, daemon=True)
    t.start()

    player = ContinuousWaveOut(dev_id, sample_rate=24000, volume_scale=vol_scale, stop_flag=ch_stop_flag)
    if not player.open():
        return

    try:
        while True:
            pcm = q.get()
            if pcm is None or _stopped():
                break
            if not player.write_pcm(pcm):
                break
    finally:
        player.close()
        try:
            if ch_pid_file.exists() and ch_pid_file.read_text(encoding="utf-8").strip() == str(os.getpid()):
                ch_pid_file.unlink()
        except Exception:
            pass


def read_latest_assistant_reply(transcript_path: str, final_only: bool = False) -> tuple[int, str]:
    p = Path(transcript_path)
    if not p.exists():
        return -1, ""
    last_step = -1
    last_line_no = -1
    last_content = ""
    last_truncated = False
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            for line_no, line in enumerate(f):
                line = line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except Exception:
                    continue
                if obj.get("type") == "PLANNER_RESPONSE" and obj.get("source") == "MODEL":
                    if final_only and (obj.get("tool_calls") or obj.get("status") != "DONE"):
                        continue
                    content = (obj.get("content") or "").strip()
                    if content:
                        last_step = int(obj.get("step_index", -1))
                        last_line_no = line_no
                        last_content = content
                        last_truncated = "content" in (obj.get("truncated_fields") or [])
        if last_truncated and last_line_no >= 0:
            full_p = p.with_name("transcript_full.jsonl")
            if full_p.exists():
                with open(full_p, "r", encoding="utf-8", errors="ignore") as ff:
                    for idx, line in enumerate(ff):
                        if idx == last_line_no:
                            obj = json.loads(line)
                            full_content = (obj.get("content") or "").strip()
                            if full_content:
                                last_content = full_content
                            break
    except Exception as e:
        log(f"read_latest_assistant_reply error: {e}")
    return last_step, last_content


def speak_from_transcript(transcript_path: str, conversation_id: str = "") -> None:
    if not wait_while_user_speaking():
        return

    last_spoken = {}
    try:
        if LAST_SPOKEN_FILE.exists():
            last_spoken = json.loads(LAST_SPOKEN_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass

    prev_key = last_spoken.get(conversation_id or transcript_path, -1)
    step_idx, content = -1, ""
    for _ in range(10):
        step_idx, content = read_latest_assistant_reply(transcript_path, final_only=True)
        if content and step_idx > prev_key:
            break
        time.sleep(0.15)

    if not content or step_idx <= prev_key:
        return

    # Re-check in case voice_chat_bar watcher already claimed this step while we waited
    try:
        if LAST_SPOKEN_FILE.exists():
            latest_map = json.loads(LAST_SPOKEN_FILE.read_text(encoding="utf-8"))
            if step_idx <= int(latest_map.get(conversation_id or transcript_path, -1)):
                return
            last_spoken = latest_map
    except Exception:
        pass

    last_spoken[conversation_id or transcript_path] = step_idx
    try:
        LAST_SPOKEN_FILE.write_text(json.dumps(last_spoken, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass

    speak_text(content)


def main() -> None:
    parser = argparse.ArgumentParser(description="Seamless CosyVoice2/WinMM multi-speaker TTS.")
    parser.add_argument("--text", type=str, help="Direct text to speak")
    parser.add_argument("--from-transcript", type=str, help="Path to Antigravity transcript.jsonl")
    parser.add_argument("--conversation-id", type=str, default="", help="Conversation ID")
    parser.add_argument("--stop", action="store_true", help="Stop current playback immediately")
    parser.add_argument("--force", action="store_true", help="Speak even if enabled=false")
    parser.add_argument("--device", type=str, default=None, help="Output device keyword (IN糖 / S6)")
    parser.add_argument("--fallback-device", type=str, default=None, help="Fallback output keyword")
    parser.add_argument("--voice", type=str, default=None, help="CosyVoice2 voice short name (bella/claire/alex...)")
    parser.add_argument("--volume", type=float, default=None, help="Loudness scale (0.3 ~ 2.2, default from state)")
    parser.add_argument("--save-wav", type=str, default=None, help="Synthesize --text to a 24kHz PCM WAV file")
    parser.add_argument("--dub-lang", type=str, default=None, help="Output speech language: auto|zh|ja|en|ko")
    parser.add_argument("--ja-dub", dest="ja_dub", action="store_true", default=None, help="Legacy alias for --dub-lang ja")
    parser.add_argument("--no-ja-dub", dest="ja_dub", action="store_false", help="Legacy alias for --dub-lang auto")
    parser.add_argument("--list-devices", action="store_true", help="List WinMM output devices")
    args = parser.parse_args()

    if args.list_devices:
        for idx, name in list_output_devices():
            print(f"{idx}: {name}")
        return

    if args.stop:
        stop_speaking()
        return

    if args.save_wav and args.text:
        st = load_state()
        v = resolve_voice(args.voice or st.get("voice", "bella"))
        vits_sid = parse_vits2890_speaker(v)
        dub_lang = resolve_dub_lang(st, is_s6=False, dub_lang_override=args.dub_lang, ja_dub_override=args.ja_dub)
        txt_to_synth = args.text
        lang_hint = dub_lang if dub_lang in ("zh", "ja", "en", "ko") else "auto"
        if dub_lang in ("ja", "en", "ko"):
            tr = translate_for_dub(args.text, dub_lang)
            if tr:
                txt_to_synth = tr
        pcm = None
        if vits_sid is not None:
            spd = float(st.get("speed", 1.05))
            eff_spd = min(1.06, max(0.88, spd * 0.92)) if lang_hint in ("ja", "en", "ko") else spd
            pcm = synth_vits2890_pcm(txt_to_synth, vits_sid, speed=eff_spd, lang=lang_hint)
        if not pcm:
            cv = "diana" if vits_sid is not None else resolve_cosy_voice(v)
            pcm = synth_cosyvoice_pcm(txt_to_synth, cv, speed=1.12)
        if not pcm:
            cv = "diana" if vits_sid is not None else resolve_cosy_voice(v)
            pcm = synth_msedge_node_pcm(txt_to_synth, COSY_TO_EDGE.get(cv, "zh-CN-XiaoxiaoNeural"))
        assert pcm, "Failed to synthesize WAV"
        save_pcm_to_wav(pcm, args.save_wav, sample_rate=24000)
        print(f"Saved {args.save_wav} ({len(pcm)} bytes PCM)")
        return

    if args.text:
        speak_text(
            args.text,
            force=args.force,
            device_keyword=args.device,
            voice_override=args.voice,
            fallback_device_keyword=args.fallback_device,
            volume_override=args.volume,
            ja_dub_override=args.ja_dub,
            dub_lang_override=args.dub_lang,
        )
    elif args.from_transcript:
        speak_from_transcript(args.from_transcript, args.conversation_id)


if __name__ == "__main__":
    main()
