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
  등장인물 → 성별/특징 기반 프리셋 목소리 매핑 (최대 2인)
        │
        ▼
[STEP 3: 통짜 더빙]  gemini-3.1-flash-tts-preview
  에피소드 전체를 1회 호출로 녹음 (한 테이크 → 목소리 일관성)
  → 대사 글자 수 비례 예상 위치의 무음에서 대사별 분할
    (컷 오디오는 그 컷 대사들을 이어붙임, 원본 PCM도 캐시)
  → 분할 실패 시 컷마다 1회 호출로 자동 폴백
        │
        ▼
[STEP 4: 뷰어]  viewer.py (Streamlit HTML 컴포넌트)
  컷 이미지를 이어붙인 통짜 이미지 + 컷별 ▶ 버튼
  말풍선 클릭 → 살짝 확대(bubble zoom) + 그 대사 재생
  (말풍선 좌표는 STEP 1이 컷 기준 0~1000으로 추출한 box)
```

모든 API 응답은 입력 해시로 `cache/`에 캐싱됩니다. 같은 입력을 재실행하면 API 호출 없이 즉시 결과가 나옵니다.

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
