from pathlib import Path
import time

import pythoncom
import win32com.client as win32


FIELD_SEPARATOR = "\x02"
HWP_EXTENSIONS = (".hwp", ".hwpx")


class HwpAutomationError(RuntimeError):
    """Raised when HWP COM automation cannot complete an operation."""


def parse_field_list(field_list):
    if not field_list:
        return []
    return [field for field in field_list.split(FIELD_SEPARATOR) if field.strip()]


def is_hwp_filename(filename):
    return str(filename or "").lower().endswith(HWP_EXTENSIONS)


class HwpSession:
    def __init__(self, visible=False, logger=None):
        self.visible = visible
        self.logger = logger
        self.hwp = None
        self._coinitialized = False

    def __enter__(self):
        self.start()
        return self

    def __exit__(self, _exc_type, _exc, _traceback):
        self.close()

    def start(self):
        if self.hwp is not None:
            return self.hwp

        pythoncom.CoInitialize()
        self._coinitialized = True
        try:
            self.hwp = self._create_hwp_object()
            return self.hwp
        except Exception:
            self.close()
            raise

    def close(self):
        if self.hwp is not None:
            try:
                self.hwp.Quit()
            except Exception as quit_error:
                self._log(f"HWP 종료 중 오류: {quit_error}")
            finally:
                self.hwp = None
        if self._coinitialized:
            pythoncom.CoUninitialize()
            self._coinitialized = False

    def open(self, file_path):
        self._ensure_started()
        open_hwp_file(self.hwp, file_path)
        time.sleep(1)

    def save(self):
        self._ensure_started()
        self.hwp.Save()

    def save_as(self, file_path):
        self._ensure_started()
        self.hwp.SaveAs(str(file_path))

    def move_doc_begin(self):
        self._ensure_started()
        self.hwp.Run("MoveDocBegin")

    def create_field(self, field_name, field_text=""):
        self._ensure_started()
        prompt = field_text if field_text else f"{field_name}을 입력하세요"
        self.hwp.CreateField(prompt, "", field_name)

    def get_field_names(self):
        self._ensure_started()
        return parse_field_list(self.hwp.GetFieldList(0))

    def _create_hwp_object(self):
        errors = []
        hwp = None
        for factory_name, factory in (
            ("EnsureDispatch", lambda: win32.gencache.EnsureDispatch("HWPFrame.HwpObject")),
            ("Dispatch", lambda: win32.Dispatch("HWPFrame.HwpObject")),
        ):
            try:
                hwp = factory()
                self._log(f"한글 COM 객체 생성 방식: {factory_name}")
                break
            except Exception as dispatch_error:
                errors.append(f"{factory_name}: {dispatch_error}")

        if hwp is None:
            raise HwpAutomationError("한글 COM 객체 생성 실패: " + " / ".join(errors))

        try:
            hwp.RegisterModule("FilePathCheckDLL", "FilePathCheckerModule")
        except Exception as register_error:
            raise HwpAutomationError(f"한글 보안 모듈 등록 실패: {register_error}")

        set_hwp_visible(hwp, self.visible, self._log)
        return hwp

    def _ensure_started(self):
        if self.hwp is None:
            self.start()

    def _log(self, message):
        if self.logger:
            self.logger(message)


def set_hwp_visible(hwp, visible, logger=None):
    attempts = (
        lambda: setattr(hwp.XHwpWindows.Item(0), "Visible", visible),
        lambda: setattr(hwp.XHwpWindows[0], "Visible", visible),
    )
    errors = []
    for attempt in attempts:
        try:
            attempt()
            return
        except Exception as visible_error:
            errors.append(str(visible_error))
    if logger:
        logger("한글 창 표시 상태 설정 실패: " + " / ".join(errors))


def open_hwp_file(hwp, file_path):
    file_path = str(file_path)
    suffix = Path(file_path).suffix.lower()
    hwp_format = "HWPX" if suffix == ".hwpx" else "HWP"
    attempts = (
        (file_path, "", "forceopen:true"),
        (file_path, hwp_format, "forceopen:true"),
        (file_path, "", ""),
        (file_path,),
    )
    errors = []
    for args in attempts:
        try:
            result = hwp.Open(*args)
            if result is False:
                raise HwpAutomationError(f"Open{args} 반환값이 False입니다.")
            return
        except Exception as open_error:
            errors.append(f"Open{args}: {open_error}")
    raise HwpAutomationError("한글 문서 열기 실패: " + " / ".join(errors))
