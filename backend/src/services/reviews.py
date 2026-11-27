from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from src.business.review import PENDING
from src.config.settings import Session
from src.constants.workflow import Decision, Stage
from src.models.review import Review
from src.schemas.resources import review_view
from src.services import remeasure, runs
from src.services.audit import record


def lookup(db, run_id):
    return db.scalar(select(Review).where(Review.run_id == run_id))


def list_reviews():
    with Session() as db:
        return [review_view(review) for review in db.scalars(select(Review).order_by(Review.created_at.desc()))]


def sign(run_id, body, reviewer):
    with Session.begin() as db:
        run = runs.require(db, run_id)
        if run.status != Stage.SUCCEEDED.value:
            raise HTTPException(409, "计算成功后才能签审。")
        if lookup(db, run_id) is not None:
            raise HTTPException(409, "此计算单已有交接决定。")
        valid = {row["sample_id"] for row in run.result["rows"]}
        samples = list(dict.fromkeys(body.samples))
        if set(samples) - valid:
            raise HTTPException(422, "签审样本不属于这次计算。")
        snapshot = None
        if body.decision == Decision.APPROVE:
            if not samples:
                raise HTTPException(422, "签发至少需要勾选一条结果。")
            stale = remeasure.stale_samples(db, run)
            blocked = [sample for sample in samples if sample in stale]
            if blocked:
                raise HTTPException(409, f"样本 {'、'.join(blocked)} 已有新读数入档，旧结果失效。请按最新计算结果签发。")
            pending = {row["sample_id"] for row in run.result["rows"] if row["decision"] == PENDING}
            undecided = [sample for sample in samples if sample in pending]
            if undecided:
                raise HTTPException(422, f"样本 {'、'.join(undecided)} 的超量程区间未得到一致复测路线，须补测定线后才能签发。")
            selected = set(samples)
            snapshot = {
                "dataset_id": run.dataset_id,
                "parameter": run.parameter,
                "rows": [row for row in run.result["rows"] if row["sample_id"] in selected],
            }
        review = Review(run_id=run_id, decision=body.decision.value, samples=samples, note=body.note,
                        reviewer=reviewer, snapshot=snapshot)
        db.add(review)
        record(db, reviewer, f"review_{body.decision.value}", run_id)
        try:
            db.flush()
        except IntegrityError as exc:
            raise HTTPException(409, "此计算单已有交接决定。") from exc
        return review_view(review)
