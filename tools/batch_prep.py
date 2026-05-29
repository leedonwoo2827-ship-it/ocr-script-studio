# -*- coding: utf-8 -*-
"""
배치 입력 공장: assets/ 의 모든 PDF → (로컬 OCR) → scriptforge 입력 파일 일괄 생성.

산출(forge_input/):
  sample/{prefix}_{slug}.md   ← 절별 깨끗한 챕터 마크다운 (scriptforge가 읽는 원고)
  output/_series_guide.json   ← 시리즈 가이드(패널값: 장르·대상·씬수·속도)
  _manifest.json              ← 절 목록/메타

이 폴더를 scriptforge 폴더로 옮겨(또는 복사) /forge-batch 로 7개 JSON을 한 번에 생성한다.

사용:
  python tools/batch_prep.py                 # assets/*.pdf 전부
  python tools/batch_prep.py --digital       # 긁히는 PDF(텍스트추출)
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "ocr"))
sys.path.insert(0, str(ROOT / "tools" / "scriptgen"))
import ocr_pdf  # noqa: E402

ASSETS = ROOT / "assets"
OCR_DIR = ROOT / "build" / "ocr"
FORGE = ROOT / "forge_input"
SAMPLE = FORGE / "sample"
OUTDIR = FORGE / "output"


def parse_name(stem: str):
    """파일명 → (part, sec, title). 여러 표기 지원:
    '2_02_제목'→(2,02,제목) / '22_제목'→(2,2,제목) / '5_제목'→(5,'',제목)."""
    s = stem.strip()
    m = re.match(r"^(\d+)[_\-](\d+)[_\-\s]+(.+)$", s)          # 2_02_제목
    if m:
        return m.group(1), m.group(2), m.group(3).strip()
    m = re.match(r"^(\d)(\d)[_\-\s]+(.+)$", s)                  # 22_제목 → 2단원 2절
    if m:
        return m.group(1), m.group(2), m.group(3).strip()
    m = re.match(r"^(\d+)[_\-\s]+(.+)$", s)                     # 5_제목
    if m:
        return m.group(1), "", m.group(2).strip()
    return "", "", s


def slugify(text: str, maxlen: int = 30) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return text[:maxlen].strip("_") or "chapter"


def clean_body(md: str) -> str:
    """OCR 잡음·페이지헤더·메타 제거 → 연속 본문(전체, 길이 제한 없음)."""
    out = []
    for line in md.splitlines():
        s = line.strip()
        if not s or s.startswith("#") or s.startswith(">"):
            continue
        hangul = sum(1 for ch in s if "가" <= ch <= "힣")
        nonspace = sum(1 for ch in s if not ch.isspace())
        if hangul >= 6 and nonspace and (hangul / nonspace) >= 0.45:
            out.append(s)
    return "\n".join(out)


def to_forge_markdown(ocr_md: str, idx: int, part: str, sec: str, title: str) -> str:
    body = clean_body(ocr_md)
    part_label = (f"제{part}단원 {sec}절" if (part and sec)
                  else (f"제{part}단원" if part else "본문"))
    header = f"> {part_label}\n# {idx}장. {title}\n_{title}_\n"
    # 본문은 단일 섹션으로 제공(잡음 헤더가 섹션 오인 유발하지 않도록)
    return f"{header}\n## 본문\n\n{body}\n"


def series_guide() -> dict:
    return {
        "series_title": "중2 세계사 다큐 — 기말 시험범위",
        "genre": "classic-documentary-full",
        "audience": "중학교 2학년",
        "narration_style": {
            "tone": "차분하고 권위있는 3인칭 다큐멘터리 내레이션. 깊은 성찰을 이끌되 구어체로 자연스럽게.",
            "person": "3인칭", "tempo": "measured", "chars_per_second": 3.0,
        },
        "scenes_per_episode": {"min": 18, "max": 26},
        "episode_length_seconds": 900,   # 기본 15분 (최대 30분=1800)
        "image_default_model": "nano_banana",
        "language": {"narration": "ko", "image_prompt": "en"},
        "grounding_rule": "원문(챕터 MD)에 없는 사실(다른 단원 내용)을 지어내지 말 것. 인물·연도·제도는 원문 표기 준수.",
    }


def process(pdfs, digital=False, dpi=300, guide_over=None, log=print):
    """PDF 목록 → OCR(재사용) → scriptforge 챕터 MD + 가이드/매니페스트. manifest 반환.
    CLI·GUI 공용."""
    SAMPLE.mkdir(parents=True, exist_ok=True)
    OUTDIR.mkdir(parents=True, exist_ok=True)
    OCR_DIR.mkdir(parents=True, exist_ok=True)
    pdfs = [Path(p) for p in pdfs]

    manifest = []
    for idx, pdf in enumerate(pdfs, 1):
        stem = pdf.stem
        part, sec, title = parse_name(stem)
        prefix = (f"{part}{sec}" if (part and sec) else (part or slugify(title)))
        ocr_path = OCR_DIR / f"{stem}.md"

        if ocr_path.exists():
            log(f"[{idx}/{len(pdfs)}] OCR 재사용: {ocr_path.name}")
            ocr_md = ocr_path.read_text(encoding="utf-8")
        else:
            log(f"[{idx}/{len(pdfs)}] OCR 실행: {pdf.name} ...")
            ocr_md, low, n = ocr_pdf.ocr_to_markdown(
                pdf, digital=digital, dpi=dpi, device="cpu",
                save_pages_dir=None, log=lambda m: log(f"    {m}"))
            ocr_path.write_text(ocr_md, encoding="utf-8")
            if low:
                log(f"    ⚠ 신뢰도 낮은 페이지: {low}")

        forge_md = to_forge_markdown(ocr_md, idx, part, sec, title)
        out_md = SAMPLE / f"{prefix}_{slugify(title)}.md"
        out_md.write_text(forge_md, encoding="utf-8")
        body_len = len(clean_body(ocr_md))
        log(f"    → {out_md.relative_to(ROOT)}  (본문 {body_len:,}자)")
        manifest.append({"idx": idx, "prefix": prefix, "title": title,
                         "part": part, "section": sec, "source_pdf": pdf.name,
                         "chapter_md": str(out_md.relative_to(ROOT)), "body_chars": body_len})

    guide = series_guide()
    if guide_over:
        guide.update(guide_over)
    (OUTDIR / "_series_guide.json").write_text(
        json.dumps(guide, ensure_ascii=False, indent=2), encoding="utf-8")
    (FORGE / "_manifest.json").write_text(
        json.dumps({"sections": manifest}, ensure_ascii=False, indent=2), encoding="utf-8")
    log(f"완료: {len(manifest)}개 절 → {SAMPLE.relative_to(ROOT)}/*.md")
    return manifest


def main():
    ap = argparse.ArgumentParser(description="assets PDF 일괄 → scriptforge 입력 생성")
    ap.add_argument("--digital", action="store_true", help="긁히는 PDF(텍스트 레이어 추출)")
    ap.add_argument("--dpi", type=int, default=300)
    args = ap.parse_args()

    pdfs = sorted(ASSETS.glob("*.pdf"))
    if not pdfs:
        print("assets/ 에 PDF가 없습니다.", file=sys.stderr)
        sys.exit(1)
    process(pdfs, digital=args.digital, dpi=args.dpi,
            log=lambda m: print(m, flush=True))
    print("다음: forge_input/ 를 scriptforge 폴더로 옮긴 뒤 Claude Code에서 /forge-batch", flush=True)


if __name__ == "__main__":
    main()
