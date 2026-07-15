"""Gemini 호출: 대본 추출(STEP 1), 캐스팅(STEP 2), TTS(STEP 3) + 디스크 캐시."""
import array
import hashlib
import time
import wave
from pathlib import Path

from google import genai
from google.genai import types

from config import (ANALYSIS_MODEL, API_KEY, CACHE_DIR, FEMALE_VOICES,
                    MALE_VOICES, MAX_SPEAKERS, TTS_MODEL, TTS_STYLE)
from models import Character, Cut, Episode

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

_client: genai.Client | None = None


def get_client(api_key: str = "") -> genai.Client:
    global _client
    if _client is None:
        _client = genai.Client(api_key=api_key or API_KEY)
    return _client


def cache_key(*parts: bytes | str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p if isinstance(p, bytes) else p.encode())
    return h.hexdigest()[:16]


def extract_episode(images: list[bytes], api_key: str = "") -> tuple[Episode, bool]:
    """반환: (에피소드, 캐시 히트 여부)"""
    path = CACHE_DIR / f"{cache_key(ANALYSIS_MODEL, EXTRACT_PROMPT, *images)}.json"
    if path.exists():
        return Episode.model_validate_json(path.read_text()), True

    client = get_client(api_key)

    def call() -> Episode | None:
        resp = client.models.generate_content(
            model=ANALYSIS_MODEL,
            contents=[types.Part.from_bytes(data=b, mime_type="image/png") for b in images]
                     + [EXTRACT_PROMPT],
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                response_schema=Episode,
            ),
        )
        return resp.parsed or Episode.model_validate_json(resp.text)

    try:
        ep = call()
    except Exception:
        ep = call()  # 파싱/일시 오류 1회 재시도 (spec §9)

    CACHE_DIR.mkdir(exist_ok=True)
    path.write_text(ep.model_dump_json(indent=2))
    return ep, False


def cast_voices(characters: list[Character]) -> dict[str, str]:
    male, female = MALE_VOICES.copy(), FEMALE_VOICES.copy()
    casting = {}
    for c in characters[:MAX_SPEAKERS]:
        pool = {"male": male, "female": female}.get(c.gender)
        if not pool:  # unknown이거나 해당 풀 소진 → 남은 풀에서
            pool = male if len(male) >= len(female) else female
        casting[c.name] = pool.pop(0)
    return casting


def build_profiles(characters: list[Character]) -> dict[str, str]:
    """컷마다 독립 호출되는 TTS에 매번 같은 톤 기준점을 주기 위한 화자 프로필."""
    gender_ko = {"male": "남성", "female": "여성"}
    return {
        c.name: ", ".join(filter(None, [gender_ko.get(c.gender), c.personality]))
        for c in characters
    }


def synthesize_cut(cut: Cut, casting: dict[str, str],
                   profiles: dict[str, str] | None = None,
                   api_key: str = "") -> tuple[Path | None, bool]:
    """반환: (WAV 경로, 캐시 히트 여부). 대사 없는 컷은 (None, False)."""
    # set은 순서가 비결정이라 캐시 키가 흔들린다 → dict.fromkeys로 등장 순서 유지
    speakers = [s for s in dict.fromkeys(
        l.speaker for l in cut.lines if l.kind == "dialogue"
    ) if s in casting][:MAX_SPEAKERS]
    script = "\n".join(
        f"{l.speaker}: {l.text}"
        for l in cut.lines if l.kind == "dialogue" and l.speaker in speakers
    )
    if not script:
        return None, False
    style = "; ".join(
        f"{l.speaker}는 '{l.emotion}' 감정으로 연기"
        for l in cut.lines if l.kind == "dialogue" and l.speaker in speakers
    )
    # TTS 모델은 system_instruction 미지원(400) → 전역 톤 지시를 프롬프트 선두에 넣는다
    profile = "; ".join(f"{s}: {profiles[s]}" for s in speakers
                        if profiles and s in profiles)
    prompt = (f"연기 지시: {TTS_STYLE}\n"
              + (f"화자 고정 프로필(모든 대사에서 이 톤 유지): {profile}\n" if profile else "")
              + f"다음 웹툰 장면의 대화를 자연스러운 한국어 연기로 읽어주세요. {style}.\n\n{script}")

    path = CACHE_DIR / f"{cache_key(TTS_MODEL, prompt, *(f'{s}={casting[s]}' for s in speakers))}.wav"
    if path.exists():
        return path, True

    client = get_client(api_key)
    multi = _multi_speech_config(speakers, casting)
    try:
        pcm = _generate_audio(client, prompt, multi)
    except Exception as e:
        if "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e):
            time.sleep(5)  # 레이트리밋 → 5초 대기 후 1회 재시도 (spec §9)
            pcm = _generate_audio(client, prompt, multi)
        else:  # 멀티스피커 config 에러 → 싱글스피커 폴백 (spec §9)
            single = types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=casting[speakers[0]]
                    )
                )
            )
            pcm = _generate_audio(client, prompt, single)

    CACHE_DIR.mkdir(exist_ok=True)
    pcm_to_wav(pcm, str(path))
    return path, False


def synthesize_episode(episode: Episode, casting: dict[str, str],
                       profiles: dict[str, str] | None = None,
                       api_key: str = "") -> tuple[dict[int, Path] | None, bool]:
    """에피소드 전체를 1회 TTS 호출로 뽑고 장면 간 침묵에서 컷별로 분할.

    한 테이크 안에서 화자 목소리가 유지되므로 컷별 독립 호출보다 일관성이 좋다.
    분할 실패/API 오류 시 (None, False) 반환 → 호출부가 컷별 생성으로 폴백.
    반환: ({cut.index: wav_path}, 캐시 히트 여부)
    """
    dialogue_cuts = [
        c for c in episode.cuts
        if any(l.kind == "dialogue" and l.speaker in casting for l in c.lines)
    ]
    if not dialogue_cuts:
        return {}, False
    speakers = list(casting)[:MAX_SPEAKERS]

    profile = "; ".join(f"{s}: {profiles[s]}" for s in speakers
                        if profiles and s in profiles)
    blocks = []
    for c in dialogue_cuts:
        lines = "\n".join(f"{l.speaker}: ({l.emotion}) {l.text}"
                          for l in c.lines
                          if l.kind == "dialogue" and l.speaker in speakers)
        blocks.append(f"[장면 — {c.scene}]\n{lines}")
    prompt = (
        f"연기 지시: {TTS_STYLE}\n"
        + (f"화자 고정 프로필(모든 대사에서 이 톤 유지): {profile}\n" if profile else "")
        + "다음 웹툰 에피소드 전체를 한 번에 이어서 연기해 주세요. 괄호는 감정 지시입니다. "
          "'(3초간 완전한 침묵)' 표시에서는 반드시 3초 동안 아무 소리도 내지 마세요.\n\n"
        + "\n\n(3초간 완전한 침묵)\n\n".join(blocks)
    )

    key = cache_key(TTS_MODEL, prompt, *(f"{s}={casting[s]}" for s in speakers))
    paths = {c.index: CACHE_DIR / f"{key}_c{c.index}.wav" for c in dialogue_cuts}
    if all(p.exists() for p in paths.values()):
        return paths, True
    fail_marker = CACHE_DIR / f"{key}.fail"
    if fail_marker.exists():  # 이 조합은 분할 실패 이력 → 매번 재시도하지 않고 즉시 폴백
        return None, False

    client = get_client(api_key)
    try:
        try:
            pcm = _generate_audio(client, prompt, _multi_speech_config(speakers, casting))
        except Exception as e:
            if "429" not in str(e) and "RESOURCE_EXHAUSTED" not in str(e):
                raise
            time.sleep(5)
            pcm = _generate_audio(client, prompt, _multi_speech_config(speakers, casting))
    except Exception:
        return None, False  # 폴백은 호출부에서

    weights = [
        sum(len(l.text) for l in c.lines
            if l.kind == "dialogue" and l.speaker in speakers)
        for c in dialogue_cuts
    ]
    segments = _split_pcm_at_silence(pcm, weights)
    CACHE_DIR.mkdir(exist_ok=True)
    if segments is None:
        (CACHE_DIR / f"{key}.pcm").write_bytes(pcm)  # 분할 실패 원인 분석용 덤프
        fail_marker.touch()
        return None, False
    for c, seg in zip(dialogue_cuts, segments):
        pcm_to_wav(seg, str(paths[c.index]))
    return paths, False


def _split_pcm_at_silence(pcm: bytes, weights: list[int], rate: int = 24000,
                          thresh: int = 500, min_silence: float = 0.5) -> list[bytes] | None:
    """장면별 대사 글자 수 비례 예상 위치에 가장 가까운 무음에서 분할.

    모델이 지시한 3초 침묵을 그대로 지키지 않아(실측 최장 ~1초) 무음 길이만으로는
    장면 경계와 문장 사이 쉼을 구분할 수 없다 → 대본 길이를 위치 사전정보로 쓴다.
    """
    samples = array.array("h", pcm)
    if len(weights) == 1:
        return [pcm]
    min_run = int(min_silence * rate)
    runs, start = [], None
    for i, s in enumerate(samples):
        if -thresh < s < thresh:
            start = i if start is None else start
        else:
            if start is not None and i - start >= min_run:
                runs.append((start, i))
            start = None
    mids = [(a + b) // 2 for a, b in runs]

    total, total_w, acc = len(samples), sum(weights), 0
    bounds = [0]
    for w in weights[:-1]:
        acc += w
        expected = total * acc // total_w
        cands = [m for m in mids if m > bounds[-1] + rate // 2]
        if not cands:
            return None
        pick = min(cands, key=lambda m: abs(m - expected))
        if abs(pick - expected) > max(2 * rate, int(total * 0.2)):
            return None  # 예상 위치 근처에 무음이 없음 — 오분할보다 폴백이 낫다
        bounds.append(pick)
    bounds.append(total)
    pad = int(0.2 * rate)
    out = []
    for a, b in zip(bounds, bounds[1:]):
        seg = samples[a:b]
        first = next((i for i, s in enumerate(seg) if not -thresh < s < thresh), 0)
        last = next((len(seg) - i for i, s in enumerate(reversed(seg))
                     if not -thresh < s < thresh), len(seg))
        out.append(seg[max(0, first - pad):min(len(seg), last + pad)].tobytes())
    return out


def _multi_speech_config(speakers: list[str], casting: dict[str, str]) -> types.SpeechConfig:
    return types.SpeechConfig(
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
    )


def _generate_audio(client: genai.Client, prompt: str, speech_config) -> bytes:
    resp = client.models.generate_content(
        model=TTS_MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=speech_config,
        ),
    )
    return resp.candidates[0].content.parts[0].inline_data.data  # raw PCM


def pcm_to_wav(pcm: bytes, path: str):
    with wave.open(path, "wb") as wf:
        wf.setnchannels(1)      # mono
        wf.setsampwidth(2)      # 16-bit
        wf.setframerate(24000)  # 24kHz
        wf.writeframes(pcm)
