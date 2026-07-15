# ToonDub (툰덥) — 웹툰 오디오 드라마 변환기 기능명세서

> Google Cloud Study Jam Hackathon 2026.07.16 / Track 1: Gemini in Entertainment
> 개발 시간: 전날 밤에 4시간, 행사 당일 2시간 (13:20–15:20, 제출물 3종 포함)
> 이 문서는 Claude Code 작업 지시서를 겸한다. "빌드 순서" 섹션의 순서대로 구현할 것.

---

## 1. 컨셉

**한 줄 정의**: 웹툰 컷 이미지를 업로드하면 Gemini가 화자·대사·감정을 추출하고, 캐릭터별 성우 목소리로 더빙된 오디오 드라마로 자동 변환하는 웹 서비스.

**태그라인**: "읽는 웹툰에서, 듣는 웹툰으로"

**문제 정의 (Impact 심사 대응)**
- 한국 웹툰 산업은 글로벌 콘텐츠 수출의 핵심이지만, 콘텐츠가 '시각 매체'에 갇혀 있다.
- 오디오 드라마화는 검증된 2차 시장이지만 성우 캐스팅·녹음 비용 때문에 최상위 IP만 제작된다.
- 시각장애인은 웹툰 콘텐츠에 사실상 접근할 수 없다 (대체텍스트 부재).
- ToonDub은 이 변환 비용을 0에 가깝게 만들어 (1) 중소 웹툰 IP의 오디오 시장 진출, (2) 접근성, (3) 운전·운동 중 '귀로 보는 웹툰'이라는 새 소비 형태를 연다.

**창의성 포인트 (Creativity 심사 대응)**
- 단순 TTS 낭독이 아니라, 멀티모달 이해(누가 말하는지, 어떤 감정인지, 어떤 상황인지)를 기반으로 캐릭터별 목소리와 연기 톤을 자동 배정하는 '자동 더빙 감독' 콘셉트.
- 이미지 이해 → 구조화 추출 → 감정 연기 TTS로 이어지는 Gemini 멀티모달 파이프라인을 정면으로 시연.

**기술 데모 포인트 (Technical Demo 심사 대응)**
- 업로드 → 분석 → 더빙 → 재생까지 클릭 3번 이내, 에러 없이 완주하는 것이 최우선 목표.
- 모든 API 응답을 디스크에 캐싱하는 데모 모드로 현장 네트워크 장애에도 시연 가능.

---

## 2. 범위 (스코프를 절대 넘지 말 것)

### P0 — 필수 (이것만 되면 제출 가능)
1. 웹툰 컷 이미지 여러 장 업로드 (PNG/JPG, 최대 6컷)
2. Gemini 이미지 이해 + structured output으로 컷별 대본 추출 (화자/대사/감정/상황)
3. 등장인물별 목소리 자동 배정 (최대 2인) + 컷 단위 멀티스피커 TTS 더빙 생성
4. 컷 이미지와 오디오를 나란히 보여주는 뷰어 (컷별 재생 버튼)
5. API 응답 디스크 캐시 (동일 입력 재실행 시 API 호출 생략 — 데모 보험)

### P1 — 시간 남으면 (우선순위 순)
1. 내레이션 지원 (지문을 내레이터 단독 음성으로 별도 생성, 대사 앞에 순차 재생)
2. 전체 에피소드 WAV 하나로 합쳐 다운로드 버튼 (PCM 이어붙이기, ffmpeg 불필요)
3. 추출된 대본 JSON을 화면에서 수정 후 재더빙
4. 캐릭터별 목소리 수동 선택 드롭다운

### P2 — 하지 말 것 (구현 금지, 발표 때 "로드맵"으로만 언급)
- BGM/효과음 생성, 자동 재생 슬라이드쇼, 영상 export, 다국어 더빙, 3인 이상 화자, 회원/저장 기능

---

## 3. 기술 스택

| 구분 | 선택 | 이유 |
|---|---|---|
| 프론트+서버 | Streamlit (단일 app.py 중심) | 120분 내 UI 완성 가능한 유일한 선택 |
| LLM SDK | `google-genai` (pip install google-genai) | 공식 Python SDK |
| 분석 모델 | `gemini-2.5-flash` | 이미지 이해 + structured output, 속도 우선 |
| TTS 모델 | `gemini-2.5-flash-preview-tts` | 멀티스피커(최대 2인) 지원, 한국어 지원 |
| 스키마 | Pydantic v2 | response_schema로 직접 전달 |
| 오디오 | 표준 라이브러리 `wave` | PCM→WAV 래핑, 외부 의존성 없음 |

> **주의**: 모델 ID는 2026년 7월 현재 변경되었을 수 있다. 반드시 `config.py`의 상수로 분리하고, 현장에서 AI Studio 모델 목록 확인 후 상수만 교체할 수 있게 할 것. TTS 후속 모델이 있으면 그것을 우선 사용.

---

## 4. 아키텍처 / 파이프라인

```
[이미지 업로드 (1..6컷)]
        │
        ▼
[STEP 1: 대본 추출]  gemini-2.5-flash
  입력: 컷 이미지들 + 추출 프롬프트
  출력: Episode JSON (structured output)
        │
        ▼
[STEP 2: 캐스팅]  (로컬 로직, API 불필요)
  등장인물 목록 → 성별/특징 기반 프리셋 목소리 매핑 (최대 2인)
        │
        ▼
[STEP 3: 컷별 더빙]  gemini-2.5-flash-preview-tts
  컷마다 1회 호출: 해당 컷 대사 → 멀티스피커 오디오 (PCM 24kHz)
  → wave 모듈로 WAV 파일 저장 (cache/ 하위)
        │
        ▼
[STEP 4: 뷰어]  Streamlit
  컷 이미지 + 대본 텍스트 + st.audio 플레이어를 컷 순서대로 표시
```

- 모든 API 호출은 `입력 해시 → cache/{hash}.json 또는 .wav` 캐시를 먼저 확인한다.
- 컷별 TTS를 병렬화하지 않는다 (쿼터/레이트리밋 리스크). 순차 호출 + 진행 표시.

---

## 5. 데이터 모델

```python
# models.py
from pydantic import BaseModel
from typing import Literal

class Line(BaseModel):
    speaker: str          # 등장인물 이름 (내레이션은 "내레이터")
    text: str             # 대사 원문 (말풍선 텍스트)
    emotion: str          # 예: "화남", "설렘", "덤덤함" — TTS 연기 지시에 사용
    kind: Literal["dialogue", "narration", "sfx"]

class Cut(BaseModel):
    index: int            # 1부터
    scene: str            # 한 문장 상황 요약 (내레이션 소재)
    lines: list[Line]

class Character(BaseModel):
    name: str
    gender: Literal["male", "female", "unknown"]
    personality: str      # 목소리 톤 배정용 한 줄 설명

class Episode(BaseModel):
    title: str
    characters: list[Character]   # 최대 2인만 대사 화자로 사용
    cuts: list[Cut]
```

---

## 6. Gemini 호출 명세

### 6-1. 대본 추출 (STEP 1)

```python
from google import genai
from google.genai import types

client = genai.Client(api_key=API_KEY)

EXTRACT_PROMPT = """당신은 웹툰을 오디오 드라마로 각색하는 전문 각색가입니다.
첨부된 웹툰 컷 이미지들을 순서대로 분석해 오디오 드라마 대본을 추출하세요.

규칙:
1. 말풍선 텍스트는 원문 그대로 추출한다 (오탈자 수정 금지).
2. 말풍선 꼬리, 위치, 캐릭터 외형으로 화자를 일관되게 식별한다. 같은 인물은 모든 컷에서 같은 이름을 쓴다.
3. 이름이 명시되지 않으면 외형 기반 별칭을 부여한다 (예: "안경 쓴 남자").
4. 각 대사의 감정을 연기 지시가 가능한 수준으로 구체적으로 적는다 (예: "억울함을 참는", "들뜬").
5. 대사 없는 장면 묘사는 kind="narration", speaker="내레이터"로 1문장 이내 작성한다.
6. 효과음 텍스트(쿵, 두근 등)는 kind="sfx"로 분류한다.
7. 주요 등장인물은 최대 2명까지만 characters에 등록한다.
"""

def extract_episode(images: list[bytes]) -> Episode:
    parts = [types.Part.from_bytes(data=b, mime_type="image/png") for b in images]
    resp = client.models.generate_content(
        model=ANALYSIS_MODEL,
        contents=parts + [EXTRACT_PROMPT],
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=Episode,
        ),
    )
    return resp.parsed
```

### 6-2. 캐스팅 (STEP 2, 로컬)

```python
# 프리셋 (남성 후보 / 여성 후보 / 내레이터 고정)
MALE_VOICES = ["Puck", "Charon", "Fenrir"]
FEMALE_VOICES = ["Kore", "Aoede", "Leda"]
NARRATOR_VOICE = "Zephyr"
```
- characters 순서대로 성별에 맞는 목소리를 앞에서부터 배정. unknown이면 남은 풀에서 배정.
- 결과: `{캐릭터이름: voice_name}` dict. 세션 상태에 저장.

### 6-3. 컷별 멀티스피커 TTS (STEP 3)

**이 API는 문법이 틀리기 쉬우니 아래 스니펫을 그대로 사용할 것.**

```python
import wave

def synthesize_cut(cut: Cut, casting: dict[str, str]) -> bytes:
    # 해당 컷의 dialogue 라인만 사용 (P0). 화자 최대 2인.
    speakers = list({l.speaker for l in cut.lines if l.kind == "dialogue"})[:2]
    script = "\n".join(
        f"{l.speaker}: {l.text}"
        for l in cut.lines if l.kind == "dialogue" and l.speaker in speakers
    )
    style = "; ".join(
        f"{l.speaker}는 '{l.emotion}' 감정으로 연기"
        for l in cut.lines if l.kind == "dialogue" and l.speaker in speakers
    )
    prompt = f"다음 웹툰 장면의 대화를 자연스러운 한국어 연기로 읽어주세요. {style}.\n\n{script}"

    resp = client.models.generate_content(
        model=TTS_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                multi_speaker_voice_config=types.MultiSpeakerVoiceConfig(
                    speaker_voice_configs=[
                        types.SpeakerVoiceConfig(
                            speaker=name,
                            voice_config=types.VoiceConfig(
                                prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                    voice_name=casting[name]
                                )
                            ),
                        )
                        for name in speakers
                    ]
                )
            ),
        ),
    )
    return resp.candidates[0].content.parts[0].inline_data.data  # raw PCM

def pcm_to_wav(pcm: bytes, path: str):
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)      # mono
        wf.setsampwidth(2)      # 16-bit
        wf.setframerate(24000)  # 24kHz
        wf.writeframes(pcm)
```

**예외 케이스**
- 컷에 화자가 1명뿐이면: speaker_voice_configs에 1명만 넣는다 (멀티스피커 config 그대로 사용 가능하되, 에러 시 single `voice_config`로 폴백).
- 컷에 dialogue가 0개면: TTS를 건너뛰고 뷰어에 "(대사 없음)" 표시. P1에서 내레이션으로 대체.
- 내레이션(P1): `speaker="내레이터"` 단독 싱글스피커 호출로 따로 생성, 뷰어에서 대사 오디오 앞에 별도 플레이어로 배치.

### 6-4. 캐시 (STEP 공통)

```python
import hashlib, json, os

def cache_key(*parts: bytes | str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p if isinstance(p, bytes) else p.encode())
    return h.hexdigest()[:16]
```
- 추출: `cache/{key}.json`에 Episode 저장/로드
- TTS: `cache/{key}.wav`에 저장/로드
- 캐시 히트 시 사이드바에 "cached" 뱃지 표시 (심사 때 "재현성/비용 최적화"로 설명 가능)

---

## 7. UI 명세 (Streamlit, 단일 페이지)

```
┌──────────────────────────────────────────┐
│  🎧 ToonDub — 읽는 웹툰에서, 듣는 웹툰으로   │
│  [사이드바] API 키 입력(기본: env), 모델 표시 │
├──────────────────────────────────────────┤
│  1) 이미지 업로더 (multiple, png/jpg, ≤6)   │
│  2) [▶ 오디오 드라마 만들기] 버튼            │
│     └ progress: 대본 추출 중 → 컷 1/N 더빙 중 │
├──────────────────────────────────────────┤
│  결과 헤더: 에피소드 제목 + 캐스팅 보드        │
│   "지훈 → Puck (저음, 무뚝뚝)" 형태 카드      │
├──────────────────────────────────────────┤
│  컷 #1  [이미지]  │  대본(화자: 대사, 감정)    │
│                  │  [st.audio 플레이어]      │
│  컷 #2  ...                                │
└──────────────────────────────────────────┘
```

- 상태는 `st.session_state`에 보관 (episode, casting, audio_paths) — 리런 시 재호출 방지.
- 에러는 컷 단위로 격리: 컷 3 TTS 실패해도 컷 1·2는 정상 표시하고 실패 컷에 재시도 버튼.

---

## 8. 파일 구조

```
toondub/
├── app.py            # Streamlit UI + 파이프라인 오케스트레이션
├── config.py         # 모델 ID, 목소리 프리셋, 경로 상수
├── models.py         # Pydantic 스키마
├── gemini_client.py  # extract_episode, synthesize_cut, 캐시 로직
├── samples/          # 데모용 웹툰 컷 이미지 (오늘 밤 준비)
├── cache/            # gitignore
├── requirements.txt  # streamlit, google-genai, pydantic
├── .env.example      # GEMINI_API_KEY=
└── README.md         # 프로젝트 소개(제출물 1번 겸용) + 실행법 + 아키텍처 그림
```

---

## 9. 에러 핸들링 / 폴백 체인

| 상황 | 대응 |
|---|---|
| structured output 파싱 실패 | 1회 재시도 → 실패 시 raw text를 json.loads 시도 → 실패 시 에러 표시 |
| TTS 쿼터/레이트리밋 (429) | 5초 대기 후 1회 재시도 → 실패 컷은 스킵하고 계속 진행 |
| 멀티스피커 config 에러 | 싱글스피커 voice_config로 폴백 (첫 화자 목소리로 전체 낭독) |
| 네트워크 전면 장애 | 캐시된 샘플 결과로 데모 (samples/ 입력은 사전 캐시 생성해 리포에 포함) |

---

## 10. 실행 / 환경

```bash
pip install -r requirements.txt
export GEMINI_API_KEY=...   # 현장 배부 계정 키
streamlit run app.py
```

---

## 11. 수용 기준 (Acceptance Criteria)

- [ ] samples/의 4컷 이미지로 업로드→추출→더빙→재생 전 과정이 에러 없이 완료된다
- [ ] 두 등장인물이 서로 다른 목소리로 재생된다
- [ ] 같은 입력 재실행 시 API 호출 없이 캐시로 즉시 결과가 나온다
- [ ] 대사 없는 컷이 섞여 있어도 전체 흐름이 죽지 않는다
- [ ] README만 보고 제3자가 실행 가능하다

---

## 12. 데모 영상 시나리오 (90초)

1. (10초) 문제 제기: 웹툰 컷 보여주며 "이 콘텐츠는 눈으로만 소비됩니다"
2. (15초) 이미지 4컷 업로드 → 버튼 클릭
3. (20초) 추출된 대본 + 캐스팅 보드 화면 (Gemini가 화자·감정까지 잡아낸 것 강조)
4. (30초) 컷별 재생 — 두 캐릭터 목소리가 다른 것, 감정 연기가 들어간 것을 들려줌
5. (15초) 임팩트 마무리: 접근성·중소 IP 오디오 시장 + P2 로드맵 한 줄

---

## 13. 빌드 순서 (Claude Code 작업 지시)

각 단계 완료 시 커밋. 커밋 메시지는 영어 한 줄.

1. **스캐폴딩** (10분): 파일 구조 생성, requirements, config, models.py, README 골격
2. **STEP 1 구현** (15분): extract_episode + 캐시. samples 이미지로 CLI 테스트 스크립트로 검증
3. **STEP 3 구현** (20분): synthesize_cut + pcm_to_wav + 폴백. WAV 재생 확인
4. **UI 조립** (25분): app.py 전체 플로우 + 세션 상태 + 진행 표시
5. **에러 격리 + 캐시 뱃지** (10분)
6. **README 완성 + 샘플 캐시 생성 커밋** (10분)
7. 남은 시간: P1 항목을 위 우선순위 순서로

> 원칙: 어떤 단계든 예정 시간의 1.5배를 초과하면 해당 기능을 단순화하고 다음 단계로 넘어간다. 뷰어가 뜨는 상태를 항상 유지한다 (main 브랜치는 항상 실행 가능).
