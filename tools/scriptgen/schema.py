# -*- coding: utf-8 -*-
"""
다큐 대본 JSON 풀 스키마 조립 + 타이밍 + 씬 수 권장 (결정적 처리).

출력은 첨부 예시 ch01_script.json 과 키 구조 1:1 일치를 목표로 한다.
LLM이 만든 씬 콘텐츠(한국어 내레이션 / 영어 프롬프트 / scene_meta)를
받아 top-level 메타와 함께 조립하고 narration_seconds·total_duration을 계산한다.
"""
from __future__ import annotations

import math
import re
import unicodedata

VALID_SCENE_TYPES = {
    "opening_title", "part_intro", "body", "bridge",
    "climax", "closing", "next_preview",
}
VALID_TRANSITIONS = {
    "fade_in", "crossfade", "cut", "wipe", "fade_to_black", "fade_out",
}
REQUIRED_SCENE_KEYS = [
    "scene", "scene_type", "title", "narration_text", "narration_seconds",
    "prompt", "model", "image_filename", "visual_description", "scene_meta",
]
REQUIRED_META_KEYS = [
    "era", "mood", "transition_hint", "text_overlay", "subtitle", "bgm_hint",
]


# ---------------------------------------------------------------------------
# 씬 수 권장 (대상 × 분량)  — 플랜의 공식 구현
# ---------------------------------------------------------------------------
def recommend_scene_count(profile: dict, n_concepts: int, n_pages: int,
                          coverage_factor: float = 1.0, force_single: bool = False):
    """
    씬 ≈ N × scene_mult × coverage_factor + framing,  상한 = 페이지수 × page_cap.
    split_at(대상별) 초과 시 분할 권장. profile은 audience.AUDIENCES[key].
    공통 가드레일 근거: edX 690만 세션(Guo 2013) — 12분 초과 시 시청 급감.
    반환: dict(target, cap, split_recommended, episodes, note)
    """
    mult = profile.get("scene_mult", 1.5)
    framing = profile.get("framing", 6)
    page_cap = profile.get("page_cap", 1.3)
    split_at = profile.get("split_at", 30)

    raw = round(n_concepts * mult * coverage_factor) + framing
    cap = max(8, round(n_pages * page_cap)) if n_pages else raw
    target = max(8, min(raw, cap))
    split = (not force_single) and target > split_at
    episodes = math.ceil(target / split_at) if split else 1
    note = (
        f"{profile.get('label','?')}, 핵심개념 N={n_concepts}, 페이지={n_pages}, "
        f"범위×{coverage_factor} → 권장 {target}씬(raw={raw}, cap={cap}, 분할임계={split_at})."
        + (f" 분할 권장: {episodes}부작(부당 ~{math.ceil(target/episodes)}씬)."
           if split else " 단일 영상 적정.")
    )
    return {
        "target": target, "cap": cap,
        "split_recommended": split, "episodes": episodes, "note": note,
    }


# ---------------------------------------------------------------------------
# 타이밍
# ---------------------------------------------------------------------------
def narration_seconds(text: str, cps: float = 3.0) -> int:
    """공백 제외 글자수 / chars_per_second, 올림. (예시 스키마와 동일 규약)"""
    n = len(re.sub(r"\s", "", text or ""))
    return max(1, math.ceil(n / cps))


# ---------------------------------------------------------------------------
# 파일명 슬러그
# ---------------------------------------------------------------------------
def slugify(text: str, maxlen: int = 28) -> str:
    """제목/키워드 -> ascii 슬러그. 비ascii는 제거되므로 영어 키워드 권장."""
    text = unicodedata.normalize("NFKD", text or "")
    text = text.encode("ascii", "ignore").decode("ascii").lower()
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return (text[:maxlen].strip("_")) or "scene"


def image_filename(prefix: str, scene_no: int, slug_src: str) -> str:
    return f"{prefix}_{scene_no:02d}_{slugify(slug_src)}.png"


# ---------------------------------------------------------------------------
# 조립
# ---------------------------------------------------------------------------
def build_scene(scene_no: int, raw: dict, prefix: str, cps: float, default_model: str) -> dict:
    """LLM이 만든 1개 씬(raw) -> 스키마 준수 씬 dict."""
    meta_in = raw.get("scene_meta", {}) or {}
    st = raw.get("scene_type", "body")
    if st not in VALID_SCENE_TYPES:
        st = "body"
    tr = meta_in.get("transition_hint", "crossfade")
    if tr not in VALID_TRANSITIONS:
        tr = "crossfade"
    narration = (raw.get("narration_text") or "").strip()
    title = (raw.get("title") or "").strip()
    img_key = raw.get("image_keywords") or title or st
    scene = {
        "scene": scene_no,
        "scene_type": st,
        "title": title,
        "narration_text": narration,
        "narration_seconds": narration_seconds(narration, cps),
        "prompt": (raw.get("prompt") or "").strip(),
        "model": raw.get("model") or default_model,
        "image_filename": image_filename(prefix, scene_no, img_key),
        "visual_description": (raw.get("visual_description") or "").strip(),
        "scene_meta": {
            "era": meta_in.get("era", ""),
            "mood": meta_in.get("mood", "neutral"),
            "transition_hint": tr,
            "text_overlay": meta_in.get("text_overlay"),
            "subtitle": meta_in.get("subtitle", ""),
            "bgm_hint": meta_in.get("bgm_hint", ""),
        },
    }
    return scene


def assemble(meta: dict, raw_scenes: list, prefix: str,
             cps: float = 3.0, default_model: str = "nano_banana") -> dict:
    """top-level 메타 + 씬 리스트 -> 풀 스키마 dict."""
    scenes = [build_scene(i + 1, s, prefix, cps, default_model)
              for i, s in enumerate(raw_scenes)]
    total = sum(s["narration_seconds"] for s in scenes)
    mm, ss = divmod(total, 60)

    doc = {
        "version": "1.0",
        "chapter": meta.get("chapter", 1),
        "title": meta.get("title", ""),
        "subtitle": meta.get("subtitle", ""),
        "part": meta.get("part", ""),
        "genre": meta.get("genre", "classic-documentary-full"),
        "category": meta.get("category", "fullform"),
        "aspect_ratio": "16:9",
        "channel_format": "YouTube 16:9",
        "total_duration_seconds": total,
        "estimated_video_minutes": f"{mm}:{ss:02d}",
        "default_model": default_model,
        "default_transition": "crossfade",
        "narration_style": meta.get("narration_style", {
            "tone": "차분하고 권위있는, 깊은 성찰을 이끄는 목소리",
            "person": "3인칭",
            "tempo": "measured",
            "chars_per_second": cps,
        }),
        "scenes": scenes,
        "video_meta": {
            "aspect_ratio": "16:9",
            "opening_title": meta.get("opening_title", meta.get("title", "")),
            "closing_text": meta.get("closing_text", "다음 장에서 계속..."),
            "default_transition": "crossfade",
            "bgm_track": None,
        },
    }
    return doc


# ---------------------------------------------------------------------------
# 검증
# ---------------------------------------------------------------------------
def validate(doc: dict) -> list:
    """누락/오류를 문자열 리스트로 반환(빈 리스트 = 통과)."""
    errs = []
    top = ["version", "chapter", "title", "subtitle", "part", "genre",
           "total_duration_seconds", "narration_style", "scenes", "video_meta"]
    for k in top:
        if k not in doc:
            errs.append(f"top-level 키 누락: {k}")
    for i, s in enumerate(doc.get("scenes", []), 1):
        for k in REQUIRED_SCENE_KEYS:
            if k not in s:
                errs.append(f"scene {i}: 키 누락 {k}")
        for k in REQUIRED_META_KEYS:
            if k not in s.get("scene_meta", {}):
                errs.append(f"scene {i}.scene_meta: 키 누락 {k}")
        if not s.get("narration_text"):
            errs.append(f"scene {i}: narration_text 비어있음")
        if not s.get("prompt"):
            errs.append(f"scene {i}: prompt(영어 이미지 프롬프트) 비어있음")
    return errs
