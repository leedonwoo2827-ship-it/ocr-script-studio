# -*- coding: utf-8 -*-
"""
스튜디오 패널 사양(PANEL) — 대본 생성의 '결정요인'을 버튼/콤보박스로 노출하는 단일 계약.

이 파일이 진실의 원천(single source of truth)이다.
  - 향후 GUI 패널은 PANEL을 읽어 콤보박스/토글/멀티셀렉트를 렌더한다.
  - make_script.py(CLI)도 동일 PANEL을 읽어 인자/검증을 구성한다.
  - export_panel_json() 으로 panel.json 을 떨궈 외부 UI(크롬확장 등)가 소비할 수 있다.

컨트롤 타입: combobox | multiselect | number | toggle
"""
from __future__ import annotations

import json
from pathlib import Path

import audience as _aud

PANEL = [
    {
        "id": "audience",
        "label": "대상",
        "type": "combobox",
        "default": _aud.DEFAULT_AUDIENCE,
        "options": [{"value": k, "label": l} for k, l in _aud.labels()],
        "help": "시청 대상. 어휘·속도·씬 수 산정에 영향.",
    },
    {
        "id": "coverage",
        "label": "콘텐츠 범위",
        "type": "combobox",
        "default": "full",
        "options": [
            {"value": "full", "label": "시험 풀커버", "factor": 1.0},
            {"value": "summary", "label": "핵심 요약", "factor": 0.6},
            {"value": "deep", "label": "심화 확장", "factor": 1.2},
        ],
        "help": "원문을 얼마나 촘촘히 다룰지. 씬 수 배수에 곱해짐.",
    },
    {
        "id": "length_mode",
        "label": "분량 결정",
        "type": "combobox",
        "default": "minutes",
        "options": [
            {"value": "minutes", "label": "분 지정(기본)"},
            {"value": "auto", "label": "자동(콘텐츠 기반)"},
            {"value": "scenes", "label": "씬 수 지정"},
        ],
        "help": "기본 15분. minutes면 target_value(분)로 길이 결정(최대 30분). auto면 대상·페이지로 자동.",
    },
    {
        "id": "target_value",
        "label": "목표값(분 또는 씬)",
        "type": "number",
        "default": 15,
        "help": "분량=분 지정이면 분(기본 15, 최대 30). 씬 수 지정이면 씬 개수.",
    },
    {
        "id": "genre",
        "label": "장르·톤",
        "type": "combobox",
        "default": "classic-documentary-full",
        "options": [
            {"value": "classic-documentary-full", "label": "클래식 다큐(차분)"},
            {"value": "storytelling", "label": "드라마틱 스토리텔링"},
            {"value": "lecture", "label": "강의형(명료)"},
        ],
        "help": "내레이션 문체·연출 톤.",
    },
    {
        "id": "narration_speed",
        "label": "내레이션 속도",
        "type": "combobox",
        "default": "auto",
        "options": [
            {"value": "auto", "label": "대상 기본", "cps": None},
            {"value": "slow", "label": "느리게", "cps": 3.0},
            {"value": "normal", "label": "보통", "cps": 3.4},
            {"value": "fast", "label": "빠르게", "cps": 3.8},
        ],
        "help": "글자/초(cps). narration_seconds 계산에 사용. auto=대상 기본값.",
    },
    {
        "id": "image_model",
        "label": "이미지 모델",
        "type": "combobox",
        "default": "nano_banana",
        "options": [
            {"value": "nano_banana", "label": "nano_banana(역사·인물·다이어그램)"},
            {"value": "imagen", "label": "imagen(현대·기술 디테일)"},
        ],
        "help": "default_model. 씬별로 override 가능.",
    },
    {
        "id": "episode_split",
        "label": "에피소드 분할",
        "type": "combobox",
        "default": "auto",
        "options": [
            {"value": "auto", "label": "자동(권장)"},
            {"value": "single", "label": "단일 강제"},
        ],
        "help": "권장 씬 수가 임계 초과 시 분할 권장 여부. single이면 한 영상으로 강제.",
    },
    {
        "id": "fact_check",
        "label": "사실 검증",
        "type": "combobox",
        "default": "on",
        "options": [
            {"value": "on", "label": "켜기(근거 밖 내용 자동 교정)"},
            {"value": "off", "label": "끄기(빠름)"},
        ],
        "help": "생성 후 검증 LLM이 본문 근거(facts) 밖 내용·오기를 자동 제거/교정. 시간 약간 추가.",
    },
    {
        "id": "emphasis",
        "label": "강조 요소",
        "type": "multiselect",
        "default": ["concepts", "events", "people"],
        "options": [
            {"value": "timeline", "label": "연표"},
            {"value": "people", "label": "인물"},
            {"value": "events", "label": "사건"},
            {"value": "concepts", "label": "개념"},
            {"value": "maps", "label": "지도/지리"},
            {"value": "sources", "label": "사료/유물"},
        ],
        "help": "씬 설계 시 우선적으로 부각할 학습 요소.",
    },
]

_BY_ID = {c["id"]: c for c in PANEL}


def defaults() -> dict:
    return {c["id"]: c["default"] for c in PANEL}


def _option(control_id: str, value: str) -> dict:
    for o in _BY_ID[control_id]["options"]:
        if o["value"] == value:
            return o
    return {}


def resolve(overrides: dict | None = None) -> dict:
    """패널 기본값에 overrides를 적용하고 파생값(cps, coverage_factor)을 계산."""
    s = defaults()
    for k, v in (overrides or {}).items():
        if v is not None and k in s:
            s[k] = v

    prof = _aud.get(s["audience"])
    # cps: narration_speed가 auto면 대상 기본
    spd = _option("narration_speed", s["narration_speed"]).get("cps")
    s["cps"] = float(spd) if spd else float(prof["cps"])
    s["coverage_factor"] = _option("coverage", s["coverage"]).get("factor", 1.0)
    s["_audience_profile"] = prof
    return s


def export_panel_json(path: str | Path):
    """외부 UI가 렌더할 수 있도록 panel.json 저장(파생값/내부키 제외)."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(PANEL, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(p)


if __name__ == "__main__":
    # 패널 스펙을 panel.json으로 내보내고 기본 설정 미리보기
    out = export_panel_json(Path(__file__).with_name("panel.json"))
    print("panel.json written:", out)
    print(json.dumps(resolve(), ensure_ascii=False, indent=2, default=str))
