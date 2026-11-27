from datetime import datetime

from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from src.models.base import Base, new_id, utcnow


class Remeasurement(Base):
    """一片待验补样的补测读数存档，按波段记录采样时间，合并后只保留最新读数。"""
    __tablename__ = "remeasurements"
    __table_args__ = (UniqueConstraint("dataset_id", "sample_id", name="one_remeasure_per_sample"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    dataset_id: Mapped[str] = mapped_column(ForeignKey("datasets.id"), index=True)
    sample_id: Mapped[str] = mapped_column(String(120))
    readings: Mapped[dict] = mapped_column(JSON)
    author: Mapped[str] = mapped_column(String(160))
    created_at: Mapped[datetime] = mapped_column(default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(default=utcnow)
