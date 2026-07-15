"""통짜 이미지 뷰어: 컷 이미지를 이어붙인 한 장 + 컷별 ▶ 버튼 + 말풍선 클릭 재생.

말풍선을 누르면 해당 영역이 살짝 확대되며(bubble zoom) 그 대사 오디오가 재생된다.
좌표는 추출 단계가 컷 이미지 기준 0~1000으로 반환한 box를 %로 변환해 쓴다.
"""
import base64
import io
from pathlib import Path

import streamlit.components.v1 as components
from PIL import Image

DISPLAY_W = 680  # 이미지 표시 폭(px). 핫스팟은 %-좌표라 폭을 바꿔도 따라온다
GUTTER = 56      # ▶ 버튼이 놓이는 우측 여백(px)

CSS = f"""
body{{margin:0;font-family:sans-serif}}
#strip{{position:relative;width:{DISPLAY_W + GUTTER}px}}
.cut{{position:relative;width:{DISPLAY_W}px}}
.cut img{{display:block;width:100%}}
.bubble{{position:absolute;cursor:pointer;background-repeat:no-repeat;
  transition:transform .15s ease}}
.bubble.active{{transform:scale(1.12);border-radius:50%;z-index:2;
  box-shadow:0 4px 16px rgba(0,0,0,.35)}}  /* 50% = bbox 내접 타원 ≈ 말풍선 모양 */
.play{{position:absolute;right:-{GUTTER - 8}px;top:50%;transform:translateY(-50%);
  width:40px;height:40px;border-radius:50%;border:none;cursor:pointer;
  background:#ff4b4b;color:#fff;font-size:15px}}
"""

JS = """
document.querySelectorAll('.cut').forEach(cut => {
  const src = cut.querySelector('img').src;  // base64 중복 없이 확대용 배경 재사용
  cut.querySelectorAll('.bubble').forEach(b => b.style.backgroundImage = `url(${src})`);
});
let cur = null, curEl = null;
function stop() {
  if (cur) { cur.pause(); cur.currentTime = 0; }
  document.querySelectorAll('.active').forEach(e => e.classList.remove('active'));
  document.querySelectorAll('.play').forEach(b => b.textContent = '\\u25b6');
  cur = curEl = null;
}
document.querySelectorAll('[data-audio]').forEach(el => el.addEventListener('click', () => {
  const same = curEl === el;
  stop();
  if (same) return;
  cur = document.getElementById(el.dataset.audio);
  curEl = el;
  if (el.classList.contains('bubble')) el.classList.add('active');
  else el.textContent = '\\u23f8';
  cur.onended = stop;
  cur.play();
}));
"""


def _uri(mime: str, data: bytes) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def render(images: list[bytes], episode, cut_audio: dict, line_audio: dict):
    cuts = {c.index: c for c in episode.cuts}
    audio_srcs: dict[str, Path] = {}  # id → wav 경로 (컷/대사 공용)
    body, total_h = [], 0

    for i, png in enumerate(images):
        idx = i + 1
        w, h = Image.open(io.BytesIO(png)).size
        disp_h = round(h * DISPLAY_W / w)
        total_h += disp_h
        cut = cuts.get(idx)  # Gemini가 컷을 다르게 나눌 수 있음 → 없으면 이미지만

        if cut and cut_audio.get(cut.index):
            audio_srcs[f"c{cut.index}"] = cut_audio[cut.index]

        hotspots = []
        for j, line in enumerate(cut.lines if cut else []):
            if line.kind != "dialogue" or not line.box or len(line.box) != 4:
                continue
            y0, x0, y1, x1 = line.box
            bw, bh = x1 - x0, y1 - y0
            if bw <= 0 or bh <= 0:
                continue
            if (cut.index, j) in line_audio:
                aid = f"l{cut.index}_{j}"
                audio_srcs[aid] = line_audio[(cut.index, j)]
            elif f"c{cut.index}" in audio_srcs:
                aid = f"c{cut.index}"  # 대사별 분할 실패(폴백) 시 컷 오디오로 대체
            else:
                continue
            # 확대 시 밑그림과 같은 픽셀이 보이도록 하는 스프라이트 배경 좌표
            pos_x = x0 / (1000 - bw) * 100 if bw < 1000 else 0
            pos_y = y0 / (1000 - bh) * 100 if bh < 1000 else 0
            hotspots.append(
                f'<div class="bubble" data-audio="{aid}" '
                f'style="top:{y0 / 10}%;left:{x0 / 10}%;width:{bw / 10}%;height:{bh / 10}%;'
                f'background-size:{100000 / bw}% auto;'
                f'background-position:{pos_x}% {pos_y}%"></div>'
            )

        btn = (f'<button class="play" data-audio="c{cut.index}">▶</button>'
               if cut and f"c{cut.index}" in audio_srcs else "")
        body.append(
            f'<div class="cut"><img src="{_uri("image/png", png)}">'
            f'{"".join(hotspots)}{btn}</div>'
        )

    audio_tags = "".join(
        f'<audio id="{aid}" src="{_uri("audio/wav", Path(p).read_bytes())}"></audio>'
        for aid, p in audio_srcs.items()
    )
    # ponytail: base64 인라인 — 데모 규모(6컷/24kHz mono)용. 커지면 정적 파일 서빙으로
    html = (f"<style>{CSS}</style><div id='strip'>{''.join(body)}</div>"
            f"{audio_tags}<script>{JS}</script>")
    components.html(html, height=total_h + 8)
