# HWP Template Document Tool

한글(HWP/HWPX) 문서에 누름틀을 넣어 템플릿을 만들고, PM API 데이터를 매핑해 결과 문서를 생성하는 Windows용 도구입니다.

## 주요 기능

- GUI에서 HWP/HWPX 템플릿 열기
- 현재 커서 위치에 누름틀 추가
- 문서 안의 누름틀 목록 확인, 이동, 삭제
- PM 목록 API에서 제품 데이터를 불러와 필드 후보와 생성 값으로 매핑
- 템플릿 원본을 보존하고 결과 파일 사본 생성
- 선택 사항으로 REST API 서버 실행

## 요구 환경

1. Windows
2. 한글 프로그램 설치
3. Python 3.7 이상
4. Python 패키지

```bash
pip install pywin32 PyQt5 requests
```

REST API 서버까지 사용할 경우:

```bash
pip install fastapi uvicorn python-multipart pywin32
```

## 실행

GUI 실행:

```bash
python hwp_field_inserter.py
```

REST API 서버 실행:

```bash
python hwp_server.py
```

빌드된 실행 파일이 있으면 다음 파일을 실행합니다.

```text
dist\HwpTemplateTool.exe
```

## 프로젝트 구조

```text
hwpx-edit/
├── hwp_field_inserter.py        # GUI 실행 래퍼
├── hwp_server.py                # REST API 실행 래퍼
├── hwpx_edit/
│   ├── __init__.py
│   ├── gui.py                   # PyQt5 GUI
│   ├── server.py                # FastAPI 서버
│   ├── hwp_automation_service.py # 한글 COM 자동화 공통 계층
│   └── pm_mapping.py            # PM API 응답 파싱과 필드 매핑
├── tests/
│   └── test_pm_mapping.py
├── HwpTemplateTool.spec
├── HwpTemplateTool_latest.spec
├── USER_MANUAL.md
└── README.md
```

루트의 `hwp_field_inserter.py`와 `hwp_server.py`는 기존 실행 명령을 유지하기 위한 얇은 진입점입니다. 실제 구현은 `hwpx_edit/` 패키지 안에 있습니다.

## PM API 설정

기본 PM 목록 API 주소는 다음과 같습니다.

```text
http://localhost:62278/pm
```

다른 주소를 사용하려면 실행 전에 `PM_LIST_API_URL` 환경 변수를 설정합니다.

PowerShell 예시:

```powershell
$env:PM_LIST_API_URL="http://localhost:62278/pm"
python hwp_field_inserter.py
```

지원하는 PM 응답 구조 예시:

```json
{
  "success": true,
  "pms": [
    {
      "id": "pm-1",
      "name": "출입문",
      "content": [
        {"type1": "전장", "name": "정격전압", "spec": "DC 100V"},
        {"type1": "기구", "name": "재질", "spec": "STS"}
      ]
    }
  ]
}
```

`content` 항목은 `field_name` 또는 `type1 + name` 조합으로 필드명을 만들고, `spec`, `value`, `content` 값을 문서 생성 값으로 사용합니다.

## 테스트

현재 자동 테스트는 PM 응답 파싱과 매핑 로직을 검증합니다.

```bash
python -m unittest discover -s tests
```

문법 검사:

```bash
python -m compileall hwp_field_inserter.py hwp_server.py hwpx_edit tests
```

## 빌드

PyInstaller를 사용할 수 있습니다.

```bash
pyinstaller HwpTemplateTool.spec
```

## 주의 사항

- 한글 COM 자동화는 Windows와 설치된 한글 프로그램이 필요합니다.
- 한글 COM 객체는 동시 처리에 약하므로 서버에서는 요청을 직렬화합니다.
- 결과 문서는 템플릿 원본과 다른 경로에 저장해야 합니다.
- `build/`, `dist/`, `__pycache__/`, 생성 문서, 로그는 `.gitignore` 대상입니다.
