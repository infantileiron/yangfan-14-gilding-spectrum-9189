"""analyze() 接线冒烟测试：以伪造分解模型验证超量程区间核对的全流程接线。

伪造模型拟合口径：r740 固定拟合 50，r560 高读数（>90）拟合 93，其余波段完美拟合。
运行：python3 -I backend/tests/test_analyze_wiring.py
"""
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import _stub_numpy
_stub_numpy.ensure()

import numpy as np  # 真实 numpy 或测试替代实现


class ReferenceSpectra:
    def __init__(self, training):
        pass

    def decompose(self, values):
        shares, residuals = [], []
        for row in values:
            fitted = [float(value) for value in row]
            fitted[5] = 50.0
            fitted[2] = 93.0 if row[2] > 90.0 else float(row[2])
            shares.append([0.5, 0.3, 0.2])
            residuals.append([float(value) - fit for value, fit in zip(row, fitted)])
        return np.asarray(shares), np.asarray(residuals)

    def as_records(self):
        return []


fake = types.ModuleType("src.business.factorization")
fake.ReferenceSpectra = ReferenceSpectra
sys.modules["src.business.factorization"] = fake

from src.business.algorithm import analyze  # noqa: E402
from src.business.review import PENDING, RECHECK, TRIAL  # noqa: E402

BASE = ((67, 69, 55, 42, 26, 19), (16, 44, 63, 59, 38, 22), (9, 17, 29, 54, 75, 88))
FIELDS = ("r440", "r500", "r560", "r620", "r680", "r740")


def mixture(weights):
    return [sum(weight * base[band] for weight, base in zip(weights, BASE)) for band in range(6)]


def make_row(sample_id, split, values):
    return {"sample_id": sample_id, "split": split, "surface": "封闭基底", **dict(zip(FIELDS, values))}


def input_rows():
    rows = []
    for index in range(18):
        w = index / 17
        weights = (0.1 + 0.8 * w, 0.9 - 0.8 * w, 0.1 + 0.4 * ((index % 4) / 3))
        rows.append(make_row(f"YG-R{index:03}", "参照", mixture(weights)))
    for index in range(8):
        rows.append(make_row(f"YG-H{index:03}", "复核", mixture((0.3, 0.4, 0.3))))
    rows.append(make_row("YG-OK", "待验", [50.0] * 6))
    rows.append(make_row("YG-SPIKE", "待验", [50.0, 50.0, 50.0, 50.0, 50.0, 60.0]))
    rows.append(make_row("YG-OVER-STABLE", "待验", [50.0, 50.0, 50.0, 50.0, 50.0, 97.0]))
    rows.append(make_row("YG-OVER-PENDING", "待验", [50.0, 50.0, 97.0, 50.0, 50.0, 50.0]))
    return rows


class AnalyzeWiringTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = analyze(input_rows(), 7.0)

    def test_rows_sorted_by_route_then_residual(self):
        rows = self.result["rows"]
        self.assertEqual([row["sample_id"] for row in rows],
                         ["YG-OVER-STABLE", "YG-SPIKE", "YG-OVER-PENDING", "YG-OK"])
        self.assertEqual([row["decision"] for row in rows], [RECHECK, RECHECK, PENDING, TRIAL])

    def test_range_bands_reported(self):
        rows = self.result["rows"]
        self.assertEqual([row["range_bands_nm"] for row in rows], ["740", "", "560", ""])

    def test_stable_over_range_reports_worst_case(self):
        stable = self.result["rows"][0]
        self.assertEqual(stable["residual_pp"], 50.0)  # 端点 100 处残差最大
        self.assertEqual(stable["worst_band_nm"], 740)
        self.assertEqual(stable["spectrum_1_pct"], 50.0)

    def test_pending_reports_worst_case(self):
        pending = self.result["rows"][2]
        self.assertEqual(pending["residual_pp"], 7.0)  # 端点 100 处达到门槛
        self.assertEqual(pending["worst_band_nm"], 560)

    def test_summary_and_metrics(self):
        self.assertEqual(self.result["summary"],
                         "4 片待验补样，其中 2 片须全波段复测。1 片超量程读数未定线，补测定线后才能签发。")
        self.assertEqual(self.result["metrics"][-1], {"label": "超量程波段样片数", "value": 2})

    def test_notes_explain_range_rule(self):
        self.assertIn("95%", self.result["notes"][1])

    def test_clean_run_summary_unchanged(self):
        rows = [row for row in input_rows() if row["split"] != "待验"]
        rows.append(make_row("YG-OK", "待验", [50.0] * 6))
        result = analyze(rows, 7.0)
        self.assertEqual(result["summary"], "1 片待验补样，其中 0 片须全波段复测。")
        self.assertEqual(result["rows"][0]["range_bands_nm"], "")


if __name__ == "__main__":
    unittest.main()
