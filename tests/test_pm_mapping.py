import unittest

from hwpx_edit.pm_mapping import (
    extract_pm_list,
    field_candidates_from_pm,
    mapping_from_pm_data,
    pm_label,
)


class PmMappingTest(unittest.TestCase):
    def test_extracts_nested_pm_list(self):
        data = {
            "success": True,
            "data": {
                "pms": [
                    {
                        "id": "pm-1",
                        "name": "출입문",
                        "content": [{"type1": "전장", "name": "정격전압", "spec": "DC 100V"}],
                    }
                ]
            },
        }

        self.assertEqual([pm_label(pm, 1) for pm in extract_pm_list(data)], ["출입문"])

    def test_field_candidates_use_type_and_name(self):
        pm = {
            "content": [
                {"type1": "전장", "name": "정격전압", "spec": "DC 100V"},
                {"type1": "전장", "name": "정격전압", "spec": "duplicate"},
                {"field_name": "설치위치", "label": "설치 위치를 입력하세요"},
            ]
        }

        self.assertEqual(
            field_candidates_from_pm(pm),
            [("전장_정격전압", "DC 100V"), ("설치위치", "설치 위치를 입력하세요")],
        )

    def test_mapping_from_pm_data(self):
        pm = {
            "content": [
                {"type1": "전장", "name": "정격전압", "spec": "DC 100V"},
                {"field_name": "설치위치", "value": None},
                {"비고": "확인 필요"},
            ]
        }

        self.assertEqual(
            mapping_from_pm_data(pm),
            {"전장_정격전압": "DC 100V", "설치위치": "", "비고": "확인 필요"},
        )


if __name__ == "__main__":
    unittest.main()
