import os
from pathlib import Path

# 모델 ID는 현장에서 AI Studio 목록 확인 후 여기만 교체한다 (spec §3).
ANALYSIS_MODEL = "gemini-3.5-flash"       # 2.5-flash는 신규 키에 404 (2026-07 확인)
TTS_MODEL = "gemini-3.1-flash-tts-preview"

# TTS 전역 연기 지시 (변경 시 캐시 키가 바뀌어 자동 재생성됨)
TTS_STYLE = (
    "모든 화자는 첫 대사부터 마지막까지 같은 성우가 연기하듯 동일한 피치와 발성을 유지한다. "
    "감정은 목소리 자체를 바꾸지 말고 억양과 말의 속도로만 표현한다. "
    "여성 화자는 비음 없는 맑은 발성에 약간 높은 피치의 앳된 목소리. "
    "남성 화자는 고등학생의 자연스러운 청년 톤. "
    "말끝을 늘이지 않고 실제 대화하듯 약간 빠른 템포로 말한다. "
    "긴 대사일수록 늘어지지 않게 한다. "
    "과장된 연기는 하지 않는다."
)

# 목소리 프리셋 (spec §6-2). 순서 = 기본 배정 우선순위.
# 고등학생 캐릭터 통례: 여=Leda(Youthful)/Aoede(Breezy), 남=Puck(Upbeat) — 공식 문서 특성 기준
MALE_VOICES = ["Charon", "Puck", "Fenrir"]
FEMALE_VOICES = ["Leda", "Aoede", "Kore"]
NARRATOR_VOICE = "Zephyr"
VOICE_DESC = {
    "Puck": "밝고 경쾌", "Fenrir": "격정적", "Charon": "차분한 저음",
    "Leda": "앳된", "Aoede": "산뜻한", "Kore": "단단한 톤", "Zephyr": "밝은",
}

ROOT = Path(__file__).parent
CACHE_DIR = ROOT / "cache"
SAMPLES_DIR = ROOT / "samples"

MAX_CUTS = 6
MAX_SPEAKERS = 2

API_KEY = os.environ.get("GEMINI_API_KEY", "")
