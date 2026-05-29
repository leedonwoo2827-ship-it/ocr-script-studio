# -*- coding: utf-8 -*-
"""
로컬 LLM(qwen2.5:14b) 프롬프트 빌더.

scriptforge의 스킬 로직(analyze-chapter → prompt-craft → generate-script)을
한국어 지시 프롬프트로 이식. 모든 프롬프트는 단일 JSON 객체를 반환하도록 지시한다
(Ollama format=json 과 함께 사용).
"""
from __future__ import annotations

import json

GENRE_TONE = {
    "classic-documentary-full": "차분하고 권위있는 3인칭 다큐멘터리 내레이션. 깊은 성찰을 이끌되 구어체로 자연스럽게.",
    "storytelling": "긴장과 감정을 살린 드라마틱한 스토리텔링. 장면이 눈앞에 그려지도록.",
    "lecture": "명료하고 군더더기 없는 강의형 설명. 핵심을 또박또박 정리.",
}

# 시대별 이미지 톤 어휘(영어 프롬프트용)
ERA_TONE_HINT = (
    "고대/중세=oil-painting or fresco texture, weathered stone, warm earth tones; "
    "근대(1800s)=sepia, archival photography; 20세기 초중반=black-and-white vintage grain; "
    "현대=clean modern HD. 추상 개념은 conceptual symbolic composition + diagram."
)


def _ctx(settings: dict) -> str:
    prof = settings["_audience_profile"]
    return (
        f"[시청 대상] {prof['label']} — {prof['tone']}\n"
        f"[장르/톤] {GENRE_TONE.get(settings['genre'], GENRE_TONE['classic-documentary-full'])}\n"
        f"[강조 요소] {', '.join(settings.get('emphasis', []))}\n"
    )


# ---------------------------------------------------------------------------
# 1) 챕터 분석
# ---------------------------------------------------------------------------
def analyze_prompt(ocr_text: str, settings: dict) -> str:
    return f"""당신은 교육 다큐멘터리 기획자다. 아래는 교과서/교재를 OCR한 본문이다.
{_ctx(settings)}
이 본문에서 '시험에 나올 만한 핵심 내용'을 빠짐없이 분석하라. OCR 잡음/페이지번호/머리말은 무시한다.

반드시 아래 형식의 **단일 JSON 객체**만 출력하라(설명 금지):
{{
  "chapter_title": "한국어 단원 제목",
  "subtitle": "한 줄 부제(한국어)",
  "part": "상위 단원/부 표기(없으면 빈 문자열)",
  "era_span": "다루는 시대 범위(예: 기원전 3000년~기원후 476년)",
  "concepts": [
    {{
      "name": "핵심 개념/사건/제도 이름(한국어)",
      "summary": "2~3문장 핵심 설명(한국어)",
      "era": "이 개념의 시대/지역(한국어 또는 영어 짧게)",
      "people": ["관련 인물"],
      "events": ["관련 사건/연도"],
      "keywords_en": "이미지 생성을 위한 영어 키워드 3~6개(쉼표구분)"
    }}
  ]
}}
- concepts는 본문 분량에 맞춰 충분히(보통 8~16개) 추출하되 중복은 합쳐라.
- 시험 빈출(연표·인물·사건·제도·지리)을 우선 포함하라.

[OCR 본문]
{ocr_text}
"""


# ---------------------------------------------------------------------------
# 2) 씬 라인업 설계
# ---------------------------------------------------------------------------
def lineup_prompt(analysis: dict, target_scenes: int, settings: dict) -> str:
    concepts = json.dumps(analysis.get("concepts", []), ensure_ascii=False)
    return f"""당신은 다큐멘터리 구성작가다. 아래 분석 결과로 총 {target_scenes}개 씬의 라인업을 설계하라.
{_ctx(settings)}
서사 아크를 지켜라: 1) opening_title 1개, 2) part_intro 1개, 3) body 다수,
4) 중간 bridge 1~2개, 5) climax 1개, 6) closing 1개, 7) next_preview 1개.
총 씬 수는 정확히 {target_scenes}개가 되도록 body 수를 조절하라.

반드시 아래 형식의 **단일 JSON 객체**만 출력하라:
{{
  "scenes": [
    {{
      "scene_type": "opening_title|part_intro|body|bridge|climax|closing|next_preview",
      "title": "한국어 씬 제목",
      "key_points": "이 씬에서 다룰 핵심(한국어, 1~2문장)",
      "era": "시대/지역",
      "image_keywords_en": "영어 키워드 3~6개"
    }}
  ]
}}
- 각 body 씬은 분석의 서로 다른 개념을 다뤄 시험 범위를 고르게 커버하라. **같은 사건/전투/인물을 두 씬에 중복 배치하지 말 것.**
- 분석에 나온 개념(조로아스터교, 아테네 민주정의 솔론·클레이스테네스·페리클레스·도편추방제 등 세부 포함)을 빠짐없이 안배하라.
- 시각적으로 단조롭지 않게 인물/사건/지도/유물/개념도를 번갈아 배치하라.

[분석 결과 concepts]
{concepts}
"""


# ---------------------------------------------------------------------------
# 3) 씬 상세 생성 (배치)
# ---------------------------------------------------------------------------
def scene_detail_prompt(batch: list, settings: dict, full_title: str) -> str:
    cps = settings["cps"]
    items = json.dumps(batch, ensure_ascii=False, indent=2)
    return f"""당신은 다큐멘터리 대본 작가 겸 이미지 프롬프트 엔지니어다.
단원 「{full_title}」의 아래 씬들을 각각 상세 대본으로 완성하라.
{_ctx(settings)}
[규칙]
- narration_text: 한국어. 위 대상/톤에 맞춰 구어체로. **본문의 구체적 사실(인물·연도·제도·사건)을 충분히 담아라.**
  1씬당 약 {int(cps*40)}~{int(cps*55)}자(약 40~55초 분량)로 **넉넉히** 쓴다(짧게 끝내지 말 것).
  scene_type이 opening_title/next_preview면 짧게(15~22초).
- **중복 금지**: 같은 사건/전투/인물을 다른 씬에서 반복 설명하지 말 것. 각 씬은 서로 다른 내용을 다룬다.
- 어색한 비유(예: "한국에서…") 금지. 한국어/영어 외 다른 문자(키릴 등) 절대 혼입 금지.
- prompt: **영어**. 이미지 생성용. 구조 = [주요 피사체/배경] + [시대 디테일] + [구도] + [색조/톤] + [스타일 태그].
  30~80단어. 화면에 글자(text) 렌더 금지. 시대 톤 가이드: {ERA_TONE_HINT}
- visual_description: 한국어 한 줄 요약.
- scene_meta.mood: discovery|hope|tension|warmth|contemplation|opening|teaser|neutral 중 하나.
- scene_meta.transition_hint: fade_in|crossfade|cut|wipe|fade_to_black|fade_out 중 하나.
- scene_meta.text_overlay: 화면 자막용 짧은 영어/한국어 라벨(없으면 null).
- scene_meta.subtitle: 한국어 부제 한 줄. bgm_hint: 분위기 영어 짧게.

반드시 아래 형식의 **단일 JSON 객체**만 출력하라:
{{
  "scenes": [
    {{
      "title": "한국어 제목",
      "narration_text": "한국어 내레이션",
      "prompt": "English image prompt",
      "visual_description": "한국어 한 줄",
      "image_keywords": "english_keywords_for_filename",
      "scene_meta": {{
        "era": "...", "mood": "...", "transition_hint": "...",
        "text_overlay": "... or null", "subtitle": "...", "bgm_hint": "..."
      }}
    }}
  ]
}}
- 입력 씬 개수와 출력 scenes 개수는 정확히 같아야 하고 순서도 같아야 한다.

[완성할 씬들]
{items}
"""
