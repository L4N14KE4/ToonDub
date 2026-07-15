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

    bounds = [0] + [g for g in gaps if MIN_CUT <= g <= h - MIN_CUT] + [h]
    merged = [0]
    for b in bounds[1:]:
        if b - merged[-1] >= MIN_CUT:
            merged.append(b)
    merged[-1] = h

    if len(merged) == 2:  # 여백 미검출 → 등분 폴백
        n = min(max_cuts, max(2, round(h / (w * 4))))
        merged = [h * i // n for i in range(n + 1)]

    while len(merged) - 1 > max_cuts:  # 가장 작은 인접 조각 쌍부터 병합
        i = min(range(1, len(merged) - 1), key=lambda i: merged[i + 1] - merged[i - 1])
        merged.pop(i)

    return [_png(img.crop((0, a, w, b))) for a, b in zip(merged, merged[1:])]


def _png(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "PNG")
    return buf.getvalue()
