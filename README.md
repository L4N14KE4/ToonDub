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
export GEMINI_API_KEY=...
.venv/bin/streamlit run app.py
```

## 아키텍처

```
[이미지 업로드 (1..6컷)]
        │
        ▼
[STEP 1: 대본 추출]  gemini-2.5-flash
  컷 이미지들 → Episode JSON (structured output)
        │
        ▼
[STEP 2: 캐스팅]  로컬 로직, API 불필요
  등장인물 → 성별/특징 기반 프리셋 목소리 매핑 (최대 2인)
        │
        ▼
[STEP 3: 컷별 더빙]  gemini-2.5-flash-preview-tts
  컷마다 1회 호출 → 멀티스피커 PCM 24kHz → WAV
        │
        ▼
[STEP 4: 뷰어]  Streamlit
  컷 이미지 + 대본 + 오디오 플레이어
```

모든 API 응답은 입력 해시로 `cache/`에 캐싱됩니다. 같은 입력을 재실행하면 API 호출 없이 즉시 결과가 나옵니다.

## 구성

| 파일 | 역할 |
|---|---|
| `app.py` | Streamlit UI + 파이프라인 오케스트레이션 |
| `config.py` | 모델 ID, 목소리 프리셋, 경로 상수 |
| `models.py` | Pydantic 스키마 (Episode/Cut/Line/Character) |
| `gemini_client.py` | 대본 추출, TTS 더빙, 캐시 |

기능 명세는 `toondub-spec.md` 참고.
