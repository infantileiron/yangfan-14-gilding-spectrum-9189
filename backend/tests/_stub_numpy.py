"""numpy 缺失时的最小替代实现，仅供单元测试导入与接线验证。

仅覆盖测试用到的 asarray/any/abs/max/mean/sqrt/quantile/linalg.matrix_rank。
生产环境始终安装真实 numpy，此模块不会被启用。
"""
import math
import sys
import types


class _Arr(list):
    def _map(self, fn):
        return _Arr([_Arr([fn(x) for x in item]) if isinstance(item, list) else fn(item) for item in self])

    def __pow__(self, power):
        return self._map(lambda x: x ** power)

    def __eq__(self, other):
        return _Arr([item == other for item in self])

    def sum(self, axis=None):
        if axis == 1:
            return _Arr([sum(row) for row in self])
        if axis is None:
            return sum(sum(row) if isinstance(row, list) else row for row in self)
        raise NotImplementedError(f"axis={axis}")


def _asarray(obj, dtype=None):
    def convert(value):
        if isinstance(value, (list, tuple)):
            return _Arr([convert(item) for item in value])
        return float(value) if dtype is float else value
    return _Arr(convert(list(obj)))


def _mean(arr):
    total = arr.sum() if isinstance(arr, _Arr) else sum(arr)
    count = sum(len(row) if isinstance(row, list) else 1 for row in arr)
    return total / count


def _quantile(arr, q):
    xs = sorted(float(x) for x in arr)
    if len(xs) == 1:
        return xs[0]
    pos = (len(xs) - 1) * q
    low = int(pos)
    high = min(low + 1, len(xs) - 1)
    return xs[low] + (xs[high] - xs[low]) * (pos - low)


def _matrix_rank(arr, tol=1e-10):
    m = [[float(x) for x in row] for row in arr]
    rank = 0
    for col in range(len(m[0])):
        pivot = None
        for r in range(rank, len(m)):
            if pivot is None or abs(m[r][col]) > abs(m[pivot][col]):
                pivot = r
        if pivot is None or abs(m[pivot][col]) <= tol:
            continue
        m[rank], m[pivot] = m[pivot], m[rank]
        for r in range(len(m)):
            if r != rank and abs(m[r][col]) > tol:
                factor = m[r][col] / m[rank][col]
                m[r] = [x - factor * y for x, y in zip(m[r], m[rank])]
        rank += 1
        if rank == len(m):
            break
    return rank


def ensure():
    """numpy 不可用时把最小替代实现注册进 sys.modules；已安装则什么也不做。"""
    try:
        import numpy  # noqa: F401
        return
    except ImportError:
        pass
    module = types.ModuleType("numpy")
    module.asarray = _asarray
    module.any = lambda arr: any(arr)
    module.abs = lambda arr: arr._map(abs) if isinstance(arr, _Arr) else abs(arr)
    module.max = lambda arr, axis=None: _Arr([max(row) for row in arr]) if axis == 1 else max(arr)
    module.mean = _mean
    module.sqrt = math.sqrt
    module.quantile = _quantile
    module.linalg = types.SimpleNamespace(matrix_rank=_matrix_rank)
    sys.modules["numpy"] = module
