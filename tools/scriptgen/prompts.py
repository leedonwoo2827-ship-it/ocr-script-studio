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
  "chapter_title": "한국어 단원 제목(본문 제목 그대로)",
  "subtitle": "한 줄 부제(한국어)",
  "part": "상위 단원/부 표기(없으면 빈 문자열)",
  "era_span": "다루는 시대 범위(예: 기원전 3000년~기원후 476년)",
  "concepts": [
    {{
      "name": "핵심 개념/사건/제도 이름(한국어)",
      "summary": "본문 근거에 기반한 3~4문장 상세 설명(한국어). 인물·연도·제도·인과를 구체적으로.",
      "era": "이 개념의 시대/지역(한국어)",
      "people": ["관련 인물(본문에 나온 정확한 이름)"],
      "events": ["관련 사건/연도(본문 근거)"],
      "keywords_en": "이미지 생성을 위한 영어 키워드 3~6개(쉼표구분)"
    }}
  ]
}}
[중요]
- concepts는 **본문에 실제로 나온 내용만** 시간순으로 **14~20개로 잘게** 추출하라(큰 주제는 쪼갠다).
  예) 페르시아 통치 / 조로아스터교 / 폴리스 형성 / 스파르타 / 아테네 민주정(솔론·클레이스테네스·페리클레스·도편추방제) /
  그리스·페르시아 전쟁 / 펠로폰네소스 전쟁 / 그리스 철학·문화 / 알렉산드로스·헬레니즘 / 로마 공화정(원로원·집정관·호민관) /
  그라쿠스 형제 / 카이사르 / 옥타비아누스(아우구스투스)·제정 / 팍스 로마나 / 로마법(12표법·유스티니아누스) / 로마 건축 /
  크리스트교 / 로마의 분열·멸망(476) 등 본문에 있는 것만.
- **본문에 없는 사실(다른 단원의 이집트·메소포타미아·피라미드 등)을 절대 지어내지 마라.**
- 인물 이름은 본문 표기를 정확히 따르라(예: '옥타비아누스/아우구스투스').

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
def verify_prompt(items: list, settings: dict) -> str:
    """사실 검증·교정 패스: 각 narration_text가 facts 근거에 충실한지 검사하고
    근거 밖 내용을 제거·교정한 narration을 돌려준다."""
    payload = json.dumps(items, ensure_ascii=False, indent=2)
    return f"""당신은 엄격한 사실 검증 편집자다. 아래 각 씬의 narration_text가 같은 씬의 facts(근거 사실)에
충실한지 검사하라. **facts에 없는 사건·지명·인물·연도(다른 단원 내용이나 모델이 지어낸 것)** 가 있으면
그 부분을 제거하고 facts 범위 안에서 자연스럽게 다시 쓴다. 인물·용어 오기는 facts 표기로 교정한다.
(예: facts에 없는 '이집트/피라미드/메소포타미아', '오르투스 카이사르'(→옥타비아누스) 같은 것)

반드시 아래 형식의 **단일 JSON 객체**만 출력하라:
{{
  "scenes": [
    {{
      "grounded": true,
      "issues": ["발견한 근거 밖 내용/오기 목록(없으면 빈 배열)"],
      "narration_text": "검증·교정된 한국어 내레이션(문제 없으면 원문 그대로, 길이 유지)"
    }}
  ]
}}
- 입력 개수와 출력 scenes 개수·순서는 정확히 같아야 한다. 한국어/영어 외 문자 혼입 금지.

[검사할 씬들]
{payload}
"""


def scene_detail_prompt(batch: list, settings: dict, full_title: str) -> str:
    cps = settings["cps"]
    body_min = int(cps * 42)   # body 내레이션 최소 글자수(약 42초)
    body_max = int(cps * 58)
    items = json.dumps(batch, ensure_ascii=False, indent=2)
    return f"""당신은 다큐멘터리 대본 작가 겸 이미지 프롬프트 엔지니어다.
단원 「{full_title}」의 아래 씬들을 각각 상세 대본으로 완성하라. 각 씬에는 'facts'(근거 사실)가 주어진다.
{_ctx(settings)}
[절대 규칙 — 사실 충실]
- narration_text는 **반드시 해당 씬의 facts에 적힌 내용만** 근거로 쓴다.
  facts에 없는 사건·지명·인물(예: 이집트·피라미드·메소포타미아 등 다른 단원 내용)을 **절대 지어내지 마라.**
- 인물·용어는 facts의 표기를 정확히 따른다(예: '옥타비아누스(아우구스투스)'를 '오르투스'로 바꾸지 마라).
- 한국어/영어 외 다른 문자(키릴 등) 혼입 금지. 같은 사건을 다른 씬에서 반복 금지.

[길이 규칙 — 짧게 쓰지 말 것]
- scene_type이 body/bridge/climax/part_intro: **4~6문장, {body_min}~{body_max}자**로 충실히 서술(2문장으로 끝내면 안 됨).
- scene_type이 opening_title/closing/next_preview: 2~3문장({int(cps*15)}~{int(cps*22)}자).
- 대상({settings['_audience_profile']['label']})에 맞는 어휘로, facts의 인물·연도·제도·인과를 풀어서 설명한다.

[이미지 프롬프트 규칙 — 매우 중요]
- prompt: **영어, 완전한 묘사 문장으로 55~85단어.** 키워드 나열(예: "world_map, history_book / warm tones") **절대 금지.**
- 반드시 포함: ① 구체적 피사체와 동작/표정 ② 시대·지역 디테일(복식·건축·유물) ③ 빛·분위기 ④ 카메라 구도(wide shot / medium shot / close-up, side angle 등) ⑤ 색조·스타일 태그.
- 문장은 항상 스타일 태그로 끝맺는다: "..., documentary style, cinematic quality." 화면에 글자(text) 렌더 금지. 시대 톤: {ERA_TONE_HINT}
- 좋은 예시(이 수준으로 써라):
  "An ancient Persian throne hall at Persepolis, King Darius I in royal robes receiving tribute from kneeling envoys of conquered peoples, towering carved stone columns and winged-bull reliefs, warm torchlight glowing on sandstone, dust motes in the air, wide establishing shot slowly pushing in, oil-painting texture, warm earth tones, weathered stone, documentary style, cinematic quality."
- visual_description: 한국어 한 줄. image_keywords: 파일명용 영어 키워드(짧게).
- scene_meta.mood: discovery|hope|tension|warmth|contemplation|opening|teaser|neutral 중 하나.
- scene_meta.transition_hint: fade_in|crossfade|cut|wipe|fade_to_black|fade_out 중 하나.
- scene_meta.text_overlay: 짧은 라벨(없으면 null). subtitle: 한국어 부제. bgm_hint: 영어 짧게.

반드시 아래 형식의 **단일 JSON 객체**만 출력하라:
{{
  "scenes": [
    {{
      "title": "한국어 제목",
      "narration_text": "한국어 내레이션(길이 규칙 준수)",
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
- 입력 씬 개수와 출력 scenes 개수는 정확히 같고 순서도 같아야 한다.

[완성할 씬들 (각 facts 근거로)]
{items}
"""
