# 📚 대본 스튜디오 (Script Studio)

스캔/디지털 **PDF → OCR → 로컬 LLM → 다큐멘터리 대본(JSON)** 을 만드는 NotebookLM 스타일 로컬 웹앱.
교과서·교재를 이해·암기하기 쉬운 다큐 영상 대본으로 바꾼다. **전부 로컬**(외부 API 없음).

```
PDF ──▶ OCR/추출 ──▶ 스튜디오 패널(대상·범위·톤…) ──▶ 로컬 LLM ──▶ 대본 JSON
```

생성된 JSON은 후속 도구가 소비:
[voicewright](https://github.com/leedonwoo2827-ship-it/voicewright)(음성·자막) ·
[flowgenie](https://github.com/leedonwoo2827-ship-it/flowgenie)(이미지) ·
[mp4maker](https://github.com/leedonwoo2827-ship-it/mp4maker)(렌더).
대본 스키마는 [scriptforge](https://github.com/leedonwoo2827-ship-it/scriptforge) 호환,
OCR 코어는 [pdf-ocr-local](https://github.com/leedonwoo2827-ship-it/pdf-ocr-local) 차용.

## 빠른 시작 (Windows)
```bat
setup.bat   :: Python 의존성 설치 + Ollama 모델(qwen2.5:14b, gemma2:9b) 받기
run.bat     :: http://127.0.0.1:7861 로 앱 실행 (콘솔에 진행 로그 표시)
```
macOS/Linux: `./setup.sh` → `./run.sh`

## 사용
1. **PDF 드래그** → 입력 종류 선택(스캔본=OCR / 디지털=텍스트 추출) → **① OCR 실행**
2. **② 스튜디오 패널**에서 대본 결정요인 설정
3. **③ 대본 생성** → **④ 결과**에서 JSON 다운로드

## 스튜디오 패널 (대본 결정요인)
| 컨트롤 | 값 |
|---|---|
| 대상 | 중학교2 · 중학교3 · 고등학교1 · 고등학교2 · 고등학교3 · 대학생 · 직장인 |
| 콘텐츠 범위 | 시험 풀커버 / 핵심 요약 / 심화 확장 |
| 분량 | 자동(권장) / 분 지정 / 씬 수 지정 |
| 장르·톤 | 클래식 다큐 / 드라마틱 스토리텔링 / 강의형 |
| 내레이션 속도 | 대상 기본 / 느리게 / 보통 / 빠르게 |
| 이미지 모델 | nano_banana / imagen |
| 에피소드 분할 | 자동 / 단일 강제 |
| 강조 요소 | 연표 · 인물 · 사건 · 개념 · 지도 · 사료 |

**씬 수 자동 권장**: `씬 ≈ 핵심개념 N × 배수 × 범위 + 프레이밍`, 상한 = 페이지수 기반, 대상별 분할 임계 적용.
근거: edX 690만 세션(Guo 2013) — 12분 초과 시 시청 급감.

## 구조
```
setup.bat / run.bat (.sh)      실행 스크립트
requirements.txt               의존성 (paddle 3.0.0 핀 고정)
tools/
  studio_app.py                Gradio 웹앱 (포트 7861)
  ocr/ocr_pdf.py               OCR 엔진 (PaddleOCR PP-OCRv5 + pypdfium2, --digital)
  scriptgen/
    panel.py                   스튜디오 패널 사양 (UI/CLI 공용 계약)
    audience.py                대상 레지스트리
    prompts.py / schema.py     LLM 프롬프트 / 풀스키마 조립·타이밍·검증
    make_script.py             분석→라인업→씬상세 오케스트레이션 (Ollama)
build/                         산출물 (OCR md, 대본 json) — git 제외
```

## 요구사항
- Python 3.10+, [Ollama](https://ollama.com) (qwen2.5:14b 권장 / gemma2:9b 빠름)
- 8GB VRAM에서 qwen2.5:14b는 CPU 분할로 느릴 수 있음 → 속도 우선 시 gemma2:9b

## CLI (앱 없이)
```bash
python tools/ocr/ocr_pdf.py "교재.pdf" -o build/ocr/x.md          # 스캔본
python tools/ocr/ocr_pdf.py "교재.pdf" -o build/ocr/x.md --digital # 긁히는 PDF
python tools/scriptgen/make_script.py build/ocr/x.md --audience middle2 --prefix x
```
