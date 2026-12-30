"""Imports every table so that the metadata is complete, then attaches the generated constraints."""

from importlib import import_module

from app.core.model import Base, finalize

MODEL_MODULES = (
    "identity", "tenancy", "platform", "academics", "people", "admissions", "attendance", "timetable", "fees",
    "exams", "hr", "library", "transport", "inventory", "hostel", "canteen", "front_office", "events", "welfare",
    "communication", "documents", "lms",
)

for _name in MODEL_MODULES:
    import_module(f"app.modules.{_name}.models")

finalize(Base.metadata)
metadata = Base.metadata
MODELS = {mapper.local_table.name: mapper.class_ for mapper in Base.registry.mappers}  # type: ignore[attr-defined]
