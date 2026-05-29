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
                temperature: float = 0.6, retries: int = 2, out_headroom: int = 3072) -> dict:
    """format=json 으로 호출하고 단일 JSON 객체를 파싱해 반환.
    num_ctx는 프롬프트 길이 + 출력 여유분에 맞춰 자동 확장."""
    # 한국어/영어 혼합 대략 추정: 문자수/2 ≈ 토큰수. 출력 여유분 out_headroom.
    need = len(prompt) // 2 + out_headroom
    if need > num_ctx:
        num_ctx = min(20480, ((need // 1024) + 1) * 1024)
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


def clean_ocr(md: str, max_chars: int = 14000) -> str:
    """OCR 잡음(지도 라벨·낱글자·깨진 줄) 제거 → 분석 입력을 줄여 출력 컨텍스트 확보.
    한글이 충분하고 한글 비율이 높은 줄만 남긴다(헤더 ## p.N 유지)."""
    out = []
    for line in md.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):          # 제목/페이지 헤더 유지
            out.append(s)
            continue
        if s.startswith(">"):          # source 메타 줄 스킵
            continue
        hangul = sum(1 for ch in s if "가" <= ch <= "힣")
        nonspace = sum(1 for ch in s if not ch.isspace())
        if hangul >= 6 and nonspace and (hangul / nonspace) >= 0.45:
            out.append(s)
    text = "\n".join(out)
    return text[:max_chars]


def analyze(md: str, settings: dict, model: str, log=lambda m: None):
    """분석 + 권장 씬 수. 잡음 제거 + 개념 비면 1회 재시도."""
    text = clean_ocr(md)
    analysis = ollama_json(model, prompts.analyze_prompt(text, settings), out_headroom=4096)
    if not analysis.get("concepts"):
        log("    ! 개념 0개 → 재시도(컨텍스트 축소)")
        analysis = ollama_json(model, prompts.analyze_prompt(clean_ocr(md, 10000), settings),
                               out_headroom=4096, temperature=0.4)
    concepts = analysis.get("concepts", [])
    rec = schema.recommend_scene_count(
        settings["_audience_profile"], len(concepts), count_pages(md),
        settings["coverage_factor"], force_single=(settings["episode_split"] == "single"),
    )
    return analysis, rec


AVG_SCENE_SEC = 45      # 씬당 평균 길이(내레이션 길이 하한 기준)
MAX_SCENES = 44         # 약 30분 상한


def resolve_target(rec: dict, settings: dict) -> int:
    mode = settings["length_mode"]
    tv = int(settings.get("target_value") or 0)
    if mode == "scenes" and tv > 0:
        return max(8, min(tv, MAX_SCENES))
    if mode == "minutes" and tv > 0:
        mins = min(tv, 30)  # 최대 30분
        return max(8, min(round(mins * 60 / AVG_SCENE_SEC), MAX_SCENES))
    return rec["target"]


def _stderr_log(msg):
    print(msg, file=sys.stderr)


def _concept_facts(c: dict) -> str:
    parts = [c.get("summary", "")]
    if c.get("people"):
        parts.append("인물: " + ", ".join(c["people"]))
    if c.get("events"):
        parts.append("사건/연도: " + ", ".join(c["events"]))
    return " / ".join(p for p in parts if p)


def build_skeleton(analysis: dict, target: int, title: str) -> list:
    """개념 리스트로 씬 골격을 결정적으로 구성(개수·커버리지 보장, 환각 차단).
    각 stub: scene_type, title, era, facts(근거 사실)."""
    concepts = analysis.get("concepts", [])
    era_span = analysis.get("era_span", "")
    overview = "이 단원 개관: " + ", ".join(c.get("name", "") for c in concepts)

    # 본문 body 슬롯 = target - 프레이밍(opening, part_intro, closing, next_preview = 4)
    n_body = max(1, target - 4)
    if not concepts:
        chosen = []
    elif len(concepts) >= n_body:
        chosen = [dict(c) for c in concepts[:n_body]]
    else:
        # 개념이 모자라면 측면을 쪼개 채운다(라운드로빈 + 측면 주석으로 중복 방지)
        reps = {}
        chosen = []
        idx = 0
        # 각 개념이 몇 번 쓰일지
        from math import ceil
        per = ceil(n_body / len(concepts))
        for c in concepts:
            reps[c.get("name", "")] = 0
        while len(chosen) < n_body:
            c = concepts[idx % len(concepts)]
            nm = c.get("name", "")
            reps[nm] += 1
            d = dict(c)
            total_for_c = min(per, n_body)  # 표시용
            if reps[nm] > 1 or per > 1:
                d["_aspect"] = reps[nm]
                d["facts"] = (_concept_facts(c) +
                              f" (이 씬은 '{nm}'의 {reps[nm]}번째 측면 — 앞 씬과 겹치지 않는 다른 세부·인물·사건을 다뤄라.)")
            chosen.append(d)
            idx += 1

    stubs = [
        {"scene_type": "opening_title", "title": title,
         "era": era_span, "facts": f"단원 「{title}」 전체를 여는 도입. {overview}"},
        {"scene_type": "part_intro", "title": f"{title} 들어가기",
         "era": era_span, "facts": f"이 단원에서 배울 핵심을 예고. {overview}"},
    ]
    last = len(chosen) - 1
    mid = len(chosen) // 2
    for i, c in enumerate(chosen):
        st = "body"
        if i == last:
            st = "climax"        # 마지막 개념은 클라이맥스로
        elif i == mid and len(chosen) >= 5:
            st = "bridge"        # 중간 전환
        nm = c.get("name", f"개념 {i+1}")
        if c.get("_aspect", 0) > 1:
            nm = f"{nm} ({c['_aspect']})"
        stubs.append({"scene_type": st, "title": nm,
                      "era": c.get("era", era_span),
                      "facts": c.get("facts") or _concept_facts(c)})
    stubs.append({"scene_type": "closing", "title": f"{title} 정리",
                  "era": era_span, "facts": f"배운 내용 요약·의의. {overview}"})
    stubs.append({"scene_type": "next_preview", "title": "다음 장 예고",
                  "era": "", "facts": "다음 단원으로의 자연스러운 연결(다음 시대/주제 예고)."})
    return stubs


def generate(md: str, settings: dict, model: str, meta_over: dict, prefix: str, log=_stderr_log):
    # 1) 분석
    log("· [1/3] 챕터 분석 (LLM)...")
    analysis, rec = analyze(md, settings, model, log=log)
    concepts = analysis.get("concepts", [])
    n_pages = count_pages(md)
    target = resolve_target(rec, settings)
    log(f"  → 개념 {len(concepts)}개, 페이지 {n_pages}. {rec['note']}")
    log(f"  → 최종 목표 씬 수: {target} (length_mode={settings['length_mode']})")

    title = (meta_over.get("title") or analysis.get("chapter_title") or "").strip()
    if not title:  # 폴백: OCR 마크다운 첫 H1
        m = re.search(r"^#\s+(.+)$", md, re.M)
        title = (m.group(1).strip() if m else "제목 미상")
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

    # 2) 골격(결정적): 개념마다 1씬 + 프레이밍 → 개수·커버리지 보장, 환각 차단
    log("· [2/3] 씬 골격 구성 (결정적, 개념 기반)...")
    outline = build_skeleton(analysis, target, title)
    log(f"  → 골격 {len(outline)}개 씬 (body={len(outline)-4})")

    # 3) 씬 상세 (3개씩 배치, 각 씬을 facts에 근거)
    log("· [3/3] 씬 상세 생성 (LLM, 3개씩 배치)...")
    raw_scenes = []
    for i in range(0, len(outline), 3):
        batch = outline[i:i + 3]
        out = ollama_json(model, prompts.scene_detail_prompt(batch, settings, title))
        got = out.get("scenes", [])
        # 골격의 scene_type/era/title을 결과에 보존(LLM이 바꾸지 못하게)
        for j in range(len(batch)):
            sc = got[j] if j < len(got) else {}
            src = batch[j]
            sc["scene_type"] = src["scene_type"]
            sc.setdefault("scene_meta", {})
            sc["scene_meta"].setdefault("era", src.get("era", ""))
            if not sc.get("title"):
                sc["title"] = src.get("title", "")
            sc.setdefault("model", settings["image_model"])
            sc["_facts"] = src.get("facts", "")
            raw_scenes.append(sc)
        log(f"    · {min(i+3, len(outline))}/{len(outline)} 완료")

    # 4) 사실 검증·교정 패스 (옵션) — 근거 밖 내용 자동 제거/교정
    if settings.get("fact_check", "on") == "on":
        log("· [검증] 사실 검증·교정 (LLM)...")
        flagged = 0
        for i in range(0, len(raw_scenes), 3):
            batch = raw_scenes[i:i + 3]
            items = [{"title": s.get("title", ""),
                      "narration_text": s.get("narration_text", ""),
                      "facts": s.get("_facts", "")} for s in batch]
            try:
                out = ollama_json(model, prompts.verify_prompt(items, settings))
                checked = out.get("scenes", [])
            except Exception as e:  # noqa: BLE001
                log(f"    ! 검증 배치 실패(건너뜀): {e}")
                continue
            for j, ck in enumerate(checked):
                if j >= len(batch):
                    break
                fixed = (ck.get("narration_text") or "").strip()
                issues = ck.get("issues") or []
                if fixed:
                    batch[j]["narration_text"] = fixed
                if issues and not ck.get("grounded", True):
                    flagged += 1
                    log(f"    ⚠ '{batch[j].get('title','')}': {', '.join(map(str, issues))[:120]}")
        log(f"  → 검증 완료 (교정 {flagged}건)")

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
        analysis, rec = analyze(md, settings, args.model, log=_stderr_log)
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
