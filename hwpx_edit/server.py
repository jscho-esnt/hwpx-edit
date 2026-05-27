from fastapi import FastAPI, File, UploadFile, HTTPException, Form
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import Optional
import time
import shutil
from pathlib import Path
import tempfile
import uuid
import json
import logging
import threading

from hwpx_edit.hwp_automation_service import HwpSession, is_hwp_filename

app = FastAPI(title="HWP Document Generator API", description="한글 문서 생성 전용 API", version="2.0.0")

# 로깅 설정
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('hwp_server.log', encoding='utf-8'),
        logging.StreamHandler()  # 콘솔에도 출력
    ]
)
logger = logging.getLogger(__name__)

# CORS 설정
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 모든 오리진 허용 (개발용)
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 임시 디렉토리 설정
TEMP_DIR = Path(tempfile.gettempdir()) / "hwp_generator"
TEMP_DIR.mkdir(exist_ok=True)
HWP_COM_LOCK = threading.Lock()

class FieldData(BaseModel):
    field_name: str
    value: str

def cleanup_temp_files():
    """임시 파일 정리 (오래된 파일 삭제)"""
    try:
        current_time = time.time()
        deleted_count = 0
        for file_path in TEMP_DIR.glob("*"):
            if file_path.is_file():
                # 1시간 이상 된 파일 삭제
                if current_time - file_path.stat().st_mtime > 3600:
                    file_path.unlink()
                    deleted_count += 1
        if deleted_count > 0:
            logger.info(f"임시 파일 {deleted_count}개 정리 완료")
    except Exception as e:
        logger.error(f"임시 파일 정리 중 오류: {str(e)}", exc_info=True)


def save_upload_file(upload_file: UploadFile, target_path: Path):
    with open(target_path, "wb") as buffer:
        shutil.copyfileobj(upload_file.file, buffer)


def temp_file_path(prefix: str, suffix: str):
    return TEMP_DIR / f"{prefix}_{int(time.time())}_{uuid.uuid4().hex[:8]}{suffix}"


def safe_download_filename(filename: Optional[str], default_prefix: str, suffix: str):
    if filename:
        safe_name = Path(filename).name.strip()
        if safe_name and safe_name not in (".", ".."):
            if not is_hwp_filename(safe_name):
                safe_name += suffix
            return safe_name
    return f"{default_prefix}_{int(time.time())}{suffix}"


def parse_fields_json(fields_json: str):
    try:
        fields_data = json.loads(fields_json)
        if not isinstance(fields_data, list):
            raise ValueError("fields_json은 배열이어야 합니다.")
        return [FieldData(**field) for field in fields_data]
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="fields_json이 올바른 JSON 형식이 아닙니다.")
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"필드 데이터 파싱 오류: {str(e)}")


def cleanup_path(path: Optional[Path], label: str):
    if path and path.exists():
        try:
            path.unlink()
        except Exception as cleanup_error:
            logger.warning(f"{label} 삭제 실패: {str(cleanup_error)}")

@app.post("/generate")
def generate_document(
    template_file: UploadFile = File(..., description="템플릿 한글 파일 (.hwp, .hwpx)"),
    fields_json: str = Form(..., description="필드 데이터 JSON 문자열"),
    output_filename: Optional[str] = Form(None, description="출력 파일명 (선택사항)")
):
    """
    템플릿 파일과 필드 데이터를 받아서 문서를 생성하고 파일을 반환합니다.

    - template_file: 템플릿 한글 파일
    - fields_json: 필드 데이터 JSON 문자열 (예: [{"field_name": "이름", "value": "홍길동"}])
    - output_filename: 출력 파일명 (선택사항, 지정하지 않으면 자동 생성)

    반환: 생성된 한글 문서 파일
    """
    # 파일 형식 검증
    if not is_hwp_filename(template_file.filename):
        raise HTTPException(status_code=400, detail="한글 파일(.hwp, .hwpx)만 업로드 가능합니다.")

    fields = parse_fields_json(fields_json)

    # 임시 파일 경로
    suffix = Path(template_file.filename).suffix
    temp_input = temp_file_path("input", suffix)
    temp_output = temp_file_path("generated", suffix)
    download_filename = safe_download_filename(output_filename, "generated", suffix)

    try:
        # 템플릿 파일 저장
        save_upload_file(template_file, temp_input)

        # 템플릿 파일 복사
        shutil.copy2(temp_input, temp_output)
        cleanup_path(temp_input, "임시 입력 파일")

        # 한글로 필드 채우기
        with HWP_COM_LOCK:
            with HwpSession(visible=False, logger=logger.info) as session:
                session.open(temp_output)
                session.move_doc_begin()

                # 필드 값 입력
                logger.info(f"문서 생성 시작: {len(fields)}개 필드 처리")
                for field_data in fields:
                    try:
                        session.hwp.MoveToField(field_data.field_name, True, True, False)
                        session.hwp.PutFieldText(field_data.field_name, field_data.value)
                        logger.debug(f"필드 '{field_data.field_name}' 처리 완료: '{field_data.value}'")
                    except Exception as field_error:
                        logger.warning(f"필드 '{field_data.field_name}' 처리 중 오류: {str(field_error)}", exc_info=True)
                        # 필드가 없어도 계속 진행
                session.save()

        logger.info(f"문서 생성 완료: {download_filename}")

        # 생성된 파일 반환
        return FileResponse(
            path=str(temp_output),
            filename=download_filename,
            media_type='application/octet-stream'
        )

    except Exception as e:
        logger.error(f"문서 생성 중 오류 발생: {str(e)}", exc_info=True)
        cleanup_path(temp_input, "임시 입력 파일")
        cleanup_path(temp_output, "임시 출력 파일")

        raise HTTPException(status_code=500, detail=f"문서 생성 중 오류: {str(e)}")

@app.post("/insert-field")
def insert_field(
    file: UploadFile = File(..., description="한글 파일 (.hwp, .hwpx)"),
    field_name: str = Form(..., description="필드 이름"),
    field_text: str = Form("", description="필드 안내문 (선택사항)")
):
    """
    한글 문서에 필드를 삽입하고 파일을 반환합니다.

    - file: 한글 파일
    - field_name: 필드 이름 (필수)
    - field_text: 필드 안내문 (선택사항)

    반환: 필드가 삽입된 한글 문서 파일
    """
    if not is_hwp_filename(file.filename):
        raise HTTPException(status_code=400, detail="한글 파일(.hwp, .hwpx)만 업로드 가능합니다.")

    # 임시 파일 경로
    suffix = Path(file.filename).suffix
    temp_input = temp_file_path("input", suffix)
    temp_output = temp_file_path("field_inserted", suffix)

    try:
        logger.info(f"필드 삽입 시작: 필드명='{field_name}', 파일='{file.filename}'")

        # 파일 저장
        save_upload_file(file, temp_input)

        # 필드 삽입
        with HWP_COM_LOCK:
            with HwpSession(visible=False, logger=logger.info) as session:
                session.open(temp_input)
                session.move_doc_begin()
                session.create_field(field_name, field_text)
                session.save_as(temp_output)

        # 임시 입력 파일 삭제
        cleanup_path(temp_input, "임시 입력 파일")

        logger.info(f"필드 삽입 완료: 필드명='{field_name}'")

        # 생성된 파일 반환
        return FileResponse(
            path=str(temp_output),
            filename=Path(file.filename).stem + "_field_inserted" + Path(file.filename).suffix,
            media_type='application/octet-stream'
        )

    except Exception as e:
        logger.error(f"필드 삽입 중 오류 발생: 필드명='{field_name}', 오류={str(e)}", exc_info=True)
        cleanup_path(temp_input, "임시 입력 파일")
        cleanup_path(temp_output, "임시 출력 파일")

        raise HTTPException(status_code=500, detail=f"필드 삽입 중 오류: {str(e)}")

@app.post("/insert-field-at-position")
def insert_field_at_position(
    file: UploadFile = File(..., description="한글 파일 (.hwp, .hwpx)"),
    field_name: str = Form(..., description="필드 이름"),
    field_text: str = Form("", description="필드 안내문 (선택사항)"),
    position_x: int = Form(0, description="X 좌표"),
    position_y: int = Form(0, description="Y 좌표")
):
    """
    한글 문서의 특정 위치에 필드를 삽입하고 파일을 반환합니다.

    - file: 한글 파일
    - field_name: 필드 이름 (필수)
    - field_text: 필드 안내문 (선택사항)
    - position_x: X 좌표
    - position_y: Y 좌표

    반환: 필드가 삽입된 한글 문서 파일
    """
    if not is_hwp_filename(file.filename):
        raise HTTPException(status_code=400, detail="한글 파일(.hwp, .hwpx)만 업로드 가능합니다.")

    # 임시 파일 경로
    suffix = Path(file.filename).suffix
    temp_input = temp_file_path("input", suffix)
    temp_output = temp_file_path("field_inserted_pos", suffix)

    try:
        logger.info(f"필드 삽입 시작 (위치 지정): 필드명='{field_name}', 위치=({position_x}, {position_y}), 파일='{file.filename}'")

        # 파일 저장
        save_upload_file(file, temp_input)

        # 필드 삽입
        with HWP_COM_LOCK:
            with HwpSession(visible=False, logger=logger.info) as session:
                session.open(temp_input)
                session.hwp.SetPos(position_x, position_y, 0)
                session.create_field(field_name, field_text)
                session.save_as(temp_output)

        # 임시 입력 파일 삭제
        cleanup_path(temp_input, "임시 입력 파일")

        logger.info(f"필드 삽입 완료 (위치 지정): 필드명='{field_name}'")

        # 생성된 파일 반환
        return FileResponse(
            path=str(temp_output),
            filename=Path(file.filename).stem + "_field_inserted_pos" + Path(file.filename).suffix,
            media_type='application/octet-stream'
        )

    except Exception as e:
        logger.error(f"필드 삽입 중 오류 발생 (위치 지정): 필드명='{field_name}', 위치=({position_x}, {position_y}), 오류={str(e)}", exc_info=True)
        cleanup_path(temp_input, "임시 입력 파일")
        cleanup_path(temp_output, "임시 출력 파일")

        raise HTTPException(status_code=500, detail=f"필드 삽입 중 오류: {str(e)}")

@app.get("/")
async def root():
    """API 정보"""
    return {
        "message": "HWP Document Generator API",
        "version": "2.0.0",
        "description": "템플릿 파일과 필드 데이터를 받아서 문서를 생성하는 전용 API",
        "endpoints": {
            "POST /generate": "템플릿 파일과 필드 데이터를 받아서 문서 생성 및 파일 반환",
            "POST /insert-field": "문서 시작 위치에 필드 삽입 및 파일 반환",
            "POST /insert-field-at-position": "특정 위치에 필드 삽입 및 파일 반환"
        }
    }

@app.on_event("startup")
async def startup_event():
    """서버 시작 시 임시 파일 정리"""
    logger.info("=" * 50)
    logger.info("HWP Document Generator API 서버 시작")
    logger.info(f"서버 버전: 2.0.0")
    logger.info(f"임시 디렉토리: {TEMP_DIR}")
    logger.info("=" * 50)
    cleanup_temp_files()

def main():
    import uvicorn
    logger.info("서버 실행 중...")
    logger.info("접속 주소: http://0.0.0.0:8000")
    logger.info("API 문서: http://localhost:8000/docs")
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="info")


if __name__ == "__main__":
    main()
