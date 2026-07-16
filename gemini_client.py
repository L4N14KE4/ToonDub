"""Gemini 호출: 대본 추출(STEP 1), 캐스팅(STEP 2), TTS(STEP 3) + 디스크 캐시."""
import array
import hashlib
import time
import wave
from pathlib import Path

from google import genai
from google.genai import types

from config import (ANALYSIS_MODEL, API_KEY, CACHE_DIR, DEFAULT_PROFILE,
                    FEMALE_VOICES, MALE_VOICES, MAX_SPEAKERS, TTS_MODEL,
                    TTS_STYLE, VOICE_DESC, VOICE_PRESETS)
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
8. kind="dialogue"인 대사는 말풍선의 경계 상자를 box=[ymin, xmin, ymax, xmax]로 적는다.
   좌표는 그 대사가 속한 컷 이미지 기준 0~1000 정규화 값. 말풍선이 안 보이면 box=null.
9. 각 인물의 외형(나이 인상·머리 모양·옷차림)과 대사 말투에서 목소리를 추정한다:
   age_group은 청년|중년|노년|학생|초등학생|유아 중 하나,
   voice_style은 성우에게 줄 연기 지시 한 줄 — 톤·피치·말투·속도를 구체적으로
   (예: "낮고 나른한 톤, 말끝을 흐리는 심드렁한 말투").
10. 각 이미지 앞에 "이미지 N:" 라벨이 붙어 있다. cuts 배열은 이미지와 반드시 1:1 대응하며,
   각 컷의 index는 그 라벨의 N(1부터 시작)과 정확히 같아야 한다. 컷 개수 = 이미지 개수.
   한 이미지를 여러 컷으로 나누거나 여러 이미지를 한 컷으로 합치지 않는다.
   (말풍선 box 좌표가 해당 번호 이미지에 그려지므로 어긋나면 안 된다.)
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
        parts: list = []
        for n, b in enumerate(images, 1):  # 라벨로 컷↔이미지 정렬을 앵커링 (규칙 10)
            parts += [f"이미지 {n}:", types.Part.from_bytes(data=b, mime_type="image/png")]
        resp = client.models.generate_content(
            model=ANALYSIS_MODEL,
            contents=parts + [EXTRACT_PROMPT],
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

    if ep.cuts and min(c.index for c in ep.cuts) == 0:
        for c in ep.cuts:  # 모델이 0부터 세면 뷰어의 1-기반 매핑이 전부 밀린다 → 보정
            c.index += 1

    CACHE_DIR.mkdir(exist_ok=True)
    path.write_text(ep.model_dump_json(indent=2))
    return ep, False


# 이 연령대만 프리셋 보이스로 자동 캐스팅. 청년·학생·미상은 풀 기본값(남 Charon, 여 Leda).
# ponytail: 모델 보이스 추천은 실행마다 흔들려서 제거 — 톤 뉘앙스는 voice_style이 프롬프트로 반영
DISTINCT_AGES = {"중년", "노년", "초등학생", "유아"}


def cast_voices(characters: list[Character]) -> dict[str, str]:
    """뚜렷한 연령대만 프리셋 보이스, 그 외는 성별 풀 기본값 순서대로."""
    male, female = MALE_VOICES.copy(), FEMALE_VOICES.copy()
    casting = {}
    for c in characters[:MAX_SPEAKERS]:
        age = getattr(c, "age_group", None)
        preset = VOICE_PRESETS.get((age, c.gender))
        if age in DISTINCT_AGES and preset and preset[0] not in casting.values():
            casting[c.name] = preset[0]
        else:
            pool = {"male": male, "female": female}.get(c.gender)
            if not pool:  # unknown이거나 해당 풀 소진 → 남은 풀에서
                pool = male if len(male) >= len(female) else female
            casting[c.name] = pool.pop(0)
        for p in (male, female):  # 배정된 보이스는 풀에서 제거 (중복 배정 방지)
            if casting[c.name] in p:
                p.remove(casting[c.name])
    return casting


def build_profiles(characters: list[Character]) -> dict[str, str]:
    """컷마다 독립 호출되는 TTS에 매번 같은 톤 기준점을 주기 위한 화자 프로필.

    연령대 프리셋 톤(추정 성공 시) + 추정 목소리 스타일 + 성격 한 줄을 합친다.
    """
    profiles = {}
    for c in characters:
        age = getattr(c, "age_group", None)
        preset = VOICE_PRESETS.get((age, c.gender))
        # 프리셋 프로필은 프리셋 보이스가 실제 캐스팅되는 연령대에서만 (cast_voices와 같은 규칙).
        # 기본 캐스팅(Charon 저음)에 청년 프리셋의 '밝고 경쾌' 문구가 붙으면
        # 남성 대사 피치가 여성 음역까지 끌려 올라간다 (sample2 실측)
        base = (preset[1] if preset and age in DISTINCT_AGES
                else DEFAULT_PROFILE.get(c.gender))
        profiles[c.name] = ", ".join(
            filter(None, [base, getattr(c, "voice_style", ""), c.personality]))
    return profiles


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
                       api_key: str = "") -> tuple[dict[int, Path] | None,
                                                   dict[tuple[int, int], Path], bool]:
    """에피소드 전체를 1회 TTS 호출로 뽑고 대사 사이 침묵에서 대사별로 분할.

    한 테이크 안에서 화자 목소리가 유지되므로 컷별 독립 호출보다 일관성이 좋다.
    컷 오디오는 그 컷 대사 세그먼트들을 이어붙여 만든다 (마커 침묵은 분할 시 제거됨).
    분할 실패/API 오류 시 (None, {}, False) 반환 → 호출부가 컷별 생성으로 폴백.
    반환: ({cut.index: wav_path}, {(cut.index, 라인 인덱스): wav_path}, 캐시 히트 여부)
    """
    speakers = list(casting)[:MAX_SPEAKERS]
    # (컷, cut.lines 안의 원본 인덱스, 라인) — 말풍선 클릭 재생이 이 인덱스로 오디오를 찾는다
    entries = [
        (c, j, l)
        for c in episode.cuts
        for j, l in enumerate(c.lines)
        if l.kind == "dialogue" and l.speaker in speakers
    ]
    if not entries:
        return {}, {}, False

    profile = "; ".join(f"{s}: {profiles[s]}" for s in speakers
                        if profiles and s in profiles)
    parts, prev_cut = [], None
    for c, j, l in entries:
        text = f"{l.speaker}: ({l.emotion}) {l.text}"
        if c is not prev_cut:
            text = f"[장면 — {c.scene}]\n{text}"
            prev_cut = c
        parts.append(text)
    prompt = (
        f"연기 지시: {TTS_STYLE}\n"
        + (f"화자 고정 프로필(모든 대사에서 이 톤 유지): {profile}\n" if profile else "")
        # 화자 명단을 명시(공식 멀티스피커 예시 형식) — 라벨↔보이스 결합이 풀려
        # 짧은 추임새가 상대 화자 목소리로 새는 것을 줄인다 (sample2 실측)
        + f"다음 웹툰 에피소드 전체를 화자 {', '.join(speakers)}의 대화로 한 번에 "
          "이어서 연기해 주세요. 각 화자는 자기 이름이 붙은 대사만, 처음 정해진 자기 "
          "목소리로만 말합니다. 괄호는 감정 지시입니다. "
          "'(3초간 완전한 침묵)' 표시에서는 반드시 3초 동안 아무 소리도 내지 마세요.\n\n"
        + "\n\n(3초간 완전한 침묵)\n\n".join(parts)
    )

    key = cache_key(TTS_MODEL, prompt, *(f"{s}={casting[s]}" for s in speakers))
    cut_paths = {c.index: CACHE_DIR / f"{key}_c{c.index}.wav" for c, _, _ in entries}
    line_paths = {(c.index, j): CACHE_DIR / f"{key}_c{c.index}_l{j}.wav"
                  for c, j, _ in entries}
    if all(p.exists() for p in [*cut_paths.values(), *line_paths.values()]):
        return cut_paths, line_paths, True
    fail_marker = CACHE_DIR / f"{key}.fail"
    if fail_marker.exists():  # 이 조합은 분할 실패 이력 → 매번 재시도하지 않고 즉시 폴백
        return None, {}, False

    pcm_path = CACHE_DIR / f"{key}.pcm"
    if pcm_path.exists():  # 통짜 원본 PCM 캐시 — 분할 로직만 바뀌면 API 재호출 없이 재분할
        pcm = pcm_path.read_bytes()
    else:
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
            return None, {}, False  # 폴백은 호출부에서
        CACHE_DIR.mkdir(exist_ok=True)
        pcm_path.write_bytes(pcm)

    weights = [len(l.text) for _, _, l in entries]
    segments = _split_pcm_at_silence(pcm, weights)
    CACHE_DIR.mkdir(exist_ok=True)
    if segments is None:
        fail_marker.touch()
        return None, {}, False
    per_cut: dict[int, list[bytes]] = {}
    for (c, j, _), seg in zip(entries, segments):
        pcm_to_wav(seg, str(line_paths[(c.index, j)]))
        segs = per_cut.setdefault(c.index, [])
        if not segs or segs[-1] is not seg:  # 병합(공유) 세그먼트는 컷 오디오에 1번만
            segs.append(seg)
    for idx, segs in per_cut.items():
        pcm_to_wav(b"".join(segs), str(cut_paths[idx]))
    return cut_paths, line_paths, False


PEN_SCALE = 50  # 짧은 무음 경계 벌점의 분모 — 실측 두 테이크 기준 50에서 모두 정렬
                # (5~10은 줄여 발음된 마커를 병합으로 밀어냄, 무한대는 초반 미세 무음을 오선택)


def _split_pcm_at_silence(pcm: bytes, weights: list[int], rate: int = 24000,
                          thresh: int = 500, min_silence: float = 0.5) -> list[bytes] | None:
    """무음 후보 중 어떤 것이 대사 경계(마커)인지 글자 수 가중 DP로 고른다.

    길이 임계값만으로는 모델이 줄여 발음한 마커(실측 ~0.76s)와 배우가 대사
    안에서 끄는 긴 쉼(실측 ~1.07s)을 구분할 수 없다 → 모든 무음(≥0.5s)을
    경계 후보로 두고, 대사별 기대 발화 길이(글자 수 비례)와 가장 잘 맞는
    경계 조합을 선택한다. 3초 지시보다 많이 짧은 무음을 경계로 쓰면 벌점 —
    글자 수 근거가 충분할 때만 채택된다. 마커가 아예 소실된 경계는 이웃
    대사와 같은 구간을 공유(빈 세그먼트 → 다음 세그먼트 공유)로 처리.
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
    if not runs:
        return None  # 무음 전무 — 오분할보다 컷별 폴백이 낫다

    total = len(samples)
    pos = [0] + [(a + b) // 2 for a, b in runs] + [total]  # 경계 후보 위치
    dur = [0] + [b - a for a, b in runs] + [0]
    K = len(pos) - 1
    acc = [0]
    for d in dur[1:]:
        acc.append(acc[-1] + d)

    def speech(a: int, b: int) -> int:  # 후보 a→b 구간의 발화량 (경계 무음 절반씩 제외)
        return max(0, (pos[b] - pos[a]) - (acc[b - 1] - acc[a])
                   - dur[a] // 2 - dur[b] // 2)

    total_speech = max(1, speech(0, K))
    n = len(weights)
    exp = [w / sum(weights) * total_speech for w in weights]
    # 짧은 무음 경계 벌점: 글자 수 신호가 주, 벌점은 동률 깨기 수준.
    # ponytail: 오분할 재발 시 PEN_SCALE부터 조정 (클수록 벌점 약함)
    pen = [max(0, int(2.5 * rate) - d) // PEN_SCALE for d in dur]
    # 대사 구간 안에 긴 침묵(>1.5s ≈ 마커)을 삼키면 벌점 — 연기용 쉼(≤1.5s)은 무료.
    # 글자 수 합이 우연히 맞아도 진짜 마커를 건너뛴 배정이 이기지 못하게 한다.
    swal = [0]
    for d in dur[1:]:
        swal.append(swal[-1] + max(0, d - int(1.5 * rate)))
    INF = float("inf")
    dp = [[INF] * (K + 1) for _ in range(n + 1)]
    back = [[0] * (K + 1) for _ in range(n + 1)]
    dp[0][0] = 0.0
    for i in range(1, n + 1):
        ks = range(K, K + 1) if i == n else range(K)  # 마지막 대사만 끝(K)에서 종료
        for k in ks:
            for kp in range(k + 1):
                if dp[i - 1][kp] == INF:
                    continue
                c = (dp[i - 1][kp] + abs(speech(kp, k) - exp[i - 1])
                     + (swal[k - 1] - swal[kp] if k > kp else 0)
                     + (pen[k] if i < n else 0)
                     # 대사 통삼킴(빈 세그먼트)은 마커가 정말 소실됐을 때의 최후 수단 —
                     # 실제 무음 후보가 있으면 그쪽이 이기도록 고정 벌점 (진짜? 삼킴 실측)
                     + (rate if k == kp else 0))
                if c < dp[i][k]:
                    dp[i][k], back[i][k] = c, kp
    if dp[n][K] > total_speech:  # 전체적으로 크게 어긋남 = 정렬 실패 → 폴백
        return None
    picks, k = [K], K
    for i in range(n, 0, -1):
        k = back[i][k]
        picks.append(k)
    bounds = [pos[k] for k in reversed(picks)]

    pad = int(0.2 * rate)
    out = []
    for a, b in zip(bounds, bounds[1:]):
        seg = samples[a:b]
        first = next((i for i, s in enumerate(seg) if not -thresh < s < thresh), 0)
        last = next((len(seg) - i for i, s in enumerate(reversed(seg))
                     if not -thresh < s < thresh), len(seg))
        out.append(seg[max(0, first - pad):min(len(seg), last + pad)].tobytes())
    for i in range(len(out) - 2, -1, -1):
        if not out[i]:  # 마커 소실로 병합된 대사 → 다음 세그먼트 공유 (is로 중복 제거됨)
            out[i] = out[i + 1]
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
