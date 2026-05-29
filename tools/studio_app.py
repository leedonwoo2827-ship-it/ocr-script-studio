# -*- coding: utf-8 -*-
"""
스튜디오 (NotebookLM 스타일 로컬 웹앱)
  PDF 드래그 → OCR/추출 → 스튜디오 패널(대본 결정요인 버튼/콤보박스) → 대본 JSON 생성·다운로드.

엔진은 그대로 재사용:
  - OCR        : tools/ocr/ocr_pdf.ocr_to_markdown
  - 대본 생성  : tools/scriptgen/make_script.{analyze,generate}
  - 패널 사양  : tools/scriptgen/panel.PANEL  (UI 컨트롤을 여기서 동적 렌더)

실행:
  python tools/studio_app.py      →  http://127.0.0.1:7861
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import gradio as gr

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
sys.path.insert(0, str(TOOLS / "ocr"))
sys.path.insert(0, str(TOOLS / "scriptgen"))

import ocr_pdf            # noqa: E402
import panel as panel_mod  # noqa: E402
import make_script as ms  # noqa: E402
import schema             # noqa: E402
sys.path.insert(0, str(TOOLS))
import batch_prep         # noqa: E402
import shutil             # noqa: E402

ASSETS = ROOT / "assets"
FORGE = ROOT / "forge_input"

BUILD_OCR = ROOT / "build" / "ocr"
BUILD_SCRIPT = ROOT / "build" / "script"
BUILD_OCR.mkdir(parents=True, exist_ok=True)
BUILD_SCRIPT.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# 1) OCR / 추출
# ---------------------------------------------------------------------------
def _tee(prefix, store):
    """로그를 터미널(stdout)과 UI 수집 리스트에 동시 출력."""
    def _log(m):
        line = f"{prefix} {m}"
        print(line, flush=True)   # 터미널 진행상황
        store.append(m)
    return _log


def list_saved_ocr():
    """build/ocr/*.md 목록(최근순)."""
    files = sorted(BUILD_OCR.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    return [str(p.name) for p in files]


def load_saved_ocr(name):
    """저장된 OCR 마크다운을 텍스트 박스로 불러오기(재OCR 불필요)."""
    if not name:
        return "", "⚠️ 불러올 파일을 선택하세요."
    p = BUILD_OCR / name
    if not p.exists():
        return "", f"⚠️ 파일 없음: {name}"
    return p.read_text(encoding="utf-8"), f"📂 불러옴: {p} ({p.stat().st_size:,} bytes)"


def do_ocr(pdf_file, mode, dpi):
    if not pdf_file:
        return "", "⚠️ PDF를 먼저 올려주세요."
    pdf_path = Path(pdf_file)
    digital = (mode == "디지털(긁히는 PDF)")
    logs = []
    print(f"\n[OCR] 시작: {pdf_path.name} (mode={mode}, dpi={dpi})", flush=True)
    save_dir = BUILD_OCR / (pdf_path.stem + "_pages")
    md, low_conf, n = ocr_pdf.ocr_to_markdown(
        pdf_path, digital=digital, dpi=int(dpi), device="cpu",
        save_pages_dir=(None if digital else save_dir), log=_tee("[OCR]", logs),
    )
    out = BUILD_OCR / f"{pdf_path.stem}.md"
    out.write_text(md, encoding="utf-8")
    status = f"✅ OCR 완료: {n}페이지 → {out}"
    if low_conf:
        status += f"\n⚠️ 신뢰도 낮은 페이지: {low_conf} (DPI 상향 권장)"
    return md, status


# ---------------------------------------------------------------------------
# 2) 패널 설정 수집
# ---------------------------------------------------------------------------
PANEL_IDS = [c["id"] for c in panel_mod.PANEL]


def _collect(values):
    """패널 위젯 값들(순서=PANEL_IDS) → overrides dict."""
    return {cid: v for cid, v in zip(PANEL_IDS, values)}


# ---------------------------------------------------------------------------
# 3) 권장 씬 수 보기 (분석)
# ---------------------------------------------------------------------------
def do_analyze(md, model, *panel_values):
    if not md or not md.strip():
        return "⚠️ 먼저 OCR/추출을 실행하세요."
    settings = panel_mod.resolve(_collect(panel_values))
    analysis, rec = ms.analyze(md, settings, model)
    names = "\n".join(f"  - {c.get('name','?')}" for c in analysis.get("concepts", []))
    return (f"📊 분석: 핵심개념 {len(analysis.get('concepts', []))}개\n{names}\n\n"
            f"🎬 {rec['note']}\n→ 권장 씬 수: {rec['target']}"
            + (f" / {rec['episodes']}부작 권장" if rec['split_recommended'] else " (단일)"))


# ---------------------------------------------------------------------------
# 4) 대본 생성
# ---------------------------------------------------------------------------
def do_generate(md, model, chapter, title, subtitle, part, prefix, *panel_values,
                progress=gr.Progress(track_tqdm=False)):
    if not md or not md.strip():
        yield "⚠️ 먼저 OCR/추출을 실행하세요.", None, None
        return
    settings = panel_mod.resolve(_collect(panel_values))
    logs = []
    print(f"\n[GEN] 시작: model={model}, audience={settings['audience']}", flush=True)

    # 로그 메시지를 보고 진행바를 단계별로 전진시킨다.
    import re as _re
    state = {"p": 0.05}

    def log(m):
        print(f"[GEN] {m}", flush=True)
        logs.append(m)
        if "[1/3]" in m:
            state["p"] = 0.10; progress(0.10, desc="① 챕터 분석 중...")
        elif "[2/3]" in m:
            state["p"] = 0.30; progress(0.30, desc="② 씬 라인업 설계 중...")
        elif "[3/3]" in m:
            state["p"] = 0.40; progress(0.40, desc="③ 씬 상세 생성 중...")
        else:
            mt = _re.search(r"·\s*(\d+)/(\d+)\s*완료", m)
            if mt:
                done, total = int(mt.group(1)), int(mt.group(2))
                state["p"] = 0.40 + 0.5 * (done / max(1, total))
                progress(state["p"], desc=f"③ 씬 상세 {done}/{total}...")

    progress(0.05, desc="시작...")
    meta_over = {"chapter": int(chapter or 1), "title": title or None,
                 "subtitle": subtitle or None, "part": part or None}
    pfx = prefix or "ch"
    doc, analysis, rec, target = ms.generate(md, settings, model, meta_over, pfx, log=log)
    progress(0.92, desc="조립·검증...")

    errs = schema.validate(doc)
    out = BUILD_SCRIPT / f"{pfx}_script.json"
    out.write_text(json.dumps(doc, ensure_ascii=False, indent=2), encoding="utf-8")

    status = "\n".join(logs)
    status += (f"\n\n✅ 저장: {out}\n씬 {len(doc['scenes'])}개 · "
               f"{doc['total_duration_seconds']}초({doc['estimated_video_minutes']})\n")
    status += ("스키마 검증 통과 ✓" if not errs else "검증 경고:\n" + "\n".join("  - " + e for e in errs))
    progress(1.0, desc="완료")
    yield status, json.dumps(doc, ensure_ascii=False, indent=2), str(out)


# ---------------------------------------------------------------------------
# 배치: 여러 PDF → ScriptForge 입력 세트(zip)
# ---------------------------------------------------------------------------
def do_batch(uploaded, use_assets, mode, audience, minutes,
             progress=gr.Progress(track_tqdm=False)):
    logs = []

    def log(m):
        print(f"[BATCH] {m}", flush=True)
        logs.append(str(m))

    # 대상 PDF 결정
    if use_assets:
        pdfs = sorted(ASSETS.glob("*.pdf"))
    else:
        pdfs = [u for u in (uploaded or [])]
    if not pdfs:
        yield "⚠️ PDF가 없습니다. 업로드하거나 'assets/ 폴더 전체' 체크.", None
        return

    digital = (mode == "디지털(긁히는 PDF)")
    prof = panel_mod._aud.get(audience)
    guide_over = {
        "audience": prof["label"],
        "episode_length_seconds": int(minutes) * 60,
        "narration_style": {"tone": ms.prompts.GENRE_TONE["classic-documentary-full"],
                            "person": "3인칭", "tempo": "measured",
                            "chars_per_second": prof["cps"]},
    }
    log(f"대상 {len(pdfs)}개 PDF · {prof['label']} · {minutes}분 · {'디지털' if digital else 'OCR'}")
    progress(0.05, desc="배치 시작...")
    try:
        manifest = batch_prep.process(pdfs, digital=digital, dpi=300,
                                      guide_over=guide_over, log=log)
    except Exception as e:  # noqa: BLE001
        yield "오류:\n" + "\n".join(logs) + f"\n\n{e}", None
        return
    progress(0.9, desc="zip 생성...")

    # 핸드오프 문서 포함 보장 후 zip
    zip_base = ROOT / "build" / "forge_input"
    (ROOT / "build").mkdir(exist_ok=True)
    shutil.make_archive(str(zip_base), "zip", root_dir=str(FORGE))
    log(f"zip: {zip_base}.zip ({len(manifest)}개 절)")
    progress(1.0, desc="완료")
    summary = "\n".join(logs) + (
        f"\n\n✅ {len(manifest)}개 절 입력 생성 완료.\n"
        f"forge_input/ (sample/*.md, output/_series_guide.json, HANDOFF_FOR_SCRIPTFORGE.md)\n"
        "→ 압축 다운로드해서 scriptforge 폴더로 옮긴 뒤 /forge-batch")
    yield summary, str(zip_base) + ".zip"


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------
def build_ui():
    with gr.Blocks(title="대본 스튜디오 (로컬)", theme=gr.themes.Soft()) as demo:
        gr.Markdown("# 📚 대본 스튜디오 — PDF → OCR → 로컬 LLM 다큐 대본(JSON)\n"
                    "PDF를 올리고 ① OCR → ② 스튜디오 패널 설정 → ③ 대본 생성. 전부 로컬(Ollama).")

        with gr.Accordion("🗂 배치 → ScriptForge 입력 (여러 PDF 한 번에)", open=True):
            gr.Markdown("여러 PDF(또는 assets/ 폴더 전체)를 일괄 OCR·정제해 **scriptforge 입력 세트**"
                        "(`sample/*.md` + `_series_guide.json` + 핸드오프 문서)를 만들고 ZIP으로 받습니다.\n"
                        "→ ZIP을 scriptforge 폴더로 옮겨 `/forge-batch` 하면 고품질 대본(Claude)이 절별로 생성됩니다.")
            with gr.Row():
                with gr.Column(scale=5):
                    batch_use_assets = gr.Checkbox(value=True, label="assets/ 폴더 전체 사용(체크 해제 시 아래 업로드)")
                    batch_files = gr.File(label="여러 PDF 업로드(드래그)", file_types=[".pdf"],
                                          file_count="multiple", type="filepath")
                with gr.Column(scale=4):
                    batch_mode = gr.Radio(["스캔본(OCR)", "디지털(긁히는 PDF)"],
                                          value="스캔본(OCR)", label="입력 종류")
                    batch_audience = gr.Dropdown(choices=[(l, k) for k, l in panel_mod._aud.labels()],
                                                 value=panel_mod._aud.DEFAULT_AUDIENCE, label="대상")
                    batch_minutes = gr.Slider(6, 30, value=15, step=1, label="목표 분량(분)")
            batch_btn = gr.Button("🗂 배치 입력 생성 (전체 OCR + 정제)", variant="primary")
            batch_status = gr.Textbox(label="배치 로그/상태", lines=8)
            batch_zip = gr.File(label="ScriptForge 입력 ZIP 다운로드")

        with gr.Row():
            # ── 좌: 소스 ──
            with gr.Column(scale=5):
                gr.Markdown("### ① 소스 PDF")
                pdf = gr.File(label="PDF 드래그·드롭", file_types=[".pdf"], type="filepath")
                with gr.Row():
                    mode = gr.Radio(["스캔본(OCR)", "디지털(긁히는 PDF)"],
                                    value="스캔본(OCR)", label="입력 종류")
                    dpi = gr.Slider(150, 400, value=300, step=50, label="렌더 DPI(OCR)")
                ocr_btn = gr.Button("① OCR / 추출 실행", variant="primary")
                ocr_status = gr.Textbox(label="OCR 상태", lines=2)
                with gr.Row():
                    saved_dd = gr.Dropdown(choices=list_saved_ocr(), label="기존 OCR 불러오기(재OCR 불필요)",
                                           scale=3, info="build/ocr/*.md")
                    refresh_btn = gr.Button("🔄 목록", scale=1)
                    load_btn = gr.Button("📂 불러오기", scale=1)
                md_box = gr.Textbox(label="추출 텍스트(수정 가능)", lines=16, max_lines=30)

            # ── 우: 스튜디오 패널 ──
            with gr.Column(scale=4):
                gr.Markdown("### ② 스튜디오 패널 — 대본 결정요인")
                panel_widgets = []
                for c in panel_mod.PANEL:
                    label = f"{c['label']}"
                    if c["type"] == "combobox":
                        ch = [(o["label"], o["value"]) for o in c["options"]]
                        w = gr.Dropdown(choices=ch, value=c["default"], label=label, info=c.get("help"))
                    elif c["type"] == "multiselect":
                        ch = [(o["label"], o["value"]) for o in c["options"]]
                        w = gr.CheckboxGroup(choices=ch, value=c["default"], label=label, info=c.get("help"))
                    elif c["type"] == "number":
                        w = gr.Number(value=c["default"], label=label, info=c.get("help"))
                    else:
                        w = gr.Textbox(value=str(c["default"]), label=label)
                    panel_widgets.append(w)

                gr.Markdown("### ③ 메타 / 모델")
                with gr.Row():
                    chapter = gr.Number(value=1, label="chapter", precision=0)
                    prefix = gr.Textbox(value="ch", label="파일 접두사(prefix)")
                title = gr.Textbox(label="title (비우면 LLM 자동)")
                subtitle = gr.Textbox(label="subtitle (선택)")
                part = gr.Textbox(label="part (선택)")
                model = gr.Dropdown(
                    choices=["qwen2.5:14b", "gemma2:9b", "qwen2.5:7b", "qwen2.5:3b"],
                    value="qwen2.5:14b", label="로컬 LLM (Ollama)")

                with gr.Row():
                    analyze_btn = gr.Button("권장 씬 수 보기(분석)")
                    gen_btn = gr.Button("③ 대본 생성", variant="primary")
                analyze_out = gr.Textbox(label="분석/권장", lines=6)

        gr.Markdown("### ④ 결과")
        gen_status = gr.Textbox(label="생성 로그/상태", lines=8)
        json_out = gr.Code(label="대본 JSON", language="json")
        file_out = gr.File(label="JSON 다운로드")

        batch_btn.click(do_batch,
                        [batch_files, batch_use_assets, batch_mode, batch_audience, batch_minutes],
                        [batch_status, batch_zip])
        ocr_btn.click(do_ocr, [pdf, mode, dpi], [md_box, ocr_status])
        refresh_btn.click(lambda: gr.update(choices=list_saved_ocr()), None, [saved_dd])
        load_btn.click(load_saved_ocr, [saved_dd], [md_box, ocr_status])
        analyze_btn.click(do_analyze, [md_box, model] + panel_widgets, [analyze_out])
        gen_btn.click(
            do_generate,
            [md_box, model, chapter, title, subtitle, part, prefix] + panel_widgets,
            [gen_status, json_out, file_out],
        )
    return demo


if __name__ == "__main__":
    build_ui().launch(server_name="127.0.0.1", server_port=7861, inbrowser=True)
