# -*- coding: utf-8 -*-
"""
OCR 텍스트 -> 로컬 LLM(qwen2.5:14b) -> 다큐 대본 JSON (풀 스키마).

scriptforge 로직(analyze → lineup → scene-detail)을 로컬 Ollama로 재현하고
schema.py로 결정적 조립/타이밍/검증한다. 모든 '대본 결정요인'은 panel.py(스튜디오 패널)에서 온다.

사용 예:
  python tools/scriptgen/make_script.py build/ocr/2_02.md \
      --audience middle2 --chapter 1 --prefix 2_02 \
      --out build/script/2_02_script.json
  python tools/scriptgen/make_script.py build/ocr/2_02.md --audience middle2 --analyze-only
  python tools/scriptgen/make_script.py --export-panel        # panel.json 내보내기
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audience as aud          # noqa: E402
import panel as panel_mod       # noqa: E402
import prompts                  # noqa: E402
import schema                   # noqa: E402

OLLAMA_URL = "http://localhost:11434/api/generate"


# ---------------------------------------------------------------------------
# Ollama 클라이언트
# ---------------------------------------------------------------------------
def ollama_json(model: str, prompt: str, num_ctx: int = 8192,
                temperature: float = 0.6, retries: int = 2) -> dict:
    """format=json 으로 호출하고 단일 JSON 객체를 파싱해 반환.
    num_ctx는 프롬프트 길이에 맞춰 자동 확장(과도한 컨텍스트는 14B 모델 prefill을 느리게 함)."""
    # 한국어/영어 혼합 대략 추정: 문자수/2 ≈ 토큰수. 여유 2k.
    need = len(prompt) // 2 + 2048
    if need > num_ctx:
        num_ctx = min(16384, ((need // 1024) + 1) * 1024)
    payload = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": "json",
        "options": {"temperature": temperature, "num_ctx": num_ctx},
    }
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(
                OLLAMA_URL,
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=600) as r:
                body = json.loads(r.read().decode("utf-8"))
            text = body.get("response", "")
            return _parse_json(text)
        except Exception as e:  # noqa: BLE001
            last = e
            print(f"  ! ollama 시도 {attempt+1} 실패: {e}", file=sys.stderr)
    raise RuntimeError(f"Ollama 호출 실패: {last}")


def _parse_json(text: str) -> dict:
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise


# ---------------------------------------------------------------------------
# 파이프라인 단계
# ---------------------------------------------------------------------------
def count_pages(md: str) -> int:
    return max(1, len(re.findall(r"^## p\.\d+", md, re.M)))


def resolve_target(rec: dict, settings: dict) -> int:
    mode = settings["length_mode"]
    tv = int(settings.get("target_value") or 0)
    if mode == "scenes" and tv > 0:
        return tv
    if mode == "minutes" and tv > 0:
        return max(8, round(tv * 60 / 42))  # ~42초/씬 가정
    return rec["target"]


def _stderr_log(msg):
    print(msg, file=sys.stderr)


def analyze(md: str, settings: dict, model: str):
    """분석 + 권장 씬 수 계산 (UI '권장 씬 수 보기'에서도 재사용)."""
    analysis = ollama_json(model, prompts.analyze_prompt(md, settings))
    concepts = analysis.get("concepts", [])
    rec = schema.recommend_scene_count(
        settings["_audience_profile"], len(concepts), count_pages(md),
        settings["coverage_factor"], force_single=(settings["episode_split"] == "single"),
    )
    return analysis, rec


def generate(md: str, settings: dict, model: str, meta_over: dict, prefix: str, log=_stderr_log):
    # 1) 분석
    log("· [1/3] 챕터 분석 (LLM)...")
    analysis, rec = analyze(md, settings, model)
    concepts = analysis.get("concepts", [])
    n_pages = count_pages(md)
    target = resolve_target(rec, settings)
    log(f"  → 개념 {len(concepts)}개, 페이지 {n_pages}. {rec['note']}")
    log(f"  → 최종 목표 씬 수: {target} (length_mode={settings['length_mode']})")

    title = meta_over.get("title") or analysis.get("chapter_title", "")
    full_meta = {
        "chapter": meta_over.get("chapter", 1),
        "title": title,
        "subtitle": meta_over.get("subtitle") or analysis.get("subtitle", ""),
        "part": meta_over.get("part") or analysis.get("part", ""),
        "genre": settings["genre"],
        "category": "fullform",
        "narration_style": {
            "tone": prompts.GENRE_TONE.get(settings["genre"]),
            "person": "3인칭", "tempo": "measured", "chars_per_second": settings["cps"],
        },
        "opening_title": f"{meta_over.get('chapter',1)}장. {title}",
        "closing_text": "다음 장에서 계속...",
    }

    # 2) 라인업
    log("· [2/3] 씬 라인업 설계 (LLM)...")
    lineup = ollama_json(model, prompts.lineup_prompt(analysis, target, settings))
    outline = lineup.get("scenes", [])
    log(f"  → 라인업 {len(outline)}개 씬")

    # 3) 씬 상세 (3개씩 배치)
    log("· [3/3] 씬 상세 생성 (LLM, 3개씩 배치)...")
    raw_scenes = []
    for i in range(0, len(outline), 3):
        batch = outline[i:i + 3]
        out = ollama_json(model, prompts.scene_detail_prompt(batch, settings, title))
        got = out.get("scenes", [])
        # 입력 scene_type/era를 결과에 보존
        for j, sc in enumerate(got):
            src = batch[j] if j < len(batch) else {}
            sc.setdefault("scene_type", src.get("scene_type", "body"))
            sc["scene_type"] = src.get("scene_type", sc.get("scene_type", "body"))
            sc.setdefault("model", settings["image_model"])
        raw_scenes.extend(got)
        log(f"    · {min(i+3, len(outline))}/{len(outline)} 완료")

    doc = schema.assemble(full_meta, raw_scenes, prefix,
                          cps=settings["cps"], default_model=settings["image_model"])
    return doc, analysis, rec, target


# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="OCR 텍스트 -> 로컬 LLM -> 다큐 대본 JSON")
    ap.add_argument("ocr_md", nargs="?", help="OCR 마크다운 경로")
    ap.add_argument("-o", "--out", help="출력 JSON 경로")
    ap.add_argument("--model", default="qwen2.5:14b", help="Ollama 모델")
    ap.add_argument("--prefix", default="ch", help="image_filename 접두사(예: 2_02)")
    # 패널 컨트롤 (CLI 매핑)
    ap.add_argument("--audience", choices=aud.keys(), help="대상")
    ap.add_argument("--coverage", choices=["full", "summary", "deep"])
    ap.add_argument("--length-mode", dest="length_mode", choices=["auto", "minutes", "scenes"])
    ap.add_argument("--target", dest="target_value", type=int)
    ap.add_argument("--genre", choices=["classic-documentary-full", "storytelling", "lecture"])
    ap.add_argument("--speed", dest="narration_speed", choices=["auto", "slow", "normal", "fast"])
    ap.add_argument("--image-model", dest="image_model", choices=["nano_banana", "imagen"])
    ap.add_argument("--episode-split", dest="episode_split", choices=["auto", "single"])
    ap.add_argument("--emphasis", help="쉼표구분 (timeline,people,events,concepts,maps,sources)")
    # 메타 오버라이드
    ap.add_argument("--chapter", type=int, default=1)
    ap.add_argument("--title"); ap.add_argument("--subtitle"); ap.add_argument("--part")
    ap.add_argument("--settings-json", help="패널 설정 JSON 파일 경로(overrides)")
    ap.add_argument("--analyze-only", action="store_true", help="분석+권장 씬 수만 리포트")
    ap.add_argument("--export-panel", action="store_true", help="panel.json 내보내고 종료")
    args = ap.parse_args()

    if args.export_panel:
        print("panel.json:", panel_mod.export_panel_json(Path(__file__).with_name("panel.json")))
        return

    if not args.ocr_md:
        ap.error("ocr_md 경로가 필요합니다 (또는 --export-panel)")

    overrides = {}
    if args.settings_json:
        overrides.update(json.loads(Path(args.settings_json).read_text(encoding="utf-8")))
    for k in ["audience", "coverage", "length_mode", "target_value", "genre",
              "narration_speed", "image_model", "episode_split"]:
        v = getattr(args, k, None)
        if v is not None:
            overrides[k] = v
    if args.emphasis:
        overrides["emphasis"] = [x.strip() for x in args.emphasis.split(",") if x.strip()]

    settings = panel_mod.resolve(overrides)
    md = Path(args.ocr_md).read_text(encoding="utf-8")

    meta_over = {"chapter": args.chapter, "title": args.title,
                 "subtitle": args.subtitle, "part": args.part}

    if args.analyze_only:
        print("· 챕터 분석 (LLM)...", file=sys.stderr)
        analysis = ollama_json(args.model, prompts.analyze_prompt(md, settings))
        concepts = analysis.get("concepts", [])
        rec = schema.recommend_scene_count(
            settings["_audience_profile"], len(concepts), count_pages(md),
            settings["coverage_factor"], settings["episode_split"] == "single")
        print(json.dumps({"analysis": analysis, "recommendation": rec,
                          "settings": {k: v for k, v in settings.items() if not k.startswith("_")}},
                         ensure_ascii=False, indent=2))
        return

    doc, analysis, rec, target = generate(md, settings, args.model, meta_over, args.prefix)
    errs = schema.validate(doc)
    out = Path(args.out or f"build/script/{args.prefix}_script.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n저장: {out}  씬 {len(doc['scenes'])}개  "
          f"{doc['total_duration_seconds']}초({doc['estimated_video_minutes']})", file=sys.stderr)
    if errs:
        print("검증 경고:", file=sys.stderr)
        for e in errs:
            print("  -", e, file=sys.stderr)
    else:
        print("스키마 검증 통과 ✓", file=sys.stderr)


if __name__ == "__main__":
    main()
