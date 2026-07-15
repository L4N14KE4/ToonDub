import os
from pathlib import Path

# 모델 ID는 현장에서 AI Studio 목록 확인 후 여기만 교체한다 (spec §3).
ANALYSIS_MODEL = "gemini-3.5-flash"       # 2.5-flash는 신규 키에 404 (2026-07 확인)
TTS_MODEL = "gemini-3.1-flash-tts-preview"

# TTS 전역 연기 지시 (변경 시 캐시 키가 바뀌어 자동 재생성됨)
# 성별·나이 지시는 여기 넣지 않는다 — 연령대 프리셋(VOICE_PRESETS)의 프로필과 충돌함
TTS_STYLE = (
    "모든 화자는 첫 대사부터 마지막까지 같은 성우가 연기하듯 동일한 피치와 발성을 유지한다. "
    "감정은 목소리 자체를 바꾸지 말고 억양과 말의 속도로만 표현한다. "
    "말끝을 늘이지 않고 실제 대화하듯 약간 빠른 템포로 말한다. "
    "긴 대사일수록 늘어지지 않게 한다. "
    "과장된 연기는 하지 않는다."
)

# 목소리 풀 (spec §6-2). 순서 = 기본 배정 우선순위 (맨 앞이 기본값).
# 앞 3개 = 기존 기본, 뒤 2개 = 인기 보이스 (남성은 저음 위주로 선별).
MALE_VOICES = ["Charon", "Puck", "Fenrir", "Algieba", "Orus"]
FEMALE_VOICES = ["Leda", "Aoede", "Kore", "Zephyr", "Despina"]
NARRATOR_VOICE = "Zephyr"
VOICE_DESC = {
    "Puck": "밝고 경쾌", "Fenrir": "격정적", "Charon": "차분한 저음",
    "Leda": "앳된", "Aoede": "산뜻한", "Kore": "단단한 톤", "Zephyr": "밝은",
    "Algieba": "부드러운 저음", "Orus": "묵직한", "Despina": "매끄러운",
    "Algenib": "낮고 거친", "Gacrux": "원숙한", "Sadachbia": "활기찬",
    "Laomedeia": "명랑한", "Achernar": "부드러운",
}

# 연령대 미선택 시 화자 기본 프로필 (기존 TTS_STYLE의 성별 지시를 프로필로 이동.
# 프리셋 선택 시 이 값 대신 프리셋 프롬프트가 쓰인다). 남성은 저음을 약간 섞는다.
DEFAULT_PROFILE = {
    "male": "남성. 고등학생의 자연스러운 청년 톤에 약간 낮은 저음",
    "female": "여성. 비음 없는 맑은 발성에 약간 높은 피치의 앳된 목소리",
}

# 연령대×성별 프리셋: 성별·나이의 기본은 보이스 선택, 세부 연기는 프로필 프롬프트.
# 공식 문서엔 성별 표기가 없어 커뮤니티 청음 교차 검증 기준으로 선정
# (성별 판정이 엇갈리는 Sulafat/Pulcherrima는 제외).
# 아이 전용 보이스는 없음 → 초등/유아는 앳된 보이스 + 나이 프롬프트로 연기 (더빙 관행).
AGE_GROUPS = ["청년", "중년", "노년", "학생", "초등학생", "유아"]
VOICE_PRESETS = {  # (연령대, 성별) → (voice, 화자 고정 프로필)
    ("청년", "male"): ("Puck", "20대 청년 남성. 밝고 자연스러운 톤에 약간 낮은 저음, 가볍고 경쾌한 일상 대화 속도."),
    ("청년", "female"): ("Zephyr", "20대 청년 여성. 맑고 밝은 톤, 자연스러운 대화 속도."),
    ("중년", "male"): ("Charon", "40대 중년 남성. 차분하고 낮은 톤, 여유 있는 속도, 신뢰감 있는 발성."),
    ("중년", "female"): ("Kore", "40대 중년 여성. 단단하고 안정된 톤, 차분한 속도."),
    ("노년", "male"): ("Algenib", "70대 노인 남성. 낮고 거친 목소리, 느린 속도, 연륜 있는 말투."),
    ("노년", "female"): ("Gacrux", "70대 노인 여성. 원숙한 중저음, 느리고 부드러운 말투."),
    ("학생", "male"): ("Fenrir", "고등학생 남학생. 에너지 넘치는 톤, 변성기를 지난 약간 낮은 목소리, 약간 빠른 속도."),
    ("학생", "female"): ("Leda", "고등학생 여학생. 앳되고 발랄한 톤, 밝은 억양."),
    ("초등학생", "male"): ("Sadachbia", "10살 초등학생 남자아이. 높고 앳된 톤, 아이다운 억양."),
    ("초등학생", "female"): ("Laomedeia", "10살 초등학생 여자아이. 높고 명랑한 톤, 아이다운 억양."),
    ("유아", "male"): ("Leda", "5살 남자아이. 아주 높고 여린 목소리, 짧고 단순한 억양."),
    ("유아", "female"): ("Achernar", "5살 여자아이. 아주 높고 부드러운 목소리, 천천히 또박또박."),
}
assert set(VOICE_PRESETS) == {(a, g) for a in AGE_GROUPS for g in ("male", "female")}
assert all(v in VOICE_DESC for v, _ in VOICE_PRESETS.values())

ROOT = Path(__file__).parent
CACHE_DIR = ROOT / "cache"
SAMPLES_DIR = ROOT / "samples"

MAX_CUTS = 6
MAX_SPEAKERS = 2

API_KEY = os.environ.get("GEMINI_API_KEY", "")
