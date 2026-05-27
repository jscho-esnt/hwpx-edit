import sys
import os
import shutil
from pathlib import Path
from PyQt5.QtWidgets import (QApplication, QMainWindow, QWidget, QVBoxLayout,
                           QHBoxLayout, QLabel, QLineEdit, QPushButton,
                           QFileDialog, QMessageBox, QGroupBox, QFormLayout,
                           QTextEdit, QSplitter, QTabWidget, QTableWidget,
                           QTableWidgetItem, QHeaderView, QAbstractItemView,
                           QDialog, QListWidget, QListWidgetItem,
                           QDialogButtonBox)
from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QFont, QColor
import time
import requests
import json

from hwpx_edit.hwp_automation_service import HwpSession, open_hwp_file, parse_field_list
from hwpx_edit.pm_mapping import (
    extract_pm_list,
    field_candidates_from_pm,
    mapping_from_pm_data,
    pm_label,
)

PM_LIST_API_URL = os.environ.get("PM_LIST_API_URL", "http://localhost:62278/pm")

class HwpFieldInserter(QMainWindow):
    def __init__(self):
        super().__init__()
        self.hwp = None
        self.hwp_session = None
        self.file_path = None
        self.generate_template_path = None
        self.generate_output_path = None
        self.pm_list = []
        self.api_field_candidates = []
        self.initUI()

        # HWP 상태 체크 타이머
        self.status_timer = QTimer()
        self.status_timer.timeout.connect(self.check_hwp_status)
        self.status_timer.start(1000)  # 1초마다 상태 체크

    def initUI(self):
        self.setWindowTitle('한글 템플릿/문서 생성 도구')
        self.setGeometry(100, 100, 1200, 800)

        # 메인 위젯과 레이아웃 설정
        main_widget = QWidget()
        self.setCentralWidget(main_widget)

        # 탭 위젯 생성
        tab_widget = QTabWidget()
        main_widget.setLayout(QVBoxLayout())
        main_widget.layout().addWidget(tab_widget)

        # 1. 템플릿 편집 탭
        insert_tab = self.create_insert_tab()
        tab_widget.addTab(insert_tab, "템플릿 편집")


        # 2. 필드 목록 탭
        field_info_tab = self.create_field_info_tab()
        tab_widget.addTab(field_info_tab, "필드 목록")

        # 3. 문서 생성 탭
        generate_tab = self.create_document_generate_tab()
        tab_widget.addTab(generate_tab, "문서 생성")

        # 상태바
        self.statusBar().showMessage("준비")

    def create_insert_tab(self):
        """필드 삽입 탭 생성"""
        widget = QWidget()

        # 수직 분할 레이아웃
        splitter = QSplitter(Qt.Vertical)
        widget.setLayout(QVBoxLayout())
        widget.layout().addWidget(splitter)

        # 상단 컨트롤 패널
        control_panel = self.create_control_panel()
        splitter.addWidget(control_panel)

        # 하단 로그 패널
        log_panel = self.create_log_panel()
        splitter.addWidget(log_panel)

        # 분할 비율 설정
        splitter.setSizes([560, 220])

        return widget

    def create_field_info_tab(self):
        """필드 정보 탭 생성"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # 상단 버튼 그룹
        button_group = QGroupBox("필드 관리")
        button_layout = QHBoxLayout(button_group)

        refresh_btn = QPushButton("필드 정보 새로고침")
        refresh_btn.clicked.connect(self.manual_refresh_field_info)
        button_layout.addWidget(refresh_btn)

        self.move_to_field_btn = QPushButton("선택된 필드로 이동")
        self.move_to_field_btn.clicked.connect(self.move_to_selected_field)
        self.move_to_field_btn.setEnabled(False)
        button_layout.addWidget(self.move_to_field_btn)

        self.delete_field_btn = QPushButton("선택된 필드 삭제")
        self.delete_field_btn.clicked.connect(self.delete_selected_field)
        self.delete_field_btn.setEnabled(False)
        button_layout.addWidget(self.delete_field_btn)



        layout.addWidget(button_group)

        # 필드 목록 (테이블 형태)

        self.field_table = QTableWidget()
        self.field_table.setColumnCount(2)
        self.field_table.setHorizontalHeaderLabels(["필드명", "값"])
        self.field_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.field_table.itemSelectionChanged.connect(self.on_field_selected)

        # 테이블 편집 가능하게 설정 (내용 열만 편집 가능)
        self.field_table.setEditTriggers(QAbstractItemView.DoubleClicked)

        # 셀 편집 완료 시그널 연결
        self.field_table.itemChanged.connect(self.on_field_content_changed)

        layout.addWidget(self.field_table)

        # 필드 정보 텍스트 (상세 정보용)
        self.field_info_text = QTextEdit()
        self.field_info_text.setReadOnly(True)
        self.field_info_text.setFont(QFont("Consolas", 9))
        self.field_info_text.setMaximumHeight(150)
        layout.addWidget(self.field_info_text)

        return widget

    def create_control_panel(self):
        """컨트롤 패널 생성"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # 파일 선택 그룹
        file_group = QGroupBox("템플릿 파일")
        file_layout = QHBoxLayout(file_group)

        self.file_path_label = QLabel("파일을 선택하세요")
        self.file_path_label.setStyleSheet("QLabel { padding: 5px; border: 1px solid #ccc; }")
        file_layout.addWidget(self.file_path_label)

        select_btn = QPushButton("선택")
        select_btn.clicked.connect(self.select_file)
        file_layout.addWidget(select_btn)

        open_hwp_btn = QPushButton("열기")
        open_hwp_btn.clicked.connect(self.open_hwp)
        file_layout.addWidget(open_hwp_btn)

        layout.addWidget(file_group)

        # 필드 정보 입력 그룹
        field_group = QGroupBox("누름틀 추가")
        field_layout = QFormLayout(field_group)

        self.field_name_input = QLineEdit()
        self.field_name_input.setPlaceholderText("필드 이름 입력 (예: 이름, 날짜, 제목)")
        field_layout.addRow("필드 이름:", self.field_name_input)

        self.field_text_input = QLineEdit()
        self.field_text_input.setPlaceholderText("선택한 PM 값/참고 내용. 누름틀 안내문은 필드명으로 생성됩니다.")
        field_layout.addRow("값/참고:", self.field_text_input)

        layout.addWidget(field_group)

        api_group = QGroupBox("누름틀 목록")
        api_layout = QVBoxLayout(api_group)

        api_button_layout = QHBoxLayout()
        select_pm_btn = QPushButton("PM 선택")
        select_pm_btn.clicked.connect(lambda _checked=False: self.open_pm_selector("template"))
        api_button_layout.addWidget(select_pm_btn)

        self.template_pm_label = QLabel("PM을 선택하세요")
        self.template_pm_label.setStyleSheet("QLabel { padding: 5px; border: 1px solid #ccc; }")
        api_button_layout.addWidget(self.template_pm_label)

        api_layout.addLayout(api_button_layout)

        self.api_field_table = QTableWidget()
        self.api_field_table.setColumnCount(3)
        self.api_field_table.setHorizontalHeaderLabels(["필드명", "안내문/값", "상태"])
        self.api_field_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.api_field_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.api_field_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.api_field_table.setMinimumHeight(340)
        self.api_field_table.itemSelectionChanged.connect(self.on_api_field_selected)
        self.api_field_table.cellDoubleClicked.connect(self.on_api_field_double_clicked)
        api_layout.addWidget(self.api_field_table)

        layout.addWidget(api_group)

        # 주요 작업 버튼
        button_group = QGroupBox("작업")
        button_layout = QHBoxLayout(button_group)

        self.insert_btn = QPushButton("현재 위치에 누름틀 추가")
        self.insert_btn.clicked.connect(self.insert_field_at_cursor)
        self.insert_btn.setEnabled(False)
        button_layout.addWidget(self.insert_btn)

        refresh_fields_btn = QPushButton("필드 목록 새로고침")
        refresh_fields_btn.clicked.connect(self.manual_refresh_field_info)
        button_layout.addWidget(refresh_fields_btn)

        self.save_btn = QPushButton("저장")
        self.save_btn.clicked.connect(self.save_file)
        self.save_btn.setEnabled(False)
        button_layout.addWidget(self.save_btn)

        layout.addWidget(button_group)

        # 상태 표시 그룹
        status_group = QGroupBox("상태 정보")
        status_layout = QFormLayout(status_group)

        self.hwp_status_label = QLabel("한글 미연결")
        self.hwp_status_label.setStyleSheet("QLabel { color: red; }")
        status_layout.addRow("한글 상태:", self.hwp_status_label)

        self.cursor_pos_label = QLabel("알 수 없음")

        self.field_count_label = QLabel("0개")
        status_layout.addRow("누름틀 수:", self.field_count_label)

        layout.addWidget(status_group)

        layout.addStretch()
        return widget

    def create_log_panel(self):
        """로그 패널 생성"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        # 로그 제목
        title_label = QLabel("작업 로그")
        title_label.setFont(QFont("Arial", 12, QFont.Bold))
        layout.addWidget(title_label)

        # 로그 텍스트 영역
        self.log_text = QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFont(QFont("Consolas", 9))
        layout.addWidget(self.log_text)

        # 로그 버튼
        button_layout = QHBoxLayout()

        clear_log_btn = QPushButton("로그 지우기")
        clear_log_btn.clicked.connect(self.clear_log)
        button_layout.addWidget(clear_log_btn)

        layout.addLayout(button_layout)

        return widget

    def log_message(self, message):
        """로그 메시지 추가"""
        timestamp = time.strftime("%Y-%m-%d %H:%M:%S")
        log_entry = f"[{timestamp}] {message}"
        self.log_text.append(log_entry)
        print(log_entry)

    def clear_log(self):
        """로그 지우기"""
        self.log_text.clear()

    def select_file(self):
        """파일 선택"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "한글 파일 선택", "", "한글 파일 (*.hwp *.hwpx)"
        )
        if file_path:
            self.file_path = file_path
            self.file_path_label.setText(os.path.basename(file_path))
            if hasattr(self, 'generate_template_label'):
                self.generate_template_path = file_path
                self.generate_template_label.setText(os.path.basename(file_path))
                template_path = Path(file_path)
                default_output = template_path.with_name(f"{template_path.stem}_generated{template_path.suffix}")
                self.generate_output_path = str(default_output)
                self.generate_output_label.setText(str(default_output))
            self.log_message(f"파일 선택: {file_path}")
            self.statusBar().showMessage(f"파일 선택됨: {os.path.basename(file_path)}")

    def refresh_pm_list(self, show_message=True):
        """고정된 PM 목록 API에서 제품 목록을 불러옵니다."""
        try:
            response = requests.get(PM_LIST_API_URL, timeout=10)
            response.raise_for_status()
            data = response.json()

            pm_list = extract_pm_list(data)
            if not pm_list:
                QMessageBox.warning(self, "오류", "PM 목록 API 응답에서 제품 목록을 찾을 수 없습니다.")
                return False

            self.pm_list = pm_list
            self.log_message(f"PM 목록 로드 완료: {len(pm_list)}개 ({PM_LIST_API_URL})")
            self.statusBar().showMessage(f"PM 목록 {len(pm_list)}개 로드")
            if show_message:
                QMessageBox.information(self, "PM 목록", f"PM 목록 {len(pm_list)}개를 불러왔습니다.")
            return True

        except requests.exceptions.RequestException as e:
            self.log_message(f"API 요청 오류: {str(e)}")
            QMessageBox.critical(self, "오류", f"API 요청 중 오류: {str(e)}")
        except json.JSONDecodeError as e:
            self.log_message(f"API JSON 파싱 오류: {str(e)}")
            QMessageBox.critical(self, "오류", f"API 응답 JSON 파싱 중 오류: {str(e)}")
        except Exception as e:
            self.log_message(f"PM 목록 로드 오류: {str(e)}")
            QMessageBox.critical(self, "오류", f"PM 목록 로드 중 오류: {str(e)}")
        return False

    def ensure_pm_list_loaded(self):
        """PM 목록이 없으면 API에서 먼저 불러옵니다."""
        if self.pm_list:
            return True
        return self.refresh_pm_list(show_message=False)

    def open_pm_selector(self, target):
        """PM 목록을 검색 가능한 팝업으로 표시합니다."""
        if not self.ensure_pm_list_loaded():
            return

        dialog = QDialog(self)
        dialog.setWindowTitle("PM 선택")
        dialog.resize(520, 520)
        layout = QVBoxLayout(dialog)

        search_input = QLineEdit()
        search_input.setPlaceholderText("PM 이름 검색")
        layout.addWidget(search_input)

        pm_list_widget = QListWidget()
        pm_list_widget.setSelectionMode(QAbstractItemView.SingleSelection)
        layout.addWidget(pm_list_widget)

        button_box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        layout.addWidget(button_box)

        def refill_pm_list():
            query = search_input.text().strip().lower()
            pm_list_widget.clear()
            for index, pm in enumerate(self.pm_list):
                display_name = pm_label(pm, index + 1)
                if query and query not in display_name.lower():
                    continue
                item = QListWidgetItem(display_name)
                item.setData(Qt.UserRole, index)
                pm_list_widget.addItem(item)

            if pm_list_widget.count() > 0:
                pm_list_widget.setCurrentRow(0)

        search_input.textChanged.connect(lambda _text: refill_pm_list())
        pm_list_widget.itemDoubleClicked.connect(lambda _item: dialog.accept())
        button_box.accepted.connect(dialog.accept)
        button_box.rejected.connect(dialog.reject)

        refill_pm_list()
        search_input.setFocus()

        if dialog.exec_() != QDialog.Accepted:
            return

        selected_item = pm_list_widget.currentItem()
        if selected_item is None:
            QMessageBox.warning(self, "오류", "선택된 PM이 없습니다.")
            return

        pm_index = selected_item.data(Qt.UserRole)
        if pm_index is None or pm_index < 0 or pm_index >= len(self.pm_list):
            QMessageBox.warning(self, "오류", "선택한 PM 정보를 찾을 수 없습니다.")
            return

        self.apply_selected_pm(target, self.pm_list[pm_index], selected_item.text())

    def apply_selected_pm(self, target, pm, display_name):
        """선택된 PM을 탭 목적에 맞게 반영합니다."""
        if target == "template":
            if hasattr(self, "template_pm_label"):
                self.template_pm_label.setText(display_name)
            self.apply_template_pm(pm)
            return

        if target == "generation":
            if hasattr(self, "generation_pm_label"):
                self.generation_pm_label.setText(display_name)
            self.apply_generation_pm(pm)

    def apply_template_pm(self, pm):
        """선택한 PM의 content를 누름틀 후보 테이블에 반영합니다."""
        candidates = field_candidates_from_pm(pm)
        if not candidates:
            QMessageBox.warning(self, "오류", "선택한 PM의 content에서 필드 정보를 찾을 수 없습니다.")
            return
        self.populate_api_field_table(candidates)
        pm_name = pm_label(pm, 1)
        self.log_message(f"누름틀 후보 반영: {pm_name}, {len(candidates)}개")

    def refresh_unified_field_list_from_document(self, selected_field_name=None):
        """현재 문서 필드 상태만 갱신합니다."""
        self.refresh_combined_field_table(selected_field_name)

    def apply_generation_pm(self, pm):
        """선택한 PM의 content를 문서 생성 매핑에 반영합니다."""
        mapping = mapping_from_pm_data(pm)
        if not mapping:
            QMessageBox.warning(self, "오류", "선택한 PM의 content에서 매핑 데이터를 찾을 수 없습니다.")
            return
        self.apply_mapping_to_generation_table(mapping)
        pm_name = pm_label(pm, 1)
        self.log_message(f"문서 생성 매핑 반영: {pm_name}, {len(mapping)}개")

    def current_hwp_field_map(self):
        """현재 열린 한글 문서의 필드명-값 맵을 반환합니다."""
        if not self.hwp:
            return {}
        try:
            field_names = self.get_current_hwp_field_names()
            result = {}
            for field_name in field_names:
                try:
                    result[field_name] = self.hwp.GetFieldText(field_name) or ""
                except Exception:
                    result[field_name] = ""
            return result
        except Exception as e:
            self.log_message(f"현재 누름틀 목록 확인 오류: {str(e)}")
            return {}

    def get_current_hwp_field_names(self):
        """현재 열린 한글 문서의 필드명 목록을 반환합니다."""
        if not self.hwp:
            return []
        return parse_field_list(self.hwp.GetFieldList(0))

    def populate_api_field_table(self, candidates):
        """PM 후보와 현재 문서 필드 목록을 하나의 누름틀 목록으로 갱신합니다."""
        self.api_field_candidates = list(candidates)
        self.refresh_combined_field_table()

    def refresh_combined_field_table(self, selected_field_name=None):
        """누름틀 후보와 한글에 삽입된 필드를 합쳐 표시합니다."""
        if selected_field_name is None and hasattr(self, "api_field_table"):
            current_row = self.api_field_table.currentRow()
            if current_row >= 0:
                current_item = self.api_field_table.item(current_row, 0)
                if current_item:
                    selected_field_name = current_item.text()

        inserted_fields = self.current_hwp_field_map()
        candidate_map = {field_name: field_text for field_name, field_text in self.api_field_candidates}
        ordered_names = []

        for field_name, _field_text in self.api_field_candidates:
            if field_name not in ordered_names:
                ordered_names.append(field_name)
        for field_name in inserted_fields:
            if field_name not in ordered_names:
                ordered_names.append(field_name)

        self.api_field_table.blockSignals(True)
        try:
            self.api_field_table.setRowCount(0)
            selected_row = -1
            for field_name in ordered_names:
                is_inserted = field_name in inserted_fields
                field_text = candidate_map.get(field_name, inserted_fields.get(field_name, ""))
                status_text = "삽입됨" if is_inserted else "후보"

                row = self.api_field_table.rowCount()
                self.api_field_table.insertRow(row)
                name_item = QTableWidgetItem(field_name)
                text_item = QTableWidgetItem(field_text)
                status_item = QTableWidgetItem(status_text)

                if is_inserted:
                    background = QColor("#dff3df")
                    for item in (name_item, text_item, status_item):
                        item.setBackground(background)
                else:
                    status_item.setBackground(QColor("#fff4cc"))

                self.api_field_table.setItem(row, 0, name_item)
                self.api_field_table.setItem(row, 1, text_item)
                self.api_field_table.setItem(row, 2, status_item)
                if selected_field_name and field_name == selected_field_name:
                    selected_row = row
        finally:
            self.api_field_table.blockSignals(False)

        if ordered_names:
            if selected_row < 0:
                selected_row = 0
            self.api_field_table.selectRow(selected_row)
            self.apply_api_field_row(selected_row)

    def on_api_field_selected(self):
        """API 후보 테이블에서 선택한 필드를 입력칸에 반영합니다."""
        current_row = self.api_field_table.currentRow()
        if current_row >= 0:
            self.apply_api_field_row(current_row)

    def on_api_field_double_clicked(self, row, column):
        """누름틀 목록의 필드명을 더블클릭하면 현재 커서 위치에 추가합니다."""
        if column != 0:
            return
        self.apply_api_field_row(row)
        self.insert_field_at_cursor()

    def apply_api_field_row(self, row):
        """API 후보 한 행을 누름틀 입력칸에 반영합니다."""
        name_item = self.api_field_table.item(row, 0)
        text_item = self.api_field_table.item(row, 1)
        status_item = self.api_field_table.item(row, 2)
        if not name_item:
            return
        self.field_name_input.setText(name_item.text())
        self.field_text_input.setText(text_item.text() if text_item else "")
        status_text = status_item.text() if status_item else "후보"
        self.statusBar().showMessage(f"누름틀 선택: {name_item.text()} ({status_text})")

    def open_hwp(self):
        """한글 실행 및 파일 열기"""
        if not self.file_path:
            QMessageBox.warning(self, "오류", "먼저 파일을 선택하세요.")
            return

        try:
            self.close_hwp_session()

            # 한글 실행
            self.log_message("한글 COM 객체 생성 중...")
            self.hwp_session = HwpSession(visible=True, logger=self.log_message)
            self.hwp = self.hwp_session.start()

            # 파일 열기
            self.log_message(f"한글 문서 열기 중: {self.file_path}")
            self.hwp_session.open(self.file_path)

            self.log_message(f"한글 실행 및 파일 열기 성공: {self.file_path}")
            self.statusBar().showMessage("한글 실행됨")

            # 버튼 활성화
            self.insert_btn.setEnabled(True)
            self.save_btn.setEnabled(True)

            # 상태 새로고침
            self.refresh_status()
            self.refresh_field_info()
            self.refresh_unified_field_list_from_document()

        except Exception as e:
            QMessageBox.critical(self, "오류", f"한글 실행 중 오류: {str(e)}")
            self.log_message(f"한글 실행 오류: {str(e)}")
            self.close_hwp_session()

    def close_hwp_session(self):
        """열린 한글 COM 세션을 정리합니다."""
        if self.hwp_session:
            try:
                self.hwp_session.close()
            finally:
                self.hwp_session = None
                self.hwp = None
        elif self.hwp:
            try:
                self.hwp.Quit()
            except Exception:
                pass
            self.hwp = None

    def check_hwp_status(self):
        """한글 상태 확인"""
        if self.hwp:
            try:
                # 한글 상태 확인
                self.hwp_status_label.setText("한글 연결됨")
                self.hwp_status_label.setStyleSheet("QLabel { color: green; }")

                # 커서 위치 확인
                pos = self.hwp.GetPos()
                self.cursor_pos_label.setText(f"X: {pos[0]}, Y: {pos[1]}")

                # 필드 수 확인
                field_count = len(parse_field_list(self.hwp.GetFieldList(0)))
                self.field_count_label.setText(f"{field_count}개")

            except Exception as e:
                self.hwp_status_label.setText("한글 연결 끊김")
                self.hwp_status_label.setStyleSheet("QLabel { color: red; }")
                self.close_hwp_session()
                self.insert_btn.setEnabled(False)
                self.save_btn.setEnabled(False)
        else:
            self.hwp_status_label.setText("한글 미연결")

            self.hwp_status_label.setStyleSheet("QLabel { color: red; }")
            self.cursor_pos_label.setText("알 수 없음")

    def refresh_status(self):
        """상태 새로고침"""
        self.check_hwp_status()
        self.log_message("상태 새로고침 완료")


    def insert_field_at_cursor(self):
        """현재 커서 위치에 필드 삽입"""
        if not self.hwp:
            QMessageBox.warning(self, "오류", "한글이 실행되지 않았습니다.")
            return

        field_name = self.field_name_input.text().strip()
        if not field_name:
            QMessageBox.warning(self, "오류", "필드 이름을 입력하세요.")
            return

        try:
            # 현재 커서 위치 저장
            current_pos = self.hwp.GetPos()
            self.log_message(f"삽입 전 커서 위치: X={current_pos[0]}, Y={current_pos[1]}")
            # 누름틀 만들기 (안내문, 내용, 필드명 순서)
            self.hwp.CreateField(field_name, "", field_name)

            # 파일 저장
            self.hwp.Save()
            self.exit_field_edit_state()

            self.log_message(f"필드 삽입 및 저장 성공: {field_name} (위치: 현재 커서)")
            self.field_name_input.clear()
            self.field_text_input.clear()
            self.insert_btn.setFocus()

            # 상태 새로고침
            self.refresh_status()

            # 필드 정보 수동 새로고침
            self.refresh_field_info()
            self.refresh_unified_field_list_from_document(field_name)

        except Exception as e:
            self.log_message(f"필드 삽입 오류: {str(e)}")
            QMessageBox.critical(self, "오류", f"필드 삽입 중 오류: {str(e)}")

    def exit_field_edit_state(self):
        """누름틀 생성 후 필드 내부 편집 상태만 해제합니다."""
        errors = []
        for action_name, runner in (
            ("Run.Cancel", lambda: self.hwp.Run("Cancel")),
            ("HAction.Cancel", lambda: self.hwp.HAction.Run("Cancel")),
        ):
            try:
                result = runner()
                if result is False:
                    raise Exception("Cancel returned False")
                self.log_message(f"누름틀 편집 상태 해제 완료: {action_name}")
                return
            except Exception as e:
                errors.append(f"{action_name}: {e}")

        self.log_message("누름틀 내부 편집 상태 해제 실패: " + " / ".join(errors))

    def save_file(self):
        """파일 저장"""
        if not self.hwp:
            QMessageBox.warning(self, "오류", "한글이 실행되지 않았습니다.")
            return

        try:
            self.hwp.Save()
            self.log_message("파일 저장 완료")
            self.statusBar().showMessage("파일 저장 완료")

        except Exception as e:
            error_msg = str(e)
            self.log_message(f"파일 저장 오류: {error_msg}")
            QMessageBox.critical(self, "오류", f"파일 저장 중 오류: {error_msg}")

    def refresh_field_info(self):
        """필드 정보를 새로고침"""
        if not self.hwp:
            return

        try:
            # 새로고침 전 커서 위치 저장
            original_pos = self.hwp.GetPos()

            # itemChanged 시그널 일시 차단
            self.field_table.blockSignals(True)

            # GetFieldList는 문자열을 반환하므로 올바르게 파싱
            field_names = parse_field_list(self.hwp.GetFieldList(0))

            self.field_table.setRowCount(len(field_names))

            for i, field_name in enumerate(field_names):
                try:
                    # 자동 새로고침 중에는 커서를 필드로 이동하지 않고 값만 읽습니다.
                    content = self.hwp.GetFieldText(field_name)

                    # 테이블에 정보 설정
                    name_item = QTableWidgetItem(field_name)
                    name_item.setFlags(name_item.flags() & ~Qt.ItemIsEditable)
                    self.field_table.setItem(i, 0, name_item)
                    self.field_table.setItem(i, 1, QTableWidgetItem(content if content else "(없음)"))

                except Exception as e:
                    # 개별 필드 오류 시에도 계속 진행
                    name_item = QTableWidgetItem(field_name)
                    name_item.setFlags(name_item.flags() & ~Qt.ItemIsEditable)
                    self.field_table.setItem(i, 0, name_item)
                    self.field_table.setItem(i, 1, QTableWidgetItem("내용 확인 실패"))

            # 시그널 차단 해제
            self.field_table.blockSignals(False)

            # 원래 커서 위치로 복원
            self.hwp.SetPos(original_pos[0], original_pos[1], original_pos[2])

            # 필드 수 업데이트
            self.field_count_label.setText(f"{len(field_names)}개")
            self.refresh_unified_field_list_from_document()

            self.log_message(f"필드 정보 새로고침 완료. 총 {len(field_names)}개 필드")

        except Exception as e:
            # 시그널 차단 해제 (오류 발생 시에도)
            self.field_table.blockSignals(False)
            # 오류 발생 시에도 커서 위치 복원 시도
            try:
                self.hwp.SetPos(original_pos[0], original_pos[1], original_pos[2])
            except:
                pass
            self.log_message(f"필드 정보 새로고침 오류: {str(e)}")

    def on_field_selected(self):
        """필드 테이블에서 필드가 선택되었을 때 호출되는 슬롯"""
        selected_items = self.field_table.selectedItems()
        if selected_items:
            self.move_to_field_btn.setEnabled(True)
            self.delete_field_btn.setEnabled(True)
            self.field_info_text.clear()

            # 선택된 행의 필드명 가져오기 (첫 번째 열)
            current_row = self.field_table.currentRow()
            if current_row >= 0:
                field_name_item = self.field_table.item(current_row, 0)  # 필드명은 0번 열
                if field_name_item:
                    field_name = field_name_item.text()
                else:
                    self.field_info_text.append("필드명을 가져올 수 없습니다.\n")
                    return
            else:
                self.field_info_text.append("행을 선택하세요.\n")
                return

            try:
                self.hwp.MoveToField(field_name, True, True, False)
                pos = self.hwp.GetPos()

                # 필드 내용 읽기
                field_value = self.hwp.GetFieldText(field_name)

                self.field_info_text.append(f"=== 선택된 필드 정보 ===\n")
                self.field_info_text.append(f"필드명: {field_name}\n")
                self.field_info_text.append(f"위치: X={pos[0]}, Y={pos[1]}\n")
                self.field_info_text.append(f"내용: {field_value if field_value else '(없음)'}\n")
                self.field_info_text.append(f"편집 방법: 필드명과 내용 열을 더블클릭하여 직접 수정하세요.\n")
                self.field_info_text.append(f"{'='*50}\n")
            except Exception as e:
                self.field_info_text.append(f"선택된 필드 정보 표시 오류: {str(e)}\n")
                self.field_info_text.append(f"{'='*50}\n")
        else:
            self.move_to_field_btn.setEnabled(False)
            self.delete_field_btn.setEnabled(False)
            self.field_info_text.clear()
            self.field_info_text.append("필드를 선택하세요.\n")
            self.field_info_text.append("필드 목록을 새로고침하여 필드를 확인하세요.\n")
            self.field_info_text.append("필드 목록 새로고침 버튼을 클릭하세요.\n")
            self.field_info_text.append(f"{'='*50}\n")

    def move_to_selected_field(self):
        """선택된 필드로 이동"""
        if not self.hwp:
            QMessageBox.warning(self, "오류", "한글이 실행되지 않았습니다.")
            return

        selected_items = self.field_table.selectedItems()
        if selected_items:
            # 선택된 행의 필드명 가져오기 (두 번째 열)
            current_row = self.field_table.currentRow()
            if current_row >= 0:
                field_name_item = self.field_table.item(current_row, 0)  # 필드명은 0번 열
                if field_name_item:
                    field_name = field_name_item.text()
                else:
                    QMessageBox.warning(self, "오류", "필드명을 가져올 수 없습니다.")
                    return
            else:
                QMessageBox.warning(self, "오류", "행을 선택하세요.")
                return

            try:
                self.hwp.MoveToField(field_name, True, True, False)
                self.log_message(f"필드 '{field_name}'으로 이동 완료.")
                self.statusBar().showMessage(f"필드 '{field_name}'으로 이동됨")
                self.refresh_status() # 상태 표시 업데이트
            except Exception as e:
                self.log_message(f"필드 이동 오류: {str(e)}")
                QMessageBox.critical(self, "오류", f"필드 이동 중 오류: {str(e)}")
        else:
            QMessageBox.warning(self, "오류", "필드를 선택하세요.")

    def delete_selected_field(self):
        """선택된 필드를 삭제"""
        if not self.hwp:
            QMessageBox.warning(self, "오류", "한글이 실행되지 않았습니다.")
            return

        selected_items = self.field_table.selectedItems()
        if selected_items:
            # 선택된 행의 필드명 가져오기 (0번 열)
            current_row = self.field_table.currentRow()
            if current_row >= 0:
                field_name_item = self.field_table.item(current_row, 0)  # 필드명은 0번 열
                if field_name_item:
                    field_name = field_name_item.text()
                else:
                    QMessageBox.warning(self, "오류", "필드명을 가져올 수 없습니다.")
                    return
            else:
                QMessageBox.warning(self, "오류", "행을 선택하세요.")
                return

            try:
                # 현재 커서 위치 저장
                current_pos = self.hwp.GetPos()

                self.log_message(f"필드 삭제 시작: '{field_name}'")

                # 삭제 전 필드 목록 확인
                try:
                    field_list_before = self.hwp.GetFieldList(0)
                    if field_list_before:
                        field_names_before = parse_field_list(field_list_before)
                        self.log_message(f"삭제 전 필드 개수: {len(field_names_before)}개")

                        # 삭제할 필드가 존재하는지 확인
                        if field_name in field_names_before:
                            self.log_message(f"확인: 삭제할 필드 '{field_name}'가 목록에 존재합니다.")
                        else:
                            self.log_message(f"경고: 삭제할 필드 '{field_name}'가 목록에 없습니다!")
                    else:
                        self.log_message("삭제 전 필드 목록을 가져올 수 없습니다.")
                except Exception as e:
                    self.log_message(f"삭제 전 필드 목록 확인 실패: {str(e)}")

                # 필드 삭제 시도 - 블록 삭제 방식
                try:
                    # 1. 필드로 이동하여 위치 확인
                    self.hwp.MoveToField(field_name, True, True, False)
                    field_pos = self.hwp.GetPos()
                    self.log_message(f"필드 위치 확인: X={field_pos[0]}, Y={field_pos[1]}")

                    # 2. 필드 내용 가져오기
                    field_content = self.hwp.GetFieldText(field_name)
                    self.log_message(f"필드 내용: '{field_content}'")

                    # 3. 필드 시작 위치로 이동
                    self.hwp.MoveToField(field_name, False)  # 누름틀 위치로 이동
                    start_pos = self.hwp.GetPos()
                    self.log_message(f"필드 시작 위치: X={start_pos[0]}, Y={start_pos[1]}")

                    # 4. 필드 전체 삭제 (내용 먼저, 누름틀 나중에)
                    if field_content:
                        self.log_message(f"내용 길이: {len(field_content)}")

                        # 1단계: 필드 내용 삭제
                        self.hwp.PutFieldText(field_name, "")
                        self.log_message("필드 내용 삭제 완료")

                        # 2단계: 누름틀 선택 및 삭제
                        self.hwp.Run("SelectField")
                        self.log_message("누름틀 선택 완료")

                        self.hwp.Run("Delete")
                        self.log_message("누름틀 삭제 완료")
                    else:
                        # 내용이 없으면 누름틀만 삭제
                        self.hwp.Run("SelectField")
                        self.hwp.Run("Delete")
                        self.log_message("빈 필드 누름틀 삭제 완료")

                except Exception as e:
                    self.log_message(f"블록 삭제 실패: {str(e)}")
                    # 대안: 텍스트 검색 기반 삭제 시도
                    try:
                        self.log_message("텍스트 검색 기반 삭제 시도")
                        field_content = self.hwp.GetFieldText(field_name)
                        if field_content:
                            # 개선된 텍스트 검색 삭제 사용
                            success = self.delete_field_by_content_improved(field_name, field_content)
                            if success:
                                self.log_message("텍스트 검색 기반 삭제 성공")
                            else:
                                self.log_message("텍스트 검색 기반 삭제 실패")
                                # 최후의 수단: 내용만 빈 문자열로 설정
                                self.hwp.PutFieldText(field_name, "")
                                self.log_message("필드 내용만 삭제 완료")
                        else:
                            self.log_message("필드 내용이 없어 삭제 불필요")
                    except Exception as e2:
                        self.log_message(f"텍스트 검색 삭제도 실패: {str(e2)}")
                        raise Exception(f"필드 삭제 실패: {str(e)}, 텍스트 검색도 실패: {str(e2)}")

                # 파일 저장
                self.hwp.Save()

                self.log_message(f"필드 '{field_name}' 삭제 및 저장 완료.")

                # 삭제 후 필드 목록 확인
                try:
                    field_list_after = self.hwp.GetFieldList(0)
                    if field_list_after:
                        field_names_after = parse_field_list(field_list_after)
                        self.log_message(f"삭제 후 필드 개수: {len(field_names_after)}개")

                        # 삭제된 필드가 여전히 존재하는지 확인
                        if field_name in field_names_after:
                            self.log_message(f"경고: 필드 '{field_name}'가 여전히 존재합니다!")
                        else:
                            self.log_message(f"확인: 필드 '{field_name}'가 성공적으로 삭제되었습니다.")

                        # FieldExist 메서드로도 확인
                        try:
                            if self.hwp.FieldExist(field_name):
                                self.log_message(f"FieldExist 확인: 필드 '{field_name}'가 여전히 존재합니다!")
                            else:
                                self.log_message(f"FieldExist 확인: 필드 '{field_name}'가 삭제되었습니다.")
                        except Exception as e:
                            self.log_message(f"FieldExist 확인 실패: {str(e)}")

                    else:
                        self.log_message("삭제 후 필드 목록을 가져올 수 없습니다.")
                except Exception as e:
                    self.log_message(f"삭제 후 필드 목록 확인 실패: {str(e)}")

                # 삭제된 필드를 테이블에서만 제거 (전체 새로고침 없이)
                try:
                    # 현재 선택된 행 찾기
                    current_row = self.field_table.currentRow()
                    if current_row >= 0:
                        # 선택된 행 삭제
                        self.field_table.removeRow(current_row)
                        self.log_message(f"테이블에서 필드 행 제거 완료 (행 {current_row})")

                        # 필드 수 업데이트
                        remaining_rows = self.field_table.rowCount()
                        self.field_count_label.setText(f"{remaining_rows}개")

                        # 버튼 상태 업데이트
                        if remaining_rows == 0:
                            self.move_to_field_btn.setEnabled(False)
                            self.delete_field_btn.setEnabled(False)
                    else:
                        self.log_message("삭제할 행을 찾을 수 없습니다")
                except Exception as e:
                    self.log_message(f"테이블 행 제거 실패: {str(e)}")

                # 커서 위치 복원
                try:
                    self.hwp.SetPos(current_pos[0], current_pos[1], current_pos[2])
                    self.log_message(f"커서 위치 복원 완료: X={current_pos[0]}, Y={current_pos[1]}")
                except Exception as e:
                    self.log_message(f"커서 위치 복원 실패: {str(e)}")

            except Exception as e:
                self.log_message(f"필드 삭제 오류: {str(e)}")
                QMessageBox.critical(self, "오류", f"필드 삭제 중 오류: {str(e)}")
        else:
            QMessageBox.warning(self, "오류", "필드를 선택하세요.")

    def on_field_content_changed(self, item):
        """테이블의 필드 내용 셀이 변경되었을 때 호출되는 슬롯"""
        self.log_message(f"셀 편집 감지: 열={item.column()}, 행={item.row()}, 값='{item.text()}'")

        if item.column() != 1:
            return

        try:
            current_pos = self.hwp.GetPos()
            row = item.row()
            field_name_item = self.field_table.item(row, 0)
            if not field_name_item:
                return

            field_name = field_name_item.text()
            new_content = item.text()
            self.hwp.PutFieldText(field_name, new_content)
            self.hwp.Save()
            self.log_message(f"테이블에서 필드 내용 수정: '{field_name}' → '{new_content}'")

            try:
                self.hwp.SetPos(current_pos[0], current_pos[1], current_pos[2])
                self.log_message(f"커서 위치 복원 완료: X={current_pos[0]}, Y={current_pos[1]}")
            except Exception as e:
                self.log_message(f"커서 위치 복원 실패: {str(e)}")

        except Exception as e:
            self.log_message(f"테이블 편집 중 오류: {str(e)}")
            QMessageBox.critical(self, "오류", f"필드 내용 수정 중 오류: {str(e)}")

    def manual_refresh_field_info(self):
        """수동으로 필드 정보를 새로고침"""
        if self.hwp and hasattr(self, 'file_path') and self.file_path:
            self.refresh_field_info()
            self.log_message("필드 정보 수동 새로고침 완료")
        else:
            self.log_message("한글이 실행되지 않았습니다.")

    def delete_field_by_content(self, target_text):
        """
        누름틀 내부에 있는 텍스트를 검색하여 해당 범위를 삭제합니다.
        누름틀 삭제가 되지 않을 때 우회적으로 사용합니다.
        """
        if not self.hwp:
            self.log_message("한글이 실행되지 않았습니다.")
            return False

        try:
            # 현재 커서 위치 저장
            current_pos = self.hwp.GetPos()
            self.log_message(f"검색 시작 위치: X={current_pos[0]}, Y={current_pos[1]}")

            found = False
            self.hwp.InitScan(0x0001, 0x0070)  # maskText, 전체 검색

            while True:
                code, text = self.hwp.GetText()
                if code == 0:  # 끝
                    break

                if target_text in text:
                    found = True
                    self.log_message(f"텍스트 발견: '{text}' (검색어: '{target_text}')")

                    # 현재 위치에서 단어 선택
                    self.hwp.HAction.Run("Select")
                    self.log_message("텍스트 선택 완료")

                    # 선택 영역 삭제
                    self.hwp.HAction.Run("Delete")
                    self.log_message("텍스트 삭제 완료")
                    break

            self.hwp.ReleaseScan()

            if found:
                self.log_message(f"텍스트 '{target_text}' 삭제 성공")
            else:
                self.log_message(f"텍스트 '{target_text}'를 찾을 수 없습니다")

            # 커서 위치 복원
            try:
                self.hwp.SetPos(current_pos[0], current_pos[1], current_pos[2])
                self.log_message("커서 위치 복원 완료")
            except Exception as e:
                self.log_message(f"커서 위치 복원 실패: {str(e)}")

            return found

        except Exception as e:
            self.log_message(f"텍스트 검색 삭제 오류: {str(e)}")
            return False

    def delete_field_by_content_improved(self, field_name, target_text):
        """
        개선된 버전: 필드명과 텍스트를 모두 고려하여 더 정확하게 삭제
        """
        if not self.hwp:
            self.log_message("한글이 실행되지 않았습니다.")
            return False

        try:
            # 현재 커서 위치 저장
            current_pos = self.hwp.GetPos()
            self.log_message(f"개선된 검색 시작: 필드명='{field_name}', 텍스트='{target_text}'")

            # 1. 먼저 필드로 이동 시도
            try:
                self.hwp.MoveToField(field_name, True, True, False)
                field_pos = self.hwp.GetPos()
                self.log_message(f"필드 위치 발견: X={field_pos[0]}, Y={field_pos[1]}")

                # 필드 내용 확인
                field_content = self.hwp.GetFieldText(field_name)
                self.log_message(f"필드 내용: '{field_content}'")

                # 필드 내용이 검색 텍스트와 일치하는지 확인
                if field_content == target_text:
                    self.log_message("필드 내용과 검색 텍스트가 일치합니다")
                    # 1단계: 필드 내용 삭제
                    self.hwp.PutFieldText(field_name, "")
                    self.log_message("필드 내용 삭제 완료")
                    # 2단계: 누름틀 선택 및 삭제
                    self.hwp.Run("SelectField")
                    self.hwp.Run("Delete")
                    self.log_message("누름틀 삭제 완료")
                    return True
                else:
                    self.log_message("필드 내용과 검색 텍스트가 일치하지 않습니다")

            except Exception as e:
                self.log_message(f"필드 이동 실패: {str(e)}")

            # 2. 필드 접근이 실패하면 텍스트 검색으로 우회
            self.log_message("텍스트 검색 방식으로 우회 시도")
            return self.delete_field_by_content(target_text)

        except Exception as e:
            self.log_message(f"개선된 삭제 오류: {str(e)}")
            return False
        finally:
            # 커서 위치 복원
            try:
                self.hwp.SetPos(current_pos[0], current_pos[1], current_pos[2])
                self.log_message("커서 위치 복원 완료")
            except Exception as e:
                self.log_message(f"커서 위치 복원 실패: {str(e)}")

    def create_document_generate_tab(self):
        """템플릿과 데이터로 결과 문서를 생성하는 탭"""
        widget = QWidget()
        layout = QVBoxLayout(widget)

        template_group = QGroupBox("템플릿 및 결과 파일")
        template_layout = QFormLayout(template_group)

        template_row = QHBoxLayout()
        self.generate_template_label = QLabel("템플릿 파일을 선택하세요")
        self.generate_template_label.setStyleSheet("QLabel { padding: 5px; border: 1px solid #ccc; }")
        template_row.addWidget(self.generate_template_label)

        template_btn = QPushButton("템플릿 선택")
        template_btn.clicked.connect(self.select_generate_template_file)
        template_row.addWidget(template_btn)
        template_layout.addRow("템플릿:", template_row)

        output_row = QHBoxLayout()
        self.generate_output_label = QLabel("결과 파일 경로를 선택하세요")
        self.generate_output_label.setStyleSheet("QLabel { padding: 5px; border: 1px solid #ccc; }")
        output_row.addWidget(self.generate_output_label)

        output_btn = QPushButton("결과 저장 위치")
        output_btn.clicked.connect(self.select_generate_output_file)
        output_row.addWidget(output_btn)
        template_layout.addRow("결과 파일:", output_row)

        layout.addWidget(template_group)

        data_group = QGroupBox("PM 데이터")
        data_layout = QFormLayout(data_group)

        data_button_row = QHBoxLayout()
        api_btn = QPushButton("PM 선택")
        api_btn.clicked.connect(lambda _checked=False: self.open_pm_selector("generation"))
        data_button_row.addWidget(api_btn)

        self.generation_pm_label = QLabel("PM을 선택하세요")
        self.generation_pm_label.setStyleSheet("QLabel { padding: 5px; border: 1px solid #ccc; }")
        data_button_row.addWidget(self.generation_pm_label)

        data_layout.addRow("PM:", data_button_row)

        layout.addWidget(data_group)

        mapping_group = QGroupBox("필드 값 매핑")
        mapping_layout = QVBoxLayout(mapping_group)

        mapping_button_row = QHBoxLayout()
        add_row_btn = QPushButton("행 추가")
        add_row_btn.clicked.connect(lambda _checked=False: self.add_generation_mapping_row("", ""))
        mapping_button_row.addWidget(add_row_btn)

        remove_row_btn = QPushButton("행 삭제")
        remove_row_btn.clicked.connect(self.remove_selected_generation_mapping_rows)
        mapping_button_row.addWidget(remove_row_btn)

        clear_row_btn = QPushButton("초기화")
        clear_row_btn.clicked.connect(lambda _checked=False: self.generation_mapping_table.setRowCount(0))
        mapping_button_row.addWidget(clear_row_btn)

        generate_btn = QPushButton("결과 문서 생성")
        generate_btn.clicked.connect(self.generate_document_from_template)
        mapping_button_row.addWidget(generate_btn)

        mapping_layout.addLayout(mapping_button_row)

        self.generation_mapping_table = QTableWidget()
        self.generation_mapping_table.setColumnCount(2)
        self.generation_mapping_table.setHorizontalHeaderLabels(["필드명", "값"])
        self.generation_mapping_table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.generation_mapping_table.setEditTriggers(QAbstractItemView.DoubleClicked)
        mapping_layout.addWidget(self.generation_mapping_table)

        layout.addWidget(mapping_group)
        return widget

    def select_generate_template_file(self):
        """문서 생성에 사용할 템플릿 파일 선택"""
        file_path, _ = QFileDialog.getOpenFileName(
            self, "템플릿 파일 선택", "", "한글 파일 (*.hwp *.hwpx)"
        )
        if not file_path:
            return

        self.generate_template_path = file_path
        self.generate_template_label.setText(os.path.basename(file_path))

        template_path = Path(file_path)
        default_output = template_path.with_name(f"{template_path.stem}_generated{template_path.suffix}")
        self.generate_output_path = str(default_output)
        self.generate_output_label.setText(str(default_output))
        self.log_message(f"문서 생성 템플릿 선택: {file_path}")
        self.load_template_fields_for_generation()

    def select_generate_output_file(self):
        """결과 문서 저장 경로 선택"""
        default_path = self.generate_output_path or ""
        file_path, _ = QFileDialog.getSaveFileName(
            self, "결과 문서 저장", default_path, "한글 파일 (*.hwp *.hwpx)"
        )
        if not file_path:
            return

        if self.generate_template_path and not file_path.lower().endswith((".hwp", ".hwpx")):
            file_path += Path(self.generate_template_path).suffix

        self.generate_output_path = file_path
        self.generate_output_label.setText(file_path)
        self.log_message(f"결과 문서 경로 선택: {file_path}")

    def load_current_fields_for_generation(self):
        """현재 열린 한글 문서의 필드를 생성 매핑 테이블에 반영"""
        if not self.hwp:
            QMessageBox.warning(self, "오류", "한글이 실행되지 않았습니다.")
            return

        try:
            field_names = parse_field_list(self.hwp.GetFieldList(0))
            self.populate_generation_fields(field_names)
            self.log_message(f"현재 열린 문서에서 {len(field_names)}개 필드를 가져왔습니다.")
        except Exception as e:
            self.log_message(f"현재 문서 필드 가져오기 오류: {str(e)}")
            QMessageBox.critical(self, "오류", f"현재 문서 필드 가져오기 중 오류: {str(e)}")

    def load_template_fields_for_generation(self):
        """선택한 템플릿 파일에서 필드 목록을 읽어 생성 매핑 테이블에 반영"""
        if not self.generate_template_path:
            QMessageBox.warning(self, "오류", "먼저 템플릿 파일을 선택하세요.")
            return

        if self.hwp:
            if self.file_path and Path(self.file_path).resolve() == Path(self.generate_template_path).resolve():
                self.load_current_fields_for_generation()
                return
            QMessageBox.warning(
                self,
                "오류",
                "현재 열린 한글 문서가 있습니다. 현재 문서 필드를 사용하거나, 열린 문서를 닫은 뒤 다른 템플릿 필드를 불러오세요."
            )
            return

        try:
            with HwpSession(visible=False, logger=self.log_message) as session:
                session.open(self.generate_template_path)
                field_names = session.get_field_names()
            self.populate_generation_fields(field_names)
            self.log_message(f"템플릿에서 {len(field_names)}개 필드를 가져왔습니다.")

        except Exception as e:
            self.log_message(f"템플릿 필드 가져오기 오류: {str(e)}")
            QMessageBox.critical(self, "오류", f"템플릿 필드 가져오기 중 오류: {str(e)}")

    def populate_generation_fields(self, field_names):
        """필드 목록을 유지하면서 생성 매핑 테이블을 구성"""
        existing_values = self.build_mapping_from_generation_table()
        self.generation_mapping_table.setRowCount(0)
        for field_name in field_names:
            self.add_generation_mapping_row(field_name, existing_values.get(field_name, ""))

    def add_generation_mapping_row(self, field_name="", value=""):
        """생성 매핑 테이블에 행 추가"""
        row = self.generation_mapping_table.rowCount()
        self.generation_mapping_table.insertRow(row)
        self.generation_mapping_table.setItem(row, 0, QTableWidgetItem(str(field_name)))
        self.generation_mapping_table.setItem(row, 1, QTableWidgetItem(str(value)))
        return row

    def remove_selected_generation_mapping_rows(self):
        """생성 매핑 테이블에서 선택 행 삭제"""
        selected_rows = sorted({item.row() for item in self.generation_mapping_table.selectedItems()}, reverse=True)
        if not selected_rows:
            QMessageBox.warning(self, "오류", "삭제할 행을 선택하세요.")
            return
        for row in selected_rows:
            self.generation_mapping_table.removeRow(row)
        self.log_message(f"생성 매핑에서 {len(selected_rows)}개 행을 삭제했습니다.")

    def apply_mapping_to_generation_table(self, mapping):
        """기존 필드 행을 우선 업데이트하고, 없는 필드는 새 행으로 추가"""
        row_by_field = {}
        for row in range(self.generation_mapping_table.rowCount()):
            item = self.generation_mapping_table.item(row, 0)
            if item and item.text().strip():
                row_by_field[item.text().strip()] = row

        self.generation_mapping_table.blockSignals(True)
        try:
            for field_name, value in mapping.items():
                if field_name in row_by_field:
                    row = row_by_field[field_name]
                    self.generation_mapping_table.setItem(row, 1, QTableWidgetItem(str(value)))
                else:
                    self.add_generation_mapping_row(field_name, value)
        finally:
            self.generation_mapping_table.blockSignals(False)

    def build_mapping_from_generation_table(self):
        """생성 매핑 테이블에서 필드명-값 딕셔너리 생성"""
        mapping = {}
        for row in range(self.generation_mapping_table.rowCount()):
            field_item = self.generation_mapping_table.item(row, 0)
            value_item = self.generation_mapping_table.item(row, 1)
            if not field_item:
                continue
            field_name = field_item.text().strip()
            if not field_name:
                continue
            mapping[field_name] = value_item.text() if value_item else ""
        return mapping

    def generate_document_from_template(self):
        """템플릿 사본을 만든 뒤 필드 값을 채워 결과 문서 생성"""
        if not self.generate_template_path:
            QMessageBox.warning(self, "오류", "템플릿 파일을 선택하세요.")
            return
        if not self.generate_output_path:
            QMessageBox.warning(self, "오류", "결과 파일 경로를 선택하세요.")
            return

        template_path = Path(self.generate_template_path)
        output_path = Path(self.generate_output_path)
        if not template_path.exists():
            QMessageBox.warning(self, "오류", "템플릿 파일을 찾을 수 없습니다.")
            return
        if template_path.resolve() == output_path.resolve():
            QMessageBox.warning(self, "오류", "결과 파일은 템플릿과 다른 경로로 저장해야 합니다.")
            return

        mapping = self.build_mapping_from_generation_table()
        if not mapping:
            QMessageBox.warning(self, "오류", "문서에 채울 필드 값을 입력하세요.")
            return

        hwp = self.hwp
        using_existing_hwp = hwp is not None
        temp_session = None
        filled_count = 0
        failed_fields = []

        try:
            if using_existing_hwp:
                try:
                    hwp.Save()
                    self.log_message("현재 열린 문서를 저장한 뒤 결과 문서를 생성합니다.")
                except Exception as save_error:
                    self.log_message(f"현재 열린 문서 저장 실패: {str(save_error)}")
                    raise

            output_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(template_path), str(output_path))

            if not using_existing_hwp:
                temp_session = HwpSession(visible=False, logger=self.log_message)
                hwp = temp_session.start()
                temp_session.open(output_path)
            else:
                open_hwp_file(hwp, str(output_path))
                time.sleep(1)

            template_fields = set(parse_field_list(hwp.GetFieldList(0)))
            for field_name, value in mapping.items():
                try:
                    if template_fields and field_name not in template_fields:
                        failed_fields.append(f"{field_name}: 템플릿에 없음")
                        continue
                    hwp.PutFieldText(field_name, value)
                    filled_count += 1
                except Exception as field_error:
                    failed_fields.append(f"{field_name}: {str(field_error)}")

            hwp.Save()
            self.log_message(f"결과 문서 생성 완료: {output_path} ({filled_count}개 필드 입력)")
            if using_existing_hwp:
                self.file_path = str(output_path)
                self.file_path_label.setText(output_path.name)
                self.refresh_status()

            if failed_fields:
                QMessageBox.warning(
                    self,
                    "문서 생성 완료",
                    f"결과 문서를 생성했습니다.\n입력 성공: {filled_count}개\n실패/누락: {len(failed_fields)}개\n\n" +
                    "\n".join(failed_fields[:10])
                )
            else:
                QMessageBox.information(self, "문서 생성 완료", f"결과 문서를 생성했습니다.\n{output_path}")

        except Exception as e:
            self.log_message(f"결과 문서 생성 오류: {str(e)}")
            QMessageBox.critical(self, "오류", f"결과 문서 생성 중 오류: {str(e)}")
        finally:
            if temp_session:
                temp_session.close()

    def closeEvent(self, event):
        """프로그램 종료 시 정리"""
        self.close_hwp_session()
        event.accept()

def main():
    app = QApplication(sys.argv)
    inserter = HwpFieldInserter()
    inserter.show()
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
