# -*- coding: utf-8 -*-
"""
PDF -> 페이지별 텍스트(마크다운) 추출 CLI.

pdf-ocr-local(https://github.com/leedonwoo2827-ship-it/pdf-ocr-local) 의
pipeline/renderer.py(pypdfium2 렌더) + pipeline/ocr_engine.py(PaddleOCR 래퍼)
핵심 로직만 자립형으로 이식했다.

모드:
  - 스캔본(기본)   : pypdfium2 렌더 -> PaddleOCR(lang=korean, PP-OCRv5)
  - 디지털(--digital): pymupdf page.get_text() 직접 추출 (긁히는 PDF, 예: 새뮤얼슨)

사용:
  python tools/ocr/ocr_pdf.py "assets/2_02_....pdf" -o build/ocr/2_02.md
  python tools/ocr/ocr_pdf.py "samuelson_ch1.pdf" -o build/ocr/eco_ch1.md --digital
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger("ocr_pdf")


# ---------------------------------------------------------------------------
# 렌더링 (renderer.py 이식)
# ---------------------------------------------------------------------------
def render_pages(pdf_path: Path, dpi: int):
    """각 페이지를 dpi 해상도의 PIL 이미지로 yield. pypdfium2 scale = dpi/72."""
    import pypdfium2 as pdfium

    scale = dpi / 72.0
    doc = pdfium.PdfDocument(str(pdf_path))
    try:
        for i in range(len(doc)):
            page = doc[i]
            bitmap = page.render(scale=scale)
            yield i, bitmap.to_pil()
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# OCR (ocr_engine.py 이식 + 읽기순서 복원)
# ---------------------------------------------------------------------------
_OCR_SINGLETON = {}


def _build_ocr(device: str):
    """PaddleOCR 지연 초기화(모드별 1회 재사용)."""
    from paddleocr import PaddleOCR

    if device in _OCR_SINGLETON:
        return _OCR_SINGLETON[device]
    kwargs = dict(
        lang="korean",
        ocr_version="PP-OCRv5",
        use_textline_orientation=True,
        use_doc_unwarping=False,
        use_doc_orientation_classify=False,
    )
    if device and device != "cpu":
        kwargs["device"] = device  # 예: "gpu:0"
    logger.info("Loading PaddleOCR (device=%s)...", device or "cpu")
    ocr = PaddleOCR(**kwargs)
    _OCR_SINGLETON[device] = ocr
    return ocr


def _poly_center(poly):
    """폴리곤([[x,y],...]) -> (왼쪽x, 평균y, 높이) 읽기순서 정렬용."""
    xs = [float(p[0]) for p in poly]
    ys = [float(p[1]) for p in poly]
    return min(xs), sum(ys) / len(ys), (max(ys) - min(ys))


def ocr_page_text(pil_img, device: str):
    """한 페이지 이미지 OCR -> (읽기순서 텍스트, 평균 신뢰도)."""
    import numpy as np

    ocr = _build_ocr(device)
    img = np.asarray(pil_img.convert("RGB"))
    raw = ocr.predict(img)

    items = []  # (xleft, ycenter, height, text, score)
    scores = []
    for entry in raw:
        polys = entry.get("rec_polys") or entry.get("dt_polys") or []
        texts = entry.get("rec_texts") or []
        recs = entry.get("rec_scores") or [1.0] * len(texts)
        for poly, txt, sc in zip(polys, texts, recs):
            if not txt:
                continue
            poly_list = np.asarray(poly).reshape(-1, 2).tolist()
            xl, yc, h = _poly_center(poly_list)
            items.append((xl, yc, h, str(txt), float(sc)))
            scores.append(float(sc))

    # 읽기순서 복원: y가 비슷하면 같은 줄로 묶어 x순 정렬, 줄은 y순
    if items:
        med_h = sorted(i[2] for i in items)[len(items) // 2] or 10.0
        tol = med_h * 0.6
        items.sort(key=lambda t: t[1])
        rows, cur, cur_y = [], [], None
        for it in items:
            if cur_y is None or abs(it[1] - cur_y) <= tol:
                cur.append(it)
                cur_y = it[1] if cur_y is None else (cur_y + it[1]) / 2
            else:
                rows.append(cur)
                cur, cur_y = [it], it[1]
        if cur:
            rows.append(cur)
        lines = [" ".join(t[3] for t in sorted(r, key=lambda t: t[0])) for r in rows]
        text = "\n".join(lines)
    else:
        text = ""

    avg = float(sum(scores) / len(scores)) if scores else 0.0
    return text, avg


# ---------------------------------------------------------------------------
# 디지털 PDF 직접 추출 (--digital)
# ---------------------------------------------------------------------------
def extract_digital(pdf_path: Path):
    """pymupdf로 텍스트 레이어 직접 추출 -> [(page_index, text), ...]."""
    import fitz  # pymupdf

    out = []
    doc = fitz.open(str(pdf_path))
    try:
        for i in range(doc.page_count):
            out.append((i, doc[i].get_text("text").strip()))
    finally:
        doc.close()
    return out


# ---------------------------------------------------------------------------
def ocr_to_markdown(pdf_path, digital=False, dpi=300, device="cpu",
                    save_pages_dir=None, log=lambda m: None):
    """PDF -> (markdown_text, low_conf_pages, n_pages). CLI/GUI 공용 엔트리."""
    pdf_path = Path(pdf_path)
    pages_dir = Path(save_pages_dir) if save_pages_dir else None
    if pages_dir:
        pages_dir.mkdir(parents=True, exist_ok=True)

    blocks, low_conf = [], []
    if digital:
        log(f"디지털 추출: {pdf_path.name}")
        for idx, text in extract_digital(pdf_path):
            blocks.append((idx, text))
            log(f"  p.{idx + 1}  chars={len(text)}")
    else:
        log(f"OCR(PaddleOCR PP-OCRv5 korean): {pdf_path.name} dpi={dpi}")
        for idx, pil in render_pages(pdf_path, dpi):
            if pages_dir:
                pil.save(pages_dir / f"{idx + 1:03d}.png")
            text, avg = ocr_page_text(pil, device)
            blocks.append((idx, text))
            if avg < 0.80:
                low_conf.append(idx + 1)
            log(f"  p.{idx + 1}  conf={avg:.3f}  chars={len(text)}"
                + ("  <LOW>" if avg < 0.80 else ""))

    header = (f"# {pdf_path.stem}\n\n> source: {pdf_path.name}  ·  "
              f"mode: {'digital' if digital else 'paddleocr'}\n")
    body = "\n\n".join(f"## p.{idx + 1}\n\n{text}" for idx, text in blocks)
    return header + "\n" + body + "\n", low_conf, len(blocks)


def main():
    ap = argparse.ArgumentParser(description="PDF -> 페이지별 텍스트(마크다운) 추출")
    ap.add_argument("pdf", help="입력 PDF 경로")
    ap.add_argument("-o", "--out", required=True, help="출력 마크다운 경로")
    ap.add_argument("--digital", action="store_true", help="긁히는 PDF: OCR 대신 텍스트 레이어 추출")
    ap.add_argument("--dpi", type=int, default=300, help="렌더 DPI (기본 300)")
    ap.add_argument("--device", default="cpu", help='PaddleOCR device ("cpu" 또는 "gpu:0")')
    ap.add_argument("--save-pages", default=None, help="렌더 PNG 저장 폴더(선택, 디버그용)")
    args = ap.parse_args()

    pdf_path = Path(args.pdf)
    if not pdf_path.exists():
        logger.error("PDF를 찾을 수 없음: %s", pdf_path)
        sys.exit(1)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    md, low_conf, n = ocr_to_markdown(
        pdf_path, digital=args.digital, dpi=args.dpi, device=args.device,
        save_pages_dir=args.save_pages, log=logger.info,
    )
    out_path.write_text(md, encoding="utf-8")
    logger.info("저장 완료: %s  (%d pages)", out_path, n)
    if low_conf:
        logger.warning("신뢰도 낮은 페이지(<0.80): %s -> DPI 상향 또는 qwen2.5vl 보조 검토", low_conf)


if __name__ == "__main__":
    main()
