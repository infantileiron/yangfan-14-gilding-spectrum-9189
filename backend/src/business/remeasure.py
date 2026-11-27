"""补测读数合并口径：按各波段最新采样时间取值，迟到记录不覆盖新读数。"""


def merge_readings(current, incoming):
    """合并一条补测记录。current/incoming 均为 {波段字段: {"value", "sampled_at"}}。

    某波段仅当新记录采样时间严格晚于已存档采样时间时才覆盖；
    采样时间相同或更早的迟到记录不覆盖新读数。
    返回 (合并后读数, 生效波段, 被忽略的迟到波段)。
    """
    merged = dict(current)
    applied = []
    ignored = []
    for field, reading in incoming.items():
        existing = merged.get(field)
        if existing is None or reading["sampled_at"] > existing["sampled_at"]:
            merged[field] = reading
            applied.append(field)
        else:
            ignored.append(field)
    return merged, applied, ignored


def apply_remeasurements(rows, remeasurements):
    """把已存档补测读数并入数据行（仅待验补样），返回 (新行列表, 并入样本编号)。不改动原行。"""
    by_sample = {item.sample_id: item for item in remeasurements}
    merged = []
    applied = []
    for row in rows:
        record = by_sample.get(row["sample_id"])
        if record is None or row.get("split") != "待验":
            merged.append(row)
            continue
        updated = dict(row)
        for field, entry in record.readings.items():
            updated[field] = entry["value"]
        merged.append(updated)
        applied.append(row["sample_id"])
    return merged, applied
