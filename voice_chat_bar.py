import collections
import ctypes
import glob
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.request
import uuid
import wave
from ctypes import wintypes
from pathlib import Path
from tkinter import ttk

import numpy as np
import zstandard as zstd

BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

from desktop_bridge import DesktopUiaBridge
from glass_ui import (
    ASSETS_DIR,
    THEMES,
    THEME_ORDER,
    TRANS_KEY,
    AgentAvatarCard,
    CanvasPill,
    GlassDropdown,
    GlassToggleChip,
    apply_dark_ttk_theme,
    build_panel_backdrop,
    render_rounded_rect,
)
from PIL import ImageTk
from speak_intang import (
    LAST_SPOKEN_FILE,
    PID_FILE,
    STOP_FLAG,
    VITS2890_BASE_URL,
    channel_files,
    ensure_vits2890_server,
    find_output_device,
    get_vits2890_speaker_name,
    is_vits2890_voice,
    load_bv2_zh_speakers,
    load_state,
    load_vits2890_speakers,
    log,
    parse_vits2890_speaker,
    play_wav_to_device,
    read_latest_assistant_reply,
    resolve_cosy_voice,
    resolve_dub_lang,
    resolve_voice,
    save_state,
    set_user_speaking_flag,
    stop_speaking,
)

SPEAK_PY = BASE_DIR / "speak_intang.py"
SENSEVOICE_JS = BASE_DIR / "sensevoice_worker.js"
BAR_PID_FILE = BASE_DIR / "voice_bar.pid"

WAKE_ACK_WAV = BASE_DIR / "wake_ack.wav"
FISH_ACK_WAV = BASE_DIR / "fish_ack.wav"
DRAGON_ACK_WAV = BASE_DIR / "baigongniang_ack.wav"
HAKIMI_AGENT_ACK_WAV = BASE_DIR / "hakimi_agent_ack.wav"
FISH_AGENT_ACK_WAV = BASE_DIR / "fish_agent_ack.wav"
DRAGON_AGENT_ACK_WAV = BASE_DIR / "baigongniang_agent_ack.wav"

HAKIMI_MEMORY_FILE = BASE_DIR / "voice_memory.json"
DAFEIYU_MEMORY_FILE = BASE_DIR / "dafeiyu_memory.json"
FANGYULONG_MEMORY_FILE = BASE_DIR / "fangyulong_memory.json"
FANGYULONG_CODEX_SESSION_FILE = BASE_DIR / "fangyulong_codex_session.json"
CODEX_WORKDIR = Path(r"D:\哈基米\修改地图及方案")
OWNER_VOICEPRINT_FILE = BASE_DIR / "owner_voiceprint.json"
ASR_HOTWORDS_FILE = BASE_DIR / "asr_hotwords.json"

AGENT_NAMES = {
    "hakimi": "哈基米",
    "dafeiyu": "大肥鱼",
    "fangyulong": "白龙娘",
}

VP_THRESHOLDS = [
    ("宽松", 0.42),
    ("标准", 0.50),
    ("严格", 0.58),
]

# (key, badge_label, end_silence_100ms, max_utt_100ms, active_window_sec)
TALK_PACE_PRESETS = [
    ("standard", "标准 · 停顿1.5s/45s", 15, 450, 40.0),
    ("long", "长聊 · 停顿3.2s/4分", 32, 2400, 150.0),
    ("marathon", "演讲 · 停顿4.8s/8分", 48, 4800, 360.0),
]
TALK_PACE_MAP = {p[0]: p for p in TALK_PACE_PRESETS}

ENROLL_PROMPTS = [
    "哈基米，今天天气不错，以后只听我一个人的声音。",
    "大肥鱼，大肥鱼，帮我看看电脑上的文件吧。",
    "哈基米，晚上好，咱们聊聊天或者一起干点活吧。",
    "大肥鱼，大肥鱼，在吗？听到我喊你了吗？",
    "大肥鱼，声音刚刚好，咱们聊两句或者查点东西吧。",
    "大肥鱼，哈基米，都要认出我的声音哦。",
]

USER_HOME = Path(os.environ.get("USERPROFILE", ""))
BRAIN_DIR = USER_HOME / ".gemini" / "antigravity" / "brain"
DSH_SESSIONS_DIR = USER_HOME / ".dsh" / "sessions"
DSH_CRED_FILE = USER_HOME / ".dsh" / ".credentials.yaml"
FATFISH_PERSONA_FILE = USER_HOME / ".dsh" / "dsh-roost" / "personas" / "fatfish.md"

PYTHON_EXE = Path(sys.executable)
PYTHONW = PYTHON_EXE.with_name("pythonw.exe")
if not PYTHONW.exists():
    PYTHONW = PYTHON_EXE

VOICE_CHOICES = [
    ("✨ 芙宁娜·44K超清 (原神中配)", "vits2890:10013"),
    ("✨ 流萤·44K超清 (星铁中配)", "vits2890:10230"),
    ("✨ 纳西妲·44K超清 (原神中配)", "vits2890:10001"),
    ("✨ 胡桃·44K超清 (原神中配)", "vits2890:10035"),
    ("✨ 神里绫华·44K超清 (原神中配)", "vits2890:10023"),
    ("✨ 派蒙·44K超清 (原神中配)", "vits2890:10000"),
    ("✨ 甘雨·44K超清 (原神中配)", "vits2890:10057"),
    ("✨ 可莉·44K超清 (原神中配)", "vits2890:10026"),
    ("✨ 三月七·44K超清 (星铁中配)", "vits2890:10209"),
    ("✨ 银狼·44K超清 (星铁中配)", "vits2890:10252"),
    ("✨ 卡芙卡·44K超清 (星铁中配)", "vits2890:10232"),
    ("✨ 刻晴·44K超清 (原神中配)", "vits2890:10046"),
    ("✨ 雷电将军·44K超清 (原神中配)", "vits2890:10031"),
    ("✨ 八重神子·44K超清 (原神中配)", "vits2890:10011"),
    ("✨ 宵宫·44K超清 (原神中配)", "vits2890:10012"),
    ("✨ 莫娜·44K超清 (原神中配)", "vits2890:10021"),
    ("✨ 符玄·44K超清 (星铁中配)", "vits2890:10223"),
    ("✨ 藿藿·44K超清 (星铁中配)", "vits2890:10228"),
    ("✨ 钟离·44K超清 (原神中配)", "vits2890:10007"),
    ("✨ 那维莱特·44K超清 (原神中配)", "vits2890:10009"),
    ("🎭 东海帝王·HD (赛马娘日配)", "vits2890:1073"),
    ("🎭 诗歌剧/曼波·HD (赛马娘日配)", "vits2890:1087"),
    ("🎭 黄金船·HD (赛马娘日配)", "vits2890:1057"),
    ("🎭 雷姆·水濑祈 (2890)", "vits2890:590"),
    ("🎭 智乃·水濑祈 (2890)", "vits2890:757"),
    ("🎭 加藤惠·安野 (2890)", "vits2890:1756"),
    ("🎭 千石抚子·香菜 (2890)", "vits2890:2462"),
    ("🎭 南小鸟·内田彩 (2890)", "vits2890:1573"),
    ("🎭 阿尼亚·种崎 (2890)", "vits2890:602"),
    ("🎭 惠惠·高桥李依 (2890)", "vits2890:748"),
    ("🎭 千束·安济知佳 (2890)", "vits2890:1606"),
    ("甜美女声 (bella)", "bella"),
    ("俏皮女声 (claire)", "claire"),
    ("温婉女声 (anna)", "anna"),
    ("元气女声 (diana)", "diana"),
    ("清亮男声 (alex)", "alex"),
    ("磁性男声 (benjamin)", "benjamin"),
    ("暖男声 (charles)", "charles"),
    ("活力男声 (david)", "david"),
]

DUB_LANG_CHOICES = [
    ("日配 · 中字 (JA)", "ja"),
    ("中文 · 直读 (ZH)", "zh"),
    ("英配 · 中字 (EN)", "en"),
    ("韩配 · 中字 (KO)", "ko"),
    ("自动 · 原文", "auto"),
]

VITS2890_SEARCH_ALIASES = {
    "雷姆": "レム",
    "蕾姆": "レム",
    "拉姆": "ラム",
    "爱蜜莉雅": "エミリア",
    "智乃": "チノ",
    "惠惠": "めぐみん",
    "阿库娅": "アクア",
    "阿尼亚": "アーニャ",
    "可莉": "クレー（",
    "派蒙": "パイモン",
    "胡桃": "胡桃",
    "钟离": "鍾離",
    "神里绫华": "神里綾華",
    "甘雨": "甘雨",
    "刻晴": "刻晴",
    "宵宫": "宵宮",
    "雷电将军": "雷電将軍",
    "八重神子": "八重神子",
    "温迪": "ウェンティ",
    "芭芭拉": "バーバラ",
    "莫娜": "モナ",
    "达达利亚": "タルタ",
    "迪卢克": "ディルック",
    "水濑祈": "水瀬いのり",
    "花泽香菜": "花澤香菜",
    "钉宫理惠": "釘宮理恵",
    "钉宫": "釘宮理恵",
    "早见沙织": "早見沙織",
    "佐仓绫音": "佐倉綾音",
    "悠木碧": "悠木碧",
    "东山奈央": "東山奈央",
    "高桥李依": "高橋李依",
    "竹达彩奈": "竹達彩奈",
    "小仓唯": "小倉唯",
    "雨宫天": "雨宮天",
    "茅野爱衣": "茅野愛衣",
    "种崎敦美": "種﨑敦美",
    "零二": "ゼロツー",
    "辉夜": "四宮かぐや",
    "御坂美琴": "御坂美琴",
    "炮姐": "御坂美琴",
    "狂三": "時崎狂三",
    "三玖": "中野三玖",
    "真由理": "椎名まゆり",
    "小圆": "鹿目まどか",
    "千束": "錦木千束",
    "桐人": "キリト",
    "加藤惠": "加藤恵",
    "千石抚子": "千石撫子",
    "南小鸟": "南ことり",
    "东海帝王": "トウカイテイオー",
    "帝宝": "トウカイテイオー",
    "哈基米": "トウカイテイオー",
    "诗歌剧": "マチカネタンホイザ",
    "曼波": "マチカネタンホイザ",
    "黄金船": "ゴールドシップ",
    "特别周": "スぺシャルウィ―ク",
    "无声铃鹿": "サイレンススズカ",
    "目白麦昆": "メジロマックイ―ン",
    "米浴": "ライスシャワー",
    "赛马娘": "ウマ娘",
}

HAKIMI_VARIANTS = [
    "哈基米",
    "机器猫",
    "机气猫",
    "鸡气猫",
    "几起猫",
    "吉起猫",
    "哈迪米",
    "Хадими",
    "хадими",
    "哈吉米",
    "哈鸡米",
    "哈机米",
    "哈奇米",
    "哈西米",
    "哈几米",
    "哈极米",
    "哈记米",
    "哈济米",
    "哈急米",
    "哈气米",
    "哈鸡尼",
    "哈基尼",
    "哈吉尼",
    "哈机尼",
    "阿基米",
    "阿吉米",
    "啊吉米",
    "啊基米",
    "啊金咪",
    "下吉米",
    "下基米",
    "好吉咪",
    "海迪米",
    "嗨迪米",
    "海吉米",
    "海基米",
    "海几米",
    "好吉米",
    "好基米",
    "海精米",
    "海精明",
    "还精敏",
    "还几米",
    "还吉米",
    "卡吉米",
    "嗨吉米",
    "嗨基米",
    "哈基密",
    "哈吉密",
    "哈基",
    "hakimi",
    "ha ji mi",
]

DAFEIYU_VARIANTS = [
    "大肥鱼",
    "八股鱼",
    "八古鱼",
    "巴古鱼",
    "巴股鱼",
    "八姑鱼",
    "把股鱼",
    "八鼓鱼",
    "八骨鱼",
    "八股余",
    "大飞鱼",
    "大菲鱼",
    "大非鱼",
    "大肥玉",
    "大肥渔",
    "大肥宇",
    "大肥余",
    "达肥鱼",
    "大费鱼",
    "打肥鱼",
    "肥鱼",
]

FANGYULONG_VARIANTS = [
    "白龙娘", "白公娘", "白宫娘", "白工娘", "白笼娘", "白隆娘", "防御龙",
    "防雨龙",
    "房御龙",
    "放御龙",
    "防玉龙",
    "方羽龙",
    "方宇龙",
    "防御隆",
    "防御珑",
    "防鱼龙",
    "胖鱼龙",
    "chatgpt",
    "chat gpt",
    "codex",
    "gpt",
    "g p t",
    "gbt",
    "jpt",
    "鸡屁踢",
    "吉屁踢",
    "机屁踢",
    "鸡皮踢",
    "基皮踢",
]

DAFEIYU_RE = re.compile("|".join(re.escape(v) for v in sorted(DAFEIYU_VARIANTS, key=len, reverse=True)), re.IGNORECASE)
HAKIMI_RE = re.compile("|".join(re.escape(v) for v in sorted(HAKIMI_VARIANTS, key=len, reverse=True)), re.IGNORECASE)
FANGYULONG_RE = re.compile("|".join(re.escape(v) for v in sorted(FANGYULONG_VARIANTS, key=len, reverse=True)), re.IGNORECASE)

SLEEP_PHRASES = [
    "退下",
    "拜拜",
    "再见",
    "休息吧",
    "休眠",
    "没事了",
    "不用说了",
    "先这样",
    "结束了",
]

# Explicit action/operation intent triggers -> immediate direct-to-Agent escalation in smart mode
EXPLICIT_AGENT_RE = re.compile(
    r"(转给\s*agent|让\s*agent|找\s*agent|叫\s*agent|直连\s*agent|用\s*agent|"
    r"帮我改|帮我修|帮我写|帮我查文件|帮我整理|帮我运行|帮我执行|帮我打开|帮我创建|帮我删除|帮我装|帮我测|"
    r"改一下代码|修一下|修复一下|写个脚本|写个代码|写一个程序|改地图|查一下文件|看下文件|看看代码|跑一下|运行一下|操作电脑|动手处理)",
    re.IGNORECASE,
)

HALLUCINATION_RE = re.compile(
    r"(点赞|订阅|打赏|转发|明镜|点点栏目|谢谢观看|感谢观看|欢迎订阅|字幕由|优优独播|Amara\.org)",
    re.IGNORECASE,
)

VOLUME_MAX_RE = re.compile(r"(声音|音量).{0,4}(最大|拉满|最高|满格)|(最大|拉满)(声音|音量)")
VOLUME_UP_RE = re.compile(r"(声音|音量).{0,4}(大|高|提高|调大|调高|放大|加|增)|(大声|响亮|大一点|高一点)(点|些|啦|吧)?$")
VOLUME_DOWN_RE = re.compile(r"(声音|音量).{0,4}(小|低|降低|调小|调低|轻|减)|(小声|轻一点|小一点|低一点)(点|些|啦|吧)?$")
ENROLL_VOICEPRINT_RE = re.compile(r"(录|录入|建立|新建|重新录|添加|更新|采集|再建).{0,6}声纹")
SWITCH_VOICE_RE = re.compile(
    r"(?:把?(?:声音|音色|语音|语音包)?(?:换成|切换成|改为|改成|换回|切回)|(?:换个|换成|切换成|用))(.{1,12}?)(?:的?(?:声音|音色|语音|语音包|配音))?$"
)


def match_vits2890_local(query: str, limit: int = 120) -> list[tuple[int, str]]:
    bv2_map = load_bv2_zh_speakers()
    spks = load_vits2890_speakers()
    q = (query or "").strip()
    if not q:
        bv2_curated = [
            10013, 10230, 10001, 10035, 10023, 10000, 10057, 10026,
            10209, 10252, 10232, 10046, 10031, 10011, 10012, 10021,
            10223, 10239, 10228, 10007, 10009,
        ]
        curated_2890 = [1073, 1087, 1057, 1058, 1096, 1099, 590, 748, 807, 1606, 602, 1311]
        out: list[tuple[int, str]] = [(sid, f"✨ {bv2_map[sid]}") for sid in bv2_curated if sid in bv2_map]
        out.extend((i, spks[i]) for i in curated_2890 if 0 <= i < len(spks))
        return out[:limit]
    if q.isdigit():
        sid = int(q)
        if sid in bv2_map:
            return [(sid, f"✨ {bv2_map[sid]}")]
        return [(sid, spks[sid])] if 0 <= sid < len(spks) else []

    ql = q.lower()
    # 1) Search 292 Studio-HD 44K Chinese characters first!
    bv2_hits: list[tuple[int, str]] = []
    for sid, label in sorted(bv2_map.items()):
        if ql in label.lower() or ql in ("44k", "超清", "高清", "中文", "中配", "星铁", "星穹铁道"):
            bv2_hits.append((sid, f"✨ {label}"))

    # 2) Search Voistock 2890 characters
    terms = [ql]
    if q in VITS2890_SEARCH_ALIASES:
        terms.append(VITS2890_SEARCH_ALIASES[q].lower())
    elif ql in VITS2890_SEARCH_ALIASES:
        terms.append(VITS2890_SEARCH_ALIASES[ql].lower())
    for k, v in VITS2890_SEARCH_ALIASES.items():
        if len(k) >= 2 and k in ql and v.lower() not in terms:
            terms.append(v.lower())
    zh_first: list[tuple[int, str]] = []
    others: list[tuple[int, str]] = []
    for sid, name in enumerate(spks):
        nl = name.lower()
        if any(t in nl for t in terms):
            if any(va in name for va in ("陶典", "花玲", "小N", "彭博", "鱼冻", "马洋", "Tingting Chen", "张沛", "杨昕燃", "Mace")):
                zh_first.append((sid, name))
            else:
                others.append((sid, name))
    return (bv2_hits + zh_first + others)[:limit]


def extract_enroll_target_name(text: str) -> str:
    """Extract optional speaker name from e.g. '再建立一个声纹存为猪猪' or '给猪猪录声纹'."""
    patterns = [
        r"(?:存为|保存为|命名为|叫做|叫|名为)\s*([\u4e00-\u9fa5A-Za-z0-9_]{1,8})",
        r"(?:给|帮|为)\s*([\u4e00-\u9fa5A-Za-z0-9_]{1,6})\s*(?:录|录入|建立|建|添加|采集)",
    ]
    for pat in patterns:
        m = re.search(pat, text)
        if m:
            cand = m.group(1).strip()
            if cand and cand not in ("一个", "新的", "声纹", "自己", "我"):
                return cand
    return ""

# ---------------- Win32 / WinMM 64-bit safe API ----------------
winmm = ctypes.WinDLL("winmm")
user32 = ctypes.WinDLL("user32")
kernel32 = ctypes.WinDLL("kernel32")

ULONG_PTR = ctypes.c_size_t


class WAVEINCAPSW(ctypes.Structure):
    _fields_ = [
        ("wMid", wintypes.WORD),
        ("wPid", wintypes.WORD),
        ("vDriverVersion", wintypes.UINT),
        ("szPname", wintypes.WCHAR * 32),
        ("dwFormats", wintypes.DWORD),
        ("wChannels", wintypes.WORD),
        ("wReserved1", wintypes.WORD),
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


winmm.waveInGetNumDevs.argtypes = []
winmm.waveInGetNumDevs.restype = wintypes.UINT
winmm.waveInGetDevCapsW.argtypes = [ctypes.c_size_t, ctypes.POINTER(WAVEINCAPSW), wintypes.UINT]
winmm.waveInGetDevCapsW.restype = wintypes.UINT
winmm.waveInOpen.argtypes = [
    ctypes.POINTER(ctypes.c_void_p),
    wintypes.UINT,
    ctypes.POINTER(WAVEFORMATEX),
    ctypes.c_size_t,
    ctypes.c_size_t,
    wintypes.DWORD,
]
winmm.waveInOpen.restype = wintypes.UINT
winmm.waveInPrepareHeader.argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR), wintypes.UINT]
winmm.waveInPrepareHeader.restype = wintypes.UINT
winmm.waveInAddBuffer.argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR), wintypes.UINT]
winmm.waveInAddBuffer.restype = wintypes.UINT
winmm.waveInStart.argtypes = [ctypes.c_void_p]
winmm.waveInStart.restype = wintypes.UINT
winmm.waveInStop.argtypes = [ctypes.c_void_p]
winmm.waveInStop.restype = wintypes.UINT
winmm.waveInReset.argtypes = [ctypes.c_void_p]
winmm.waveInReset.restype = wintypes.UINT
winmm.waveInUnprepareHeader.argtypes = [ctypes.c_void_p, ctypes.POINTER(WAVEHDR), wintypes.UINT]
winmm.waveInUnprepareHeader.restype = wintypes.UINT
winmm.waveInClose.argtypes = [ctypes.c_void_p]
winmm.waveInClose.restype = wintypes.UINT

WHDR_DONE = 0x00000001
WAVE_MAPPER = 0xFFFFFFFF

CF_UNICODETEXT = 13
GMEM_MOVEABLE = 0x0002

user32.OpenClipboard.argtypes = [wintypes.HWND]
user32.OpenClipboard.restype = wintypes.BOOL
user32.EmptyClipboard.argtypes = []
user32.EmptyClipboard.restype = wintypes.BOOL
user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = wintypes.HANDLE
user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
user32.SetClipboardData.restype = wintypes.HANDLE
user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype = wintypes.BOOL

kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalLock.restype = ctypes.c_void_p
kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
kernel32.GlobalUnlock.restype = wintypes.BOOL
kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
kernel32.CreateMutexW.restype = wintypes.HANDLE
kernel32.GetLastError.argtypes = []
kernel32.GetLastError.restype = wintypes.DWORD
kernel32.GetCurrentThreadId.argtypes = []
kernel32.GetCurrentThreadId.restype = wintypes.DWORD

user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = wintypes.HWND
user32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL
user32.UnregisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL
user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = wintypes.SHORT


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", wintypes.HWND),
        ("message", wintypes.UINT),
        ("wParam", wintypes.WPARAM),
        ("lParam", wintypes.LPARAM),
        ("time", wintypes.DWORD),
        ("pt", wintypes.POINT),
    ]


user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = wintypes.BOOL
user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
user32.PostThreadMessageW.restype = wintypes.BOOL

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_CONTROL = 0x0002
VK_OEM_3 = 0xC0  # ` / ~
VK_CONTROL = 0x11
VK_SHIFT = 0x10
VK_MENU = 0x12
VK_V = 0x56
VK_RETURN = 0x0D
KEYEVENTF_KEYUP = 0x0002
INPUT_KEYBOARD = 1


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUTunion(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT), ("hi", HARDWAREINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("union", _INPUTunion)]


user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT


def send_key(vk: int, key_up: bool = False) -> None:
    inp = INPUT(
        type=INPUT_KEYBOARD,
        union=_INPUTunion(
            ki=KEYBDINPUT(wVk=vk, wScan=0, dwFlags=KEYEVENTF_KEYUP if key_up else 0, time=0, dwExtraInfo=0)
        ),
    )
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def wait_modifiers_released(timeout: float = 0.6) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if not (
            (user32.GetAsyncKeyState(VK_CONTROL) & 0x8000)
            or (user32.GetAsyncKeyState(VK_MENU) & 0x8000)
            or (user32.GetAsyncKeyState(VK_SHIFT) & 0x8000)
        ):
            return
        time.sleep(0.02)


def send_ctrl_v() -> None:
    wait_modifiers_released()
    send_key(VK_CONTROL, False)
    time.sleep(0.02)
    send_key(VK_V, False)
    time.sleep(0.02)
    send_key(VK_V, True)
    time.sleep(0.02)
    send_key(VK_CONTROL, True)


def send_enter() -> None:
    send_key(VK_RETURN, False)
    time.sleep(0.02)
    send_key(VK_RETURN, True)


def get_clipboard_text() -> str | None:
    if not user32.OpenClipboard(None):
        return None
    try:
        h = user32.GetClipboardData(CF_UNICODETEXT)
        if not h:
            return None
        ptr = kernel32.GlobalLock(h)
        if not ptr:
            return None
        try:
            return ctypes.wstring_at(ptr)
        finally:
            kernel32.GlobalUnlock(h)
    finally:
        user32.CloseClipboard()


def set_clipboard_text(text: str) -> bool:
    for _ in range(5):
        if user32.OpenClipboard(None):
            try:
                user32.EmptyClipboard()
                data = (text + "\0").encode("utf-16-le")
                hmem = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
                if not hmem:
                    return False
                ptr = kernel32.GlobalLock(hmem)
                if not ptr:
                    return False
                try:
                    ctypes.memmove(ptr, data, len(data))
                finally:
                    kernel32.GlobalUnlock(hmem)
                user32.SetClipboardData(CF_UNICODETEXT, hmem)
                return True
            finally:
                user32.CloseClipboard()
        time.sleep(0.03)
    return False


def list_mic_devices() -> list[tuple[int, str]]:
    devices: list[tuple[int, str]] = []
    n = winmm.waveInGetNumDevs()
    for i in range(n):
        caps = WAVEINCAPSW()
        if winmm.waveInGetDevCapsW(i, ctypes.byref(caps), ctypes.sizeof(caps)) == 0:
            devices.append((i, caps.szPname))
    devices.append((WAVE_MAPPER, "系统默认麦克风"))
    return devices


def find_mic_device(keyword: str = "WL24A") -> tuple[int, str]:
    devs = list_mic_devices()
    kw_lower = (keyword or "").lower()
    if kw_lower:
        for dev_id, name in devs:
            if dev_id != WAVE_MAPPER and kw_lower in name.lower():
                return dev_id, name
    for dev_id, name in devs:
        if dev_id != WAVE_MAPPER and "steam" not in name.lower():
            return dev_id, name
    return WAVE_MAPPER, "系统默认麦克风"


def is_hallucination(text: str) -> bool:
    t = text.strip()
    if not t:
        return True
    if HALLUCINATION_RE.search(t):
        return True
    letters = re.sub(r"[\s，,。\.！？!?\-、~…]+", "", t)
    if len(letters) <= 1 and letters not in ("是", "好", "对", "嗯", "不"):
        return True
    return False


def detect_wake_target(text: str) -> tuple[str | None, str, str, bool]:
    """Returns (agent_or_none, normalized_text, cleaned_query, is_bare_wake)."""
    raw = text.strip()
    m_fish = DAFEIYU_RE.search(raw)
    m_haki = HAKIMI_RE.search(raw)
    m_drag = FANGYULONG_RE.search(raw)
    matches = []
    if m_fish:
        matches.append((m_fish.start(), "dafeiyu"))
    if m_haki:
        matches.append((m_haki.start(), "hakimi"))
    if m_drag:
        matches.append((m_drag.start(), "fangyulong"))
    if not matches:
        return None, raw, raw, False

    # Normalize all three agent names so transcripts look clean
    norm = FANGYULONG_RE.sub("白龙娘", DAFEIYU_RE.sub("大肥鱼", HAKIMI_RE.sub("哈基米", raw))).strip()

    # If multiple names appear in the same utterance, pick whichever was addressed FIRST
    matches.sort(key=lambda item: item[0])
    target = matches[0][1]

    t_name = AGENT_NAMES.get(target, "哈基米")
    # Strip the target wake name to form cleaned query (keeps any other agent name intact)
    query = re.sub(
        rf"(?:[\s，,。\.！？!?\-、喂哎嘿嗨切切换到叫唤]*{t_name})+[\s，,。\.！？!?\-、]*",
        "",
        norm,
    ).strip()
    rem = re.sub(r"[\s，,。\.！？!?\-、喂哎嘿嗨你好呀啊呢嘛在吗过来听得到吗切切换到]+", "", query)
    return target, norm, query, (len(rem) < 2)


def is_sleep_command(text: str) -> bool:
    clean = re.sub(r"[\s，,。\.！？!?\-、]", "", text)
    # Only treat short explicit farewells as sleep commands — never cut off a long explanation
    if len(clean) > 10:
        return False
    return any(p in clean for p in SLEEP_PHRASES)


def needs_explicit_agent(text: str) -> bool:
    return bool(EXPLICIT_AGENT_RE.search(text))


def is_speaker_active() -> bool:
    for pid_p in (PID_FILE, BASE_DIR / "speaker_intang.pid", BASE_DIR / "speaker_s6.pid"):
        try:
            if not pid_p.exists():
                continue
            pid = int(pid_p.read_text(encoding="utf-8").strip())
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not h:
                continue
            code = wintypes.DWORD(0)
            ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
            ctypes.windll.kernel32.CloseHandle(h)
            if code.value == 259:
                return True
        except Exception:
            continue
    return False


def claim_conversation_spoken(conv_id: str, step_idx: int = 999999) -> None:
    try:
        last_spoken = {}
        if LAST_SPOKEN_FILE.exists():
            last_spoken = json.loads(LAST_SPOKEN_FILE.read_text(encoding="utf-8"))
        last_spoken[conv_id] = max(step_idx, int(last_spoken.get(conv_id, -1)))
        LAST_SPOKEN_FILE.write_text(json.dumps(last_spoken, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def load_memory(path: Path) -> list[dict]:
    try:
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data[-8:]
    except Exception:
        pass
    return []


def append_memory(path: Path, user_text: str, assistant_text: str) -> None:
    try:
        hist = load_memory(path)
        hist.append({"u": user_text[:200], "a": assistant_text[:320]})
        path.write_text(json.dumps(hist[-8:], ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass


def load_deepseek_api_key() -> str:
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


def load_siliconflow_api_key() -> str:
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


_HOTWORD_CACHE: dict = {"mtime": -1.0, "hotwords": [], "replacements": []}


def load_asr_hotwords() -> tuple[list[str], list[tuple[str, str]]]:
    try:
        if ASR_HOTWORDS_FILE.exists():
            mt = ASR_HOTWORDS_FILE.stat().st_mtime
            if mt != _HOTWORD_CACHE["mtime"]:
                data = json.loads(ASR_HOTWORDS_FILE.read_text(encoding="utf-8"))
                hws = [str(x).strip() for x in (data.get("hotwords") or []) if str(x).strip()]
                rep_map = data.get("exact_replacements") or {}
                reps = sorted(
                    [(str(k), str(v)) for k, v in rep_map.items() if k and v],
                    key=lambda kv: len(kv[0]),
                    reverse=True,
                )
                _HOTWORD_CACHE["mtime"] = mt
                _HOTWORD_CACHE["hotwords"] = hws
                _HOTWORD_CACHE["replacements"] = reps
    except Exception as e:
        log(f"load_asr_hotwords error: {e}")
    return _HOTWORD_CACHE["hotwords"], _HOTWORD_CACHE["replacements"]


def apply_hotword_rules(text: str) -> str:
    out = (text or "").strip()
    if not out:
        return ""
    _, reps = load_asr_hotwords()
    for wrong, right in reps:
        if wrong in out:
            out = out.replace(wrong, right)
    return out


def _normalize_chunk_to_wav(seg_f32: np.ndarray, sr: int = 16000) -> bytes:
    if len(seg_f32) == 0:
        return b""
    rms = float(np.sqrt(np.mean(seg_f32 * seg_f32)))
    peak = float(np.max(np.abs(seg_f32)))
    if peak > 0.0025 and rms > 0.0008:
        gain = min(14.0, max(0.8, 0.11 / max(rms, 0.005)))
        scaled = seg_f32 * gain
        over = np.abs(scaled) > 0.85
        if np.any(over):
            scaled = np.where(over, np.tanh(scaled), scaled)
    else:
        scaled = seg_f32
    i16 = np.clip(scaled * 32767.0, -32768.0, 32767.0).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(i16.tobytes())
    return buf.getvalue()


def pcm_to_clean_wav_chunks(pcm: bytes, sr: int = 16000, max_chunk_sec: float = 42.0) -> list[bytes]:
    raw = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    if len(raw) < 4000:
        return []
    # Remove DC offset cleanly (per-chunk RMS AGC handles loudness balance)
    raw = raw - float(np.mean(raw))
    max_len = int(max_chunk_sec * sr)
    if len(raw) <= max_len:
        return [_normalize_chunk_to_wav(raw, sr)]

    chunks: list[bytes] = []
    win = int(0.1 * sr)
    min_seg = int(28.0 * sr)
    pos = 0
    while pos < len(raw):
        remain = len(raw) - pos
        end = len(raw)
        if remain > max_len:
            s_start = pos + min_seg
            s_end = min(len(raw) - win, pos + max_len)
            best_cut = pos + int(36.0 * sr)
            best_e = float("inf")
            for c in range(s_start, s_end + 1, win):
                sl = raw[c : c + win]
                e = float(np.dot(sl, sl))
                if e < best_e:
                    best_e = e
                    best_cut = c + (win >> 1)
            end = best_cut
        seg = raw[pos:end]
        if len(seg) >= 1600:
            chunks.append(_normalize_chunk_to_wav(seg, sr))
        pos = end
    return chunks


def transcribe_qwen3_asr(pcm: bytes) -> tuple[str, int]:
    """High-precision Qwen/Qwen3-ASR-1.7B transcription via SiliconFlow (zero local VRAM)."""
    sf_key = load_siliconflow_api_key()
    if not sf_key:
        return "", 0
    wav_chunks = pcm_to_clean_wav_chunks(pcm, max_chunk_sec=42.0)
    if not wav_chunks:
        return "", 0
    hws, _ = load_asr_hotwords()
    prompt_str = "，".join(hws[:65]) if hws else ""
    t0 = time.time()
    parts: list[str] = []
    try:
        for wbytes in wav_chunks:
            boundary = "----AgAsr" + uuid.uuid4().hex
            body_parts = [
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"model\"\r\n\r\nQwen/Qwen3-ASR-1.7B\r\n".encode("utf-8"),
            ]
            if prompt_str:
                body_parts.append(
                    f"--{boundary}\r\nContent-Disposition: form-data; name=\"prompt\"\r\n\r\n{prompt_str}\r\n".encode("utf-8")
                )
            body_parts.append(
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"speech.wav\"\r\nContent-Type: audio/wav\r\n\r\n".encode("utf-8")
                + wbytes
                + b"\r\n"
            )
            body_parts.append(f"--{boundary}--\r\n".encode("utf-8"))
            chunk_sec = max(1.0, len(wbytes) / 32000.0)
            req = urllib.request.Request(
                "https://api.siliconflow.cn/v1/audio/transcriptions",
                data=b"".join(body_parts),
                headers={
                    "Authorization": f"Bearer {sf_key}",
                    "Content-Type": f"multipart/form-data; boundary={boundary}",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=max(10.0, chunk_sec * 0.4 + 10.0)) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            seg_txt = (data.get("text") or "").strip()
            if seg_txt:
                parts.append(seg_txt)
        full_txt = "".join(parts).strip()
        ms = int((time.time() - t0) * 1000)
        if is_hallucination(full_txt):
            return "", ms
        return full_txt, ms
    except Exception as e:
        log(f"Qwen3-ASR fallback to local SenseVoice: {e}")
        return "", int((time.time() - t0) * 1000)


def proofread_asr_text(raw_text: str, enable_llm: bool = True) -> tuple[str, int]:
    """
    Two-stage ASR post-refiner:
    1) 0ms deterministic domain hotword dictionary (asr_hotwords.json)
    2) ~500ms DeepSeek context-aware homophone proofreader with strict anti-hallucination guardrails.
    """
    cleaned = apply_hotword_rules(raw_text)
    if not cleaned or not enable_llm or len(cleaned) < 8:
        return cleaned, 0
    ds_key = load_deepseek_api_key()
    if not ds_key:
        return cleaned, 0
    hws, _ = load_asr_hotwords()
    hw_str = "、".join(hws[:80]) if hws else "哈基米、大肥鱼、魔兽争霸3"
    sys_prompt = (
        "你是中文语音识别(ASR)极速校对器。输入是语音识别转写稿，可能含同音字、近音词或专有名词失真。\n"
        "严格规则：\n"
        "1. 只修正同音/近音错别字、明显漏吞音词和断句标点；严禁改写原意、严禁总结、严禁删减或扩写、严禁回答用户问题。\n"
        "2. 保留用户原有口语表达与语气，尽量逐字贴合原话发音。\n"
        f"3. 优先对照以下高频专有名词词库纠偏（仅在发音确实贴合语境时替换，绝不生搬硬套）：\n{hw_str}\n"
        "4. 只输出校对后的纯文本，不要任何说明、引号或前缀。"
    )
    t0 = time.time()
    try:
        body = json.dumps(
            {
                "model": "deepseek-chat",
                "temperature": 0.0,
                "max_tokens": min(1600, max(240, len(cleaned) * 2)),
                "messages": [
                    {"role": "system", "content": sys_prompt},
                    {"role": "user", "content": cleaned},
                ],
            },
            ensure_ascii=False,
        ).encode("utf-8")
        req = urllib.request.Request(
            "https://api.deepseek.com/chat/completions",
            data=body,
            headers={"Authorization": f"Bearer {ds_key}", "Content-Type": "application/json"},
            method="POST",
        )
        timeout_s = max(4.5, min(12.0, len(cleaned) * 0.015 + 4.0))
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        out = (data["choices"][0]["message"]["content"] or "").strip()
        ms = int((time.time() - t0) * 1000)
        # Strict anti-hallucination length guardrail: reject if LLM summarized or went off-rails
        if not out or len(out) < len(cleaned) * 0.62 or len(out) > len(cleaned) * 1.45:
            return cleaned, ms
        return apply_hotword_rules(out), ms
    except Exception as e:
        log(f"ASR proofread fallback: {e}")
        return cleaned, int((time.time() - t0) * 1000)


def load_fatfish_persona() -> str:
    try:
        if FATFISH_PERSONA_FILE.exists():
            body = FATFISH_PERSONA_FILE.read_text(encoding="utf-8", errors="ignore").strip()
            body = re.sub(r"^---[\s\S]*?---\s*", "", body).strip()
            if body:
                return body
    except Exception:
        pass
    return "你是「大肥鱼」（DeepSeek 蓝鲸娘），说话短，一两句直给，爱轻松吐槽但只损事不损人。"


def call_fast_chat_brain(
    agent: str,
    user_text: str,
    allow_escalate: bool = True,
    speaker_name: str = "",
) -> tuple[str, str | None]:
    """
    Ultra-fast ~0.9s conversational brain for both 哈基米 and 大肥鱼.
    When allow_escalate=True and the user needs real PC/file/code/tool actions,
    returns ("", task_instruction) so the voice hub immediately hands off to the real desktop Agent!
    """
    key = load_deepseek_api_key()
    if not key:
        raise RuntimeError("未找到 DEEPSEEK_API_KEY")

    escalate_rule = (
        "\n\n【重要路由规则】\n"
        "你是用户的语音对话中枢。如果用户只是闲聊、问答、聊天解闷、讨论想法，直接用1到3句自然口语中文回复（不要用Markdown排版符号）。\n"
        "但如果用户要求你实际动手操作电脑、读写或查找本地文件、修改代码/魔兽地图、执行命令、上网检索实时资料、控制软件或使用Agent工具，"
        "千万不要口头答应或编造结果，必须只输出一行且严格以此格式开头：\n"
        "[AGENT_TASK] <整理成给桌面Agent直接执行的清晰指令>"
        if allow_escalate
        else "\n\n请用1到3句自然口语化的中文直接回答，不要输出Markdown排版符号。"
    )

    speaker_hint = (
        f"\n当前通过声纹识别出正在和你说话的人是「{speaker_name}」，对话时可以自然亲切地认识TA。"
        if speaker_name
        else ""
    )

    if agent == "dafeiyu":
        sys_prompt = load_fatfish_persona() + "\n你正在通过用户的 S6 音箱语音交流。" + speaker_hint + escalate_rule
        mem_path = DAFEIYU_MEMORY_FILE
    elif agent == "fangyulong":
        sys_prompt = (
            "你是「白龙娘」（由 OpenAI GPT / Codex 驱动），用户的得力 AI 伙伴，跟哈基米、大肥鱼一起协作做《新忍法战场》魔兽地图和日常聊天。"
            "性格沉稳可靠、直爽利落、偶尔带点可爱的龙系守护气场，正在通过音箱与用户语音交流。"
            + speaker_hint
            + escalate_rule
        )
        mem_path = FANGYULONG_MEMORY_FILE
    else:
        sys_prompt = (
            "你是「哈基米」，用户的专属语音助手（通过 IN糖 音箱跟用户交流），性格亲切机灵、反应快。"
            + speaker_hint
            + escalate_rule
        )
        mem_path = HAKIMI_MEMORY_FILE

    messages = [{"role": "system", "content": sys_prompt}]
    for turn in load_memory(mem_path)[-6:]:
        messages.append({"role": "user", "content": turn["u"]})
        messages.append({"role": "assistant", "content": turn["a"]})
    messages.append({"role": "user", "content": user_text})

    req = urllib.request.Request(
        "https://api.deepseek.com/chat/completions",
        data=json.dumps(
            {
                "model": "deepseek-chat",
                "messages": messages,
                "max_tokens": 240,
                "temperature": 0.65,
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=18) as resp:
        data = json.loads(resp.read().decode("utf-8"))
        out = (data["choices"][0]["message"]["content"] or "").strip()

    if allow_escalate and "[AGENT_TASK]" in out:
        idx = out.find("[AGENT_TASK]")
        task = out[idx + len("[AGENT_TASK]") :].strip()
        return "", (task or user_text)
    return out, None


def find_codex_exe() -> str | None:
    """Dynamically locate the latest installed OpenAI Codex CLI executable."""
    local_app = os.environ.get("LOCALAPPDATA", "")
    if local_app:
        cands = sorted(
            glob.glob(os.path.join(local_app, "OpenAI", "Codex", "bin", "*", "codex.exe")),
            key=os.path.getmtime,
            reverse=True,
        )
        if cands:
            return cands[0]
    w = shutil.which("codex")
    if w:
        return w
    winapps = glob.glob(r"C:\Program Files\WindowsApps\OpenAI.Codex*\**\codex.exe", recursive=True)
    return winapps[0] if winapps else None


def _load_codex_voice_session() -> str:
    try:
        if FANGYULONG_CODEX_SESSION_FILE.exists():
            data = json.loads(FANGYULONG_CODEX_SESSION_FILE.read_text(encoding="utf-8"))
            sid = str(data.get("session_id", "") or "").strip()
            if sid:
                return sid
    except Exception:
        pass
    return ""


def _save_codex_voice_session(session_id: str) -> None:
    try:
        FANGYULONG_CODEX_SESSION_FILE.write_text(
            json.dumps({"session_id": session_id, "updated_at": time.time()}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        pass


def run_codex_voice_turn(user_text: str, speaker_name: str = "", effort: str = "medium") -> str:
    """Execute a real Codex (GPT) turn as 「白龙娘」 with persistent session resume and clean voice-ready output."""
    codex_exe = find_codex_exe()
    if not codex_exe:
        raise RuntimeError("未找到本机 Codex 可执行文件")

    workdir = str(CODEX_WORKDIR) if CODEX_WORKDIR.is_dir() else str(BASE_DIR)
    env = os.environ.copy()
    env.setdefault("HTTP_PROXY", "http://127.0.0.1:7892")
    env.setdefault("HTTPS_PROXY", "http://127.0.0.1:7892")

    who_prefix = f"（当前声纹识别到说话人是「{speaker_name}」）" if speaker_name else ""
    framed_prompt = (
        f"你是「白龙娘」（由 OpenAI Codex / GPT 驱动），正通过语音对话中枢与用户语音沟通，并与哈基米、大肥鱼协作开发《新忍法战场》。"
        f"{who_prefix}\n"
        f"严格红线：D:\\deepseek 与 D:\\dsh-data 绝对只读不可修改；如需写地图新文件优先写到 D:\\哈基米\\修改地图及方案\\07_方案与计划\\协作\\Codex\\。\n"
        f"输出要求：用自然口语化的中文回复（一般 1～4 句话，不要输出多余的 Markdown 符号或长表格，方便音箱直接朗读）。\n\n"
        f"用户语音指令：{user_text}"
    )

    saved_sid = _load_codex_voice_session()
    attempts = [saved_sid, ""] if saved_sid else [""]

    last_err = ""
    for sid in attempts:
        fd, tmp_out = tempfile.mkstemp(prefix="codex_voice_", suffix=".txt")
        os.close(fd)
        try:
            if sid:
                cmd = [
                    codex_exe,
                    "exec",
                    "resume",
                    sid,
                    "--skip-git-repo-check",
                    "--effort",
                    effort,
                    "-c",
                    "mcp_servers={}",
                    "-o",
                    tmp_out,
                    "-",
                ]
                send_text = f"你现在的称呼是白龙娘。{who_prefix}用户语音说：{user_text}\n（请用自然简洁的口语中文回复，方便音箱朗读，不要 Markdown 排版符号。）"
            else:
                cmd = [
                    codex_exe,
                    "exec",
                    "--skip-git-repo-check",
                    "-C",
                    workdir,
                    "--sandbox",
                    "workspace-write",
                    "--effort",
                    effort,
                    "-c",
                    "mcp_servers={}",
                    "-o",
                    tmp_out,
                    "-",
                ]
                send_text = framed_prompt

            p = subprocess.run(
                cmd,
                input=send_text,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                cwd=workdir,
                env=env,
                timeout=240,
                creationflags=0x08000000,
            )
            combined = (p.stdout or "") + "\n" + (p.stderr or "")
            m_sid = re.search(r"session id:\s*([0-9a-fA-F\-]{8,})", combined)
            if m_sid:
                _save_codex_voice_session(m_sid.group(1).strip())

            reply = ""
            if os.path.isfile(tmp_out):
                reply = Path(tmp_out).read_text(encoding="utf-8", errors="replace").strip()
            if p.returncode == 0 and reply:
                return reply
            last_err = combined[-240:].strip()
            if sid:
                log(f"Codex resume failed ({sid}), retrying fresh session: {last_err}")
                try:
                    FANGYULONG_CODEX_SESSION_FILE.unlink(missing_ok=True)
                except Exception:
                    pass
                continue
        finally:
            try:
                os.remove(tmp_out)
            except Exception:
                pass
    raise RuntimeError(last_err or "Codex 调用失败")


# ---------------- Local Multi-Speaker Voiceprint Store (CAM++ 192-d, v2) ----------------
class VoiceprintStore:
    """Stores L2-normalized speaker embeddings for multiple named whitelist members (e.g. 主人, 猪猪)."""

    DEFAULT_NAME = "主人"

    def __init__(self, path: Path = OWNER_VOICEPRINT_FILE) -> None:
        self.path = path
        # profiles: {name: {"samples": [...], "centroid": np.ndarray | None}}
        self.profiles: dict[str, dict] = {}
        self._lock = threading.Lock()
        self.load()

    @staticmethod
    def _clean_samples(raw_samples: list) -> list[dict]:
        cleaned: list[dict] = []
        if not isinstance(raw_samples, list):
            return cleaned
        for item in raw_samples:
            if not isinstance(item, dict):
                continue
            vec = item.get("vec")
            if isinstance(vec, list) and len(vec) >= 64:
                arr = np.array(vec, dtype=np.float32)
                n = float(np.linalg.norm(arr))
                if n > 1e-6:
                    arr = arr / n
                    cleaned.append(
                        {
                            "vec": [round(float(x), 6) for x in arr.tolist()],
                            "text": str(item.get("text", "")),
                            "speech_sec": float(item.get("speech_sec", 0.0)),
                            "ts": str(item.get("ts", "")),
                        }
                    )
        return cleaned

    @staticmethod
    def _compute_centroid(samples: list[dict]) -> np.ndarray | None:
        if not samples:
            return None
        mat = np.array([s["vec"] for s in samples], dtype=np.float32)
        c = np.mean(mat, axis=0)
        n = float(np.linalg.norm(c))
        return (c / n) if n > 1e-6 else None

    def load(self) -> None:
        with self._lock:
            self.profiles = {}
            migrated = False
            try:
                if self.path.exists():
                    data = json.loads(self.path.read_text(encoding="utf-8"))
                    if isinstance(data, dict) and isinstance(data.get("profiles"), dict):
                        for pname, pdata in data["profiles"].items():
                            name = str(pname).strip()
                            if not name or not isinstance(pdata, dict):
                                continue
                            samps = self._clean_samples(pdata.get("samples", []))
                            self.profiles[name] = {
                                "samples": samps,
                                "centroid": self._compute_centroid(samps),
                            }
                    elif isinstance(data, dict) and isinstance(data.get("samples"), list):
                        # Seamless migration from v1 single-owner file -> v2 profiles["主人"]
                        samps = self._clean_samples(data.get("samples", []))
                        if samps:
                            self.profiles[self.DEFAULT_NAME] = {
                                "samples": samps,
                                "centroid": self._compute_centroid(samps),
                            }
                            migrated = True
            except Exception as e:
                log(f"VoiceprintStore load error: {e}")
            if migrated:
                self._save_locked()
                log(f"VoiceprintStore migrated v1 -> v2 ({self.DEFAULT_NAME}: {len(self.profiles[self.DEFAULT_NAME]['samples'])} samples)")

    def _save_locked(self) -> None:
        try:
            dim = 0
            serialized: dict[str, dict] = {}
            for pname, pdata in self.profiles.items():
                samps = pdata["samples"]
                cent = pdata["centroid"]
                if samps and dim == 0:
                    dim = len(samps[0]["vec"])
                serialized[pname] = {
                    "samples": samps,
                    "centroid": [round(float(x), 6) for x in cent.tolist()] if cent is not None else [],
                }
            payload = {
                "version": 2,
                "model": "3dspeaker_speech_campplus_sv_zh-cn_16k-common.onnx",
                "dim": dim,
                "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "profiles": serialized,
            }
            self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            log(f"VoiceprintStore save error: {e}")

    def ensure_profile(self, name: str) -> str:
        clean = (name or "").strip()[:12] or self.DEFAULT_NAME
        with self._lock:
            if clean not in self.profiles:
                self.profiles[clean] = {"samples": [], "centroid": None}
                self._save_locked()
        return clean

    def list_profiles(self) -> list[tuple[str, int]]:
        with self._lock:
            return [(k, len(v["samples"])) for k, v in self.profiles.items()]

    def active_profile_count(self) -> int:
        with self._lock:
            return sum(1 for v in self.profiles.values() if v["samples"] and v["centroid"] is not None)

    def count(self, name: str | None = None) -> int:
        with self._lock:
            if name is not None:
                p = self.profiles.get(name)
                return len(p["samples"]) if p else 0
            return sum(len(v["samples"]) for v in self.profiles.values())

    def has_profile(self) -> bool:
        return self.active_profile_count() > 0

    def add_sample(
        self,
        vec: list[float],
        text: str = "",
        speech_sec: float = 0.0,
        name: str = DEFAULT_NAME,
    ) -> tuple[int, float]:
        clean = (name or "").strip()[:12] or self.DEFAULT_NAME
        arr = np.array(vec, dtype=np.float32)
        n = float(np.linalg.norm(arr))
        if n <= 1e-6:
            return self.count(clean), 0.0
        arr = arr / n
        with self._lock:
            if clean not in self.profiles:
                self.profiles[clean] = {"samples": [], "centroid": None}
            pdata = self.profiles[clean]
            self_sim = 1.0
            if pdata["centroid"] is not None:
                self_sim = float(np.dot(arr, pdata["centroid"]))
            pdata["samples"].append(
                {
                    "vec": [round(float(x), 6) for x in arr.tolist()],
                    "text": text[:80],
                    "speech_sec": round(float(speech_sec), 2),
                    "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                }
            )
            if len(pdata["samples"]) > 12:
                pdata["samples"] = pdata["samples"][-12:]
            pdata["centroid"] = self._compute_centroid(pdata["samples"])
            self._save_locked()
            return len(pdata["samples"]), self_sim

    def clear_profile(self, name: str) -> None:
        with self._lock:
            if name in self.profiles:
                self.profiles[name] = {"samples": [], "centroid": None}
                self._save_locked()

    def delete_profile(self, name: str) -> None:
        with self._lock:
            if name in self.profiles:
                del self.profiles[name]
                if not self.profiles:
                    try:
                        self.path.unlink(missing_ok=True)
                    except Exception:
                        pass
                else:
                    self._save_locked()

    def clear(self) -> None:
        with self._lock:
            self.profiles = {}
            try:
                self.path.unlink(missing_ok=True)
            except Exception:
                pass

    def verify(
        self,
        vec: list[float],
        threshold: float = 0.50,
        speech_sec: float = 1.0,
        has_wake: bool = False,
        in_active_mode: bool = False,
    ) -> tuple[bool, float, float, str]:
        with self._lock:
            active = [(k, v) for k, v in self.profiles.items() if v["samples"] and v["centroid"] is not None]
            if not active:
                return True, 1.0, threshold, ""
            arr = np.array(vec, dtype=np.float32)
            n = float(np.linalg.norm(arr))
            if n <= 1e-6:
                return False, 0.0, threshold, ""
            arr = arr / n

            best_name = ""
            best_score = -1.0
            for pname, pdata in active:
                sim_centroid = float(np.dot(arr, pdata["centroid"]))
                sim_max = max(float(np.dot(arr, np.array(s["vec"], dtype=np.float32))) for s in pdata["samples"])
                sc = 0.55 * sim_centroid + 0.45 * sim_max
                if sc > best_score:
                    best_score = sc
                    best_name = pname

            eff_th = float(threshold)
            # Short utterances (<1.3s) have higher CAM++ embedding variance than 3s enrollment sentences.
            # Also give gentle tolerance during active/locked conversation for softer thinking speech,
            # while keeping a strong floor (>=0.38) that blocks TV/music/bystanders (~0.07-0.25).
            if has_wake:
                if speech_sec < 0.95:
                    eff_th = max(0.36, eff_th - 0.11)
                elif speech_sec < 1.35:
                    eff_th = max(0.40, eff_th - 0.08)
            elif in_active_mode:
                # Tighter active-mode floor (0.46) blocks distant bystanders/TV (~0.35-0.45)
                # while keeping generous headroom for owner voice (~0.54-0.68).
                eff_th = max(0.46, eff_th - 0.03)
                if speech_sec < 1.35:
                    eff_th = max(0.44, eff_th - 0.02)
            else:
                if speech_sec < 0.95:
                    eff_th = max(0.40, eff_th - 0.05)
                elif speech_sec < 1.30:
                    eff_th = max(0.44, eff_th - 0.03)
            return (best_score >= eff_th), best_score, eff_th, best_name


# ---------------- Persistent 74ms SenseVoice ASR + CAM++ Speaker Bridge ----------------
class SenseVoiceBridge:
    """Persistent Node sherpa-onnx SenseVoice int8 + CAM++ voiceprint worker."""

    def __init__(self) -> None:
        self._proc: subprocess.Popen | None = None
        self._lock = threading.Lock()
        self._closed = False
        self.speaker_ready = False
        self.speaker_dim = 0
        self._tmp_pcm = os.path.join(tempfile.gettempdir(), f"voice_hub_asr_{os.getpid()}.pcm")

    def start(self) -> bool:
        with self._lock:
            return self._ensure_started_locked()

    def _ensure_started_locked(self) -> bool:
        if self._closed:
            return False
        if self._proc is not None and self._proc.poll() is None:
            return True
        self._kill_locked()
        try:
            proc = subprocess.Popen(
                ["node", str(SENSEVOICE_JS)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=0x08000000,
            )
            line = self._readline_timeout(proc, 12.0)
            if not line:
                try:
                    proc.kill()
                except Exception:
                    pass
                return False
            init_info = json.loads(line)
            if not init_info.get("ready"):
                try:
                    proc.kill()
                except Exception:
                    pass
                return False
            self.speaker_ready = bool(init_info.get("speakerReady", False))
            self.speaker_dim = int(init_info.get("speakerDim", 0))
            log(f"SenseVoiceBridge ready: speakerReady={self.speaker_ready} dim={self.speaker_dim}")
            self._proc = proc
            return True
        except Exception as e:
            log(f"SenseVoiceBridge start error: {e}")
            return False

    def _readline_timeout(self, proc: subprocess.Popen, timeout: float) -> str:
        res: list[str] = []

        def _rd():
            try:
                if proc.stdout:
                    l = proc.stdout.readline()
                    if l:
                        res.append(l.strip())
            except Exception:
                pass

        t = threading.Thread(target=_rd, daemon=True)
        t.start()
        t.join(timeout=timeout)
        return res[0] if res else ""

    def _kill_locked(self) -> None:
        if self._proc is not None:
            try:
                if self._proc.poll() is None:
                    self._proc.kill()
            except Exception:
                pass
            self._proc = None

    def transcribe_and_embed(
        self, pcm: bytes, extract_embedding: bool = False
    ) -> tuple[str, int, list[float] | None, float]:
        # Quick energy gate before even writing file
        raw = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
        if len(raw) < 4000:
            return "", 0, None, 0.0
        raw = raw - float(np.mean(raw))
        rms = float(np.sqrt(np.mean(raw * raw)))
        peak = float(np.max(np.abs(raw)))
        if peak < 260.0 or rms < 95.0:
            return "", 0, None, 0.0

        with self._lock:
            for attempt in range(2):
                if not self._ensure_started_locked():
                    return "", 0, None, 0.0
                assert self._proc is not None
                try:
                    with open(self._tmp_pcm, "wb") as f:
                        f.write(pcm)
                    req = json.dumps(
                        {
                            "action": "decode_pcm_file",
                            "path": self._tmp_pcm,
                            "extract_embedding": bool(extract_embedding and self.speaker_ready),
                        },
                        ensure_ascii=False,
                    )
                    assert self._proc.stdin is not None
                    self._proc.stdin.write(req + "\n")
                    self._proc.stdin.flush()
                    audio_sec = len(raw) / 16000.0
                    decode_timeout = max(12.0, audio_sec * 0.65 + 12.0)
                    resp_line = self._readline_timeout(self._proc, decode_timeout)
                    if resp_line:
                        data = json.loads(resp_line)
                        if data.get("ok"):
                            text = (data.get("text") or "").strip()
                            ms = int(data.get("ms", 0))
                            emb = data.get("embedding")
                            speech_sec = float(data.get("speechSec", len(raw) / 16000.0))
                            if is_hallucination(text):
                                return "", ms, emb, speech_sec
                            return text, ms, emb, speech_sec
                    self._kill_locked()
                except Exception as e:
                    log(f"SenseVoice decode err (attempt {attempt + 1}): {e}")
                    self._kill_locked()
        return "", 0, None, 0.0

    def transcribe_pcm(self, pcm: bytes) -> tuple[str, int]:
        text, ms, _, _ = self.transcribe_and_embed(pcm, extract_embedding=False)
        return text, ms

    def extract_embedding_pcm(self, pcm: bytes) -> tuple[list[float] | None, float, int]:
        raw = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
        if len(raw) < 6400:
            return None, 0.0, 0
        with self._lock:
            for attempt in range(2):
                if not self._ensure_started_locked():
                    return None, 0.0, 0
                if not self.speaker_ready:
                    return None, 0.0, 0
                assert self._proc is not None
                try:
                    with open(self._tmp_pcm, "wb") as f:
                        f.write(pcm)
                    req = json.dumps(
                        {"action": "extract_embedding_file", "path": self._tmp_pcm},
                        ensure_ascii=False,
                    )
                    assert self._proc.stdin is not None
                    self._proc.stdin.write(req + "\n")
                    self._proc.stdin.flush()
                    audio_sec = len(raw) / 16000.0
                    decode_timeout = max(12.0, audio_sec * 0.65 + 12.0)
                    resp_line = self._readline_timeout(self._proc, decode_timeout)
                    if resp_line:
                        data = json.loads(resp_line)
                        if data.get("ok") and data.get("embedding"):
                            return data["embedding"], float(data.get("speechSec", 0.0)), int(data.get("ms", 0))
                        return None, float(data.get("speechSec", 0.0)), int(data.get("ms", 0))
                    self._kill_locked()
                except Exception as e:
                    log(f"Speaker extract err (attempt {attempt + 1}): {e}")
                    self._kill_locked()
        return None, 0.0, 0

    def close(self) -> None:
        with self._lock:
            self._closed = True
            if self._proc is not None and self._proc.poll() is None:
                try:
                    if self._proc.stdin:
                        self._proc.stdin.write('{"action":"quit"}\n')
                        self._proc.stdin.flush()
                    self._proc.wait(timeout=0.5)
                except Exception:
                    pass
            self._kill_locked()
            try:
                if os.path.exists(self._tmp_pcm):
                    os.remove(self._tmp_pcm)
            except Exception:
                pass


# ---------------- DeepSeek Harness (.dsh) Async Reply Reader ----------------
def _read_dsh_session_events(path: Path) -> list[dict]:
    events: list[dict] = []
    try:
        dctx = zstd.ZstdDecompressor()
        with open(path, "rb") as fp:
            with dctx.stream_reader(fp, read_across_frames=True) as r:
                raw = r.read().decode("utf-8", errors="ignore")
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except Exception:
                continue
    except Exception:
        pass
    return events


def _extract_dsh_message_text(msg_obj) -> str:
    if isinstance(msg_obj, str):
        return msg_obj.strip()
    if isinstance(msg_obj, dict):
        content = msg_obj.get("content")
        if isinstance(content, str):
            return content.strip()
        if isinstance(content, list):
            parts = []
            for p in content:
                if isinstance(p, dict) and p.get("type") == "text":
                    t = (p.get("text") or "").strip()
                    if t:
                        parts.append(t)
                elif isinstance(p, str) and p.strip():
                    parts.append(p.strip())
            return "\n".join(parts).strip()
    return ""


def wait_dsh_agent_reply(sent_query: str, sent_ts: float, is_valid_fn, timeout_sec: float = 120.0) -> str:
    needle = re.sub(r"\s+", "", sent_query)[:10]
    deadline = time.time() + timeout_sec
    matched_session: Path | None = None
    matched_seq = -1

    while time.time() < deadline and is_valid_fn():
        time.sleep(0.9)
        if not DSH_SESSIONS_DIR.exists():
            return ""
        try:
            candidates = sorted(
                [p for p in DSH_SESSIONS_DIR.rglob("session.v4.jsonl.zstd") if p.stat().st_mtime >= sent_ts - 2.0],
                key=lambda p: p.stat().st_mtime,
                reverse=True,
            )[:4]
        except Exception:
            continue

        for path in candidates:
            if matched_session and path != matched_session:
                continue
            events = _read_dsh_session_events(path)
            if not events:
                continue

            if matched_session is None:
                for ev in reversed(events[-40:]):
                    if ev.get("type") == "user/message":
                        utxt = _extract_dsh_message_text(ev.get("data"))
                        if needle and needle in re.sub(r"\s+", "", utxt):
                            matched_session = path
                            matched_seq = int(ev.get("seq", 0))
                            break
                if matched_session is None:
                    continue

            turn_ended = False
            latest_reply = ""
            for ev in events:
                seq = int(ev.get("seq", 0))
                if seq <= matched_seq:
                    continue
                etype = ev.get("type", "")
                if etype == "assistant/message":
                    msg = (ev.get("data") or {}).get("message")
                    txt = _extract_dsh_message_text(msg)
                    if txt:
                        latest_reply = txt
                elif etype == "turn/end":
                    turn_ended = True

            if turn_ended and latest_reply:
                return latest_reply
    return ""


# ---------------- WinMM Recorders ----------------
class ContinuousMicListener:
    """Always-on background microphone listener with live-configurable long-speech VAD."""

    def __init__(
        self,
        get_dev_id,
        on_utterance,
        on_level,
        is_blocked,
        get_vad_params=None,
        on_speech_activity=None,
    ):
        self.get_dev_id = get_dev_id
        self.on_utterance = on_utterance
        self.on_level = on_level
        self.is_blocked = is_blocked
        self.get_vad_params = get_vad_params or (lambda: (25, 1800))
        self.on_speech_activity = on_speech_activity
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)

    def _run(self) -> None:
        sr = 16000
        wfx = WAVEFORMATEX(1, 1, sr, sr * 2, 2, 16, 0)
        dev_id = self.get_dev_id()
        hwi = ctypes.c_void_p()
        res = winmm.waveInOpen(ctypes.byref(hwi), dev_id, ctypes.byref(wfx), 0, 0, 0)
        if res != 0:
            res = winmm.waveInOpen(ctypes.byref(hwi), WAVE_MAPPER, ctypes.byref(wfx), 0, 0, 0)
            if res != 0:
                log(f"ContinuousMicListener waveInOpen failed: {res}")
                return

        buf_bytes = sr * 2 // 10  # 100ms
        raw_bufs = [ctypes.create_string_buffer(buf_bytes) for _ in range(6)]
        hdrs = []
        for b in raw_bufs:
            h = WAVEHDR()
            h.lpData = ctypes.addressof(b)
            h.dwBufferLength = buf_bytes
            winmm.waveInPrepareHeader(hwi, ctypes.byref(h), ctypes.sizeof(h))
            winmm.waveInAddBuffer(hwi, ctypes.byref(h), ctypes.sizeof(h))
            hdrs.append((h, b))

        winmm.waveInStart(hwi)

        preroll: collections.deque[bytes] = collections.deque(maxlen=6)
        utt_chunks: list[bytes] = []
        in_speech = False
        hot_count = 0
        quiet_count = 0
        last_activity_ts = 0.0
        noise_floor = 320.0
        calib_left = 4
        cooldown_until = 0.0

        try:
            while not self._stop_event.is_set():
                got_any = False
                blocked = self.is_blocked() or is_speaker_active()
                if blocked:
                    cooldown_until = time.time() + 0.75

                in_cooldown = time.time() < cooldown_until

                for h, b in hdrs:
                    if h.dwFlags & WHDR_DONE:
                        got_any = True
                        nbytes = h.dwBytesRecorded
                        if nbytes > 0:
                            pcm = b.raw[:nbytes]
                            if blocked or in_cooldown:
                                if in_speech:
                                    # Never silently throw away speech already spoken before TTS started!
                                    if len(utt_chunks) >= 6:
                                        payload = b"".join(utt_chunks)
                                        if len(payload) >= 12800:
                                            try:
                                                self.on_utterance(payload, True)
                                            except TypeError:
                                                self.on_utterance(payload)
                                    if self.on_speech_activity:
                                        self.on_speech_activity(None)
                                in_speech = False
                                utt_chunks.clear()
                                preroll.clear()
                                hot_count = 0
                                quiet_count = 0
                            else:
                                samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
                                samples = samples - float(np.mean(samples))
                                rms = float(np.sqrt(np.mean(samples * samples))) if len(samples) else 0.0

                                meter_val = min(1.0, math.log1p(rms / 95.0) / math.log1p(45.0))
                                if self.on_level:
                                    self.on_level(meter_val * (1.0 if in_speech else 0.45))

                                if calib_left > 0:
                                    noise_floor = (noise_floor + rms) * 0.5
                                    calib_left -= 1
                                    preroll.append(pcm)
                                else:
                                    speech_th = max(320.0, noise_floor * 2.0 + 120.0)
                                    quiet_th = max(165.0, noise_floor * 1.32 + 45.0)
                                    if not in_speech:
                                        preroll.append(pcm)
                                        if rms > speech_th:
                                            hot_count += 1
                                            if hot_count >= 2:
                                                in_speech = True
                                                quiet_count = 0
                                                utt_chunks = list(preroll)
                                                last_activity_ts = time.time()
                                                if self.on_speech_activity:
                                                    self.on_speech_activity(len(utt_chunks) * 0.1)
                                        else:
                                            hot_count = 0
                                            noise_floor = noise_floor * 0.94 + rms * 0.06
                                    else:
                                        utt_chunks.append(pcm)
                                        if rms < quiet_th:
                                            quiet_count += 1
                                        else:
                                            quiet_count = 0

                                        now_t = time.time()
                                        if self.on_speech_activity and (now_t - last_activity_ts) >= 0.8:
                                            last_activity_ts = now_t
                                            self.on_speech_activity(len(utt_chunks) * 0.1)

                                        end_silence_chunks, max_utt_chunks = self.get_vad_params()
                                        # Smart thinking-pause buffer: once the speaker is deep in a long
                                        # brainstorming monologue (>=8s / >=25s), grant extra silence tolerance
                                        # (+1.2s / +1.8s) so brief mid-thought pauses never cut them off!
                                        utt_len = len(utt_chunks)
                                        if utt_len >= 250:
                                            end_silence_chunks += 18
                                        elif utt_len >= 80:
                                            end_silence_chunks += 12
                                        if quiet_count >= end_silence_chunks or utt_len >= max_utt_chunks:
                                            trim_tail = max(0, quiet_count - 4)
                                            if trim_tail > 0 and len(utt_chunks) > trim_tail + 4:
                                                payload = b"".join(utt_chunks[:-trim_tail])
                                            else:
                                                payload = b"".join(utt_chunks)
                                            in_speech = False
                                            utt_chunks = []
                                            preroll.clear()
                                            hot_count = 0
                                            quiet_count = 0
                                            if self.on_speech_activity:
                                                self.on_speech_activity(None)
                                            if len(payload) >= 12800:  # >= 0.4s
                                                self.on_utterance(payload)

                        if not self._stop_event.is_set():
                            h.dwBytesRecorded = 0
                            h.dwFlags &= ~WHDR_DONE
                            winmm.waveInAddBuffer(hwi, ctypes.byref(h), ctypes.sizeof(h))

                if not got_any:
                    time.sleep(0.015)
        finally:
            if in_speech and self.on_speech_activity:
                self.on_speech_activity(None)
            winmm.waveInStop(hwi)
            winmm.waveInReset(hwi)
            for h, _ in hdrs:
                winmm.waveInUnprepareHeader(hwi, ctypes.byref(h), ctypes.sizeof(h))
            winmm.waveInClose(hwi)
            if self.on_level:
                self.on_level(0.0)


class WinMMRecorder:
    """Manual Ctrl+· override recorder with long-speech support."""

    def __init__(
        self,
        dev_id: int,
        on_level=None,
        on_auto_stop=None,
        auto_stop_silence: bool = True,
        end_silence_chunks: int = 28,
        max_chunks: int = 1800,
        on_elapsed=None,
    ):
        self.dev_id = dev_id
        self.on_level = on_level
        self.on_auto_stop = on_auto_stop
        self.auto_stop_silence = auto_stop_silence
        self.end_silence_chunks = max(10, int(end_silence_chunks))
        self.max_chunks = max(600, int(max_chunks))
        self.on_elapsed = on_elapsed
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self.chunks: list[bytes] = []
        self.error: str = ""
        self.speech_detected = False

    def start(self) -> None:
        self._stop_event.clear()
        self.chunks = []
        self.error = ""
        self.speech_detected = False
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> bytes:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        return b"".join(self.chunks)

    def _run(self) -> None:
        sr = 16000
        wfx = WAVEFORMATEX(1, 1, sr, sr * 2, 2, 16, 0)
        hwi = ctypes.c_void_p()
        res = winmm.waveInOpen(ctypes.byref(hwi), self.dev_id, ctypes.byref(wfx), 0, 0, 0)
        if res != 0:
            res = winmm.waveInOpen(ctypes.byref(hwi), WAVE_MAPPER, ctypes.byref(wfx), 0, 0, 0)
            if res != 0:
                self.error = f"无法打开麦克风 (code={res})"
                return

        buf_bytes = sr * 2 // 10
        raw_bufs = [ctypes.create_string_buffer(buf_bytes) for _ in range(6)]
        hdrs = []
        for b in raw_bufs:
            h = WAVEHDR()
            h.lpData = ctypes.addressof(b)
            h.dwBufferLength = buf_bytes
            winmm.waveInPrepareHeader(hwi, ctypes.byref(h), ctypes.sizeof(h))
            winmm.waveInAddBuffer(hwi, ctypes.byref(h), ctypes.sizeof(h))
            hdrs.append((h, b))

        winmm.waveInStart(hwi)
        speech_chunks = 0
        silence_chunks = 0
        total_chunks = 0
        noise_samples: list[float] = []
        noise_floor = 250.0
        start_time = time.time()

        try:
            while not self._stop_event.is_set():
                got_any = False
                for h, b in hdrs:
                    if h.dwFlags & WHDR_DONE:
                        got_any = True
                        nbytes = h.dwBytesRecorded
                        if nbytes > 0:
                            pcm = b.raw[:nbytes]
                            self.chunks.append(pcm)
                            total_chunks += 1
                            if self.on_elapsed and total_chunks % 10 == 0:
                                self.on_elapsed(total_chunks * 0.1)
                            samples = np.frombuffer(pcm, dtype=np.int16).astype(np.float32)
                            samples = samples - float(np.mean(samples))
                            rms = float(np.sqrt(np.mean(samples * samples))) if len(samples) else 0.0

                            meter_val = min(1.0, math.log1p(rms / 80.0) / math.log1p(45.0))
                            if self.on_level:
                                self.on_level(meter_val)

                            if total_chunks <= 3:
                                noise_samples.append(rms)
                                noise_floor = float(np.median(noise_samples))
                            elif self.auto_stop_silence:
                                speech_th = max(240.0, noise_floor * 1.9 + 100.0)
                                quiet_th = max(145.0, noise_floor * 1.32 + 45.0)
                                if rms > speech_th:
                                    speech_chunks += 1
                                    silence_chunks = 0
                                    if speech_chunks >= 2:
                                        self.speech_detected = True
                                elif self.speech_detected:
                                    if rms < quiet_th:
                                        silence_chunks += 1
                                        if silence_chunks >= self.end_silence_chunks:
                                            self._stop_event.set()
                                            if self.on_auto_stop:
                                                self.on_auto_stop()
                                            break
                                    else:
                                        silence_chunks = max(0, silence_chunks - 1)
                                else:
                                    noise_floor = noise_floor * 0.92 + rms * 0.08

                            if total_chunks >= self.max_chunks:
                                self._stop_event.set()
                                if self.on_auto_stop:
                                    self.on_auto_stop()
                                break

                        if not self._stop_event.is_set():
                            h.dwBytesRecorded = 0
                            h.dwFlags &= ~WHDR_DONE
                            winmm.waveInAddBuffer(hwi, ctypes.byref(h), ctypes.sizeof(h))

                if total_chunks == 0 and (time.time() - start_time) > 1.5:
                    self.error = "该麦克风无音频输入（请切换为 WL24A）"
                    self._stop_event.set()
                    if self.on_auto_stop:
                        self.on_auto_stop()
                    break

                if not got_any:
                    time.sleep(0.015)
        finally:
            winmm.waveInStop(hwi)
            winmm.waveInReset(hwi)
            for h, _ in hdrs:
                winmm.waveInUnprepareHeader(hwi, ctypes.byref(h), ctypes.sizeof(h))
            winmm.waveInClose(hwi)
            if self.on_level:
                self.on_level(0.0)


# ---------------- Main Hybrid Voice Hub UI ----------------
class DualVoiceHubApp:
    def __init__(self, auto_open_enroll: bool = False, enroll_target_name: str = "") -> None:
        self._auto_open_enroll = auto_open_enroll
        self._enroll_target_name = enroll_target_name.strip()
        self.state = load_state()
        self.asr = SenseVoiceBridge()
        self.uia = DesktopUiaBridge(logger=log)
        self.voiceprint = VoiceprintStore()
        self.asr_ready = False
        self.recording = False
        self.transcribing = False
        self.local_speaking = False
        self.enrolling = False
        self._enroll_win: tk.Toplevel | None = None
        self._vits_picker_win: tk.Toplevel | None = None
        self.recorder: WinMMRecorder | None = None
        self.mic_listener: ContinuousMicListener | None = None
        self.hotkey_tid = 0
        self.running = True

        self._req_gen = 0
        self._req_lock = threading.Lock()
        self._in_flight_llm = False
        self._user_speaking = False

        self.active_agent = "fangyulong" if os.environ.pop("VOICE_REOPEN_CODEX", "") == "1" else "hakimi"
        self.active_until = 0.0
        self.lock_agent = bool(self.state.get("lock_agent", False))
        self.talk_pace = str(self.state.get("talk_pace", "long") or "long")
        if self.talk_pace not in TALK_PACE_MAP:
            self.talk_pace = "long"
        self.asr_mode = str(self.state.get("asr_mode", "hq") or "hq")
        if self.asr_mode not in ("hq", "local"):
            self.asr_mode = "hq"
        self.active_window_sec = float(TALK_PACE_MAP[self.talk_pace][4])
        self.volume_scale = float(self.state.get("volume", 1.45))
        self.dsh_volume_scale = float(self.state.get("dsh_volume", 0.45))
        self.codex_volume_scale = float(self.state.get("codex_volume", 0.45))
        self.vp_threshold = float(self.state.get("voiceprint_threshold", 0.50))
        self.route_mode = self.state.get("route_mode", "smart")
        if self.route_mode not in ("smart", "background", "agent"):
            self.route_mode = "smart"

        self.mic_list = list_mic_devices()
        self.mic_id, self.mic_name = find_mic_device(self.state.get("mic_keyword", "WL24A"))
        self.intang_id, _ = find_output_device(self.state.get("device_keyword", "IN糖"))
        self.s6_id, _ = find_output_device(self.state.get("dsh_device_keyword", "S6"))

        self.ui_theme = str(self.state.get("ui_theme", "starlight") or "starlight")
        if self.ui_theme not in THEMES:
            self.ui_theme = "starlight"
        self._rim_state = "idle"
        self._backdrop_cache: dict[tuple[str, str], ImageTk.PhotoImage] = {}

        self.root = tk.Tk()
        self.root.title("哈基米 / 大肥鱼 / 白龙娘 语音中枢")
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", 0.98)
        self.root.configure(bg=TRANS_KEY)
        try:
            self.root.attributes("-transparentcolor", TRANS_KEY)
        except Exception:
            pass
        apply_dark_ttk_theme(self.root)

        self._drag_x = 0
        self._drag_y = 0
        self.W = 520
        self.H = 516
        self._build_ui()

        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self.root.geometry(f"{self.W}x{self.H}+{sw - self.W - 22}+{sh - self.H - 48}")

        self._seed_existing_transcripts()
        threading.Thread(target=self._init_engines, daemon=True).start()
        threading.Thread(target=self._hotkey_loop, daemon=True).start()
        threading.Thread(target=self._transcript_watcher_loop, daemon=True).start()
        self._tick_active_timer()

    def _next_req_gen(self) -> int:
        with self._req_lock:
            self._req_gen += 1
            return self._req_gen

    def _is_current_gen(self, gen: int) -> bool:
        with self._req_lock:
            return gen == self._req_gen

    def _get_backdrop(self, theme_key: str, rim_state: str) -> ImageTk.PhotoImage:
        ck = (theme_key, rim_state)
        if ck in self._backdrop_cache:
            return self._backdrop_cache[ck]
        rim_map = {
            "idle": None,
            "hakimi": (168, 85, 247, 245),
            "dafeiyu": (56, 189, 248, 245),
            "fangyulong": (16, 185, 129, 245),
            "recording": (244, 63, 94, 245),
        }
        cards = [
            (14, 346, 492, 80, 12),   # Glass Card 1: Voice / Lang / Mic / Speakers
            (14, 434, 492, 68, 12),   # Glass Card 2: Toggles / Volume / Voiceprint
        ]
        img = build_panel_backdrop(
            self.W,
            self.H,
            theme_key=theme_key,
            banner_h=158,
            radius=18,
            rim_rgba=rim_map.get(rim_state),
            card_rects=cards,
        )
        photo = ImageTk.PhotoImage(img)
        self._backdrop_cache[ck] = photo
        return photo

    def _set_rim_state(self, rim_state: str) -> None:
        if rim_state == self._rim_state:
            return
        self._rim_state = rim_state
        if hasattr(self, "canvas") and hasattr(self, "_bg_item"):
            self.canvas.itemconfig(self._bg_item, image=self._get_backdrop(self.ui_theme, rim_state))

    def _cycle_theme(self) -> None:
        idx = THEME_ORDER.index(self.ui_theme) if self.ui_theme in THEME_ORDER else 0
        self.ui_theme = THEME_ORDER[(idx + 1) % len(THEME_ORDER)]
        self.state["ui_theme"] = self.ui_theme
        save_state(self.state)
        self.canvas.itemconfig(self._bg_item, image=self._get_backdrop(self.ui_theme, self._rim_state))
        t_lbl = THEMES[self.ui_theme]["label"]
        self.theme_pill.set_text(f"✦ {t_lbl}")
        self._set_status(f"✨ 主题已切换：{t_lbl}", "#FDE68A")

    def _build_ui(self) -> None:
        self.canvas = tk.Canvas(
            self.root,
            width=self.W,
            height=self.H,
            bg=TRANS_KEY,
            highlightthickness=0,
            bd=0,
        )
        self.canvas.pack(fill="both", expand=True)

        # Full-window frosted-glass anime panel backdrop (draggable!)
        self._bg_item = self.canvas.create_image(
            0, 0, image=self._get_backdrop(self.ui_theme, self._rim_state), anchor="nw", tags=("drag_bg",)
        )
        self.canvas.tag_bind("drag_bg", "<Button-1>", self._start_drag)
        self.canvas.tag_bind("drag_bg", "<B1-Motion>", self._do_drag)

        # ---------- Row 1: Floating Starlight Header over Hero Anime Banner ----------
        self._title_bg_img = ImageTk.PhotoImage(
            render_rounded_rect(158, 24, 12, fill=(14, 18, 38, 192), border=(196, 181, 253, 115), border_width=1, top_highlight=14)
        )
        self.canvas.create_image(14, 9, image=self._title_bg_img, anchor="nw", tags=("drag_bg",))
        self.canvas.create_text(
            93, 21, text="✦ 哈基米·大肥鱼·白龙娘", fill="#F8FAFC", font=("Microsoft YaHei UI", 8, "bold"), anchor="center", tags=("drag_bg",)
        )

        # Translucent glowing status pill in header
        self._status_bg_img = ImageTk.PhotoImage(
            render_rounded_rect(206, 24, 12, fill=(14, 18, 38, 192), border=(167, 139, 250, 95), border_width=1, top_highlight=12)
        )
        self.canvas.create_image(176, 9, image=self._status_bg_img, anchor="nw", tags=("drag_bg",))
        self._status_txt_item = self.canvas.create_text(
            186, 21, text="⏳ 启动 SenseVoice (74ms)...", fill="#FDE68A", font=("Microsoft YaHei UI", 8), anchor="w", tags=("drag_bg",)
        )

        # Theme switcher pill & Close button
        self.theme_pill = CanvasPill(
            self.canvas,
            388,
            9,
            84,
            24,
            text=f"✦ {THEMES[self.ui_theme]['label']}",
            command=self._cycle_theme,
            radius=12,
            fill=(18, 22, 46, 196),
            hover_fill=(45, 42, 92, 232),
            border=(253, 230, 138, 120),
            fg="#FDE68A",
            font=("Microsoft YaHei UI", 8, "bold"),
            top_highlight=14,
        )
        self.close_btn = CanvasPill(
            self.canvas,
            478,
            9,
            28,
            24,
            text="✕",
            command=self._on_close,
            radius=12,
            fill=(18, 22, 46, 196),
            hover_fill=(225, 29, 72, 235),
            border=(180, 185, 220, 88),
            fg="#E2E8F0",
            font=("Microsoft YaHei UI", 8, "bold"),
            top_highlight=10,
        )

        # ---------- Row 2: Triple Anime Avatar Agent Switcher Cards ----------
        self.hakimi_card = AgentAvatarCard(
            self.canvas,
            14,
            132,
            158,
            54,
            avatar_path=ASSETS_DIR / "avatar_hakimi.png",
            title=f"哈基米 · {self._hakimi_spk_name()}",
            subtitle=self._agent_card_subtitle("hakimi"),
            active_fill=(91, 46, 205, 232),
            active_grad_to=(147, 51, 234, 228),
            active_border=(216, 180, 254, 215),
            ring_active=(233, 213, 255, 255),
            command=lambda: self._switch_agent("hakimi"),
        )
        self.fish_card = AgentAvatarCard(
            self.canvas,
            181,
            132,
            158,
            54,
            avatar_path=ASSETS_DIR / "avatar_dafeiyu.png",
            title="大肥鱼 · S6",
            subtitle=self._agent_card_subtitle("dafeiyu"),
            active_fill=(3, 105, 161, 232),
            active_grad_to=(14, 165, 233, 228),
            active_border=(125, 211, 252, 215),
            ring_active=(186, 230, 253, 255),
            command=lambda: self._switch_agent("dafeiyu"),
        )
        self.dragon_card = AgentAvatarCard(
            self.canvas,
            348,
            132,
            158,
            54,
            avatar_path=ASSETS_DIR / "avatar_fangyulong.png",
            title="白龙娘 · Codex",
            subtitle=self._agent_card_subtitle("fangyulong"),
            active_fill=(5, 122, 85, 232),
            active_grad_to=(16, 185, 129, 228),
            active_border=(110, 231, 183, 215),
            ring_active=(167, 243, 208, 255),
            command=lambda: self._switch_agent("fangyulong"),
        )

        # ---------- Row 3: 3-Mode Segmented Glass Bar ----------
        self.mode_btns: dict[str, CanvasPill] = {}
        mode_specs = [
            ("smart", 14, 178, "🧠 智能分流(快聊+Agent)"),
            ("background", 198, 148, "🛡️ 纯后台无打扰"),
            ("agent", 352, 154, "🖥️ 全程直连Agent"),
        ]
        for mkey, mx, mw, mlabel in mode_specs:
            self.mode_btns[mkey] = CanvasPill(
                self.canvas,
                mx,
                194,
                mw,
                28,
                text=mlabel,
                command=lambda k=mkey: self._set_route_mode(k),
                radius=10,
                fill=(26, 31, 58, 188),
                border=(130, 140, 200, 66),
                fg="#CBD5E1",
                font=("Microsoft YaHei UI", 8),
                top_highlight=14,
            )

        # ---------- Row 3.5: Lock Agent Switch & Long-Talk Pace Bar ----------
        self.lock_agent_btn = CanvasPill(
            self.canvas,
            14,
            229,
            244,
            28,
            text="",
            command=self._toggle_lock_agent,
            radius=10,
            fill=(26, 31, 58, 195),
            hover_fill=(44, 52, 92, 232),
            border=(130, 140, 200, 80),
            fg="#CBD5E1",
            font=("Microsoft YaHei UI", 8, "bold"),
            top_highlight=16,
        )
        self.talk_pace_btn = CanvasPill(
            self.canvas,
            264,
            229,
            242,
            28,
            text="",
            command=self._cycle_talk_pace,
            radius=10,
            fill=(15, 76, 92, 224),
            hover_fill=(20, 102, 122, 244),
            border=(103, 232, 249, 130),
            fg="#E0F2FE",
            font=("Microsoft YaHei UI", 8, "bold"),
            top_highlight=16,
        )

        # ---------- Row 4: Glowing Hero Talk CTA + Mute + Test ----------
        self.talk_btn = CanvasPill(
            self.canvas,
            14,
            266,
            344,
            38,
            text="🎤 喊「哈基米/机器猫 · 大肥鱼/八股鱼 · 白龙娘/GPT」",
            command=self.toggle_recording,
            radius=13,
            fill=(79, 70, 229, 240),
            hover_fill=(99, 102, 241, 250),
            grad_to=(147, 51, 234, 240),
            hover_grad_to=(168, 85, 247, 250),
            border=(216, 180, 254, 175),
            fg="#FFFFFF",
            font=("Microsoft YaHei UI", 9, "bold"),
            top_highlight=34,
        )
        self.mute_btn = CanvasPill(
            self.canvas,
            366,
            266,
            66,
            38,
            text="🔇 闭嘴",
            command=self._stop_tts_now,
            radius=12,
            fill=(30, 35, 64, 204),
            hover_fill=(54, 42, 74, 232),
            border=(150, 155, 215, 78),
            fg="#E2E8F0",
            font=("Microsoft YaHei UI", 8, "bold"),
            top_highlight=16,
        )
        self.test_btn = CanvasPill(
            self.canvas,
            440,
            266,
            66,
            38,
            text="🔊 试音",
            command=self._test_current_speaker,
            radius=12,
            fill=(30, 35, 64, 204),
            hover_fill=(44, 58, 102, 232),
            border=(125, 211, 252, 92),
            fg="#E0F2FE",
            font=("Microsoft YaHei UI", 8, "bold"),
            top_highlight=16,
        )

        # ---------- Row 5: Glowing Live Audio Level Bar & Preview Line ----------
        self._meter_x, self._meter_y, self._meter_w, self._meter_h = 16, 311, 488, 6
        self._meter_track_img = ImageTk.PhotoImage(
            render_rounded_rect(self._meter_w, self._meter_h, 3, fill=(18, 22, 42, 200), border=(110, 120, 175, 55), top_highlight=0, scale=2)
        )
        self.canvas.create_image(self._meter_x, self._meter_y, image=self._meter_track_img, anchor="nw")
        self.meter_bar = self.canvas.create_rectangle(
            self._meter_x + 1, self._meter_y + 1, self._meter_x + 1, self._meter_y + self._meter_h - 1, fill="#34D399", width=0
        )

        self._preview_txt_item = self.canvas.create_text(
            18,
            331,
            text="智能分流：日常聊天~2秒极速后台答，要干活自动直连桌面 Agent！",
            fill="#C7D2FE",
            font=("Microsoft YaHei UI", 8),
            anchor="w",
        )

        # ---------- Glass Card 1 (y=346..426): Voice + 2890 + Language & Mic + Speakers ----------
        self.canvas.create_text(24, 368, text="音色", fill="#A5B4FC", font=("Microsoft YaHei UI", 8, "bold"), anchor="w")
        self.voice_var = tk.StringVar()
        self.voice_dd = GlassDropdown(
            self.root,
            self.canvas,
            56,
            354,
            180,
            28,
            options=[lbl for lbl, _ in VOICE_CHOICES],
            initial="",
            on_select=self._on_voice_selected_val,
            max_chars=14,
            popup_width=216,
        )

        self.vits_btn = CanvasPill(
            self.canvas,
            242,
            354,
            64,
            28,
            text="🎭2890",
            command=self.open_vits2890_picker,
            radius=9,
            fill=(67, 56, 202, 222),
            hover_fill=(99, 102, 241, 245),
            grad_to=(124, 58, 237, 222),
            border=(196, 181, 253, 155),
            fg="#FFFFFF",
            font=("Microsoft YaHei UI", 8, "bold"),
            top_highlight=24,
        )

        self.canvas.create_text(314, 368, text="语种", fill="#7DD3FC", font=("Microsoft YaHei UI", 8, "bold"), anchor="w")
        self.lang_var = tk.StringVar()
        self.lang_dd = GlassDropdown(
            self.root,
            self.canvas,
            346,
            354,
            150,
            28,
            options=[lbl for lbl, _ in DUB_LANG_CHOICES],
            initial="",
            on_select=self._on_lang_selected_val,
            max_chars=14,
            popup_width=158,
        )

        # Row B inside Glass Card 1: Mic + Refresh + Clickable Speaker Toggle
        self.canvas.create_text(24, 404, text="麦克", fill="#A5B4FC", font=("Microsoft YaHei UI", 8, "bold"), anchor="w")
        self.mic_var = tk.StringVar(value=self.mic_name)
        self.mic_dd = GlassDropdown(
            self.root,
            self.canvas,
            56,
            390,
            280,
            28,
            options=[name for _, name in self.mic_list],
            initial=self.mic_name,
            on_select=self._on_mic_selected_val,
            max_chars=24,
            popup_width=292,
        )
        self.refresh_btn = CanvasPill(
            self.canvas,
            342,
            390,
            28,
            28,
            text="🔄",
            command=self._refresh_devices,
            radius=8,
            fill=(24, 30, 56, 205),
            hover_fill=(44, 54, 96, 232),
            border=(148, 152, 224, 85),
            fg="#E2E8F0",
            font=("Microsoft YaHei UI", 8),
            top_highlight=12,
        )
        self.spk_lbl = CanvasPill(
            self.canvas,
            376,
            390,
            120,
            28,
            text=self._speaker_badge_text(),
            command=self._cycle_hakimi_speaker,
            radius=8,
            fill=(20, 38, 48, 205),
            hover_fill=(28, 62, 76, 235),
            border=(110, 231, 183, 108),
            fg="#A7F3D0",
            font=("Microsoft YaHei UI", 8, "bold"),
            top_highlight=14,
        )

        # ---------- Glass Card 2 (y=434..502): Toggles, Volume & Voiceprint Shield ----------
        self.wake_enabled_var = tk.BooleanVar(value=bool(self.state.get("wake_word_enabled", True)))
        self.tts_enabled_var = tk.BooleanVar(value=bool(self.state.get("enabled", True)))
        self.dsh_s6_tts_var = tk.BooleanVar(value=bool(self.state.get("dsh_s6_tts", True)))
        self.auto_send_var = tk.BooleanVar(value=bool(self.state.get("auto_send", True)))
        vp_default = bool(self.state.get("voiceprint_enabled", False)) and self.voiceprint.has_profile()
        self.vp_enabled_var = tk.BooleanVar(value=vp_default)

        self.wake_chip = GlassToggleChip(self.canvas, 24, 441, 88, 24, "三词唤醒", self.wake_enabled_var, self._on_wake_toggle)
        self.hakimi_tts_chip = GlassToggleChip(
            self.canvas, 118, 441, 88, 24, f"{self._hakimi_spk_name()}朗读", self.tts_enabled_var, self._save_opts
        )
        self.s6_tts_chip = GlassToggleChip(self.canvas, 212, 441, 82, 24, "S6朗读", self.dsh_s6_tts_var, self._save_opts)
        self.vp_chip = GlassToggleChip(self.canvas, 300, 441, 100, 24, "声纹白名单", self.vp_enabled_var, self._on_vp_toggle)

        self.vp_thresh_btn = CanvasPill(
            self.canvas,
            406,
            441,
            90,
            24,
            text=self._vp_thresh_label(),
            command=self._cycle_vp_threshold,
            radius=9,
            fill=(28, 33, 62, 195),
            hover_fill=(46, 52, 94, 225),
            border=(148, 152, 224, 80),
            fg="#CBD5E1",
            font=("Microsoft YaHei UI", 7, "bold"),
            top_highlight=12,
        )

        # Row B inside Glass Card 2: Volume controls + Voiceprint Manage Button
        self.canvas.create_text(24, 484, text="🔊 音量", fill="#FDE68A", font=("Microsoft YaHei UI", 8, "bold"), anchor="w")
        self.vol_down_btn = CanvasPill(
            self.canvas,
            74,
            472,
            24,
            24,
            text="−",
            command=lambda: self._adjust_volume(-0.15),
            radius=8,
            fill=(28, 34, 62, 205),
            hover_fill=(52, 60, 102, 232),
            border=(165, 160, 255, 80),
            fg="#F8FAFC",
            font=("Microsoft YaHei UI", 9, "bold"),
            top_highlight=12,
        )
        self._vol_txt_item = self.canvas.create_text(
            122,
            484,
            text=f"{int(round(self.volume_scale * 100))}%",
            fill="#FDE68A",
            font=("Microsoft YaHei UI", 8, "bold"),
            anchor="center",
        )
        self.vol_up_btn = CanvasPill(
            self.canvas,
            146,
            472,
            24,
            24,
            text="+",
            command=lambda: self._adjust_volume(0.15),
            radius=8,
            fill=(28, 34, 62, 205),
            hover_fill=(52, 60, 102, 232),
            border=(165, 160, 255, 80),
            fg="#F8FAFC",
            font=("Microsoft YaHei UI", 9, "bold"),
            top_highlight=12,
        )

        self.asr_mode_btn = CanvasPill(
            self.canvas,
            180,
            471,
            190,
            25,
            text="",
            command=self._toggle_asr_mode,
            radius=9,
            fill=(30, 58, 138, 224),
            hover_fill=(37, 99, 235, 245),
            border=(147, 197, 253, 150),
            fg="#EFF6FF",
            font=("Microsoft YaHei UI", 8, "bold"),
            top_highlight=16,
        )

        self.vp_enroll_btn = CanvasPill(
            self.canvas,
            378,
            471,
            118,
            25,
            text="",
            command=lambda: self.open_voiceprint_dialog(auto_speak_guide=False),
            radius=9,
            fill=(6, 95, 70, 224),
            hover_fill=(16, 125, 92, 245),
            border=(110, 231, 183, 145),
            fg="#ECFDF5",
            font=("Microsoft YaHei UI", 8, "bold"),
            top_highlight=18,
        )

        self._refresh_agent_pills()
        self._refresh_mode_buttons()
        self._refresh_lock_ui()
        self._refresh_pace_ui()
        self._refresh_asr_mode_ui()
        self._sync_voice_dropdown()
        self._sync_lang_dropdown()
        self._refresh_volume_label()
        self._refresh_vp_ui()

    def _set_preview(self, text: str, color: str = "#C7D2FE") -> None:
        if hasattr(self, "canvas") and hasattr(self, "_preview_txt_item"):
            disp = text if len(text) <= 44 else text[:43] + "…"
            self.canvas.itemconfig(self._preview_txt_item, text=disp, fill=color)

    def _short_voice_label(self, raw_voice: str) -> str:
        code = resolve_voice(raw_voice)
        for lbl, c in VOICE_CHOICES:
            if c == code:
                clean = lbl.replace("🎭 ", "").replace("✨ ", "").split(" (")[0].strip()
                return clean[:10]
        sid = parse_vits2890_speaker(code)
        if sid is not None:
            return get_vits2890_speaker_name(sid).split("（")[0][:10]
        return code

    def _short_lang_label(self, lang_code: str) -> str:
        short_map = {"ja": "日配", "zh": "中文", "en": "英配", "ko": "韩配", "auto": "自动"}
        return short_map.get(lang_code, lang_code)

    def _agent_raw_voice(self, agent: str | None = None) -> str:
        a = agent or self.active_agent
        if a == "dafeiyu":
            return str(self.state.get("dsh_voice", "claire"))
        if a == "fangyulong":
            return str(self.state.get("codex_voice", "vits2890:10031"))
        return str(self.state.get("voice", "bella"))

    def _agent_display_with_spk(self, agent: str | None = None) -> str:
        a = agent or self.active_agent
        if a == "dafeiyu":
            return "大肥鱼(S6)"
        if a == "fangyulong":
            return f"白龙娘({self._codex_spk_name()})"
        return f"哈基米({self._hakimi_spk_name()})"

    def _agent_card_subtitle(self, agent: str) -> str:
        raw_v = self._agent_raw_voice(agent)
        v_short = self._short_voice_label(raw_v).split("·")[0].split("/")[0].strip()[:5]
        l_short = self._short_lang_label(self._agent_dub_lang(agent))
        return f"{v_short} · {l_short}"

    def _refresh_agent_subtitles(self) -> None:
        if hasattr(self, "hakimi_card"):
            self.hakimi_card.set_labels(
                title=f"哈基米·{self._hakimi_spk_name()}",
                subtitle=self._agent_card_subtitle("hakimi"),
            )
        if hasattr(self, "fish_card"):
            self.fish_card.set_labels(
                title="大肥鱼·S6",
                subtitle=self._agent_card_subtitle("dafeiyu"),
            )
        if hasattr(self, "dragon_card"):
            self.dragon_card.set_labels(
                title="白龙娘·Codex",
                subtitle=self._agent_card_subtitle("fangyulong"),
            )

    def _codex_spk_name(self):
        return self.state.get("codex_device_keyword") or "IN糖"

    def _speaker_for(self, agent):
        if agent == "fangyulong":
            return self._codex_spk_name()
        if agent == "dafeiyu":
            return self.state.get("dsh_device_keyword", "S6")
        return self._hakimi_spk_name()

    def _hakimi_spk_name(self) -> str:
        return str(self.state.get("device_keyword", "小爱") or "小爱").strip()

    def _speaker_badge_text(self) -> str:
        kw = self._hakimi_spk_name()
        t1 = f"{kw}✓" if self.intang_id is not None else f"{kw}✕"
        t2 = "S6✓" if self.s6_id is not None else "S6✕"
        return f"🔊 {t1} · {t2}"

    def _cycle_hakimi_speaker(self) -> None:
        cur = self._hakimi_spk_name()
        nxt = "IN糖" if cur == "小爱" else "小爱"
        self.state["device_keyword"] = nxt
        save_state(self.state)
        self.intang_id, dev_name = find_output_device(nxt)
        self._refresh_agent_subtitles()
        self.hakimi_tts_chip.set_label(f"{nxt}朗读")
        self.spk_lbl.set_text(self._speaker_badge_text())
        if self.intang_id is not None:
            self._set_status(f"🔊 哈基米输出已切到 {nxt} ({dev_name[:12]})", "#4ADE80")
        else:
            self._set_status(f"⚠️ 未检测到音箱: {nxt}", "#FDE68A")

    def _set_talk_btn_state(self, state: str, text: str | None = None) -> None:
        if not hasattr(self, "talk_btn"):
            return
        if state == "recording":
            self.talk_btn.set_style(
                fill=(225, 29, 72, 245),
                hover_fill=(244, 63, 94, 255),
                grad_to=(234, 88, 12, 245),
                hover_grad_to=(249, 115, 22, 255),
                border=(253, 164, 175, 200),
                fg="#FFFFFF",
                text=text or "⏹️ 正在录音... (再按发送)",
            )
            self._set_rim_state("recording")
        elif state == "busy":
            self.talk_btn.set_style(
                fill=(55, 65, 81, 225),
                hover_fill=(75, 85, 99, 235),
                grad_to=None,
                border=(156, 163, 175, 115),
                fg="#E5E7EB",
                text=text or "⚡ 极速识别中...",
            )
        else:
            cur_name = AGENT_NAMES.get(self.active_agent, "哈基米")
            if self.lock_agent:
                idle_txt = f"🔒 已锁{cur_name} · 直接畅聊 (Ctrl+·手动)"
            else:
                idle_txt = "🎤 喊「哈基米/机器猫 · 大肥鱼/八股鱼 · 白龙娘/GPT」"
            if self.active_agent == "dafeiyu":
                self.talk_btn.set_style(
                    fill=(2, 132, 199, 240),
                    hover_fill=(14, 165, 233, 250),
                    grad_to=(37, 99, 235, 240),
                    hover_grad_to=(59, 130, 246, 250),
                    border=(125, 211, 252, 185),
                    fg="#FFFFFF",
                    text=text or idle_txt,
                )
            elif self.active_agent == "fangyulong":
                self.talk_btn.set_style(
                    fill=(5, 122, 85, 240),
                    hover_fill=(16, 185, 129, 250),
                    grad_to=(13, 148, 136, 240),
                    hover_grad_to=(20, 184, 166, 250),
                    border=(110, 231, 183, 185),
                    fg="#FFFFFF",
                    text=text or idle_txt,
                )
            else:
                self.talk_btn.set_style(
                    fill=(79, 70, 229, 240),
                    hover_fill=(99, 102, 241, 250),
                    grad_to=(147, 51, 234, 240),
                    hover_grad_to=(168, 85, 247, 250),
                    border=(216, 180, 254, 185),
                    fg="#FFFFFF",
                    text=text or idle_txt,
                )

    def _refresh_agent_pills(self) -> None:
        self.hakimi_card.set_active(self.active_agent == "hakimi")
        self.fish_card.set_active(self.active_agent == "dafeiyu")
        if hasattr(self, "dragon_card"):
            self.dragon_card.set_active(self.active_agent == "fangyulong")
        self._refresh_lock_ui()
        if not self.recording and not self.transcribing:
            self._set_talk_btn_state("idle")

    def _pace_preset(self) -> tuple[str, str, int, int, float]:
        return TALK_PACE_MAP.get(self.talk_pace, TALK_PACE_MAP["long"])

    def _get_vad_params(self) -> tuple[int, int]:
        _, _, sil_chunks, max_chunks, _ = self._pace_preset()
        return sil_chunks, max_chunks

    def _refresh_lock_ui(self) -> None:
        if not hasattr(self, "lock_agent_btn"):
            return
        cur_name = AGENT_NAMES.get(self.active_agent, "哈基米")
        if self.lock_agent:
            if self.active_agent == "dafeiyu":
                self.lock_agent_btn.set_style(
                    fill=(2, 132, 199, 238),
                    hover_fill=(14, 165, 233, 250),
                    grad_to=(6, 182, 212, 232),
                    hover_grad_to=(34, 211, 238, 248),
                    border=(165, 243, 252, 210),
                    fg="#FFFFFF",
                    text=f"🔒 已锁{cur_name} · 提别人不切",
                )
            elif self.active_agent == "fangyulong":
                self.lock_agent_btn.set_style(
                    fill=(5, 122, 85, 238),
                    hover_fill=(16, 185, 129, 250),
                    grad_to=(13, 148, 136, 232),
                    hover_grad_to=(20, 184, 166, 248),
                    border=(167, 243, 208, 210),
                    fg="#FFFFFF",
                    text=f"🔒 已锁{cur_name} · 提别人不切",
                )
            else:
                self.lock_agent_btn.set_style(
                    fill=(124, 58, 237, 238),
                    hover_fill=(139, 92, 246, 250),
                    grad_to=(192, 38, 211, 232),
                    hover_grad_to=(217, 70, 239, 248),
                    border=(233, 213, 255, 210),
                    fg="#FFFFFF",
                    text=f"🔒 已锁{cur_name} · 提别人不切",
                )
        else:
            self.lock_agent_btn.set_style(
                fill=(26, 31, 58, 195),
                hover_fill=(44, 52, 92, 232),
                grad_to=None,
                border=(130, 140, 200, 82),
                fg="#CBD5E1",
                text=f"🔓 喊名自动切 · 点此锁定{cur_name}",
            )

    def _refresh_pace_ui(self) -> None:
        if not hasattr(self, "talk_pace_btn"):
            return
        key, lbl, _, _, _ = self._pace_preset()
        if key == "marathon":
            self.talk_pace_btn.set_style(
                fill=(180, 83, 9, 232),
                hover_fill=(217, 119, 6, 245),
                grad_to=(217, 119, 6, 228),
                border=(253, 230, 138, 185),
                fg="#FFFBEB",
                text=f"⏱️ {lbl}",
            )
        elif key == "long":
            self.talk_pace_btn.set_style(
                fill=(6, 95, 70, 228),
                hover_fill=(16, 125, 92, 245),
                grad_to=(13, 148, 136, 225),
                border=(110, 231, 183, 165),
                fg="#ECFDF5",
                text=f"⏱️ {lbl}",
            )
        else:
            self.talk_pace_btn.set_style(
                fill=(26, 31, 58, 195),
                hover_fill=(44, 52, 92, 232),
                grad_to=None,
                border=(130, 140, 200, 82),
                fg="#CBD5E1",
                text=f"⏱️ {lbl}",
            )

    def _toggle_lock_agent(self) -> None:
        self.lock_agent = not self.lock_agent
        self._save_opts()
        self._refresh_lock_ui()
        if not self.recording and not self.transcribing:
            self._set_talk_btn_state("idle")
        cur_name = AGENT_NAMES.get(self.active_agent, "哈基米")
        color_map = {"hakimi": "#E9D5FF", "dafeiyu": "#7DD3FC", "fangyulong": "#6EE7B7"}
        if self.lock_agent:
            self._extend_active_window()
            self._set_rim_state(self.active_agent)
            self._set_status(f"🔒 已锁{cur_name} · 持续聆听", color_map.get(self.active_agent, "#E9D5FF"))
            self._set_preview(f"🔒 已锁定{cur_name}：随便提其他伙伴也不会切换，且持续听你讲！", "#E9D5FF")
        else:
            self._set_status("🔓 已解锁 · 喊名自动切", "#CBD5E1")
            self._set_preview("🔓 已恢复自动切换：喊「哈基米 / 大肥鱼 / 白龙娘」即可切换对象", "#94A3B8")

    def _cycle_talk_pace(self) -> None:
        keys = [p[0] for p in TALK_PACE_PRESETS]
        idx = keys.index(self.talk_pace) if self.talk_pace in keys else 1
        self.talk_pace = keys[(idx + 1) % len(keys)]
        _, lbl, sil_c, max_c, win_s = self._pace_preset()
        self.active_window_sec = float(win_s)
        if self._is_active_chat_window() or self.lock_agent:
            self._extend_active_window()
        self._save_opts()
        self._refresh_pace_ui()
        self._set_status(f"⏱️ {lbl}", "#6EE7B7")
        self._set_preview(
            f"⏱️ 已切为【{lbl}】：停顿 {sil_c/10:.1f}s 才断句，单次最长 {max_c//10}s，保持对话 {int(win_s)}s",
            "#A7F3D0",
        )

    def _refresh_asr_mode_ui(self) -> None:
        if not hasattr(self, "asr_mode_btn"):
            return
        if self.asr_mode == "hq":
            self.asr_mode_btn.set_style(
                fill=(30, 64, 175, 228),
                hover_fill=(37, 99, 235, 246),
                grad_to=(79, 70, 229, 225),
                border=(147, 197, 253, 165),
                fg="#EFF6FF",
                text="🎯 高精识别 (Qwen3+校对)",
            )
        else:
            self.asr_mode_btn.set_style(
                fill=(26, 31, 58, 195),
                hover_fill=(44, 52, 92, 232),
                grad_to=None,
                border=(130, 140, 200, 82),
                fg="#CBD5E1",
                text="⚡ 本地极速 (SenseVoice)",
            )

    def _toggle_asr_mode(self) -> None:
        self.asr_mode = "local" if self.asr_mode == "hq" else "hq"
        self._save_opts()
        self._refresh_asr_mode_ui()
        if self.asr_mode == "hq":
            self._set_status("🎯 已开高精识别+校对", "#93C5FD")
            self._set_preview("🎯 高精识别已开启：先本地声纹验证，再走 Qwen3-ASR 1.7B + 词库校对！", "#BFDBFE")
        else:
            self._set_status("⚡ 已切纯本地识别", "#CBD5E1")
            self._set_preview("⚡ 已切回纯本地 SenseVoice 识别（保留本地热词替换）", "#94A3B8")

    def _on_speech_activity(self, elapsed_sec: float | None) -> None:
        if elapsed_sec is None:
            self._user_speaking = False
            if not self.recording:
                set_user_speaking_flag(False)
            return
        self._user_speaking = True
        set_user_speaking_flag(True)
        if self._is_active_chat_window() or self.lock_agent:
            self._extend_active_window()
            sec_i = max(1, int(elapsed_sec))
            who = AGENT_NAMES.get(self.active_agent, "哈基米")
            color = {"dafeiyu": "#38BDF8", "fangyulong": "#34D399"}.get(self.active_agent, "#DDD6FE")
            self.root.after(0, lambda w=who, s=sec_i, c=color: self._set_status(f"🎙️ {w}听你讲 ({s}s)", c))

    def _refresh_mode_buttons(self) -> None:
        active_styles = {
            "smart": ((5, 150, 105, 232), (16, 185, 129, 232), (110, 231, 183, 175)),
            "background": ((99, 102, 241, 232), (139, 92, 246, 232), (196, 181, 253, 175)),
            "agent": ((217, 119, 6, 232), (245, 158, 11, 232), (253, 230, 138, 175)),
        }
        for key, btn in self.mode_btns.items():
            if key == self.route_mode:
                c1, c2, bd = active_styles[key]
                btn.set_style(fill=c1, grad_to=c2, border=bd, fg="#FFFFFF")
            else:
                btn.set_style(
                    fill=(24, 29, 54, 188),
                    hover_fill=(38, 44, 80, 218),
                    grad_to=None,
                    border=(125, 132, 188, 66),
                    fg="#94A3B8",
                )

    def _sync_voice_dropdown(self) -> None:
        raw_v = self._agent_raw_voice(self.active_agent)
        code = resolve_voice(raw_v)
        disp = VOICE_CHOICES[0][0]
        matched = False
        for lbl, c in VOICE_CHOICES:
            if c == code:
                disp = lbl
                matched = True
                break
        if not matched:
            sid = parse_vits2890_speaker(code)
            if sid is not None:
                spk = get_vits2890_speaker_name(sid)
                short_spk = spk.split("（")[0][:10]
                disp = f"🎭 #{sid} {short_spk}"
        self.voice_var.set(disp)
        if hasattr(self, "voice_dd"):
            self.voice_dd.set(disp)
        self._refresh_agent_subtitles()

    def _apply_voice_code(self, code: str, agent: str | None = None, refresh_acks: bool = True) -> None:
        target_agent = agent or self.active_agent
        norm_code = resolve_voice(code)
        if target_agent == "dafeiyu":
            self.state["dsh_voice"] = norm_code
        elif target_agent == "fangyulong":
            self.state["codex_voice"] = norm_code
        else:
            self.state["voice"] = norm_code
        save_state(self.state)
        self.root.after(0, self._sync_voice_dropdown)
        who = self._agent_display_with_spk(target_agent)
        sid = parse_vits2890_speaker(norm_code)
        disp = f"#{sid} {get_vits2890_speaker_name(sid).split('（')[0]}" if sid is not None else norm_code
        self.root.after(0, lambda: self._set_status(f"🎵 {who}音色已设为 {disp}", "#7DD3FC"))
        if refresh_acks:
            threading.Thread(
                target=self._rebuild_ack_wavs,
                args=(target_agent, norm_code),
                daemon=True,
            ).start()

    def _agent_dub_lang(self, agent: str | None = None) -> str:
        a = agent or self.active_agent
        return resolve_dub_lang(self.state, is_s6=(a == "dafeiyu"), agent=a)

    def _sync_lang_dropdown(self) -> None:
        if not hasattr(self, "lang_var"):
            return
        code = self._agent_dub_lang(self.active_agent)
        disp = DUB_LANG_CHOICES[0][0]
        for lbl, c in DUB_LANG_CHOICES:
            if c == code:
                disp = lbl
                break
        self.lang_var.set(disp)
        if hasattr(self, "lang_dd"):
            self.lang_dd.set(disp)
        self._refresh_agent_subtitles()

    def _apply_dub_lang(self, lang_code: str, agent: str | None = None, refresh_acks: bool = True) -> None:
        target_agent = agent or self.active_agent
        code = lang_code if lang_code in ("ja", "zh", "en", "ko", "auto") else "ja"
        if target_agent == "dafeiyu":
            self.state["dsh_dub_lang"] = code
            self.state["dsh_vits2890_ja_dub"] = (code == "ja")
        elif target_agent == "fangyulong":
            self.state["codex_dub_lang"] = code
            self.state["codex_vits2890_ja_dub"] = (code == "ja")
        else:
            self.state["dub_lang"] = code
            self.state["vits2890_ja_dub"] = (code == "ja")
        save_state(self.state)
        self.root.after(0, self._sync_lang_dropdown)
        who = self._agent_display_with_spk(target_agent)
        lbl_disp = next((l for l, c in DUB_LANG_CHOICES if c == code), code)
        self.root.after(0, lambda: self._set_status(f"🌐 {who}语种已切为 {lbl_disp}", "#38BDF8"))
        if refresh_acks:
            cur_v = self._agent_raw_voice(target_agent)
            threading.Thread(target=self._rebuild_ack_wavs, args=(target_agent, resolve_voice(cur_v)), daemon=True).start()

    def _on_lang_selected_val(self, chosen_lbl: str) -> None:
        self.lang_var.set(chosen_lbl)
        for lbl, code in DUB_LANG_CHOICES:
            if lbl == chosen_lbl:
                self._apply_dub_lang(code, agent=self.active_agent, refresh_acks=True)
                break

    def _on_voice_selected_val(self, chosen_lbl: str) -> None:
        self.voice_var.set(chosen_lbl)
        for lbl, code in VOICE_CHOICES:
            if lbl == chosen_lbl:
                self._apply_voice_code(code, agent=self.active_agent, refresh_acks=True)
                break

    def _rebuild_ack_wavs(self, agent: str, voice_code: str) -> None:
        """Regenerate cached wake/agent ack WAVs asynchronously so instant responses match the new voice & language."""
        try:
            if agent == "dafeiyu":
                pairs = [(FISH_ACK_WAV, "大肥鱼在呢，你说！"), (FISH_AGENT_ACK_WAV, "收到，转给大肥鱼代理去干活！")]
            elif agent == "fangyulong":
                pairs = [(DRAGON_ACK_WAV, "白龙娘在呢，请讲！"), (DRAGON_AGENT_ACK_WAV, "收到，白龙娘马上动手处理！")]
            else:
                pairs = [(WAKE_ACK_WAV, "在呢，你说！"), (HAKIMI_AGENT_ACK_WAV, "好嘞，直接交给桌面代理动手处理！")]
            dub_lang = self._agent_dub_lang(agent)
            for wav_p, txt in pairs:
                tmp_p = wav_p.with_suffix(".tmp.wav")
                r = subprocess.run(
                    [
                        str(PYTHONW),
                        str(SPEAK_PY),
                        "--voice",
                        voice_code,
                        "--text",
                        txt,
                        "--save-wav",
                        str(tmp_p),
                        "--dub-lang",
                        dub_lang,
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=35,
                    creationflags=0x08000000,
                )
                if r.returncode == 0 and tmp_p.exists() and tmp_p.stat().st_size > 1000:
                    tmp_p.replace(wav_p)
        except Exception as e:
            log(f"_rebuild_ack_wavs error: {e}")

    def open_vits2890_picker(self) -> None:
        """Open searchable 2890-character Voistock anime voice pack picker & live audition dialog."""
        if self._vits_picker_win is not None and self._vits_picker_win.winfo_exists():
            self._vits_picker_win.lift()
            self._vits_picker_win.focus_force()
            return

        win = tk.Toplevel(self.root)
        self._vits_picker_win = win
        who = self._agent_display_with_spk(self.active_agent)
        win.title(f"🎭 2890人角色语音包 · 为 {who} 选音色")
        tcfg = THEMES.get(self.ui_theme, THEMES["starlight"])
        dlg_bg = tcfg["dialog_bg"]
        dlg_surf = tcfg["dialog_surface"]
        win.configure(bg=dlg_bg)
        win.attributes("-topmost", True)
        win.geometry("570x585")
        win.resizable(True, True)

        body = tk.Frame(win, bg=dlg_bg, padx=14, pady=12)
        body.pack(fill="both", expand=True)

        tk.Label(
            body,
            text="✨ 搜索 292位 44K超清中文(芙宁娜/流萤/纳西妲/胡桃/派蒙/三月七/银狼/卡芙卡) + 2890动漫角色(东海帝王/曼波/雷姆/阿尼亚)",
            bg=dlg_bg,
            fg="#A5B4FC",
            font=("Microsoft YaHei UI", 8),
            wraplength=536,
            justify="left",
        ).pack(anchor="w", pady=(0, 6))

        search_row = tk.Frame(body, bg=dlg_bg)
        search_row.pack(fill="x", pady=(0, 6))
        search_var = tk.StringVar()
        search_entry = tk.Entry(
            search_row,
            textvariable=search_var,
            bg=dlg_surf,
            fg="#F1F5F9",
            insertbackground="#C4B5FD",
            relief="flat",
            highlightthickness=1,
            highlightbackground=tcfg["dialog_border"],
            highlightcolor="#8B5CF6",
            font=("Microsoft YaHei UI", 9),
        )
        search_entry.pack(side="left", fill="x", expand=True, ipady=5)

        count_lbl = tk.Label(
            search_row,
            text="",
            bg=dlg_bg,
            fg="#7DD3FC",
            font=("Microsoft YaHei UI", 8, "bold"),
            width=12,
            anchor="e",
        )
        count_lbl.pack(side="right", padx=(6, 0))

        list_frame = tk.Frame(body, bg=dlg_surf, highlightbackground=tcfg["dialog_border"], highlightthickness=1)
        list_frame.pack(fill="both", expand=True, pady=(0, 8))
        scrollbar = tk.Scrollbar(list_frame)
        scrollbar.pack(side="right", fill="y")
        listbox = tk.Listbox(
            list_frame,
            yscrollcommand=scrollbar.set,
            bg=dlg_surf,
            fg="#E2E8F0",
            selectbackground="#6D28D9",
            selectforeground="#FFFFFF",
            bd=0,
            highlightthickness=0,
            font=("Microsoft YaHei UI", 9),
        )
        listbox.pack(side="left", fill="both", expand=True)
        scrollbar.config(command=listbox.yview)

        lang_row = tk.Frame(body, bg=dlg_bg)
        lang_row.pack(fill="x", pady=(0, 6))
        tk.Label(lang_row, text="试听语言:", bg=dlg_bg, fg="#A5B4FC", font=("Microsoft YaHei UI", 8, "bold")).pack(side="left")

        SAMPLE_PRESETS = {
            "ja": "こんにちは、ハキミです！この声はどうですか？これからもよろしくお願いしますね！",
            "zh": "你好呀，我是哈基米，用这个声音陪你聊天怎么样？",
            "en": "Hello! I am Hakimi, your voice assistant. How do you like this voice?",
            "ko": "안녕하세요, 하키미입니다! 이 목소리 어때요? 앞으로도 잘 부탁해요!",
        }
        SAMPLE_SUBTITLES = {
            "ja": "中文字幕：你好呀，我是哈基米！这个声音怎么样？今后也请多多关照哦！",
            "zh": "提示：带「✨ 44K超清」标记的 292 位原神/星铁角色均为 44.1kHz 录音棚级超清中配！",
            "en": "中文字幕：你好！我是哈基米，你的语音助手。你喜欢这个声音吗？",
            "ko": "中文字幕：你好呀，我是哈基米！这个声音怎么样？今后也请多多关照哦！",
        }
        cur_agent_lang = self._agent_dub_lang(self.active_agent)
        init_sample_lang = cur_agent_lang if cur_agent_lang in SAMPLE_PRESETS else "ja"
        sample_var = tk.StringVar(value=SAMPLE_PRESETS[init_sample_lang])
        sample_lang_state = {"code": init_sample_lang}
        lang_btns: dict[str, tk.Button] = {}

        def set_sample_lang(lang_code: str) -> None:
            sample_lang_state["code"] = lang_code
            sample_var.set(SAMPLE_PRESETS[lang_code])
            subtitle_lbl.configure(text=SAMPLE_SUBTITLES[lang_code])
            for k, b in lang_btns.items():
                if k == lang_code:
                    b.configure(bg="#6D28D9", fg="#FFFFFF")
                else:
                    b.configure(bg=dlg_surf, fg="#94A3B8")

        for lcode, llabel in [("ja", "🇯🇵 日语"), ("zh", "🇨🇳 中文"), ("en", "🇺🇸 英语"), ("ko", "🇰🇷 韩语")]:
            b = tk.Button(
                lang_row,
                text=llabel,
                command=lambda lc=lcode: set_sample_lang(lc),
                bg="#6D28D9" if lcode == init_sample_lang else dlg_surf,
                fg="#FFFFFF" if lcode == init_sample_lang else "#94A3B8",
                activebackground="#7C3AED",
                activeforeground="#FFFFFF",
                bd=0,
                font=("Microsoft YaHei UI", 8, "bold" if lcode == init_sample_lang else "normal"),
                cursor="hand2",
                padx=8,
                pady=3,
            )
            b.pack(side="left", padx=(6, 0))
            lang_btns[lcode] = b

        sample_row = tk.Frame(body, bg=dlg_bg)
        sample_row.pack(fill="x", pady=(0, 3))
        tk.Label(sample_row, text="试听台词:", bg=dlg_bg, fg="#A5B4FC", font=("Microsoft YaHei UI", 8, "bold")).pack(side="left")
        tk.Entry(
            sample_row,
            textvariable=sample_var,
            bg=dlg_surf,
            fg="#F1F5F9",
            insertbackground="#C4B5FD",
            relief="flat",
            highlightthickness=1,
            highlightbackground=tcfg["dialog_border"],
            highlightcolor="#8B5CF6",
            font=("Microsoft YaHei UI", 8),
        ).pack(side="left", fill="x", expand=True, padx=(6, 0), ipady=4)

        subtitle_lbl = tk.Label(
            body,
            text=SAMPLE_SUBTITLES[init_sample_lang],
            bg=dlg_bg,
            fg="#7DD3FC",
            font=("Microsoft YaHei UI", 8),
            anchor="w",
        )
        subtitle_lbl.pack(fill="x", pady=(0, 6))

        dub_row = tk.Frame(body, bg=dlg_bg)
        dub_row.pack(fill="x", pady=(0, 5))
        who_txt = (
            "大肥鱼 → S6"
            if self.active_agent == "dafeiyu"
            else (f"白龙娘 → {self._codex_spk_name()}" if self.active_agent == "fangyulong" else f"哈基米 → {self._hakimi_spk_name()}")
        )
        tk.Label(
            dub_row,
            text=f"🎬 对话输出语种 ({who_txt}，屏幕始终显示中文字幕):",
            bg=dlg_bg,
            fg="#F8FAFC",
            font=("Microsoft YaHei UI", 8, "bold"),
        ).pack(side="left")

        picker_lang_var = tk.StringVar(
            value=next((l for l, c in DUB_LANG_CHOICES if c == cur_agent_lang), DUB_LANG_CHOICES[0][0])
        )
        picker_lang_cb = ttk.Combobox(
            dub_row,
            textvariable=picker_lang_var,
            values=[l for l, _ in DUB_LANG_CHOICES],
            state="readonly",
            style="Star.TCombobox",
            width=12,
            font=("Microsoft YaHei UI", 8),
        )
        picker_lang_cb.pack(side="right")

        def on_picker_lang_change(_e=None) -> None:
            chosen = picker_lang_var.get()
            for l, c in DUB_LANG_CHOICES:
                if l == chosen:
                    self._apply_dub_lang(c, agent=self.active_agent, refresh_acks=True)
                    if c in SAMPLE_PRESETS:
                        set_sample_lang(c)
                    status_lbl.configure(text=f"🌐 {who_txt} 对话语种已切为 {l}（屏幕仍显示中文）！", fg="#4ADE80")
                    break

        picker_lang_cb.bind("<<ComboboxSelected>>", on_picker_lang_change)

        spk_hint = self._speaker_for(self.active_agent)
        status_lbl = tk.Label(body, text=f"双击角色或点「🔊 试听音色」即可在 {spk_hint} 试听当前台词！", bg=dlg_bg, fg="#A7F3D0", font=("Microsoft YaHei UI", 8), anchor="w")
        status_lbl.pack(fill="x", pady=(0, 8))

        shown_items: list[tuple[int, str]] = []

        def refresh_list(*_args) -> None:
            nonlocal shown_items
            q = search_var.get().strip()
            shown_items = match_vits2890_local(q, limit=200)
            listbox.delete(0, tk.END)
            for sid, name in shown_items:
                listbox.insert(tk.END, f"[{sid:04d}]  {name}")
            if shown_items:
                listbox.selection_set(0)
            count_lbl.configure(text=f"共 {len(shown_items)} 项" if q else f"精选 {len(shown_items)} 项")

        def get_selected() -> tuple[int, str] | None:
            sel = listbox.curselection()
            if not sel:
                return None
            idx = sel[0]
            if 0 <= idx < len(shown_items):
                return shown_items[idx]
            return None

        def on_audition() -> None:
            item = get_selected()
            if not item:
                return
            sid, name = item
            txt = sample_var.get().strip() or "你好呀，我是哈基米。"
            status_lbl.configure(text=f"🔊 正在试听 [{sid}] {name[:28]}...", fg="#EBCB8B")
            target_agent = self.active_agent

            def _run():
                dev_kw = self._speaker_for(target_agent)
                vol = self._current_volume(target_agent)
                try:
                    subprocess.run(
                        [
                            str(PYTHONW),
                            str(SPEAK_PY),
                            "--force",
                            "--dub-lang",
                            "auto",
                            "--device",
                            dev_kw,
                            "--voice",
                            f"vits2890:{sid}",
                            "--volume",
                            f"{vol:.2f}",
                            "--text",
                            txt,
                        ],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        timeout=35,
                        creationflags=0x08000000,
                    )
                    if win.winfo_exists():
                        win.after(0, lambda: status_lbl.configure(text=f"✅ 试听完成: [{sid}] {name[:32]}", fg="#A3BE8C"))
                except Exception as e:
                    if win.winfo_exists():
                        win.after(0, lambda err=e: status_lbl.configure(text=f"❌ 试听失败: {err}", fg="#BF616A"))

            threading.Thread(target=_run, daemon=True).start()

        def on_apply() -> None:
            item = get_selected()
            if not item:
                return
            sid, name = item
            self._apply_voice_code(f"vits2890:{sid}", agent=self.active_agent, refresh_acks=True)
            status_lbl.configure(text=f"✅ 已设为 {who} 音色：[{sid}] {name[:30]}", fg="#4ADE80")

        btn_row = tk.Frame(body, bg=dlg_bg)
        btn_row.pack(fill="x")
        tk.Button(
            btn_row,
            text="🔊 试听音色",
            command=on_audition,
            bg="#0284C7",
            fg="#FFFFFF",
            activebackground="#0369A1",
            bd=0,
            font=("Microsoft YaHei UI", 9, "bold"),
            cursor="hand2",
            padx=12,
            pady=6,
        ).pack(side="left")
        tk.Button(
            btn_row,
            text=f"✅ 设为{who.split(' ')[0]}语音",
            command=on_apply,
            bg="#7C3AED",
            fg="#FFFFFF",
            activebackground="#6D28D9",
            bd=0,
            font=("Microsoft YaHei UI", 9, "bold"),
            cursor="hand2",
            padx=12,
            pady=6,
        ).pack(side="left", padx=(8, 0))
        tk.Button(
            btn_row,
            text="关闭",
            command=win.destroy,
            bg=dlg_surf,
            fg="#E2E8F0",
            activebackground="#334155",
            bd=0,
            font=("Microsoft YaHei UI", 9),
            cursor="hand2",
            padx=12,
            pady=6,
        ).pack(side="right")

        search_var.trace_add("write", refresh_list)
        listbox.bind("<Double-Button-1>", lambda _e: on_audition())
        refresh_list()
        search_entry.focus_set()

    def _set_route_mode(self, mode: str) -> None:
        self.route_mode = mode
        self.state["route_mode"] = mode
        save_state(self.state)
        self._refresh_mode_buttons()
        hints = {
            "smart": "🧠 智能分流：日常~2秒快聊，要操作自动直连桌面 Agent",
            "background": "🛡️ 纯后台无打扰：绝不切窗、绝不碰剪贴板，游戏/办公零干扰",
            "agent": "🖥️ 全程直连Agent：每句话自动定位输入框直发桌面 Agent",
        }
        self._set_preview(hints[mode], "#E0E7FF")

    def _switch_agent(self, agent: str) -> None:
        self.active_agent = agent
        self.root.after(0, self._refresh_agent_pills)
        self.root.after(0, self._sync_voice_dropdown)
        self.root.after(0, self._sync_lang_dropdown)
        self.root.after(0, self._refresh_volume_label)

    def _current_volume(self, agent: str | None = None) -> float:
        a = agent or self.active_agent
        if a == "dafeiyu":
            return self.dsh_volume_scale
        if a == "fangyulong":
            return self.codex_volume_scale
        return self.volume_scale

    def _refresh_volume_label(self) -> None:
        if hasattr(self, "canvas") and hasattr(self, "_vol_txt_item"):
            self.canvas.itemconfig(self._vol_txt_item, text=f"{int(round(self._current_volume() * 100))}%")

    def _set_volume(self, new_val: float, agent: str | None = None) -> float:
        a = agent or self.active_agent
        clamped = round(max(0.15, min(2.0, float(new_val))), 2)
        if a == "dafeiyu":
            self.dsh_volume_scale = clamped
            self.state["dsh_volume"] = clamped
        elif a == "fangyulong":
            self.codex_volume_scale = clamped
            self.state["codex_volume"] = clamped
        else:
            self.volume_scale = clamped
            self.state["volume"] = clamped
        save_state(self.state)
        self.root.after(0, self._refresh_volume_label)
        who = self._agent_display_with_spk(a)
        self.root.after(0, lambda: self._set_status(f"🔊 {who}音量已设为 {int(round(clamped * 100))}%", "#EBCB8B"))
        return clamped

    def _adjust_volume(self, delta: float, agent: str | None = None) -> float:
        cur = self._current_volume(agent)
        return self._set_volume(cur + delta, agent=agent)

    def _vp_thresh_label(self) -> str:
        best_lbl, best_val = VP_THRESHOLDS[1]
        best_dist = 99.0
        for lbl, val in VP_THRESHOLDS:
            d = abs(self.vp_threshold - val)
            if d < best_dist:
                best_dist = d
                best_lbl, best_val = lbl, val
        return f"{best_lbl} {best_val:.2f}"

    def _refresh_vp_ui(self) -> None:
        n_people = self.voiceprint.active_profile_count()
        total_cnt = self.voiceprint.count()
        if hasattr(self, "vp_enroll_btn"):
            if n_people >= 1 and total_cnt >= 3:
                self.vp_enroll_btn.set_style(
                    fill=(6, 95, 70, 226),
                    hover_fill=(16, 125, 92, 245),
                    border=(110, 231, 183, 150),
                    fg="#ECFDF5",
                    text=f"🧬 声纹✓({n_people}人)",
                )
            elif total_cnt > 0:
                self.vp_enroll_btn.set_style(
                    fill=(146, 64, 14, 226),
                    hover_fill=(180, 83, 9, 245),
                    border=(253, 230, 138, 150),
                    fg="#FEF3C7",
                    text=f"🧬 声纹({total_cnt}/3)",
                )
            else:
                self.vp_enroll_btn.set_style(
                    fill=(67, 56, 202, 226),
                    hover_fill=(99, 102, 241, 245),
                    border=(196, 181, 253, 150),
                    fg="#E0E7FF",
                    text="🧬 录声纹 (0/3)",
                )
        if hasattr(self, "vp_thresh_btn"):
            self.vp_thresh_btn.set_text(self._vp_thresh_label())
        if hasattr(self, "vp_chip"):
            self.vp_chip.refresh()

    def _on_vp_toggle(self) -> None:
        if self.vp_enabled_var.get() and not self.voiceprint.has_profile():
            self.vp_enabled_var.set(False)
            self._refresh_vp_ui()
            self._save_opts()
            self._set_status("🧬 请先录制3句声纹再开启", "#FDE68A")
            self.open_voiceprint_dialog(auto_speak_guide=True)
            return
        self._save_opts()
        if self.vp_enabled_var.get():
            names = "、".join(k for k, c in self.voiceprint.list_profiles() if c > 0)
            self._set_status(f"🛡️ 已开启声纹白名单 ({names} · 阈值{self.vp_threshold:.2f})", "#4ADE80")
        else:
            self._set_status("🔓 已关闭声纹过滤 (所有人可唤醒)", "#94A3B8")

    def _cycle_vp_threshold(self) -> None:
        idx = 1
        for i, (_, v) in enumerate(VP_THRESHOLDS):
            if abs(self.vp_threshold - v) < 0.03:
                idx = i
                break
        next_lbl, next_val = VP_THRESHOLDS[(idx + 1) % len(VP_THRESHOLDS)]
        self.vp_threshold = next_val
        self.state["voiceprint_threshold"] = next_val
        save_state(self.state)
        self._refresh_vp_ui()
        self._set_status(f"🛡️ 声纹严格度：{next_lbl} ({next_val:.2f})", "#7DD3FC")

    def _start_drag(self, event) -> None:
        GlassDropdown.close_any()
        self._drag_x = event.x
        self._drag_y = event.y

    def _do_drag(self, event) -> None:
        x = self.root.winfo_x() + event.x - self._drag_x
        y = self.root.winfo_y() + event.y - self._drag_y
        self.root.geometry(f"+{x}+{y}")

    def _is_active_chat_window(self) -> bool:
        return time.time() < self.active_until

    def _extend_active_window(self, seconds: float | None = None) -> None:
        self.active_until = time.time() + (seconds if seconds is not None else self.active_window_sec)

    def _tick_active_timer(self) -> None:
        if self.running:
            if (
                self.asr_ready
                and not self.recording
                and not self.transcribing
                and not self._in_flight_llm
                and not self._user_speaking
                and not self.local_speaking
                and not self.enrolling
                and not is_speaker_active()
            ):
                if self.lock_agent:
                    if self.active_agent == "hakimi":
                        self._set_rim_state("hakimi")
                        self._set_status("🔒 锁哈基米 · 持续聆听", "#DDD6FE")
                    elif self.active_agent == "fangyulong":
                        self._set_rim_state("fangyulong")
                        self._set_status("🔒 锁白龙娘 · 持续聆听", "#6EE7B7")
                    else:
                        self._set_rim_state("dafeiyu")
                        self._set_status("🔒 锁大肥鱼 · 持续聆听", "#7DD3FC")
                else:
                    rem = self.active_until - time.time()
                    if rem > 0:
                        if self.active_agent == "hakimi":
                            self._set_rim_state("hakimi")
                            self._set_status(f"🐱 哈基米听着呢 ({int(math.ceil(rem))}s)", "#C4B5FD")
                        elif self.active_agent == "fangyulong":
                            self._set_rim_state("fangyulong")
                            self._set_status(f"🐉 白龙娘听着呢 ({int(math.ceil(rem))}s)", "#34D399")
                        else:
                            self._set_rim_state("dafeiyu")
                            self._set_status(f"🐟 大肥鱼听着呢·S6 ({int(math.ceil(rem))}s)", "#38BDF8")
                    else:
                        self._set_rim_state("idle")
                        self._set_status(self._idle_status_text(), "#A7F3D0")
            self.root.after(450, self._tick_active_timer)

    def _idle_status_text(self) -> str:
        if self.lock_agent:
            cur_name = AGENT_NAMES.get(self.active_agent, "哈基米")
            return f"🔒 锁{cur_name} · 持续聆听"
        if self.vp_enabled_var.get() and self.voiceprint.has_profile():
            return "⚡ 就绪 · 🛡️ 声纹护盾已开启"
        if self.wake_enabled_var.get():
            return "⚡ 就绪 · 喊哈基米/大肥鱼/白龙娘"
        return "⚡ 就绪 · 按 Ctrl+· 说话"

    def _init_engines(self) -> None:
        # Warm up local 2890-character GPU TTS server in background if selected
        if (
            is_vits2890_voice(self.state.get("voice", ""))
            or is_vits2890_voice(self.state.get("dsh_voice", ""))
            or is_vits2890_voice(self.state.get("codex_voice", ""))
        ):
            threading.Thread(target=ensure_vits2890_server, kwargs={"timeout": 35.0}, daemon=True).start()
        ok_asr = self.asr.start()
        self.uia.start()
        if ok_asr:
            self.asr_ready = True
            self.root.after(0, self._refresh_vp_ui)
            self.root.after(0, lambda: self._set_status(self._idle_status_text(), "#A3BE8C"))
            if getattr(self, "_auto_open_enroll", False):
                self._auto_open_enroll = False
                target_n = getattr(self, "_enroll_target_name", "") or None
                self.root.after(
                    250,
                    lambda tn=target_n: self.open_voiceprint_dialog(auto_speak_guide=False, target_name=tn),
                )
            else:
                self._sync_mic_listener()
        else:
            self.root.after(0, lambda: self._set_status("❌ SenseVoice 启动失败", "#BF616A"))

    def _sync_mic_listener(self) -> None:
        should_run = (
            self.running
            and self.asr_ready
            and self.wake_enabled_var.get()
            and not self.recording
            and not self.enrolling
        )
        if should_run:
            if self.mic_listener is None:
                self.mic_listener = ContinuousMicListener(
                    get_dev_id=lambda: self.mic_id,
                    on_utterance=self._on_listener_utterance,
                    on_level=self._update_meter,
                    is_blocked=lambda: self.recording or self.transcribing or self.local_speaking or self.enrolling,
                    get_vad_params=self._get_vad_params,
                    on_speech_activity=self._on_speech_activity,
                )
            self.mic_listener.start()
        else:
            if self.mic_listener is not None:
                self.mic_listener.stop()

    def _on_wake_toggle(self) -> None:
        self._save_opts()
        threading.Thread(target=self._sync_mic_listener, daemon=True).start()

    def _on_mic_selected_val(self, chosen: str) -> None:
        self.mic_var.set(chosen)
        for dev_id, name in self.mic_list:
            if name == chosen:
                self.mic_id = dev_id
                self.mic_name = name
                self.state["mic_keyword"] = "" if dev_id == WAVE_MAPPER else name
                save_state(self.state)
                self._set_status(f"🎙️ 已切换麦: {name[:14]}", "#7DD3FC")
                if self.mic_listener is not None:
                    def _restart():
                        self.mic_listener.stop()
                        self._sync_mic_listener()
                    threading.Thread(target=_restart, daemon=True).start()
                break

    def _refresh_devices(self) -> None:
        self.mic_list = list_mic_devices()
        self.mic_dd.set_options([name for _, name in self.mic_list])
        self.mic_id, self.mic_name = find_mic_device(self.state.get("mic_keyword", "WL24A"))
        self.mic_var.set(self.mic_name)
        self.mic_dd.set(self.mic_name)
        self.intang_id, _ = find_output_device(self.state.get("device_keyword", "IN糖"))
        self.s6_id, _ = find_output_device(self.state.get("dsh_device_keyword", "S6"))
        self.spk_lbl.set_text(self._speaker_badge_text())
        self._set_status("🔄 设备已刷新", "#7DD3FC")

    def _save_opts(self) -> None:
        self.state["enabled"] = bool(self.tts_enabled_var.get())
        self.state["dsh_s6_tts"] = bool(self.dsh_s6_tts_var.get())
        self.state["wake_word_enabled"] = bool(self.wake_enabled_var.get())
        self.state["route_mode"] = self.route_mode
        self.state["volume"] = self.volume_scale
        self.state["dsh_volume"] = self.dsh_volume_scale
        self.state["codex_volume"] = self.codex_volume_scale
        self.state["voiceprint_enabled"] = bool(self.vp_enabled_var.get()) if hasattr(self, "vp_enabled_var") else False
        self.state["voiceprint_threshold"] = self.vp_threshold
        self.state["lock_agent"] = bool(self.lock_agent)
        self.state["talk_pace"] = self.talk_pace
        self.state["asr_mode"] = self.asr_mode
        self.state["active_window_sec"] = int(self.active_window_sec)
        save_state(self.state)

    def _seed_existing_transcripts(self) -> None:
        try:
            if not BRAIN_DIR.exists():
                return
            last_spoken = {}
            if LAST_SPOKEN_FILE.exists():
                last_spoken = json.loads(LAST_SPOKEN_FILE.read_text(encoding="utf-8"))
            for tpath in BRAIN_DIR.glob("*/.system_generated/logs/transcript.jsonl"):
                conv_id = tpath.parents[2].name
                step_idx, _ = read_latest_assistant_reply(str(tpath), final_only=True)
                if step_idx >= 0 and step_idx > last_spoken.get(conv_id, -1):
                    last_spoken[conv_id] = step_idx
            LAST_SPOKEN_FILE.write_text(json.dumps(last_spoken, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception as e:
            log(f"seed transcripts error: {e}")

    def _transcript_watcher_loop(self) -> None:
        """Speaks replies from the real desktop Antigravity Agent out of IN糖."""
        while self.running:
            try:
                if (
                    self.tts_enabled_var.get()
                    and BRAIN_DIR.exists()
                    and not self._user_speaking
                    and not self.recording
                    and not self.transcribing
                ):
                    newest = None
                    newest_mtime = 0.0
                    for tpath in BRAIN_DIR.glob("*/.system_generated/logs/transcript.jsonl"):
                        mt = tpath.stat().st_mtime
                        if mt > newest_mtime:
                            newest_mtime = mt
                            newest = tpath
                    if newest and (time.time() - newest_mtime) < 120:
                        conv_id = newest.parents[2].name
                        step_idx, content = read_latest_assistant_reply(str(newest), final_only=True)
                        if content and step_idx >= 0:
                            last_spoken = {}
                            if LAST_SPOKEN_FILE.exists():
                                try:
                                    last_spoken = json.loads(LAST_SPOKEN_FILE.read_text(encoding="utf-8"))
                                except Exception:
                                    last_spoken = {}
                            if step_idx > last_spoken.get(conv_id, -1):
                                claim_conversation_spoken(conv_id, step_idx)
                                self._speak_blocking(content, agent="hakimi")
                                self._extend_active_window()
            except Exception as e:
                log(f"watcher error: {e}")
            time.sleep(0.75)

    def _play_cached_wav(self, wav_path: Path, agent: str, fallback_text: str) -> None:
        self.local_speaking = True
        try:
            ch = "s6" if agent == "dafeiyu" else "intang"
            _, ch_stop_flag = channel_files(ch)
            stop_speaking(ch)
            ch_stop_flag.unlink(missing_ok=True)
            STOP_FLAG.unlink(missing_ok=True)
            dev_kw = self._speaker_for(agent)
            vol = self._current_volume(agent)
            dev_id, _ = find_output_device(dev_kw)
            if dev_id is not None and wav_path.exists():
                play_wav_to_device(str(wav_path), dev_id, volume_scale=vol, stop_flag=ch_stop_flag)
            else:
                self._speak_blocking(fallback_text, agent=agent, force=True)
        except Exception as e:
            log(f"cached wav err: {e}")
        finally:
            self.local_speaking = False

    def _speak_blocking(self, text: str, agent: str = "hakimi", force: bool = False) -> None:
        if not text.strip():
            return
        if agent == "hakimi":
            if not force and not self.tts_enabled_var.get():
                return
            dev_kw = self.state.get("device_keyword", "IN糖")
            voice = resolve_voice(self.state.get("voice", "bella"))
            vol = self.volume_scale
            label = f"🔊 哈基米正通过 {self._hakimi_spk_name()} 回答..."
        elif agent == "fangyulong":
            if not force and not self.tts_enabled_var.get():
                return
            dev_kw = self._codex_spk_name()
            voice = resolve_voice(self.state.get("codex_voice", "vits2890:10031"))
            vol = self.codex_volume_scale
            label = f"🔊 白龙娘正通过 {self._codex_spk_name()} 回答..."
        else:
            if not force and not self.dsh_s6_tts_var.get():
                return
            dev_kw = self.state.get("dsh_device_keyword", "S6")
            voice = resolve_voice(self.state.get("dsh_voice", "claire"))
            vol = self.dsh_volume_scale
            label = "🔊 大肥鱼正通过 S6 回答..."

        self.local_speaking = True
        self.root.after(0, lambda: self._set_status(label, "#88C0D0"))
        try:
            cmd = [
                str(PYTHONW),
                str(SPEAK_PY),
                "--device",
                dev_kw,
                "--voice",
                voice,
                "--volume",
                f"{vol:.2f}",
                "--text",
                text,
            ]
            if force:
                cmd.append("--force")
            # 输出语种按角色分别保存：哈基米读 dub_lang，大肥鱼读 dsh_dub_lang
            cmd.extend(["--dub-lang", self._agent_dub_lang(agent)])
            p = subprocess.Popen(
                cmd,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=0x08000000,
            )
            p.wait()
        except Exception as e:
            log(f"speak_blocking error: {e}")
        finally:
            self.local_speaking = False

    def _try_local_voice_command(self, agent: str, clean_q: str, gen: int) -> bool:
        """Handle instant local commands (volume adjustments, voiceprint enrollment) without LLM latency."""
        q = (clean_q or "").strip()
        if not q:
            return False

        # Trigger voiceprint enrollment dialog (optionally with a named member, e.g. '再建一个声纹存为猪猪')
        if ENROLL_VOICEPRINT_RE.search(q) and len(q) <= 26:
            target_n = extract_enroll_target_name(q) or None
            self.root.after(0, lambda tn=target_n: self.open_voiceprint_dialog(auto_speak_guide=True, target_name=tn))
            return True

        # Open 2890 voice pack picker by voice
        if len(q) <= 16 and re.search(r"(打开|选|挑).{0,4}(2890|语音包|角色库|角色音色)", q):
            self.root.after(0, self.open_vits2890_picker)
            return True

        # Switch output speech language by voice (e.g. '换成英语说', '切换成韩语', '用日语说', '换回中文')
        if len(q) <= 18 and re.search(r"(换成|切换成|改成|换回|切回|用|说).{0,4}(日语|日文|日配|中文|汉语|国语|英语|英文|英配|韩语|韩文|韩配)", q):
            lang_map = [
                (("日语", "日文", "日配"), "ja", "好呀，已经切到日语配音啦，听起来怎么样？"),
                (("英语", "英文", "英配"), "en", "好呀，已经切到英语配音啦，现在听起来怎么样？"),
                (("韩语", "韩文", "韩配"), "ko", "好呀，已经切到韩语配音啦，现在听起来怎么样？"),
                (("中文", "汉语", "国语"), "zh", "好呀，已经切回中文直接朗读啦！"),
            ]
            for kws, lcode, ack_txt in lang_map:
                if any(k in q for k in kws):
                    self._apply_dub_lang(lcode, agent=agent, refresh_acks=True)
                    threading.Thread(
                        target=lambda t=ack_txt: self._speak_blocking(t, agent=agent, force=True),
                        daemon=True,
                    ).start()
                    if self._is_current_gen(gen):
                        self._extend_active_window()
                    return True

        # Quick voice / 2890-character switching by voice command (e.g. '换成雷姆的声音', '切换成胡桃音色', '换回默认女声')
        if len(q) <= 20 and any(k in q for k in ("声音", "音色", "语音", "配音")):
            m_sw = SWITCH_VOICE_RE.search(q)
            if m_sw:
                target_kw = m_sw.group(1).strip(" ，。！？!?的")
                if target_kw in ("默认", "原来", "以前", "元气女声", "默认女声", "戴安娜"):
                    self._apply_voice_code("diana", agent=agent, refresh_acks=True)
                    threading.Thread(
                        target=lambda: self._speak_blocking("好呀，已经换回原来的元气女声啦！", agent=agent, force=True),
                        daemon=True,
                    ).start()
                    if self._is_current_gen(gen):
                        self._extend_active_window()
                    return True
                hits = match_vits2890_local(target_kw, limit=5)
                if hits:
                    sid, full_name = hits[0]
                    short_name = full_name.split("（")[0]
                    self._apply_voice_code(f"vits2890:{sid}", agent=agent, refresh_acks=True)
                    threading.Thread(
                        target=lambda s=target_kw: self._speak_blocking(f"好呀，现在已经换成{s}的声音啦，听起来怎么样？", agent=agent, force=True),
                        daemon=True,
                    ).start()
                    if self._is_current_gen(gen):
                        self._extend_active_window()
                    return True

        # Local volume adjustments (only when sentence is short & clearly about volume)
        if len(q) <= 18:
            if VOLUME_MAX_RE.search(q):
                val = self._set_volume(2.0, agent=agent)
                pct = int(round(val * 100))
                threading.Thread(
                    target=lambda: self._speak_blocking(f"声音已经拉满到百分之{pct}啦，现在够大声吗？", agent=agent, force=True),
                    daemon=True,
                ).start()
                if self._is_current_gen(gen):
                    self._extend_active_window()
                return True
            if VOLUME_UP_RE.search(q):
                val = self._adjust_volume(0.25, agent=agent)
                pct = int(round(val * 100))
                threading.Thread(
                    target=lambda: self._speak_blocking(f"声音提高到百分之{pct}啦，现在听得清吗？", agent=agent, force=True),
                    daemon=True,
                ).start()
                if self._is_current_gen(gen):
                    self._extend_active_window()
                return True
            if VOLUME_DOWN_RE.search(q):
                val = self._adjust_volume(-0.25, agent=agent)
                pct = int(round(val * 100))
                threading.Thread(
                    target=lambda: self._speak_blocking(f"好嘞，声音调小到百分之{pct}了。", agent=agent, force=True),
                    daemon=True,
                ).start()
                if self._is_current_gen(gen):
                    self._extend_active_window()
                return True
        return False

    def _on_listener_utterance(self, pcm: bytes, from_interrupt: bool = False) -> None:
        if (
            not self.asr_ready
            or self.recording
            or self.transcribing
            or self.enrolling
        ):
            return
        if not from_interrupt and (self.local_speaking or is_speaker_active()):
            return
        threading.Thread(target=self._handle_listener_pcm, args=(pcm, from_interrupt), daemon=True).start()

    def _handle_listener_pcm(self, pcm: bytes, from_interrupt: bool = False) -> None:
        if self.recording or self.transcribing or self.enrolling:
            return
        if not from_interrupt and (self.local_speaking or is_speaker_active()):
            return
        self.transcribing = True
        in_active_mode = self._is_active_chat_window() or self.lock_agent
        vp_active = bool(self.vp_enabled_var.get()) and self.voiceprint.has_profile() and self.asr.speaker_ready
        audio_sec = len(pcm) / 32000.0
        use_hq_cloud = (
            self.asr_mode == "hq"
            and bool(load_siliconflow_api_key())
            and (in_active_mode or audio_sec >= 1.5)
        )

        text, ms, emb, speech_sec = "", 0, None, audio_sec
        vp_checked_early = False
        vp_log = ""
        speaker_name = ""
        asr_tag = "sv"

        try:
            if use_hq_cloud:
                # 1) Voiceprint-first local gate: strangers/TV get blocked locally in ~30ms with ZERO cloud upload!
                if vp_active:
                    emb, speech_sec, emb_ms = self.asr.extract_embedding_pcm(pcm)
                    if emb is not None:
                        passed, vp_score, eff_th, best_name = self.voiceprint.verify(
                            emb,
                            threshold=self.vp_threshold,
                            speech_sec=speech_sec,
                            has_wake=False,
                            in_active_mode=in_active_mode,
                        )
                        vp_log = f" vp={best_name}:{vp_score:.2f}/{'PASS' if passed else 'BLOCK'}(th={eff_th:.2f},sec={speech_sec:.2f})"
                        if not passed:
                            # Short idle clips (<1.35s) might still be an owner wake call; fall back to local check
                            if in_active_mode or speech_sec >= 1.35:
                                log(f"Local VP pre-block ({emb_ms}ms):{vp_log} active={in_active_mode} lock={self.lock_agent} (0 cloud upload)")
                                self.root.after(
                                    0,
                                    lambda sc=vp_score, th=eff_th: self._set_preview(
                                        f"🛡️ 已本地过滤陌生人/背景音 ({sc:.2f}<{th:.2f})", "#FBBF24"
                                    ),
                                )
                                return
                            use_hq_cloud = False
                        else:
                            vp_checked_early = True
                            speaker_name = best_name

                if use_hq_cloud:
                    asr_hint = f"🎯 高精识别({int(audio_sec)}s)..." if audio_sec >= 12.0 else "🎯 Qwen3高精识别中..."
                    self.root.after(0, lambda h=asr_hint: self._set_status(h, "#93C5FD"))
                    text, ms = transcribe_qwen3_asr(pcm)
                    if text:
                        asr_tag = "qwen3"
                    else:
                        # Seamless fallback to local upgraded SenseVoice
                        text, ms = self.asr.transcribe_pcm(pcm)
                        asr_tag = "sv_fb"

            if not use_hq_cloud:
                asr_hint = f"⚡ 长语音识别中({int(audio_sec)}s)..." if audio_sec >= 14.0 else "⚡ 极速识别中..."
                self.root.after(0, lambda h=asr_hint: self._set_status(h, "#EBCB8B"))
                text, ms, emb, speech_sec = self.asr.transcribe_and_embed(pcm, extract_embedding=vp_active)
                asr_tag = "sv"

            if text:
                if self.asr_mode == "hq" and len(text) >= 8:
                    self.root.after(0, lambda: self._set_status("✨ 智能词库校对中...", "#A7F3D0"))
                fixed_text, fix_ms = proofread_asr_text(text, enable_llm=(self.asr_mode == "hq"))
                if fixed_text and fixed_text != text:
                    log(f"ASR refine ({fix_ms}ms): {text!r} -> {fixed_text!r}")
                    text = fixed_text
        except Exception as e:
            log(f"asr error: {e}")
            text, ms, emb, speech_sec = "", 0, None, 0.0
        finally:
            self.transcribing = False

        if not text:
            return

        wake_agent, norm_text, query, is_bare = detect_wake_target(text)

        # Lock-Agent shield: when locked onto one agent, mentioning the other agent NEVER switches
        # and NEVER strips the other agent's name from the spoken sentence!
        if self.lock_agent and wake_agent is not None and wake_agent != self.active_agent:
            wake_agent = None
            query = norm_text
            is_bare = False

        # Multi-speaker voiceprint verification gate (if not already verified before cloud ASR)
        if not vp_checked_early and vp_active and emb is not None:
            passed, vp_score, eff_th, best_name = self.voiceprint.verify(
                emb,
                threshold=self.vp_threshold,
                speech_sec=speech_sec,
                has_wake=(wake_agent is not None),
                in_active_mode=in_active_mode,
            )
            vp_log = f" vp={best_name}:{vp_score:.2f}/{'PASS' if passed else 'BLOCK'}(th={eff_th:.2f},sec={speech_sec:.2f})"
            if not passed:
                log(f"Heard[{asr_tag}] ({ms}ms):{vp_log} active={in_active_mode} lock={self.lock_agent} wake={wake_agent} text={norm_text!r}")
                short = norm_text if len(norm_text) <= 18 else norm_text[:17] + "…"
                self.root.after(
                    0,
                    lambda s=short, sc=vp_score, th=eff_th: self._set_preview(
                        f"🛡️ 已过滤陌生人声音 ({sc:.2f}<{th:.2f}): {s}", "#FBBF24"
                    ),
                )
                return
            speaker_name = best_name

        log(f"Heard[{asr_tag}] ({ms}ms):{vp_log} active={in_active_mode} lock={self.lock_agent} cur={self.active_agent} wake={wake_agent} bare={is_bare} text={norm_text!r}")

        if wake_agent is not None:
            gen = self._next_req_gen()
            stop_speaking()
            if not self.lock_agent:
                self._switch_agent(wake_agent)
            who_tag = f"({speaker_name}) " if speaker_name else ""
            if is_bare:
                if wake_agent == "dafeiyu":
                    self.root.after(0, lambda t=who_tag: self._set_preview(f"🐟 {t}大肥鱼已唤醒 (S6)，请直接说...", "#38BDF8"))
                elif wake_agent == "fangyulong":
                    self.root.after(0, lambda t=who_tag, sp=self._codex_spk_name(): self._set_preview(f"🐉 {t}白龙娘已唤醒 ({sp})，请直接说...", "#34D399"))
                else:
                    self.root.after(0, lambda t=who_tag, sp=self._hakimi_spk_name(): self._set_preview(f"🐱 {t}哈基米已唤醒 ({sp})，请直接说...", "#C4B5FD"))
                threading.Thread(target=self._ack_then_listen, args=(wake_agent, gen), daemon=True).start()
                return

            clean_q = query if query else norm_text
            if self._try_local_voice_command(wake_agent, clean_q, gen):
                return
            self._dispatch_async(wake_agent, clean_q, gen, speaker_name=speaker_name)
            return

        if not in_active_mode:
            short = text if len(text) <= 24 else text[:23] + "…"
            self.root.after(0, lambda s=short: self._set_preview(f"(未含唤醒词，已忽略: {s})", "#94A3B8"))
            return

        if is_sleep_command(norm_text):
            self._next_req_gen()
            cur = self.active_agent
            self.active_until = 0.0
            if self.lock_agent:
                self.lock_agent = False
                self._save_opts()
                self.root.after(0, self._refresh_lock_ui)
                self.root.after(0, lambda: self._set_talk_btn_state("idle"))
            self.root.after(0, lambda: self._set_preview("😴 已回到待命，喊「哈基米 / 大肥鱼 / 白龙娘」随时唤醒", "#94A3B8"))
            bye_name = AGENT_NAMES.get(cur, "哈基米")
            bye = f"好嘞，有事随时喊{bye_name}！"
            threading.Thread(target=lambda: self._speak_blocking(bye, agent=cur), daemon=True).start()
            return

        gen = self._next_req_gen()
        self._extend_active_window()
        if self._try_local_voice_command(self.active_agent, norm_text, gen):
            return
        self._dispatch_async(self.active_agent, norm_text, gen, speaker_name=speaker_name)

    # ---------------- Interactive Multi-Speaker Voiceprint Enrollment Dialog ----------------
    def open_voiceprint_dialog(self, auto_speak_guide: bool = False, target_name: str | None = None) -> None:
        if not self.asr_ready or not self.asr.speaker_ready:
            self._set_status("⚠️ 声纹模型未就绪，请检查 models 目录", "#BF616A")
            return
        if self._enroll_win is not None and self._enroll_win.winfo_exists():
            try:
                self._enroll_win.lift()
                self._enroll_win.focus_force()
            except Exception:
                pass
            return

        self.enrolling = True
        self._next_req_gen()
        self.active_until = 0.0
        threading.Thread(target=self._sync_mic_listener, daemon=True).start()

        # Determine initial selected member
        if target_name and target_name.strip():
            init_name = self.voiceprint.ensure_profile(target_name.strip())
        else:
            existing = self.voiceprint.list_profiles()
            init_name = existing[0][0] if existing else self.voiceprint.ensure_profile(VoiceprintStore.DEFAULT_NAME)

        win = tk.Toplevel(self.root)
        self._enroll_win = win
        win.title(f"🧬 声纹白名单建档 · {init_name} (CAM++ 本地识别)")
        win.attributes("-topmost", True)
        tcfg = THEMES.get(self.ui_theme, THEMES["starlight"])
        dlg_bg = tcfg["dialog_bg"]
        dlg_surf = tcfg["dialog_surface"]
        win.configure(bg=dlg_bg)
        win.resizable(False, False)

        win_w, win_h = 496, 372
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        win.geometry(f"{win_w}x{win_h}+{(sw - win_w) // 2}+{(sh - win_h) // 2}")

        body = tk.Frame(win, bg=dlg_bg, padx=18, pady=14)
        body.pack(fill="both", expand=True)

        tk.Label(
            body,
            text="🧬 多人声纹白名单（纯本地 · 认出是谁 & 过滤陌生人）",
            bg=dlg_bg,
            fg="#F1F5F9",
            font=("Microsoft YaHei UI", 10, "bold"),
        ).pack(anchor="w")

        # Member selector + quick create row
        mem_row = tk.Frame(body, bg=dlg_bg)
        mem_row.pack(fill="x", pady=(8, 4))

        tk.Label(mem_row, text="当前成员:", bg=dlg_bg, fg="#A5B4FC", font=("Microsoft YaHei UI", 8, "bold")).pack(side="left")
        member_var = tk.StringVar(value=init_name)
        member_combo = ttk.Combobox(
            mem_row,
            textvariable=member_var,
            state="readonly",
            style="Star.TCombobox",
            width=12,
            font=("Microsoft YaHei UI", 9, "bold"),
        )
        member_combo.pack(side="left", padx=(4, 8))

        new_name_var = tk.StringVar(value="")
        new_entry = tk.Entry(
            mem_row,
            textvariable=new_name_var,
            bg=dlg_surf,
            fg="#F8FAFC",
            insertbackground="#C4B5FD",
            bd=0,
            highlightthickness=1,
            highlightbackground=tcfg["dialog_border"],
            highlightcolor="#8B5CF6",
            width=10,
            font=("Microsoft YaHei UI", 9),
        )
        new_entry.pack(side="left", ipady=3, padx=(0, 4))

        def on_add_member() -> None:
            if enroll_state["recording"] or enroll_state["busy"]:
                return
            nm = new_name_var.get().strip()
            if not nm:
                msg_lbl.configure(text="⚠️ 请先在输入框填写新成员名字（比如：猪猪）", fg="#EBCB8B")
                return
            created = self.voiceprint.ensure_profile(nm)
            new_name_var.set("")
            enroll_state["name"] = created
            msg_lbl.configure(text=f"✨ 已切换到新成员「{created}」，请点击开始录制 3 句话", fg="#38BDF8")
            refresh_dialog_ui()

        tk.Button(
            mem_row,
            text="➕ 新建成员",
            command=on_add_member,
            bg="#3730A3",
            fg="#E0E7FF",
            activebackground="#4338CA",
            bd=0,
            font=("Microsoft YaHei UI", 8, "bold"),
            cursor="hand2",
            padx=8,
            pady=3,
        ).pack(side="left")

        prog_lbl = tk.Label(
            body,
            text="",
            bg=dlg_bg,
            fg="#4ADE80",
            font=("Microsoft YaHei UI", 9, "bold"),
        )
        prog_lbl.pack(anchor="w", pady=(6, 4))

        tk.Label(
            body,
            text="请让该成员用平时自然语气读下面任意一句话（说完停顿1秒自动结束）：",
            bg=dlg_bg,
            fg="#94A3B8",
            font=("Microsoft YaHei UI", 8),
            wraplength=456,
            justify="left",
        ).pack(anchor="w", pady=(0, 6))

        prompt_box = tk.Label(
            body,
            text="",
            bg=dlg_surf,
            fg="#F8FAFC",
            font=("Microsoft YaHei UI", 10, "bold"),
            wraplength=436,
            justify="left",
            padx=12,
            pady=10,
        )
        prompt_box.pack(fill="x", pady=(0, 8))

        meter_cv = tk.Canvas(body, height=8, bg=dlg_surf, highlightthickness=0)
        meter_cv.pack(fill="x", pady=(0, 6))
        meter_rect = meter_cv.create_rectangle(0, 0, 0, 8, fill="#A78BFA", width=0)

        msg_lbl = tk.Label(
            body,
            text=f"点击下方按钮开始录制「{init_name}」的声纹（建议录满 3 条，越录越准）",
            bg=dlg_bg,
            fg="#FDE68A",
            font=("Microsoft YaHei UI", 8),
            wraplength=456,
            justify="left",
        )
        msg_lbl.pack(anchor="w", pady=(0, 10))

        btn_bar = tk.Frame(body, bg=dlg_bg)
        btn_bar.pack(fill="x")

        enroll_state = {"rec": None, "recording": False, "busy": False, "name": init_name, "prompt_offset": 0}

        def get_member_prompts(name: str) -> list[str]:
            if name == VoiceprintStore.DEFAULT_NAME:
                return ENROLL_PROMPTS
            return [
                f"哈基米你好，我是{name}，以后也要认出我的声音哦。",
                f"大肥鱼，大肥鱼，我是{name}，听到我喊你了吗？",
                f"大肥鱼，今天天气不错，{name}来找你聊聊天啦。",
                f"大肥鱼，晚上好，帮{name}查点东西或者讲个笑话吧。",
                f"哈基米和大肥鱼，都要记住{name}的声音哦。",
            ]

        def refresh_dialog_ui() -> None:
            profiles = self.voiceprint.list_profiles()
            if not profiles:
                default_n = self.voiceprint.ensure_profile(VoiceprintStore.DEFAULT_NAME)
                profiles = self.voiceprint.list_profiles()
                enroll_state["name"] = default_n
            names = [k for k, _ in profiles]
            if enroll_state["name"] not in names:
                enroll_state["name"] = names[0]
            cur_name = enroll_state["name"]
            member_combo.configure(values=[f"{k} ({c}条)" for k, c in profiles])
            cur_cnt = self.voiceprint.count(cur_name)
            member_var.set(f"{cur_name} ({cur_cnt}条)")
            win.title(f"🧬 声纹白名单建档 · {cur_name} (CAM++ 本地识别)")

            prompts = get_member_prompts(cur_name)
            # When appending beyond initial 3 samples, prioritize 大肥鱼 prompts!
            if cur_cnt >= 3 and enroll_state["prompt_offset"] == 0:
                dfy_prompts = [p for p in prompts if "大肥鱼" in p]
                if dfy_prompts:
                    prompt_text = dfy_prompts[(cur_cnt - 3) % len(dfy_prompts)]
                else:
                    prompt_text = prompts[cur_cnt % len(prompts)]
            else:
                step_idx = (cur_cnt + enroll_state["prompt_offset"]) % len(prompts)
                prompt_text = prompts[step_idx]
            if cur_cnt < 3:
                prog_lbl.configure(
                    text=f"成员「{cur_name}」进度：{cur_cnt} / 3 条样本（还需录 {3 - cur_cnt} 句）",
                    fg="#38BDF8",
                )
                rec_btn.configure(
                    text=f"🎤 为「{cur_name}」录第 {cur_cnt + 1} 句 (说完自动停)",
                    bg="#4F46E5",
                    activebackground="#4338CA",
                )
            else:
                prog_lbl.configure(
                    text=f"✅ 成员「{cur_name}」已建档：{cur_cnt} 条样本（可继续追加大肥鱼等词条）",
                    fg="#4ADE80",
                )
                rec_btn.configure(
                    text=f"➕ 为「{cur_name}」追加 1 条样本 (当前 {cur_cnt} 条)",
                    bg="#059669",
                    activebackground="#047857",
                )
            prompt_box.configure(text=f"「{prompt_text}」")
            self._refresh_vp_ui()

        def on_member_selected(_e=None) -> None:
            if enroll_state["recording"] or enroll_state["busy"]:
                return
            sel = member_var.get()
            name_only = re.sub(r"\s*\(\d+条\)$", "", sel).strip()
            if name_only:
                enroll_state["name"] = name_only
                msg_lbl.configure(text=f"已切换到成员「{name_only}」", fg="#88C0D0")
                refresh_dialog_ui()

        member_combo.bind("<<ComboboxSelected>>", on_member_selected)

        def draw_level(lv: float) -> None:
            def _u():
                if not win.winfo_exists():
                    return
                w = max(1, meter_cv.winfo_width())
                meter_cv.coords(meter_rect, 0, 0, int(w * max(0.0, min(1.0, lv))), 8)
            self.root.after(0, _u)

        def finish_enroll_rec() -> None:
            if not enroll_state["recording"]:
                return
            enroll_state["recording"] = False
            enroll_state["busy"] = True
            cur_name = enroll_state["name"]
            if win.winfo_exists():
                rec_btn.configure(text="⚡ 正在提取声纹特征...", state="disabled", bg="#4B5563")
                msg_lbl.configure(text=f"正在为「{cur_name}」提取 192 维中文声纹...", fg="#EBCB8B")

            def _worker() -> None:
                try:
                    rec_obj = enroll_state["rec"]
                    pcm = rec_obj.stop() if rec_obj else b""
                    if rec_obj and rec_obj.error:
                        err = rec_obj.error
                        self.root.after(0, lambda: _after_rec(False, f"❌ {err}"))
                        return
                    if len(pcm) < 12800:
                        self.root.after(0, lambda: _after_rec(False, "⚠️ 说话时间太短，请说完整一句（2~4秒）"))
                        return
                    text, ms, emb, speech_sec = self.asr.transcribe_and_embed(pcm, extract_embedding=True)
                    if not emb or speech_sec < 0.70:
                        self.root.after(
                            0,
                            lambda: _after_rec(False, f"⚠️ 有效人声偏短 ({speech_sec:.1f}s)，请靠近麦克风清晰再说一句"),
                        )
                        return
                    new_cnt, self_sim = self.voiceprint.add_sample(emb, text=text, speech_sec=speech_sec, name=cur_name)
                    log(f"Voiceprint enrolled [{cur_name}] sample #{new_cnt}: speech={speech_sec:.2f}s sim={self_sim:.2f} ms={ms} text={text!r}")

                    just_completed = (new_cnt == 3)
                    if new_cnt >= 3 and not self.vp_enabled_var.get():
                        self.vp_enabled_var.set(True)
                        self._save_opts()

                    info = f"✅ 「{cur_name}」第 {new_cnt} 条录入成功（{speech_sec:.1f}s，一致性 {self_sim:.2f}）：「{text[:18]}」"
                    if just_completed:
                        info = f"🎉 「{cur_name}」的 3 条声纹已建档生效！现在白名单里共有 {self.voiceprint.active_profile_count()} 位成员。"
                        spoken_done = (
                            f"{cur_name}的声纹建档完成啦！以后哈基米也能一眼认出{cur_name}的声音，陌生人说话还是会自动过滤掉。"
                            if cur_name != VoiceprintStore.DEFAULT_NAME
                            else "声纹建档完成啦！以后哈基米只认白名单里的声音，旁边陌生人说话都会自动过滤掉。"
                        )
                        threading.Thread(
                            target=lambda s=spoken_done: self._speak_blocking(s, agent="hakimi", force=True),
                            daemon=True,
                        ).start()
                    self.root.after(0, lambda m=info: _after_rec(True, m))
                except Exception as e:
                    log(f"enroll worker error: {e}")
                    self.root.after(0, lambda err=str(e): _after_rec(False, f"❌ 提取失败: {err}"))

            threading.Thread(target=_worker, daemon=True).start()

        def _after_rec(ok: bool, message: str) -> None:
            enroll_state["busy"] = False
            if not win.winfo_exists():
                return
            rec_btn.configure(state="normal")
            msg_lbl.configure(text=message, fg="#4ADE80" if ok else "#F87171")
            refresh_dialog_ui()

        def on_toggle_rec() -> None:
            if enroll_state["busy"]:
                return
            if enroll_state["recording"]:
                finish_enroll_rec()
                return
            stop_speaking()
            enroll_state["recording"] = True
            cur_name = enroll_state["name"]
            rec_btn.configure(text=f"⏹️ 正在听「{cur_name}」说话...（说完自动停）", bg="#EF4444", activebackground="#DC2626")
            msg_lbl.configure(text=f"🔴 请让「{cur_name}」正常说话（2~5秒），说完停顿 1 秒自动提取声纹...", fg="#F87171")
            rec_obj = WinMMRecorder(
                dev_id=self.mic_id,
                on_level=draw_level,
                on_auto_stop=lambda: self.root.after(0, finish_enroll_rec),
                auto_stop_silence=True,
            )
            enroll_state["rec"] = rec_obj
            rec_obj.start()

        def on_clear_member() -> None:
            if enroll_state["recording"] or enroll_state["busy"]:
                return
            cur_name = enroll_state["name"]
            self.voiceprint.clear_profile(cur_name)
            if not self.voiceprint.has_profile():
                self.vp_enabled_var.set(False)
                self._save_opts()
            msg_lbl.configure(text=f"🗑️ 已清空「{cur_name}」的样本（其他成员声纹不受影响）", fg="#EBCB8B")
            refresh_dialog_ui()

        def on_delete_member() -> None:
            if enroll_state["recording"] or enroll_state["busy"]:
                return
            cur_name = enroll_state["name"]
            self.voiceprint.delete_profile(cur_name)
            if not self.voiceprint.has_profile():
                self.vp_enabled_var.set(False)
                self._save_opts()
            msg_lbl.configure(text=f"❌ 已删除成员「{cur_name}」", fg="#F87171")
            refresh_dialog_ui()

        def on_close_dialog() -> None:
            try:
                if enroll_state["rec"] is not None:
                    enroll_state["rec"].stop()
            except Exception:
                pass
            self._enroll_win = None
            self.enrolling = False
            if self.voiceprint.has_profile() and not self.vp_enabled_var.get():
                if self.voiceprint.count() >= 3:
                    self.vp_enabled_var.set(True)
                    self._save_opts()
            self._refresh_vp_ui()
            try:
                win.destroy()
            except Exception:
                pass
            threading.Thread(target=self._sync_mic_listener, daemon=True).start()

        rec_btn = tk.Button(
            btn_bar,
            text="🎤 开始录第 1 句",
            command=on_toggle_rec,
            bg="#4F46E5",
            fg="#FFFFFF",
            activebackground="#4338CA",
            activeforeground="#FFFFFF",
            bd=0,
            font=("Microsoft YaHei UI", 9, "bold"),
            cursor="hand2",
            pady=7,
        )
        rec_btn.pack(side="left", fill="x", expand=True)

        def on_next_prompt() -> None:
            enroll_state["prompt_offset"] = enroll_state.get("prompt_offset", 0) + 1
            refresh_dialog_ui()

        tk.Button(
            btn_bar,
            text="🎲 换句",
            command=on_next_prompt,
            bg="#2B303B",
            fg="#88C0D0",
            activebackground="#3B4252",
            bd=0,
            font=("Microsoft YaHei UI", 8),
            cursor="hand2",
            padx=6,
            pady=7,
        ).pack(side="left", padx=(5, 0))

        tk.Button(
            btn_bar,
            text="🗑️ 清空",
            command=on_clear_member,
            bg="#2B303B",
            fg="#EBCB8B",
            activebackground="#3B4252",
            bd=0,
            font=("Microsoft YaHei UI", 8),
            cursor="hand2",
            padx=7,
            pady=7,
        ).pack(side="left", padx=(5, 0))

        tk.Button(
            btn_bar,
            text="删此人",
            command=on_delete_member,
            bg="#2B303B",
            fg="#F87171",
            activebackground="#3B4252",
            bd=0,
            font=("Microsoft YaHei UI", 8),
            cursor="hand2",
            padx=7,
            pady=7,
        ).pack(side="left", padx=(5, 0))

        tk.Button(
            btn_bar,
            text="完成",
            command=on_close_dialog,
            bg="#2B303B",
            fg="#ECEFF4",
            activebackground="#3B4252",
            bd=0,
            font=("Microsoft YaHei UI", 8),
            cursor="hand2",
            padx=9,
            pady=7,
        ).pack(side="left", padx=(5, 0))

        win.protocol("WM_DELETE_WINDOW", on_close_dialog)
        refresh_dialog_ui()

        if auto_speak_guide:
            guide_txt = (
                f"已经打开{init_name}的声纹建档窗口啦，让{init_name}点开始录制，读三句话就能存进声纹白名单。"
                if init_name != VoiceprintStore.DEFAULT_NAME
                else "声纹建档窗口已经打开啦，点开始录制，照着屏幕读三句话就行。"
            )
            threading.Thread(
                target=lambda g=guide_txt: self._speak_blocking(g, agent="hakimi", force=True),
                daemon=True,
            ).start()

    def _ack_then_listen(self, agent: str, gen: int) -> None:
        if agent == "dafeiyu":
            wav, fb = FISH_ACK_WAV, "大肥鱼在呢，你说！"
        elif agent == "fangyulong":
            wav, fb = DRAGON_ACK_WAV, "白龙娘在呢，请讲！"
        else:
            wav, fb = WAKE_ACK_WAV, "在呢，你说！"
        self._play_cached_wav(wav, agent, fb)
        if self._is_current_gen(gen):
            self._extend_active_window()

    def _dispatch_async(self, agent: str, text: str, gen: int, speaker_name: str = "") -> None:
        threading.Thread(target=self._run_dispatch, args=(agent, text, gen, speaker_name), daemon=True).start()

    def _run_dispatch(self, agent: str, text: str, gen: int, speaker_name: str = "") -> None:
        self._in_flight_llm = True
        try:
            who = AGENT_NAMES.get(agent, "哈基米")
            sender = speaker_name if speaker_name else "你"
            short = text if len(text) <= 26 else text[:25] + "…"
            self.root.after(0, lambda s=f"{sender} → {who}: {short}": self._set_preview(s, "#F1F5F9"))

            # Route Mode 1: Always direct to desktop Agent
            if self.route_mode == "agent":
                self._escalate_to_desktop_agent(agent, text, gen, announce=False, speaker_name=speaker_name)
                return

            # Route Mode 2: Smart mode — check explicit operation trigger first (0ms latency!)
            if self.route_mode == "smart" and needs_explicit_agent(text):
                self._escalate_to_desktop_agent(agent, text, gen, announce=True, speaker_name=speaker_name)
                return

            # Fast conversational chat (~0.9s via DeepSeek fast brain)
            self.root.after(0, lambda: self._set_status(f"⚡ {who}极速回复中...", "#88C0D0"))
            allow_esc = self.route_mode == "smart"
            reply, agent_task = call_fast_chat_brain(
                agent, text, allow_escalate=allow_esc, speaker_name=speaker_name
            )
            if not self._is_current_gen(gen):
                return

            if agent_task:
                # AI fast-chat brain determined this requires real Agent tool execution!
                log(f"Smart escalation [{agent}] -> task={agent_task!r}")
                self._escalate_to_desktop_agent(agent, agent_task, gen, announce=True, speaker_name=speaker_name)
                return

            if reply:
                mem_file = (
                    DAFEIYU_MEMORY_FILE
                    if agent == "dafeiyu"
                    else (FANGYULONG_MEMORY_FILE if agent == "fangyulong" else HAKIMI_MEMORY_FILE)
                )
                append_memory(mem_file, text, reply)
                short_r = reply.replace("\n", " ")
                short_r = short_r if len(short_r) <= 28 else short_r[:27] + "…"
                tag = self._agent_display_with_spk(agent)
                color = {"dafeiyu": "#38BDF8", "fangyulong": "#34D399"}.get(agent, "#4ADE80")
                self.root.after(0, lambda s=f"{tag}: {short_r}", c=color: self._set_preview(s, c))
                self._speak_blocking(reply, agent=agent)
                if self._is_current_gen(gen):
                    self._extend_active_window()
        except Exception as e:
            log(f"dispatch error ({agent}): {e}")
            if self._is_current_gen(gen):
                self.root.after(0, lambda: self._set_status("⚠️ 网络连接异常，请重试", "#EBCB8B"))
        finally:
            if self._is_current_gen(gen):
                self._in_flight_llm = False

    def _escalate_to_codex_agent(self, task_text: str, gen: int, announce: bool = True, speaker_name: str = "") -> None:
        """Directly dispatch voice request to real OpenAI Codex CLI (白龙娘) asynchronously and speak the reply."""
        self.root.after(0, lambda: self._set_status("🐉 直连 白龙娘 (Codex)...", "#34D399"))
        if announce:
            threading.Thread(
                target=lambda: self._play_cached_wav(DRAGON_AGENT_ACK_WAV, "fangyulong", "收到，白龙娘马上动手处理！"),
                daemon=True,
            ).start()

        short = task_text if len(task_text) <= 24 else task_text[:23] + "…"
        self.root.after(0, lambda s=f"🐉 已发给 白龙娘(Codex): {short}": self._set_preview(s, "#6EE7B7"))
        if self._is_current_gen(gen):
            self._extend_active_window()

        def _bg_codex() -> None:
            try:
                reply = run_codex_voice_turn(task_text, speaker_name=speaker_name, effort="medium")
                if reply and self._is_current_gen(gen):
                    append_memory(FANGYULONG_MEMORY_FILE, task_text, reply)
                    short_r = reply.replace("\n", " ")
                    short_r = short_r if len(short_r) <= 28 else short_r[:27] + "…"
                    self.root.after(0, lambda s=f"🐉 白龙娘(Codex): {short_r}": self._set_preview(s, "#34D399"))
                    self._speak_blocking(reply, agent="fangyulong")
                    if self._is_current_gen(gen):
                        self._extend_active_window()
            except Exception as e:
                log(f"Codex voice agent error: {e}")
                if self._is_current_gen(gen):
                    self.root.after(0, lambda: self._set_status("⚠️ 白龙娘 Codex 调用失败", "#F87171"))
                    self._speak_blocking("白龙娘这边连接 Codex 出了一点小问题，请稍后再试一次。", agent="fangyulong", force=True)

        threading.Thread(target=_bg_codex, daemon=True).start()

    def _escalate_to_desktop_agent(self, agent: str, task_text: str, gen: int, announce: bool = True, speaker_name: str = "") -> None:
        """
        Directly focus the real desktop Agent composer via UIA (no manual clicking!),
        paste & send task_text while preserving clipboard. For 白龙娘, dispatches directly to Codex CLI.
        """
        if agent == "fangyulong":
            self._escalate_to_codex_agent(task_text, gen, announce=announce, speaker_name=speaker_name)
            return
        target = "dsh" if agent == "dafeiyu" else "antigravity"
        app_label = "DeepSeek Harness" if agent == "dafeiyu" else "Antigravity"
        self.root.after(0, lambda: self._set_status(f"🤖 直连 {app_label} Agent...", "#F59E0B"))

        if announce:
            wav = FISH_AGENT_ACK_WAV if agent == "dafeiyu" else HAKIMI_AGENT_ACK_WAV
            fb = "收到，转给大肥鱼代理去干活！" if agent == "dafeiyu" else "好嘞，直接交给桌面代理动手处理！"
            threading.Thread(target=lambda: self._play_cached_wav(wav, agent, fb), daemon=True).start()

        old_clip = get_clipboard_text()
        set_clipboard_text(task_text)
        sent_ts = time.time()
        res = self.uia.focus_composer(target, click_input=True, dry_run=False)
        log(f"UIA direct-to-Agent [{agent} -> {target}]: ok={res.get('ok')} method={res.get('method')} input={res.get('input_found')}")

        if not res.get("ok"):
            if old_clip is not None:
                set_clipboard_text(old_clip)
            self.root.after(0, lambda: self._set_status(f"⚠️ 未找到 {app_label} 窗口", "#BF616A"))
            self._speak_blocking(f"没找到{app_label}窗口，请确认它已打开。", agent=agent, force=True)
            return

        time.sleep(0.08)
        send_ctrl_v()
        if self.auto_send_var.get():
            time.sleep(0.10)
            send_enter()

        if old_clip is not None:
            time.sleep(0.15)
            set_clipboard_text(old_clip)

        short = task_text if len(task_text) <= 24 else task_text[:23] + "…"
        self.root.after(0, lambda s=f"🤖 已直连 {app_label}: {short}": self._set_preview(s, "#FCD34D"))

        # Keep conversation window alive right away (never drop mid-explanation!)
        if self._is_current_gen(gen):
            self._extend_active_window()

        # For DeepSeek Harness Agent: watch its session reply asynchronously WITHOUT blocking mic!
        if agent == "dafeiyu" and self.dsh_s6_tts_var.get():
            def _bg_watch_dsh():
                reply = wait_dsh_agent_reply(task_text, sent_ts, lambda: self.running and self._is_current_gen(gen))
                if reply and self._is_current_gen(gen):
                    short_r = reply.replace("\n", " ")
                    short_r = short_r if len(short_r) <= 26 else short_r[:25] + "…"
                    self.root.after(0, lambda s=f"大肥鱼Agent(S6): {short_r}": self._set_preview(s, "#38BDF8"))
                    self._speak_blocking(reply, agent="dafeiyu")
                    if self._is_current_gen(gen):
                        self._extend_active_window()

            threading.Thread(target=_bg_watch_dsh, daemon=True).start()

    def _hotkey_loop(self) -> None:
        self.hotkey_tid = kernel32.GetCurrentThreadId()
        ok2 = user32.RegisterHotKey(None, 2, MOD_CONTROL, VK_OEM_3)
        log(f"Hotkeys registered: Ctrl+`={bool(ok2)} (F2 disabled)")
        msg = MSG()
        try:
            while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                if msg.message == WM_HOTKEY and msg.wParam == 2:
                    self.root.after(0, self.toggle_recording)
        finally:
            if ok2:
                user32.UnregisterHotKey(None, 2)

    def _set_status(self, text: str, color: str = "#F1F5F9") -> None:
        if hasattr(self, "canvas") and hasattr(self, "_status_txt_item"):
            disp = text if len(text) <= 22 else text[:21] + "…"
            self.canvas.itemconfig(self._status_txt_item, text=disp, fill=color)

    def _update_meter(self, level: float) -> None:
        def _draw() -> None:
            if not hasattr(self, "canvas"):
                return
            bar_w = int((self._meter_w - 2) * max(0.0, min(1.0, level)))
            if self.active_agent == "dafeiyu":
                color = "#38BDF8" if level < 0.72 else "#FBBF24"
            elif self.active_agent == "fangyulong":
                color = "#34D399" if level < 0.72 else "#FBBF24"
            else:
                color = "#A78BFA" if level < 0.72 else "#FBBF24"
            self.canvas.coords(
                self.meter_bar,
                self._meter_x + 1,
                self._meter_y + 1,
                self._meter_x + 1 + bar_w,
                self._meter_y + self._meter_h - 1,
            )
            self.canvas.itemconfig(self.meter_bar, fill=color)

        self.root.after(0, _draw)

    def _stop_tts_now(self) -> None:
        self._next_req_gen()
        if not self.lock_agent:
            self.active_until = 0.0
        threading.Thread(target=stop_speaking, daemon=True).start()
        self._set_status("🔇 已停止播报", "#9CA3AF")

    def _test_current_speaker(self) -> None:
        agent = self.active_agent
        dub_code = self._agent_dub_lang(agent)
        dub_lbl = next((l for l, c in DUB_LANG_CHOICES if c == dub_code), dub_code)
        spk_lbl = self._speaker_for(agent)
        self._set_status(f"🔊 试音 {spk_lbl} ({dub_lbl})...", "#88C0D0")
        who = AGENT_NAMES.get(agent, "哈基米")
        test_txt = f"{who}试音，这个声音和语种怎么样？"
        threading.Thread(
            target=lambda t=test_txt, a=agent: self._speak_blocking(t, agent=a, force=True),
            daemon=True,
        ).start()

    def toggle_recording(self) -> None:
        if self.transcribing:
            return
        if not self.asr_ready:
            self._set_status("⏳ 识别引擎还在启动，请稍等...", "#EBCB8B")
            return
        if not self.recording:
            self._start_manual_recording()
        else:
            self._finish_manual_recording()

    def _start_manual_recording(self) -> None:
        if self.recording or self.transcribing:
            return
        GlassDropdown.close_any()
        self._next_req_gen()
        self.recording = True
        set_user_speaking_flag(True)
        who = self._agent_display_with_spk(self.active_agent)
        self._set_talk_btn_state("recording", f"⏹️ 正在听你对{who}说... (再按发送)")
        self._set_status("🔴 手动录音中...", "#FDA4AF")

        def _begin() -> None:
            stop_speaking()
            if self.mic_listener is not None:
                self.mic_listener.stop()
            sil_chunks, max_chunks = self._get_vad_params()

            def _on_manual_elapsed(sec: float) -> None:
                set_user_speaking_flag(True)
                self.root.after(0, lambda s=int(sec): self._set_status(f"🔴 录音中 ({s}s)...", "#FDA4AF"))

            self.recorder = WinMMRecorder(
                dev_id=self.mic_id,
                on_level=self._update_meter,
                on_auto_stop=lambda: self.root.after(0, self._finish_manual_recording),
                auto_stop_silence=True,
                end_silence_chunks=max(24, sil_chunks + 3),
                max_chunks=max(1800, max_chunks),
                on_elapsed=_on_manual_elapsed,
            )
            self.recorder.start()

        threading.Thread(target=_begin, daemon=True).start()

    def _finish_manual_recording(self) -> None:
        if not self.recording:
            return
        self.recording = False
        set_user_speaking_flag(False)
        self.transcribing = True
        self._set_talk_btn_state("busy", "⚡ 极速识别中...")
        self._set_status("⚡ SenseVoice 识别中...", "#FDE68A")
        threading.Thread(target=self._manual_transcribe_and_send, daemon=True).start()

    def _manual_transcribe_and_send(self) -> None:
        try:
            pcm = self.recorder.stop() if self.recorder else b""
            if self.recorder and self.recorder.error:
                err = self.recorder.error
                self.root.after(0, lambda: self._after_manual(err))
                return
            if len(pcm) < 6400:
                self.root.after(0, lambda: self._after_manual("说话时间太短，请再试一次"))
                return
            text, ms = "", 0
            asr_tag = "sv"
            if self.asr_mode == "hq" and load_siliconflow_api_key():
                self.root.after(0, lambda: self._set_status("🎯 Qwen3高精识别中...", "#93C5FD"))
                text, ms = transcribe_qwen3_asr(pcm)
                if text:
                    asr_tag = "qwen3"
            if not text:
                text, ms = self.asr.transcribe_pcm(pcm)
                asr_tag = "sv_fb" if self.asr_mode == "hq" else "sv"
            if text:
                fixed_text, fix_ms = proofread_asr_text(text, enable_llm=(self.asr_mode == "hq"))
                if fixed_text and fixed_text != text:
                    log(f"Manual ASR refine ({fix_ms}ms): {text!r} -> {fixed_text!r}")
                    text = fixed_text
            log(f"Manual ASR[{asr_tag}] ({ms}ms): {text!r}")
            if not text:
                self.root.after(0, lambda: self._after_manual("未识别到清晰语音"))
                return
            wake_agent, norm_text, query, is_bare = detect_wake_target(text)
            if self.lock_agent and wake_agent is not None and wake_agent != self.active_agent:
                wake_agent = None
                query = norm_text
                is_bare = False
            target_agent = self.active_agent if self.lock_agent else (wake_agent or self.active_agent)
            if wake_agent and not self.lock_agent:
                self._switch_agent(wake_agent)
            self.root.after(0, lambda: self._after_manual(""))
            gen = self._next_req_gen()
            self._extend_active_window()
            if wake_agent and is_bare:
                threading.Thread(target=self._ack_then_listen, args=(target_agent, gen), daemon=True).start()
            else:
                clean_q = query if (wake_agent and query) else norm_text
                self._dispatch_async(target_agent, clean_q, gen)
        except Exception as e:
            log(f"manual transcribe error: {e}")
            self.root.after(0, lambda: self._after_manual(f"识别出错: {e}"))
        finally:
            self.transcribing = False
            self._sync_mic_listener()

    def _after_manual(self, err: str) -> None:
        self._set_rim_state("idle")
        self._set_talk_btn_state("idle")
        if err:
            self._set_status(f"⚠️ {err}", "#FDE68A")

    def _on_close(self) -> None:
        GlassDropdown.close_any()
        self.running = False
        set_user_speaking_flag(False)
        try:
            if self.mic_listener is not None:
                self.mic_listener.stop()
        except Exception:
            pass
        try:
            self.asr.close()
        except Exception:
            pass
        try:
            self.uia.close()
        except Exception:
            pass
        try:
            if self.hotkey_tid:
                user32.PostThreadMessageW(self.hotkey_tid, WM_QUIT, 0, 0)
        except Exception:
            pass
        try:
            BAR_PID_FILE.unlink(missing_ok=True)
        except Exception:
            pass
        self.root.destroy()

    def run(self) -> None:
        self.root.mainloop()


def acquire_single_instance() -> bool:
    mutex = kernel32.CreateMutexW(None, False, "Global\\AntigravityInTangVoiceBarMutex")
    if kernel32.GetLastError() == 183:
        return False
    globals()["_SINGLE_INSTANCE_MUTEX"] = mutex
    try:
        BAR_PID_FILE.write_text(str(os.getpid()), encoding="utf-8")
    except Exception:
        pass
    return True


if __name__ == "__main__":
    if not acquire_single_instance():
        sys.exit(0)
    enroll_name = ""
    if "--enroll-name" in sys.argv:
        idx = sys.argv.index("--enroll-name")
        if idx + 1 < len(sys.argv):
            enroll_name = sys.argv[idx + 1]
    open_enroll = ("--open-enroll" in sys.argv) or bool(enroll_name)
    app = DualVoiceHubApp(auto_open_enroll=open_enroll, enroll_target_name=enroll_name)
    app.run()
