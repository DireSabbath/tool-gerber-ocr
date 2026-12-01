> [English](README.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

# Gerber 실크 부품번호 OCR 내보내기

독립 실행 프로그램 창(브라우저 아님): RS-274X Gerber를 불러온 뒤 먼저 기판 방향을 확인하고 레이어를 선택한 다음, 동일한 패드를 사각형으로 선택해 좌표를 추출하고, 여분의 패널을 지워 하나만 남기고, 「부품번호OCR 실시간 보정」을 열어 실크 부품번호를 인식한 뒤 내보냅니다. 왼쪽 레이어 목록, 오른쪽 좌표 목록이며, 두 열의 너비는 로딩 시 내용에 맞춰 늘어나고 미리보기 캔버스는 위화 GerView처럼 확대/이동합니다.

1. **파일 → 파일 열기** (RS-274X / `.gbx`, 확장자가 없는 `to`/`ts` 포함), 앞면/뒷면을 확인하고 필요한 레이어를 선택
2. 패드/스텐실 레이어에서 **동일한 패드를 사각형으로 선택**해 좌표를 추출; 영역을 선택한 뒤 마우스 오른쪽 메뉴 **선택한 패널만 유지**로 다른 패널을 제거
3. **파일 → 부품번호OCR** 로 「부품번호OCR 실시간 보정」을 엽니다: **자동 라벨링**을 선택하면 실크(C63, U11…)를 스캔해 부품에 붙입니다. 선택을 해제하면 도형만 표시되고, 클릭한 뒤 부품번호를 직접 입력합니다. F1/F2 이전/다음
4. **파일 → 내보내기** CSV, Excel, 부품번호 도면 PDF

샘플 기판(`111/`, `DS2L02196A/`, `灯板.gbx`)은 Git 트리에 없습니다. 아래 「참고 자료 / 큰 파일」의 `business-gerber-data.zip`을 참고하세요. 저장소 루트에 압축을 풀면 창이 시작할 때 `DS2L02196A`를 자동으로 불러옵니다.

## 범위

네 단계만 합니다: RS-274X Gerber를 불러와 방향/레이어 확인 → 패드를 사각형으로 선택해 좌표 추출 및 한 개만 유지 → 부품번호OCR 실시간 보정(자동 라벨링 켜고 끄기 가능) → CSV / Excel / 부품번호 도면 PDF 내보내기.

SMT 프로그래밍, MES, 부품 라이브러리, 피더, 기기 티칭, Yamaha/ODB/DXF/드릴/네트리스트/CAM 레이어 연산, 웹 프런트엔드는 포함하지 않습니다.

## 설치

```bash
sudo apt-get install -y tesseract-ocr
pip install -r requirements.txt
```

## 독립 실행 프로그램 창

```bash
python -m gerber_ocr
# 或
python -m gerber_ocr serve --samples .
```

창 제목은 `Gerber 位号识别`: 검은 Gerber 캔버스, 자홍색 패드, 흰색 실크, 전체 화면 흰 십자(교차점은 빨간 점), 왼쪽 위 HUD(좌표/확대/**포지 네거**/**좌표 레이어**). 상단 메뉴는 **파일 / 보기 / 레이어 / 편집 / 부품번호OCR**입니다. 파일 메뉴에는 파일 열기 / 레이어 비우기 / 부품번호OCR / 내보내기 / 클립보드로가 있습니다. **파일 열기**는 「파일 가져오기」(RS-274X Gerber, 여러 레이어 선택 가능)를 띄우며, 가져온 뒤에는 레이어만 올리고 좌표 추출이나 OCR은 자동으로 실행하지 않습니다. 먼저 보기로 앞면/뒷면을 확인하고 왼쪽에서 패드 또는 스텐실 레이어를 선택하세요. 레이어를 마우스 오른쪽 클릭하면 **단일 레이어 포지/네거, 회전, 미러, 미세 이동**을 할 수 있습니다. 동일한 패드를 사각형으로 선택한 뒤 마우스 오른쪽 **선택 패드에서 좌표 추출**, 또는 편집 메뉴 **동일 패드 선택** / **원형 LED 기판** / **비스듬한 각도 동일 패드 좌표 추출1/2** / **레이어 90° 회전** / **동일 부품에 패드 중심 좌표 적용**. **동일 패드 선택**은 크기(W/H)로 강조를 확장하며 사각형 전체를 하나의 풋프린트로 취급해 대부분의 패드를 잃지 않습니다. **원형 LED 기판**은 위화처럼 모든 각도의 LED를 한 번에 추출합니다(비스듬한 각도2). 레이어 메뉴와 마우스 오른쪽으로 **90° 회전**이 가능합니다. 좌표가 생기면 마우스 오른쪽으로 **선택 부품 삭제**, **선택한 패널만 유지**, **레이어 자르기**, **패널을 한 장의 기판으로 합치기**를 할 수 있습니다. 원점은 선택한 패드 AABB의 왼쪽 아래입니다. **파일 → 부품번호OCR**로 「부품번호OCR 실시간 보정」을 엽니다: 기본적으로 자동 라벨링이 선택되어 있고 RapidOCR이 실크를 스캔해 부품에 붙입니다. 선택을 해제하면 도형만 표시되며, 부품을 클릭한 뒤 「부품번호」 칸에 입력합니다. F1/F2로 이전/다음으로 전환합니다. 결과는 창 오른쪽 좌표 목록(부품번호 / X(mm) / Y(mm) / 회전 / 레이어)에 기록되고 왼쪽은 레이어 목록입니다. 두 열의 너비는 초기화 시 머리글과 셀 내용으로 측정하며, 왼쪽과 오른쪽 사이드바는 글자가 완전히 보일 때까지 늘립니다(이후에도 열 너비는 직접 끌 수 있음). 하단 바의 상대 좌표 / 확대 / 레이어 이름 / 상태는 창 너비에 따라 배분되고, 너무 길면 줄이고 마우스를 올리면 전체 문구를 보여 주어 서로 겹치지 않습니다. **레이어 비우기**는 Gerber, 좌표, 미리보기를 내리고 캔버스를 빈 상태로 되돌립니다(가져올 때의 배경 이미지가 남지 않음). 캔버스 확대/이동은 위화 GerView pcbImagePanel을 따릅니다: 휠은 마지막 1:1 벡터를 즉시 변환하고, 오른쪽 드래그는 그 프레임을 평행 이동하며, 십자 교차점은 빨간 점입니다. 부품 상자는 항상 월드 좌표로 위에 겹쳐 표시하고, 유휴 상태에서 안티에일리어싱 벡터로 다시 그립니다. 내보내기는 먼저 면(상단 T / 하단 B)을 묻고 CSV / Excel / 부품번호 도면 PDF를 씁니다.

이 프로그램은 데스크톱 창만 있고 사용자용 명령줄 일괄 처리는 없습니다. `python -m gerber_ocr`는 창을 열 뿐입니다.

## 레이어 이름 규칙

| 역할 | 판별 단서 |
|------|----------|
| 실크 | `SY`, `silk`, `gto`, `to`, `.gts` 솔더마스크 선(overlay가 없을 때) |
| 스텐실 좌표 | `SolderPaste`, `钢网`, `paste`, `gtp` |
| 패드/동박 | `TP`, `.gtl` / `.gbl` |

## 테스트

```bash
python -m pytest tests -q
```

업무용 Gerber를 내려받지 않으면 `111/`, `DS2L02196A/`, `灯板.gbx`에 의존하는 케이스는 **skip**되며(CI가 빨개지지 않음), skip 사유에 다운로드 명령이 들어 있습니다. 로컬에서 전체 기판 수준 테스트를 돌리려면:

```bash
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
unzip -o business-gerber-data.zip
python -m pytest tests -q
```

## 데모 녹화 방법

1. 의존성을 설치한 뒤 저장소 루트에서 데스크톱 창을 시작합니다:
   ```bash
   python -m gerber_ocr serve --samples .
   ```
   샘플을 이미 풀어 두었다면 `DS2L02196A`가 자동으로 로드됩니다(해당 디렉터리가 없으면 「열기」에서 Gerber를 선택).
2. 화면 녹화를 시작합니다(Windows: Win+G 또는 OBS, macOS: Cmd+Shift+5, Linux: OBS / `ffmpeg -f x11grab`). 프로그램 창만 녹화해도 충분합니다.
3. 다음 순서로 조작합니다:
   - 검은 캔버스 위에서 마우스를 움직여 전체 화면 십자와 왼쪽 위 실시간 좌표, 확대를 보여 줍니다. 휠은 마지막 벡터를 즉시 확대합니다(계단식 PNG 아님).
   - Gerber를 가져온 뒤 기판 방향을 확인하고 패드 레이어를 선택한 다음, 패드를 사각형으로 선택해 좌표를 추출합니다. 필요하면 선택한 패널만 남깁니다.
   - **파일 → 부품번호OCR**을 열고 자동 라벨링을 선택하면 오른쪽 좌표 목록에 C63, U11 같은 부품번호가 나타납니다.
   - **파일 → 내보내기**를 클릭하고 면을 `T`로 고른 뒤 빈 폴더를 선택해 CSV / Excel / 부품번호 도면 PDF를 생성합니다.
   - (선택) **보기 → 네거** / **포지**로 극성을 바꾸고, **파일 → 파일 열기**로 다른 샘플을 불러옵니다.
4. 녹화를 멈춥니다. 45~90초면 흐름을 충분히 보여 줄 수 있습니다.

## 참고 자료 / 큰 파일

다음 항목은 Git 트리에서 빠져 비공개 프리릴리스 [refs-media](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/refs-media)로 옮겼습니다(기존 태그 `windows-portable`을 **덮어쓰지 마세요**). 기존 `yuhua-ref`는 이 Release의 `yuhua-smt-install.zip`으로 합쳐졌습니다. 테스트와 CI는 이 파일들이 **필요하지 않으며**, 없더라도 제품 결함으로 보지 마세요.

| 원래 경로 | Release 자산 | 설명 |
|--------|----------------|------|
| `SMT生产管理系统/` | `smt-mes.zip` | 참고용 MES 설치 패키지(약 41MB exe + 제거 프로그램). **현장 대조용이며 제품이 아닙니다.** 크랙/서드파티 설치 패키지를 포터블 패키지나 다른 제품 Release에 넣지 마세요. |
| 기존 `yuhua-ref` | `yuhua-smt-install.zip` | 위화 SMT 빠른 프로그래밍 시스템 / GerView 설치 패키지(레이아웃과 Gerber 파이프라인 대조용). **제품이 아니므로 포터블 패키지에 넣지 마세요.** SQL 설정이 포함되므로 ini를 Git에 커밋하지 마세요. |
| 설치 패키지에서 분리한 UI | `yuhua-ui.zip` | GerView 창, 자, 도구 모음 아이콘, 좌표 레이어 색상. **제품이 아니므로 포터블 패키지에 넣지 마세요.** SQL ini는 없습니다. 스타일 대조에는 이것을 쓰면 되고 전체 패키지를 풀 필요는 없습니다. |
| `demo.mp4` | `demo.mp4` | 데모 녹화(약 12.5MB) |
| `video/` (`.mp4` 28개, 원래 Git LFS) | `video.zip` | 참고 데모 영상 모음(약 550MB) |
| `111/`, `DS2L02196A/`, `灯板.gbx` | `business-gerber-data.zip` | 업무용 Gerber 데이터(하나의 zip, 저장소 루트에 다시 풀면 됨) |

다운로드(이 비공개 저장소 읽기 권한 필요):

```bash
# 一次拉齐全部资源
gh release download refs-media --dir refs-media

# 或按文件名
gh release download refs-media --pattern 'smt-mes.zip' --dir .
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'yuhua-ui.zip' --dir .
gh release download refs-media --pattern 'demo.mp4' --dir .
gh release download refs-media --pattern 'video.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
```

`smt-mes.zip`을 풀면 `SMT生产管理系统/`, `video.zip`을 풀면 `video/*.mp4`, `business-gerber-data.zip`을 풀면 `111/`, `DS2L02196A/`, `灯板.gbx`가 나옵니다. 이 경로들은 이미 `.gitignore`에 있으니 다시 커밋하지 마세요. 목록과 SHA256은 같은 Release의 `MANIFEST.txt`에 있습니다.

이번에는 **Git 기록을 다시 쓰지 않았습니다**: 오래된 커밋에는 LFS 포인터와 객체가 남아 있습니다. 현재 `main`을 복제해도 이 blob들은 더 이상 내려받지 않으며, GitHub LFS 할당량을 되찾으려면 별도의 기록 정리가 필요합니다.

## Windows 포터블 패키지(Python 설치 불필요)

프로그램과 64비트 Python, OCR 모델, WinForms 도면 창을 하나의 폴더에 넣어 Windows 10/11로 복사한 뒤 두 번 클릭으로 실행할 수 있습니다.

저장소 루트에서 한 명령으로 패키징하고 롤링 프리릴리스를 덮어씁니다:

```bash
python pack/publish_rolling.py
```

**`main`에 병합되면 다시 배포됩니다**. 클라우드 환경에서만 실행하며 GitHub Actions는 쓰지 않습니다. Cursor가 호스팅하는 Cloud Agent는 **`sessionStart`를 실행하지 않으므로** `.cursor/hooks.json`이 **`stop`과 `afterAgentResponse`**에서 **`origin/main`**과 현재 롤링 패키지 commit을 비교합니다. main에 아직 배포되지 않은 제품 변경이 있으면 훅이 이 머신에서 직접 `python pack/publish_rolling.py --ref origin/main`을 실행합니다(시간 제한 600초). main에 병합되지 않은 기능 브랜치는 패키징하지 않습니다. 같은 main commit을 이미 빌드했다면 건너뜁니다. 빌드 로그는 stderr로, 훅의 stdout은 JSON만 출력합니다.

`dist/GerberOCR-windows/`와 `dist/GerberOCR-windows.zip`이 만들어지고 [windows-portable](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/windows-portable)에 같은 이름의 zip을 덮어써 업로드합니다. 빌드만 하고 배포하지 않으려면:

```bash
python pack/build_windows_portable.py
```

Windows에서 압축을 풀고 `GerberOCR.bat`을 두 번 클릭합니다. `runtime` 디렉터리를 나누지 마세요. Python, pip, Tesseract를 미리 설치할 필요가 없습니다. 페이지에서 `GerberOCR-windows.zip`을 내려받으면 됩니다. 빌드에 성공할 때마다 같은 파일을 덮어씁니다.
