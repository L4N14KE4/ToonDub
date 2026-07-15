"""ToonDub — Streamlit UI + 파이프라인 오케스트레이션."""
import streamlit as st

import config
from gemini_client import (build_profiles, cast_voices, extract_episode,
                           synthesize_cut, synthesize_episode)


def dub_all(episode, casting, profiles, api_key, status):
    """통짜 생성(한 테이크 → 일관성) 우선, 분할 실패 시 컷별 생성 폴백."""
    status.update(label="에피소드 통짜 더빙 중...")
    audio, hit = synthesize_episode(episode, casting, profiles, api_key)
    if audio is not None:
        return audio, {}, hit
    errors, audio = {}, {}
    for i, cut in enumerate(episode.cuts, 1):
        status.update(label=f"컷 {i}/{len(episode.cuts)} 더빙 중... (통짜 분할 실패 → 컷별 폴백)")
        try:
            audio[cut.index], hit = synthesize_cut(cut, casting, profiles, api_key)
        except Exception as e:  # 컷 단위 격리 — 나머지 컷은 계속 (spec §7)
            errors[cut.index] = str(e)
    return audio, errors, hit
from slicer import slice_strip

st.set_page_config(page_title="ToonDub", page_icon="🎧", layout="wide")
st.title("🎧 ToonDub — 읽는 웹툰에서, 듣는 웹툰으로")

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
        casting = cast_voices(episode.characters)
        profiles = build_profiles(episode.characters)
        audio, errors, tts_hit = dub_all(episode, casting, profiles, api_key, status)
        if tts_hit:
            hits.append("더빙")
        status.update(label="완료", state="complete")

    st.session_state.update(
        episode=episode, casting=casting, profiles=profiles, images=images,
        audio=audio, errors=errors, cache_hits=hits, api_key=api_key,
    )
    if hits:
        st.rerun()  # 사이드바 뱃지 반영

if "episode" in st.session_state:
    s = st.session_state
    episode, casting = s["episode"], s["casting"]

    st.header(episode.title)
    cols = st.columns(max(len(casting), 1))
    new_casting = dict(casting)
    for col, ch in zip(cols, episode.characters):
        if ch.name not in casting:
            continue
        pool = {"male": config.MALE_VOICES, "female": config.FEMALE_VOICES}.get(
            ch.gender, config.MALE_VOICES + config.FEMALE_VOICES
        )
        with col:
            st.markdown(f"**{ch.name}** — {ch.personality}")
            new_casting[ch.name] = st.pills(
                "목소리",
                list(dict.fromkeys(pool + [casting[ch.name]])),
                default=casting[ch.name],
                key=f"voice_{ch.name}",
                format_func=lambda v: f"{v} ({config.VOICE_DESC.get(v, '')})",
            ) or casting[ch.name]  # pills는 선택 해제 시 None → 기존 값 유지

    if new_casting != casting:  # 클릭 한 번 → 재더빙 (기존 조합은 캐시로 즉시)
        with st.status("새 목소리로 재더빙 중...") as status:
            audio, errors, _ = dub_all(episode, new_casting, s.get("profiles"),
                                       s.get("api_key", ""), status)
        s["casting"], s["audio"], s["errors"] = new_casting, audio, errors
        st.rerun()

    for cut in episode.cuts:
        st.divider()
        img_col, script_col = st.columns(2)
        if cut.index - 1 < len(s["images"]):  # Gemini가 컷을 다르게 나눌 수 있음
            img_col.image(s["images"][cut.index - 1], caption=f"컷 {cut.index}")
        else:
            img_col.caption(f"컷 {cut.index} (이미지 없음)")
        with script_col:
            st.caption(cut.scene)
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
