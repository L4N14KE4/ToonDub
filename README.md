# 🎧 ToonDub (툰덥)

> 읽는 웹툰에서, 듣는 웹툰으로

웹툰 컷 이미지를 업로드하면 Gemini가 화자·대사·감정을 추출하고, 캐릭터별 성우 목소리로 더빙된 오디오 드라마로 자동 변환합니다.

Google Cloud Study Jam Hackathon 2026.07.16 / Track 1: Gemini in Entertainment

## 왜 만들었나

한국 웹툰은 글로벌 콘텐츠 수출의 핵심이지만 '시각 매체'에 갇혀 있습니다. 오디오 드라마화는 검증된 2차 시장인데도 성우 캐스팅·녹음 비용 때문에 최상위 IP만 제작됩니다. 시각장애인은 대체텍스트 부재로 웹툰에 사실상 접근할 수 없습니다.

ToonDub은 변환 비용을 0에 가깝게 만들어 (1) 중소 웹툰 IP의 오디오 시장 진출, (2) 접근성, (3) 운전·운동 중 '귀로 보는 웹툰'이라는 새 소비 형태를 엽니다.

## 실행

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
export GEMINI_API_KEY=...   # AI Studio 키 (https://aistudio.google.com/apikey)
.venv/bin/streamlit run app.py
```

UI 없이 전 과정을 CLI로 검증하려면 (`samples/` 이미지 사용):

```bash
.venv/bin/python test_pipeline.py
```

`samples/sample.jpg`에 대한 API 응답 캐시가 리포에 포함되어 있어, 같은 샘플은 API 키·네트워크 없이도 즉시 재생됩니다 (데모 보험).

## 아키텍처

```
[이미지 업로드 (1..6컷)]
        │
        ▼
[STEP 0: 컷 분할]  slicer.py (로컬)
  세로 스크롤 원본 → 흰 여백 기준 최대 6컷
        │
        ▼
[STEP 1: 대본 추출]  gemini-3.5-flash
  컷 이미지들 → Episode JSON (structured output)
        │
        ▼
[STEP 2: 캐스팅]  로컬 로직, API 불필요
  등장인물 → 성별·추정 연령대 기반 목소리 배정 (최대 2인)
        │
        ▼
[STEP 3: 더빙]  gemini-3.1-flash-tts-preview
  에피소드 전체를 1회 호출로 녹음 (한 테이크 → 목소리 일관성)
  대사 사이마다 무음 마커를 지시해 녹음
  → 무음 후보 중 글자 수 가중 DP로 마커를 골라 대사별 분할
    (컷 오디오는 그 컷 대사들을 이어붙임, 원본 PCM도 캐시)
  → 분할 실패 시 컷마다 1회 호출로 자동 폴백
        │
        ▼
[STEP 4: 뷰어]  viewer.py (Streamlit HTML 컴포넌트)
  컷 이미지를 이어붙인 통짜 이미지 + 컷별 ▶ 버튼
  말풍선 클릭 → 실제 풍선 윤곽만 살짝 확대(bubble zoom) + 그 대사 재생
  (STEP 1이 추출한 컷 기준 0~1000 box를 로컬 플러드필로
   실제 풍선 모양에 스냅 — 컷 경계에 걸친 풍선도 탐색)
```

모든 API 응답은 입력 해시로 `cache/`에 캐싱됩니다. 같은 입력을 재실행하면 API 호출 없이 즉시 결과가 나옵니다.

## 목소리 캐스팅 & 연령대 프리셋

목소리의 **음색은 프리빌트 보이스 선택**이, **연기 뉘앙스는 프롬프트**가 담당합니다 (`config.py`).

**자동 캐스팅 규칙** — 대본 추출 시 인물의 외형·말투에서 연령대(`age_group`)와 목소리 인상(`voice_style`)을 함께 추정하고:

- 기본값: 남 **Charon**(차분한 저음) / 여 **Leda**(앳된) — 청년·학생·연령 미상은 항상 이 값 (결정적)
- 뚜렷한 연령대(**중년·노년·초등학생·유아**)만 아래 프리셋 보이스로 자동 배정
- 추정된 `voice_style`은 화자 고정 프로필로 TTS 프롬프트에 들어가 연기 톤을 잡음

**연령대×성별 프리셋 12종** (`config.VOICE_PRESETS`, 보이스 + 한국어 연기 프롬프트 세트):

| 연령대 | 남 | 여 |
|---|---|---|
| 청년 | Puck (밝고 경쾌) | Zephyr (밝은) |
| 중년 | Charon (차분한 저음) | Kore (단단한 톤) |
| 노년 | Algenib (낮고 거친) | Gacrux (원숙한) |
| 학생 | Fenrir (격정적) | Leda (앳된) |
| 초등학생 | Sadachbia (활기찬) | Laomedeia (명랑한) |
| 유아 | Leda + 소년 프롬프트 | Achernar (부드러운) |

아이 전용 프리빌트 보이스는 없어서 초등학생·유아는 앳된 보이스에 나이 명시 프롬프트를 얹어 연기시킵니다 (여성 성우가 소년을 연기하는 더빙 관행과 동일). 보이스 성별 분류는 공식 문서에 없어 커뮤니티 청음 비교로 교차 검증했고, 판정이 엇갈리는 보이스(Sulafat 등)는 제외했습니다.

**UI에서 바꾸기** — 캐릭터 카드의 **연령대 pill**을 누르면 프리셋 보이스+프롬프트가 한 번에 적용되고, **목소리 pill**(성별당 5종 + 프리셋 보이스)로 음색만 따로 바꿀 수 있습니다. 클릭 즉시 재더빙되며 이미 들어본 조합은 캐시로 바로 재생됩니다.

## 구성

| 파일 | 역할 |
|---|---|
| `app.py` | Streamlit UI + 파이프라인 오케스트레이션 |
| `config.py` | 모델 ID, 목소리 프리셋, 경로 상수 |
| `models.py` | Pydantic 스키마 (Episode/Cut/Line/Character) |
| `gemini_client.py` | 대본 추출, TTS 더빙, 캐시 |
| `viewer.py` | 통짜 이미지 뷰어 (컷별 ▶, 말풍선 클릭 재생) |
| `slicer.py` | 세로 스크롤 원본 자동 컷 분할 |
| `test_pipeline.py` | CLI 전 과정 검증 + 사전 캐시 생성 |

모델 ID는 `config.py` 상수로만 관리합니다 — 모델이 바뀌면 그 파일만 수정하면 됩니다.

기능 명세는 `toondub-spec.md` 참고.
