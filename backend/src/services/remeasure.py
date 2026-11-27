from datetime import timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.business.remeasure import merge_readings
from src.config.settings import Session
from src.constants.workflow import Stage
from src.models.base import utcnow
from src.models.remeasure import Remeasurement
from src.schemas.resources import utc
from src.services import datasets
from src.services.audit import record

CLOCK_SKEW = timedelta(minutes=5)


def view(item):
    return {
        "dataset_id": item.dataset_id,
        "sample_id": item.sample_id,
        "readings": item.readings,
        "author": item.author,
        "created_at": utc(item.created_at),
        "updated_at": utc(item.updated_at),
    }


def list_for(dataset_id):
    with Session() as db:
        datasets.require(db, dataset_id)
        rows = db.scalars(select(Remeasurement).where(Remeasurement.dataset_id == dataset_id)
                          .order_by(Remeasurement.sample_id))
        return [view(row) for row in rows]


def archive(dataset_id, body, actor):
    with Session.begin() as db:
        dataset = datasets.require(db, dataset_id)
        candidates = {row["sample_id"] for row in dataset.rows if row["split"] == "待验"}
        if body.sample_id not in candidates:
            raise HTTPException(422, "补测样本不属于该数据版本的待验补样。")
        now = utcnow()
        incoming = {}
        for field, reading in body.readings.items():
            sampled_at = reading.sampled_at
            if sampled_at.tzinfo is not None:
                sampled_at = sampled_at.astimezone(timezone.utc).replace(tzinfo=None)
            if sampled_at > now + CLOCK_SKEW:
                raise HTTPException(422, "补测读数的采样时间晚于当前时间，请核对仪器时钟。")
            incoming[field] = {"value": reading.value, "sampled_at": sampled_at.isoformat(timespec="seconds")}
        item = db.scalar(select(Remeasurement).where(Remeasurement.dataset_id == dataset_id,
                                                     Remeasurement.sample_id == body.sample_id))
        merged, applied, ignored = merge_readings(item.readings if item else {}, incoming)
        if item is None:
            item = Remeasurement(dataset_id=dataset_id, sample_id=body.sample_id, readings=merged, author=actor)
            db.add(item)
        elif applied:
            item.readings = merged
            item.updated_at = now
        try:
            db.flush()
        except IntegrityError as exc:
            raise HTTPException(409, "补测记录写入冲突，请重试。") from exc
        record(db, actor, "remeasure_archived", item.id)
        return {**view(item), "applied": applied, "ignored": ignored}


def stale_samples(db, run):
    """返回该计算结果中已失效的样本编号。

    补测读数入档时间不早于计算认领时间（含同秒，保守处理）即未并入该次计算，
    对应样本的旧结果立即失效；同批其他补样不受影响，照常签发。
    """
    if run.status != Stage.SUCCEEDED.value or run.started_at is None:
        return set()
    rows = db.scalars(
        select(Remeasurement.sample_id).where(
            Remeasurement.dataset_id == run.dataset_id,
            Remeasurement.updated_at >= run.started_at,
        )
    )
    return set(rows)
