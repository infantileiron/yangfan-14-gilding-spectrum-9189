"""超量程读数的区间核对：按量程上限到 100% 的区间逐一核对端点组合。"""
from itertools import product

from .limits import RANGE_LIMIT_PCT
from .review import PENDING, classify_candidate
from .spectra import BAND_FIELDS, BANDS_NM


def over_range_bands(values):
    """返回超量程波段的下标列表。读数严格大于量程上限即超量程。"""
    return [index for index, value in enumerate(values) if value > RANGE_LIMIT_PCT]


def has_over_range(row):
    return any(row[field] > RANGE_LIMIT_PCT for field in BAND_FIELDS)


def classify_sample(decompose, row, threshold):
    """对单片待验补样定线。decompose 接收六波段读数列表，返回 (参考谱比例, 残差)。

    超量程波段按量程上限到 100% 的区间处理：逐一核对区间端点的全部读数组合，
    只有每种组合都得到同一条复测路线才按该路线定线，否则标为「超量程待补测」。
    报告的残差与光谱比例取自各组合中残差最大的组合（最保守情形）。
    """
    values = [row[field] for field in BAND_FIELDS]
    over = over_range_bands(values)
    if not over:
        shares, residual = decompose(values)
        result = classify_candidate(row, shares, residual, threshold)
        result["range_bands_nm"] = ""
        return result
    worst = None
    decisions = set()
    for endpoints in product((RANGE_LIMIT_PCT, 100.0), repeat=len(over)):
        trial = list(values)
        for index, endpoint in zip(over, endpoints):
            trial[index] = endpoint
        shares, residual = decompose(trial)
        candidate = classify_candidate(row, shares, residual, threshold)
        decisions.add(candidate["decision"])
        if worst is None or candidate["residual_pp"] > worst["residual_pp"]:
            worst = candidate
    if len(decisions) > 1:
        worst["decision"] = PENDING
    worst["range_bands_nm"] = "/".join(str(BANDS_NM[index]) for index in over)
    return worst
