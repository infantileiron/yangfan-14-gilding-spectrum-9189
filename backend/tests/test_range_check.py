"""超量程区间核对与补测合并的单元测试。

仅用标准库即可运行：python3 -I backend/tests/test_range_check.py
业务模块不依赖 numpy 的部分在此直接验证；numpy 缺失时以最小替代实现占位。
"""
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _stub_numpy
_stub_numpy.ensure()

from src.business.limits import RANGE_LIMIT_PCT
from src.business.range_check import classify_sample, has_over_range, over_range_bands
from src.business.remeasure import apply_remeasurements, merge_readings
from src.business.review import PENDING, RECHECK, TRIAL, classify_candidate, review_sheet

THRESHOLD = 7.0


def make_row(**bands):
    row = {"sample_id": "YG-T01", "surface": "封闭基底",
           "r440": 50.0, "r500": 50.0, "r560": 50.0, "r620": 50.0, "r680": 50.0, "r740": 50.0}
    row.update(bands)
    return row


def make_decompose(residual_fn, band_index, counter=None):
    """伪造分解器：仅指定波段产生残差 residual_fn(读数)，其余波段残差为零。"""
    def decompose(values):
        if counter is not None:
            counter.append(tuple(values))
        residual = [0.0] * 6
        residual[band_index] = residual_fn(values[band_index])
        return [1.0 / 3.0] * 3, residual
    return decompose


class OverRangeTest(unittest.TestCase):
    def test_reading_at_limit_is_in_range(self):
        self.assertEqual(over_range_bands([RANGE_LIMIT_PCT] * 6), [])
        self.assertFalse(has_over_range(make_row(r560=RANGE_LIMIT_PCT)))

    def test_reading_above_limit_is_over_range(self):
        self.assertEqual(over_range_bands([50.0, 96.0, 50.0, 50.0, 50.0, 100.0]), [1, 5])
        self.assertTrue(has_over_range(make_row(r560=95.5)))

    def test_clean_sample_single_decompose(self):
        calls = []
        result = classify_sample(make_decompose(lambda value: value - 49.0, 0, calls), make_row(), THRESHOLD)
        self.assertEqual(len(calls), 1)
        self.assertEqual(result["range_bands_nm"], "")
        self.assertEqual(result["decision"], TRIAL)  # 残差 1.0 低于门槛

    def test_stable_route_when_all_combinations_agree(self):
        # 端点 95 → 残差 15，端点 100 → 残差 20，均为全波段复测
        result = classify_sample(make_decompose(lambda value: value - 80.0, 2), make_row(r560=97.0), THRESHOLD)
        self.assertEqual(result["decision"], RECHECK)
        self.assertEqual(result["range_bands_nm"], "560")
        self.assertEqual(result["residual_pp"], 20.0)  # 报告最保守组合
        self.assertEqual(result["worst_band_nm"], 560)

    def test_pending_when_combinations_disagree(self):
        # 端点 95 → 残差 2（二次试贴），端点 100 → 残差 7（达到门槛，全波段复测）
        result = classify_sample(make_decompose(lambda value: value - 93.0, 2), make_row(r560=97.0), THRESHOLD)
        self.assertEqual(result["decision"], PENDING)
        self.assertEqual(result["range_bands_nm"], "560")
        self.assertEqual(result["residual_pp"], 7.0)

    def test_all_endpoint_combinations_checked(self):
        calls = []
        row = make_row(r560=97.0, r740=99.0)
        classify_sample(make_decompose(lambda value: 0.0, 2, calls), row, THRESHOLD)
        self.assertEqual(len(calls), 4)  # 两个超量程波段 → 2^2 种端点组合
        endpoints = {(call[2], call[5]) for call in calls}
        self.assertEqual(endpoints, {(RANGE_LIMIT_PCT, RANGE_LIMIT_PCT), (RANGE_LIMIT_PCT, 100.0),
                                     (100.0, RANGE_LIMIT_PCT), (100.0, 100.0)})

    def test_multi_band_pending_labels_all_bands(self):
        def residual_fn(value):
            return value - 93.0  # 95 → 二次试贴，100 → 全波段复测
        calls = []

        def decompose(values):
            calls.append(tuple(values))
            residual = [0.0] * 6
            residual[2] = residual_fn(values[2])
            residual[5] = residual_fn(values[5])
            return [1.0 / 3.0] * 3, residual

        result = classify_sample(decompose, make_row(r560=97.0, r740=98.0), THRESHOLD)
        self.assertEqual(result["decision"], PENDING)
        self.assertEqual(result["range_bands_nm"], "560/740")


class ClassifyCandidateTest(unittest.TestCase):
    def test_threshold_is_inclusive(self):
        row = make_row()
        result = classify_candidate(row, [0.5, 0.3, 0.2], [0.0, 0.0, 7.0, 0.0, 0.0, 0.0], THRESHOLD)
        self.assertEqual(result["decision"], RECHECK)
        self.assertEqual(result["worst_band_nm"], 560)

    def test_first_band_wins_ties(self):
        row = make_row()
        result = classify_candidate(row, [0.5, 0.3, 0.2], [0.0, 3.0, -3.0, 0.0, 0.0, 0.0], THRESHOLD)
        self.assertEqual(result["worst_band_nm"], 500)


class ReviewSheetTest(unittest.TestCase):
    def test_bins_cover_pending(self):
        result = {
            "reference_profiles": [],
            "rows": [
                {"sample_id": "A", "worst_band_nm": 560, "residual_pp": 9.0, "decision": RECHECK},
                {"sample_id": "B", "worst_band_nm": 440, "residual_pp": 4.0, "decision": PENDING},
                {"sample_id": "C", "worst_band_nm": 740, "residual_pp": 1.0, "decision": TRIAL},
            ],
        }
        sheet = review_sheet(result)
        self.assertEqual([row["sample_id"] for row in sheet["bins"][RECHECK]], ["A"])
        self.assertEqual([row["sample_id"] for row in sheet["bins"][PENDING]], ["B"])
        self.assertEqual([row["sample_id"] for row in sheet["bins"][TRIAL]], ["C"])


class MergeReadingsTest(unittest.TestCase):
    def test_newer_reading_wins(self):
        current = {"r560": {"value": 50.0, "sampled_at": "2026-11-27T09:00:00"}}
        incoming = {"r560": {"value": 51.5, "sampled_at": "2026-11-27T10:00:00"}}
        merged, applied, ignored = merge_readings(current, incoming)
        self.assertEqual(merged["r560"]["value"], 51.5)
        self.assertEqual(applied, ["r560"])
        self.assertEqual(ignored, [])

    def test_late_record_does_not_overwrite(self):
        current = {"r560": {"value": 51.5, "sampled_at": "2026-11-27T10:00:00"}}
        incoming = {"r560": {"value": 49.0, "sampled_at": "2026-11-27T09:00:00"}}
        merged, applied, ignored = merge_readings(current, incoming)
        self.assertEqual(merged["r560"]["value"], 51.5)
        self.assertEqual(applied, [])
        self.assertEqual(ignored, ["r560"])

    def test_equal_sampling_time_keeps_incumbent(self):
        current = {"r560": {"value": 51.5, "sampled_at": "2026-11-27T10:00:00"}}
        incoming = {"r560": {"value": 49.0, "sampled_at": "2026-11-27T10:00:00"}}
        merged, applied, ignored = merge_readings(current, incoming)
        self.assertEqual(merged["r560"]["value"], 51.5)
        self.assertEqual(ignored, ["r560"])

    def test_new_band_is_added_and_current_untouched(self):
        current = {"r560": {"value": 51.5, "sampled_at": "2026-11-27T10:00:00"}}
        incoming = {"r620": {"value": 40.0, "sampled_at": "2026-11-27T08:00:00"}}
        merged, applied, ignored = merge_readings(current, incoming)
        self.assertEqual(merged["r620"]["value"], 40.0)
        self.assertEqual(applied, ["r620"])
        self.assertEqual(current, {"r560": {"value": 51.5, "sampled_at": "2026-11-27T10:00:00"}})

    def test_mixed_record_merges_per_band(self):
        current = {"r560": {"value": 51.5, "sampled_at": "2026-11-27T10:00:00"}}
        incoming = {
            "r560": {"value": 49.0, "sampled_at": "2026-11-27T09:00:00"},   # 迟到，忽略
            "r620": {"value": 40.0, "sampled_at": "2026-11-27T11:00:00"},   # 更新，生效
        }
        merged, applied, ignored = merge_readings(current, incoming)
        self.assertEqual(merged["r560"]["value"], 51.5)
        self.assertEqual(merged["r620"]["value"], 40.0)
        self.assertEqual(applied, ["r620"])
        self.assertEqual(ignored, ["r560"])


class ApplyRemeasurementsTest(unittest.TestCase):
    def test_only_candidate_rows_updated(self):
        rows = [
            {"sample_id": "YG-R001", "split": "参照", "r560": 50.0},
            {"sample_id": "YG-P01", "split": "待验", "r560": 50.0, "r620": 40.0},
            {"sample_id": "YG-P02", "split": "待验", "r560": 55.0, "r620": 41.0},
        ]
        records = [SimpleNamespace(sample_id="YG-P01", readings={
            "r560": {"value": 58.0, "sampled_at": "2026-11-27T10:00:00"},
        })]
        merged, applied = apply_remeasurements(rows, records)
        self.assertEqual(applied, ["YG-P01"])
        self.assertEqual(merged[1]["r560"], 58.0)
        self.assertEqual(merged[1]["r620"], 40.0)  # 未补测波段保留原读数
        self.assertEqual(merged[2]["r560"], 55.0)
        self.assertEqual(rows[1]["r560"], 50.0)  # 原始数据行不被改动


if __name__ == "__main__":
    unittest.main()
