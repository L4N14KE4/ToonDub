import os
from pathlib import Path

# 모델 ID는 현장에서 AI Studio 목록 확인 후 여기만 교체한다 (spec §3).
ANALYSIS_MODEL = "gemini-3.5-flash"       # 2.5-flash는 신규 키에 404 (2026-07 확인)
TTS_MODEL = "gemini-3.1-flash-tts-preview"

# 목소리 프리셋 (spec §6-2)
MALE_VOICES = ["Puck", "Charon", "Fenrir"]
FEMALE_VOICES = ["Kore", "Aoede", "Leda"]
NARRATOR_VOICE = "Zephyr"

ROOT = Path(__file__).parent
CACHE_DIR = ROOT / "cache"
SAMPLES_DIR = ROOT / "samples"

MAX_CUTS = 6
MAX_SPEAKERS = 2

API_KEY = os.environ.get("GEMINI_API_KEY", "")
