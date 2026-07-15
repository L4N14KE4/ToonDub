from typing import Literal

from pydantic import BaseModel


class Line(BaseModel):
    speaker: str          # 등장인물 이름 (내레이션은 "내레이터")
    text: str             # 대사 원문 (말풍선 텍스트)
    emotion: str          # 예: "화남", "설렘", "덤덤함" — TTS 연기 지시에 사용
    kind: Literal["dialogue", "narration", "sfx"]
    box: list[int] | None = None  # 말풍선 [ymin, xmin, ymax, xmax], 해당 컷 이미지 기준 0~1000 정규화


class Cut(BaseModel):
    index: int            # 1부터
    scene: str            # 한 문장 상황 요약 (내레이션 소재)
    lines: list[Line]


class Character(BaseModel):
    name: str
    gender: Literal["male", "female", "unknown"]
    personality: str      # 목소리 톤 배정용 한 줄 설명
    age_group: Literal["청년", "중년", "노년", "학생", "초등학생", "유아"] | None = None  # 외형·대사로 추정
    voice_style: str = ""  # 외형·말투로 추정한 목소리 연기 지시 한 줄
    voice: str = ""        # 보이스 목록에서 목소리 인상에 맞게 고른 추천 보이스


class Episode(BaseModel):
    title: str
    characters: list[Character]   # 최대 2인만 대사 화자로 사용
    cuts: list[Cut]
