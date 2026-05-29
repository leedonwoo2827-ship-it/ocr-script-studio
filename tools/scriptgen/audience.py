# -*- coding: utf-8 -*-
"""
대상(audience) 레지스트리 — 스튜디오 패널 콤보박스의 소스.

각 대상은 (1) 내레이션 톤/어휘 가이드, (2) 발화 속도 cps,
(3) 씬 수 산정 프로필(개념→씬 배수·페이지 상한·분할 임계)을 가진다.
콤보박스 표시는 label, 내부 식별은 key.
"""
from __future__ import annotations

# 표시 순서 = 콤보박스 순서
AUDIENCES = {
    "middle2": {
        "label": "중학교 2학년",
        "cps": 3.0,
        "scene_mult": 1.6,      # 핵심개념 N → 본문 씬 배수
        "page_cap": 1.3,        # 상한 = 페이지수 × 이 값
        "framing": 6,           # 프레이밍 씬(오프닝/인트로/브릿지/클라이맥스/클로징/예고)
        "split_at": 30,         # 이 씬 수 초과 시 분할 권장
        "tone": "아주 쉬운 어휘로, 호기심을 자극하는 친근한 설명. 어려운 용어는 반드시 풀어서 비유로 설명한다.",
    },
    "middle3": {
        "label": "중학교 3학년",
        "cps": 3.0, "scene_mult": 1.5, "page_cap": 1.3, "framing": 6, "split_at": 30,
        "tone": "쉬운 어휘와 흥미로운 이야기 중심. 핵심 용어는 짧게 정의를 곁들인다.",
    },
    "high1": {
        "label": "고등학교 1학년",
        "cps": 3.2, "scene_mult": 1.35, "page_cap": 1.0, "framing": 6, "split_at": 28,
        "tone": "교과 개념을 정확하게. 적당한 학술 용어 허용, 인과관계를 분명히 짚는다.",
    },
    "high2": {
        "label": "고등학교 2학년",
        "cps": 3.2, "scene_mult": 1.3, "page_cap": 1.0, "framing": 6, "split_at": 28,
        "tone": "내신·모의고사 대비. 정확한 개념과 사건의 인과·의의를 체계적으로.",
    },
    "high3": {
        "label": "고등학교 3학년",
        "cps": 3.3, "scene_mult": 1.2, "page_cap": 0.9, "framing": 5, "split_at": 26,
        "tone": "수능 빈출·핵심 위주로 압축. 정확한 학술 용어, 함정 포인트와 비교 개념을 강조.",
    },
    "univ": {
        "label": "대학생",
        "cps": 3.4, "scene_mult": 1.0, "page_cap": 0.5, "framing": 5, "split_at": 18,
        "tone": "분석적·비판적 시각. 전문 용어를 사용하고 개념을 압축한 개요로 제시한다.",
    },
    "worker": {
        "label": "직장인",
        "cps": 3.5, "scene_mult": 0.9, "page_cap": 0.5, "framing": 5, "split_at": 16,
        "tone": "실용과 통찰 중심. 핵심만 간결하게, 현실 사례·비유로 빠르게 이해시킨다.",
    },
}

DEFAULT_AUDIENCE = "middle2"


def get(key: str) -> dict:
    return AUDIENCES.get(key, AUDIENCES[DEFAULT_AUDIENCE])


def keys() -> list:
    return list(AUDIENCES.keys())


def labels() -> list:
    """콤보박스용 (key, label) 목록."""
    return [(k, v["label"]) for k, v in AUDIENCES.items()]
