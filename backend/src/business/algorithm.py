import numpy as np

from .factorization import ReferenceSpectra
from .limits import RANGE_LIMIT_PCT
from .range_check import classify_sample, has_over_range
from .review import PENDING, RECHECK, TRIAL, classify_candidate
from .spectra import matrix, split_spectra

ROUTE_ORDER = {RECHECK: 0, PENDING: 1, TRIAL: 2}


def analyze(rows, parameter):
    reference, holdout, samples = split_spectra(rows)
    model = ReferenceSpectra(matrix(reference))
    _, holdout_residuals = model.decompose(matrix(holdout))

    def decompose(values):
        shares, residual = model.decompose(np.asarray([values], dtype=float))
        return shares[0], residual[0]

    ranged = [has_over_range(row) for row in samples]
    clean = [row for row, flag in zip(samples, ranged) if not flag]
    results = []
    if clean:
        mixes, residuals = model.decompose(matrix(clean))
        for row, shares, residual in zip(clean, mixes, residuals):
            result = classify_candidate(row, shares, residual, parameter)
            result["range_bands_nm"] = ""
            results.append(result)
    results.extend(classify_sample(decompose, row, parameter)
                   for row, flag in zip(samples, ranged) if flag)
    results.sort(key=lambda row: (ROUTE_ORDER[row["decision"]], -row["residual_pp"], row["sample_id"]))
    holdout_peaks = np.max(np.abs(holdout_residuals), axis=1)
    flagged = sum(row["decision"] == RECHECK for row in results)
    pending = sum(row["decision"] == PENDING for row in results)
    summary = f"{len(results)} 片待验补样，其中 {flagged} 片须全波段复测。"
    if pending:
        summary += f"{pending} 片超量程读数未定线，补测定线后才能签发。"
    return {
        "summary": summary,
        "metrics": [
            {"label": "独立复核片数", "value": len(holdout)},
            {"label": "独立复核全波段 RMSE（百分点）",
             "value": round(float(np.sqrt(np.mean(holdout_residuals ** 2))), 3)},
            {"label": "独立复核单片最大残差 P95（百分点）",
             "value": round(float(np.quantile(holdout_peaks, 0.95)), 3)},
            {"label": "超量程波段样片数", "value": sum(ranged)},
        ],
        "reference_profiles": model.as_records(),
        "rows": results,
        "notes": [
            "光谱比例是分解出的反射贡献，不能用于推定金箔含量。各比例单独四舍五入。",
            f"读数超过量程上限 {RANGE_LIMIT_PCT:g}% 的波段按 {RANGE_LIMIT_PCT:g}%–100% 区间逐端点组合核对复测路线；"
            "结论不一致的样片须补测定线后才能签发。",
        ],
    }
