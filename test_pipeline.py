"""CLI 검증: samples/ → 분할 → 추출 → 캐스팅 → 컷별 더빙. GEMINI_API_KEY 필요.

이 스크립트 실행이 데모 보험용 사전 캐시 생성을 겸한다 (spec §9).
"""
import sys

from config import MAX_CUTS, SAMPLES_DIR
from gemini_client import (build_profiles, cast_voices, extract_episode,
                           synthesize_cut, synthesize_episode)
from slicer import slice_strip


def main():
    files = sorted(SAMPLES_DIR.glob("*.jpg")) + sorted(SAMPLES_DIR.glob("*.png"))
    if not files:
        sys.exit(f"samples/ 에 이미지가 없습니다: {SAMPLES_DIR}")

    images = [c for f in files for c in slice_strip(f.read_bytes())][:MAX_CUTS]
    print(f"[1/3] 분할: 파일 {len(files)}개 → {len(images)}컷")

    ep, hit = extract_episode(images)
    print(f"[2/3] 추출{' (캐시)' if hit else ''}: {ep.title!r}")
    for c in ep.characters:
        print(f"      인물: {c.name} ({c.gender}) — {c.personality}")

    casting = cast_voices(ep.characters)
    profiles = build_profiles(ep.characters)
    for name, voice in casting.items():
        print(f"      캐스팅: {name} → {voice}")

    audio, line_audio, hit = synthesize_episode(ep, casting, profiles)
    if audio is not None:
        for cut in ep.cuts:
            path = audio.get(cut.index)
            if path is None:
                print(f"[3/3] 컷 {cut.index}: (대사 없음)")
            else:
                kb = path.stat().st_size // 1024
                n = sum(1 for ci, _ in line_audio if ci == cut.index)
                print(f"[3/3] 컷 {cut.index}: {path.name} {kb}KB, 대사 {n}개"
                      f" (통짜{', 캐시' if hit else ''})")
        return

    print("[3/3] 통짜 분할 실패 → 컷별 폴백")
    for cut in ep.cuts:
        try:
            path, hit = synthesize_cut(cut, casting, profiles)
        except Exception as e:
            print(f"[3/3] 컷 {cut.index}: 실패 — {e}")
            continue
        if path is None:
            print(f"[3/3] 컷 {cut.index}: (대사 없음)")
        else:
            kb = path.stat().st_size // 1024
            print(f"[3/3] 컷 {cut.index}: {path.name} {kb}KB{' (캐시)' if hit else ''}")


if __name__ == "__main__":
    main()
