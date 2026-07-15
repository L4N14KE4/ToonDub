"""세로 스크롤 웹툰 원본을 컷 단위 PNG로 분할."""
import io

from PIL import Image

WHITE = 245        # 이 밝기 이상인 행을 여백 후보로 본다
MIN_GAP = 40       # 여백으로 인정하는 최소 연속 px
MIN_CUT = 400      # 이보다 작은 조각은 이웃과 병합
TALL_RATIO = 3     # 높이/너비가 이 이상이면 스크롤 원본으로 판정


def slice_strip(img_bytes: bytes, max_cuts: int = 6) -> list[bytes]:
    img = Image.open(io.BytesIO(img_bytes))
    w, h = img.size
    if h / w <= TALL_RATIO:
        return [_png(img)]

    # BOX 리샘플링으로 1px 폭으로 줄이면 각 행의 평균 밝기가 나온다
    rows = list(img.convert("L").resize((1, h), Image.Resampling.BOX).getdata())

    gaps, start = [], None
    for y, v in enumerate(rows):
        if v >= WHITE:
            start = y if start is None else start
        else:
            if start is not None and y - start >= MIN_GAP:
                gaps.append((start + y) // 2)
            start = None

    # 균일한 목표 높이가 기본. 목표 지점 허용범위 안에 여백이 없으면
    # (= 장면이 길게 이어지는 경우) 다음 여백까지 그 컷을 길게 자른다.
    target = h / max_cuts
    tol = target * 0.35
    bounds = [0]
    while len(bounds) < max_cuts:
        ideal = bounds[-1] + target
        ahead = [g for g in gaps if g >= bounds[-1] + MIN_CUT]
        if not ahead or ideal >= h - MIN_CUT:
            break
        near = [g for g in ahead if abs(g - ideal) <= tol]
        cut_at = (min(near, key=lambda g: abs(g - ideal)) if near
                  else next((g for g in ahead if g > ideal), None))
        if cut_at is None or cut_at >= h - MIN_CUT:
            break
        bounds.append(cut_at)
    bounds.append(h)

    if len(bounds) == 2:  # 여백 미검출 → 균일 등분 폴백
        n = min(max_cuts, max(2, round(h / (w * 4))))
        bounds = [h * i // n for i in range(n + 1)]

    return [_png(img.crop((0, a, w, b))) for a, b in zip(bounds, bounds[1:])]


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "PNG")
    return buf.getvalue()
