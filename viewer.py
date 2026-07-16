"""통짜 이미지 뷰어: 컷 이미지를 이어붙인 한 장 + 말풍선별 ▶ 버튼 + 말풍선 클릭 재생.

말풍선을 누르면 해당 영역이 살짝 확대되며(bubble zoom) 그 대사 오디오가 재생된다.
좌표는 추출 단계가 컷 이미지 기준 0~1000으로 반환한 box를 %로 변환해 쓴다.
"""
import base64
import io
from functools import lru_cache
from pathlib import Path

import streamlit.components.v1 as components
from PIL import Image, ImageChops, ImageDraw, ImageFilter

DISPLAY_W = 520  # 이미지 표시 폭(px). 핫스팟은 %-좌표라 폭을 바꿔도 따라온다
GUTTER = 56      # ▶ 버튼이 놓이는 우측 여백(px)

CSS = f"""
body{{margin:0;font-family:sans-serif}}
#strip{{position:relative;width:{DISPLAY_W + GUTTER}px;margin:0 auto}}
.cut{{position:relative;width:{DISPLAY_W}px}}
.cut img{{display:block;width:100%}}
.bubble{{position:absolute;cursor:pointer;background-repeat:no-repeat;
  transition:transform .15s ease}}
.bubble.active{{transform:scale(1.12);z-index:2;
  filter:drop-shadow(0 4px 10px rgba(0,0,0,.4))}}  /* drop-shadow는 마스크 모양을 따라간다 */
.bubble.ellipse.active{{border-radius:50%}}  /* 마스크 추출 실패 시 내접 타원 폴백 */
.play{{position:absolute;right:-{GUTTER - 8}px;top:50%;transform:translateY(-50%);
  width:40px;height:40px;border-radius:50%;border:none;cursor:pointer;
  background:#ff4b4b;color:#fff;font-size:15px}}
"""

JS = """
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


def _png_uri(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return _uri("image/png", buf.getvalue())


@lru_cache(maxsize=64)  # 렌더는 rerun마다 돌지만 마스크는 (컷, box)당 1회면 된다
def _bubble_mask(png: bytes, box: tuple[int, ...],
                 above: bytes = b"", below: bytes = b"") -> tuple[str, str, tuple[int, ...]] | None:
    """말풍선의 실제 윤곽 알파 마스크·배경 crop·실제 영역(컷 픽셀 좌표). 실패 시 None.

    Gemini bbox가 글자에만 딱 붙거나 느슨한 경우가 있어, bbox를 45% 패딩한
    범위에서 흰 내부를 플러드필로 찾아 말풍선 윤곽을 잡고 핫스팟 사각형도
    그 실제 범위로 보정한다. 시드는 여러 점의 유니온(글자 획 틈 고립 대비).
    슬라이서 컷 경계가 풍선을 가로지를 수 있어 위·아래 이웃 컷을 이어붙인
    캔버스에서 탐색한다 → 반환 rect의 y는 음수/컷 높이 초과가 가능하다.
    반환: (마스크 PNG data URI, 배경 crop PNG data URI, (x0, y0, x1, y1))
    """
    img = Image.open(io.BytesIO(png)).convert("RGB")
    w, h = img.size
    parts, top_h = [], 0
    for raw in (above,):
        if raw:
            ai = Image.open(io.BytesIO(raw)).convert("RGB")
            if ai.width == w:
                parts.append(ai)
                top_h = ai.height
    parts.append(img)
    if below:
        bi = Image.open(io.BytesIO(below)).convert("RGB")
        if bi.width == w:
            parts.append(bi)
    if len(parts) == 1:
        canvas = img
    else:
        canvas = Image.new("RGB", (w, sum(p.height for p in parts)))
        yy = 0
        for p in parts:
            canvas.paste(p, (0, yy))
            yy += p.height
    H = canvas.height
    y0, x0, y1, x1 = box
    bx0, by0 = x0 * w // 1000, top_h + y0 * h // 1000
    bx1, by1 = x1 * w // 1000, top_h + y1 * h // 1000
    if bx1 - bx0 < 8 or by1 - by0 < 8:
        return None
    # bbox가 글자에만 딱 붙은 경우 풍선이 패딩보다 클 수 있다 → 경계에 닿으면 넓혀 재시도
    for mult in (1, 3, 8):
        pad_x = max(40, (bx1 - bx0) * 45 * mult // 100)
        pad_y = max(40, (by1 - by0) * 45 * mult // 100)
        cx0, cy0 = max(0, bx0 - pad_x), max(0, by0 - pad_y)
        cx1, cy1 = min(w, bx1 + pad_x), min(H, by1 + pad_y)
        crop = canvas.crop((cx0, cy0, cx1, cy1))
        cw, ch = crop.size
        gray = crop.convert("L")

        mx, my = (bx0 + bx1) // 2 - cx0, (by0 + by1) // 2 - cy0
        qx, qy = max(1, (bx1 - bx0) // 4), max(1, (by1 - by0) // 4)
        seeds = [(mx, my), (mx, my - qy), (mx, my + qy), (mx - qx, my), (mx + qx, my)]

        def flood_mask(th: int):
            work = crop.copy()
            filled = False
            for p in seeds:
                if gray.getpixel(p) >= 220 and work.getpixel(p) != (255, 0, 255):
                    ImageDraw.floodfill(work, p, (255, 0, 255), thresh=th)
                    filled = True
            if not filled:
                return None  # 내부가 흰색이 아닌 말풍선
            r, g, b = work.split()  # 마젠타(255,0,255)로 채워진 픽셀만 추출
            return ImageChops.multiply(
                ImageChops.multiply(r.point(lambda v: 255 if v > 250 else 0),
                                    b.point(lambda v: 255 if v > 250 else 0)),
                g.point(lambda v: 255 if v < 5 else 0),
            )

        def full_span(mb) -> bool:  # 캔버스 폭/높이를 거의 다 차지 = 흰 배경으로 누수
            return mb[2] - mb[0] >= cw - 2 or mb[3] - mb[1] >= ch - 2

        mask = flood_mask(60)
        if mask is None:
            return None  # 타원 폴백
        mbox = mask.getbbox()
        if mbox is None:
            return None
        if full_span(mbox):  # 테두리 틈(꼬리 등)으로 샘 → 더 엄격한 채움으로 1회 재시도
            mask = flood_mask(25)
            mbox = mask.getbbox() if mask else None
            if mbox is None or full_span(mbox):
                return None  # 못 막는 누수 — 타원 폴백이 낫다
        # 패딩 여유가 있던 방향의 경계까지 닿음 = 풍선이 더 크거나 밖으로 샘
        if ((mbox[0] <= 1 and cx0 > 0) or (mbox[1] <= 1 and cy0 > 0)
                or (mbox[2] >= cw - 1 and cx1 < w) or (mbox[3] >= ch - 1 and cy1 < H)):
            continue
        break
    else:
        return None  # 최대 패딩에서도 경계에 닿음 = 풍선 없는 흰 배경 → 폴백
    # 글자가 만든 내부 구멍 메우기: 모서리에서 닿지 않는 바깥 영역 = 구멍
    outside = mask.point(lambda v: 0 if v else 255)
    for corner in ((0, 0), (cw - 1, 0), (0, ch - 1), (cw - 1, ch - 1)):
        if outside.getpixel(corner) == 255:
            ImageDraw.floodfill(outside, corner, 0)
    mask = ImageChops.lighter(mask, outside)
    mask = mask.filter(ImageFilter.MaxFilter(11)).filter(ImageFilter.GaussianBlur(1.5))
    mbox = mask.getbbox()
    out = Image.merge("LA", (Image.new("L", mask.size, 255), mask)).crop(mbox)
    bg = crop.crop(mbox)  # 핫스팟이 자기 영역을 배경으로 가지면 스프라이트 좌표 계산이 필요 없다
    rect = (cx0 + mbox[0], cy0 + mbox[1] - top_h, cx0 + mbox[2], cy0 + mbox[3] - top_h)
    return _png_uri(out), _png_uri(bg), rect


def render(images: list[bytes], episode, cut_audio: dict, line_audio: dict):
    cuts = {c.index: c for c in episode.cuts}
    audio_srcs: dict[str, Path] = {}  # id → wav 경로 (컷/대사 공용)
    body, total_h = [], 0

    for i, png in enumerate(images):
        idx = i + 1
        im = Image.open(io.BytesIO(png))
        w, h = im.size
        disp_h = round(h * DISPLAY_W / w)
        total_h += disp_h
        cut = cuts.get(idx)  # Gemini가 컷을 다르게 나눌 수 있음 → 없으면 이미지만

        if cut and cut_audio.get(cut.index):
            audio_srcs[f"c{cut.index}"] = cut_audio[cut.index]

        hotspots, btns = [], []
        for j, line in enumerate(cut.lines if cut else []):
            if line.kind != "dialogue" or not line.box or len(line.box) != 4:
                continue
            y0, x0, y1, x1 = line.box
            if x1 - x0 <= 0 or y1 - y0 <= 0:
                continue
            if (cut.index, j) in line_audio:
                aid = f"l{cut.index}_{j}"
                audio_srcs[aid] = line_audio[(cut.index, j)]
            elif f"c{cut.index}" in audio_srcs:
                aid = f"c{cut.index}"  # 대사별 분할 실패(폴백) 시 컷 오디오로 대체
            else:
                continue
            found = _bubble_mask(png, tuple(line.box),
                                 images[i - 1] if i > 0 else b"",
                                 images[i + 1] if i + 1 < len(images) else b"")
            if found:  # 핫스팟을 bbox 대신 실제 말풍선 범위로 보정 (경계 걸침 = 음수 y 허용)
                mask, bg, (rx0, ry0, rx1, ry1) = found
                x0, y0 = rx0 / w * 1000, ry0 / h * 1000
                x1, y1 = rx1 / w * 1000, ry1 / h * 1000
                shape = (f"-webkit-mask-image:url('{mask}');-webkit-mask-size:100% 100%;"
                         f"mask-image:url('{mask}');mask-size:100% 100%;")
            else:  # 폴백: bbox 그대로 + 내접 타원
                bg = _png_uri(im.convert("RGB").crop(
                    (x0 * w // 1000, y0 * h // 1000, x1 * w // 1000, y1 * h // 1000)))
                shape = ""
            hotspots.append(
                f'<div class="bubble{"" if found else " ellipse"}" data-audio="{aid}" '
                f'style="top:{y0 / 10}%;left:{x0 / 10}%;width:{(x1 - x0) / 10}%;'
                f'height:{(y1 - y0) / 10}%;{shape}'
                f'background-image:url(\'{bg}\');background-size:100% 100%"></div>'
            )
            btns.append(  # 말풍선마다 우측 여백에 ▶ — 풍선 세로 중앙에 정렬 (인라인 top이 CSS의 top:50% 덮음)
                f'<button class="play" data-audio="{aid}" style="top:{(y0 + y1) / 20}%">▶</button>'
            )

        if not btns and cut and f"c{cut.index}" in audio_srcs:  # 말풍선 없는 컷(내레이션 등)은 컷 ▶ 유지
            btns.append(f'<button class="play" data-audio="c{cut.index}">▶</button>')
        body.append(
            f'<div class="cut"><img src="{_uri("image/png", png)}">'
            f'{"".join(hotspots)}{"".join(btns)}</div>'
        )

    audio_tags = "".join(
        f'<audio id="{aid}" src="{_uri("audio/wav", Path(p).read_bytes())}"></audio>'
        for aid, p in audio_srcs.items()
    )
    # ponytail: base64 인라인 — 데모 규모(6컷/24kHz mono)용. 커지면 정적 파일 서빙으로
    html = (f"<style>{CSS}</style><div id='strip'>{''.join(body)}</div>"
            f"{audio_tags}<script>{JS}</script>")
    components.html(html, height=total_h + 8)
