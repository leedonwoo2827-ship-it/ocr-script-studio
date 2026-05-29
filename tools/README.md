# 교재 PDF → OCR → 로컬 LLM 다큐 대본(JSON) 파이프라인

스캔/디지털 PDF를 OCR(또는 텍스트추출)한 뒤, **로컬 LLM(Ollama qwen2.5:14b)** 으로
다큐멘터리 대본 JSON(첨부 `ch01_script.json` 풀 스키마)을 생성한다. 전부 로컬, 외부 API 없음.

```
PDF ──(tools/ocr)──▶ build/ocr/<name>.md ──(tools/scriptgen)──▶ build/script/<name>_script.json
```

후속 단계(참고): voicewright(음성·자막) · flowgenie(이미지) · mp4maker(렌더)가 이 JSON을 소비.

---

## 1) OCR / 텍스트 추출 — `tools/ocr/ocr_pdf.py`
pdf-ocr-local의 핵심부(pypdfium2 렌더 + PaddleOCR PP-OCRv5 korean)만 이식.

```bash
# 스캔본(기본): PaddleOCR
python tools/ocr/ocr_pdf.py "assets/2_02_....pdf" -o build/ocr/2_02.md --save-pages build/ocr/2_02_pages

# 디지털/긁히는 PDF(예: 새뮤얼슨 경제학): OCR 없이 텍스트 레이어 추출
python tools/ocr/ocr_pdf.py "samuelson_ch1.pdf" -o build/ocr/eco_ch1.md --digital
```
- 출력: 페이지별 `## p.N` 마크다운. 신뢰도 < 0.80 페이지는 로그에 `<LOW>` 표시.
- 의존성: `pip install -r tools/ocr/requirements.txt` (paddle 3.0.0 / paddleocr 3.5.0 / paddlex 3.5.2 핀 고정 — 신버전 oneDNN 버그 회피).

## 2) 대본 생성 — `tools/scriptgen/make_script.py`
scriptforge 로직(analyze → lineup → scene-detail)을 로컬 LLM으로 재현. 결정적 조립/타이밍/검증은 `schema.py`.

```bash
# 권장 씬 수만 리포트(분석 단계)
python tools/scriptgen/make_script.py build/ocr/2_02.md --audience middle2 --analyze-only

# 풀 생성
python tools/scriptgen/make_script.py build/ocr/2_02.md \
    --audience middle2 --chapter 1 --prefix 2_02 -o build/script/2_02_script.json
```

## 3) 스튜디오 패널(대본 결정요인) — `tools/scriptgen/panel.py`
모든 '대본 결정요인'을 콤보박스/멀티셀렉트/토글로 노출하는 **단일 계약**.
GUI 패널과 CLI가 동일 스펙을 공유한다. `--export-panel`로 `panel.json`을 떨궈 외부 UI(크롬확장 등)가 렌더 가능.

| 컨트롤 | 타입 | 값 |
|---|---|---|
| 대상(audience) | combobox | 중학교2·중학교3·고등학교1·고등학교2·고등학교3·대학생·직장인 |
| 콘텐츠 범위(coverage) | combobox | 시험 풀커버 / 핵심 요약 / 심화 확장 |
| 분량(length_mode) | combobox | 자동(권장) / 분 지정 / 씬 수 지정 (+ target_value) |
| 장르·톤(genre) | combobox | 클래식 다큐 / 드라마틱 스토리텔링 / 강의형 |
| 내레이션 속도(narration_speed) | combobox | 대상 기본 / 느리게(3.0) / 보통(3.4) / 빠르게(3.8) cps |
| 이미지 모델(image_model) | combobox | nano_banana / imagen |
| 에피소드 분할(episode_split) | combobox | 자동 / 단일 강제 |
| 강조 요소(emphasis) | multiselect | 연표·인물·사건·개념·지도·사료 |

CLI 플래그는 위 컨트롤과 1:1 매핑(`--audience --coverage --length-mode --target --genre --speed --image-model --episode-split --emphasis`).
또는 `--settings-json settings.example.json` 으로 패널 설정 일괄 주입(향후 GUI가 이 JSON을 emit).

### 씬 수 권장 공식 (대상×분량)
`씬 ≈ 핵심개념 N × scene_mult × coverage_factor + framing`, 상한 = `페이지수 × page_cap`,
대상별 `split_at` 초과 시 분할 권장. 근거: edX 690만 세션(Guo 2013) — 12분 초과 시 시청 급감.
`--analyze-only`가 생성 전에 권장 씬 수·분할 여부를 먼저 리포트한다.
