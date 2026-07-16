"""ToonDub — Streamlit UI + 파이프라인 오케스트레이션."""
import time

import streamlit as st

import config
from gemini_client import (build_profiles, cast_voices, extract_episode,
                           synthesize_cut, synthesize_episode)


def dub_all(episode, casting, profiles, api_key, status):
    """통짜 생성(한 테이크 → 일관성) 우선, 분할 실패 시 컷별 생성 폴백."""
    status.update(label="에피소드 더빙 중...")
    audio, line_audio, hit = synthesize_episode(episode, casting, profiles, api_key)
    if audio is not None:
        return audio, line_audio, {}, hit
    errors, audio = {}, {}
    for i, cut in enumerate(episode.cuts, 1):
        status.update(label=f"컷 {i}/{len(episode.cuts)} 더빙 중... (통짜 분할 실패 → 컷별 폴백)")
        try:
            audio[cut.index], hit = synthesize_cut(cut, casting, profiles, api_key)
        except Exception as e:  # 컷 단위 격리 — 나머지 컷은 계속 (spec §7)
            errors[cut.index] = str(e)
    return audio, {}, errors, hit  # 폴백은 대사별 오디오 없음 → 말풍선은 컷 오디오 재생
from slicer import slice_strip
import viewer

st.set_page_config(page_title="ToonDub", page_icon="🎧", layout="wide")
st.title("ToonDub — 읽는 웹툰에서, 듣는 웹툰으로")

if "episode" not in st.session_state:  # 첫 방문 랜딩 안내 — 결과가 생기면 숨김
    st.markdown("##### 웹툰 이미지를 올리면, AI가 성우처럼 연기하는 오디오 드라마로 만들어 드립니다.")
    c1, c2, c3 = st.columns(3)
    c1.markdown("**1. 업로드** 🖼️\n\n웹툰 컷 이미지 여러 장, 또는 세로로 긴 스크롤 원본 한 장을 그대로 올리세요. 컷은 자동으로 나눠 드립니다.")
    c2.markdown("**2. AI 더빙** 🎙️\n\nAI가 말풍선의 대사와 말하는 캐릭터를 알아내고, 캐릭터마다 어울리는 목소리를 골라 감정을 담아 연기합니다.")
    c3.markdown("**3. 듣기** 🎧\n\n말풍선을 누르면 그 대사가 바로 재생됩니다. 목소리가 마음에 안 들면 클릭 한 번으로 바꿔서 다시 들을 수 있어요.")
    st.divider()

with st.sidebar:
    api_key = st.text_input("GEMINI_API_KEY", value=config.API_KEY, type="password")
    st.caption(f"분석 모델: `{config.ANALYSIS_MODEL}`")
    st.caption(f"TTS 모델: `{config.TTS_MODEL}`")
    if st.session_state.get("cache_hits"):
        st.success("cached: " + ", ".join(st.session_state["cache_hits"]))

files = st.file_uploader(
    "웹툰 컷 이미지 (PNG/JPG, 세로 스크롤 원본 1장도 가능)",
    type=["png", "jpg", "jpeg"],
    accept_multiple_files=True,
)

if files and st.button("▶ 오디오 드라마 만들기", type="primary"):
    images = [c for f in files for c in slice_strip(f.getvalue())]
    if len(images) > config.MAX_CUTS:
        st.warning(f"{len(images)}컷 중 앞 {config.MAX_CUTS}컷만 사용합니다")
        images = images[: config.MAX_CUTS]

    hits = []
    with st.status("대본 추출 중...", expanded=False) as status:
        episode, hit = extract_episode(images, api_key)
        if hit:
            hits.append("대본")
            time.sleep(2)  # ponytail: 캐시 히트가 즉시 끝나면 안 돌린 것처럼 보임 → 실제 호출처럼 로딩 연출
        casting = cast_voices(episode.characters)
        profiles = build_profiles(episode.characters)
        audio, line_audio, errors, tts_hit = dub_all(episode, casting, profiles, api_key, status)
        if tts_hit:
            hits.append("더빙")
            time.sleep(2)  # "에피소드 더빙 중..." 라벨 상태로 머묾
        status.update(label="완료", state="complete")

    st.session_state.update(
        episode=episode, casting=casting, profiles=profiles, images=images,
        audio=audio, line_audio=line_audio, errors=errors, cache_hits=hits, api_key=api_key,
        # 추정 연령대를 선택 상태로 미리 심어 첫 렌더에서 프리셋 재적용이 안 일어나게 함
        age_sel={c.name: getattr(c, "age_group", None) for c in episode.characters},
    )
    if hits:
        st.rerun()  # 사이드바 뱃지 반영

if "episode" in st.session_state:
    s = st.session_state
    episode, casting = s["episode"], s["casting"]

    st.header(episode.title)
    cols = st.columns(max(len(casting), 1))
    new_casting = dict(casting)
    new_profiles = dict(s.get("profiles") or {})
    ages = s.setdefault("age_sel", {})
    for col, ch in zip(cols, episode.characters):
        if ch.name not in casting:
            continue
        gkey = ch.gender if ch.gender in ("male", "female") else "female"
        pool = {"male": config.MALE_VOICES, "female": config.FEMALE_VOICES}.get(
            ch.gender, config.MALE_VOICES + config.FEMALE_VOICES
        )
        presets = [v for (_, g), (v, _) in config.VOICE_PRESETS.items() if g == gkey]
        inferred = getattr(ch, "age_group", None)
        with col:
            st.markdown(f"**{ch.name}** — {ch.personality}")
            if getattr(ch, "voice_style", ""):
                st.caption(f"추정 목소리: {ch.voice_style}")
            extra = [casting[ch.name]]  # 현재 보이스(풀 밖 프리셋 보이스 포함)는 항상 선택지에
            age = st.pills("연령대", config.AGE_GROUPS, key=f"age_{ch.name}",
                           default=inferred if inferred in config.AGE_GROUPS else None)
            if age and age != ages.get(ch.name):  # 프리셋 선택 → 보이스+프로필 동시 적용
                voice, prompt = config.VOICE_PRESETS[(age, gkey)]
                new_profiles[ch.name] = ", ".join(filter(None, [prompt, ch.personality]))
                taken = {v for n, v in new_casting.items() if n != ch.name}
                if voice in taken:  # 다른 캐릭터와 같은 보이스가 되면 미사용 보이스로
                    voice = next((v for v in presets + pool if v not in taken), voice)
                st.session_state[f"voice_{ch.name}"] = voice  # 아래 목소리 pills 동기화
                extra.append(voice)
            ages[ch.name] = age
            new_casting[ch.name] = st.pills(
                "목소리",
                list(dict.fromkeys(pool + extra)),
                default=casting[ch.name],
                key=f"voice_{ch.name}",
                format_func=lambda v: f"{v} ({config.VOICE_DESC.get(v, '')})",
            ) or casting[ch.name]  # pills는 선택 해제 시 None → 기존 값 유지

    # 클릭 한 번 → 재더빙 (기존 조합은 캐시로 즉시)
    if new_casting != casting or new_profiles != (s.get("profiles") or {}):
        with st.status("새 목소리로 재더빙 중...") as status:
            audio, line_audio, errors, _ = dub_all(episode, new_casting, new_profiles,
                                                   s.get("api_key", ""), status)
        s["casting"], s["profiles"] = new_casting, new_profiles
        s["audio"], s["line_audio"], s["errors"] = audio, line_audio, errors
        st.rerun()

    st.caption("말풍선이나 그 옆 ▶를 누르면 해당 대사가 재생됩니다 (컷 전체 재생은 아래 '대본'에서)")
    viewer.render(s["images"], episode, s["audio"], s.get("line_audio", {}))

    with st.expander("대본"):
        for cut in episode.cuts:
            st.markdown(f"**컷 {cut.index}** — {cut.scene}")
            for line in cut.lines:
                if line.kind == "dialogue":
                    st.markdown(f"**{line.speaker}** ({line.emotion}): {line.text}")
                else:
                    st.markdown(f"*{'[효과음] ' if line.kind == 'sfx' else ''}{line.text}*")
            path = s["audio"].get(cut.index)
            if path:
                st.audio(str(path))
            elif cut.index in s["errors"]:
                st.error(f"더빙 실패: {s['errors'][cut.index]}")
                if st.button("재시도", key=f"retry{cut.index}"):
                    try:
                        p, _ = synthesize_cut(cut, casting, s.get("profiles"), s.get("api_key", ""))
                        s["audio"][cut.index] = p
                        del s["errors"][cut.index]
                        st.rerun()
                    except Exception as e:
                        st.error(str(e))
            else:
                st.caption("(대사 없음)")
