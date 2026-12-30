import random
import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select

from app.core.audit import audit
from app.core.context import Ctx, Db, Member, require
from app.core.crud import Resource, describe, register, row_dict
from app.core.db import Session
from app.core.errors import conflict, invalid, not_found
from app.modules.academics.service import current_year, section_names
from app.modules.fees import service as fees
from app.modules.people.models import Enrolment, Student
from app.modules.transport.models import (
    Driver,
    Route,
    RouteStop,
    TransportAllocation,
    Vehicle,
    VehicleDocument,
    VehiclePosition,
    VehicleService,
)

router = APIRouter()
TAG = ["Transport"]
describe(Vehicle, lambda t: t.name + " (" + t.registration_no + ")", ("name", "registration_no"), "transport.read")
describe(Driver, lambda t: t.full_name, ("full_name",), "transport.read")
describe(Route, lambda t: t.name, ("name",), "transport.read")
describe(RouteStop, lambda t: t.name, ("name",), "transport.read")


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Allocate(Body):
    student_id: uuid.UUID
    route_id: uuid.UUID
    stop_id: uuid.UUID
    direction: Literal["both", "pickup", "drop"] = "both"
    starts_on: date | None = None


class Bill(Body):
    month: date
    due_on: date


@router.get("/transport/routes/overview", tags=TAG, dependencies=[require("transport.read")])
def overview(db: Db) -> list[dict[str, Any]]:
    year = current_year(db)
    riders = dict(db.execute(select(TransportAllocation.route_id, func.count()).where(TransportAllocation.academic_year_id == year.id, TransportAllocation.is_active).group_by(TransportAllocation.route_id)).tuples().all())
    per_stop = dict(db.execute(select(TransportAllocation.stop_id, func.count()).where(TransportAllocation.academic_year_id == year.id, TransportAllocation.is_active).group_by(TransportAllocation.stop_id)).tuples().all())
    vehicles, drivers = {v.id: v for v in db.scalars(select(Vehicle))}, {d.id: d for d in db.scalars(select(Driver))}
    stops: dict[uuid.UUID, list[dict[str, Any]]] = {}
    for stop in db.scalars(select(RouteStop).order_by(RouteStop.position)):
        stops.setdefault(stop.route_id, []).append(row_dict(stop) | {"students": per_stop.get(stop.id, 0)})
    positions = {p.vehicle_id: p for p in db.scalars(select(VehiclePosition))}
    result = []
    for route in db.scalars(select(Route).order_by(Route.name)):
        vehicle = vehicles.get(route.vehicle_id) if route.vehicle_id else None
        driver, attendant = (drivers.get(i) if i else None for i in (route.driver_id, route.attendant_id))
        result.append(row_dict(route) | {"vehicle": vehicle.name if vehicle else None, "registration_no": vehicle.registration_no if vehicle else None, "seats": vehicle.seats if vehicle else None, "students": riders.get(route.id, 0),
                                         "driver": driver.full_name if driver else None, "driver_phone": driver.phone if driver else None, "attendant": attendant.full_name if attendant else None, "stops": stops.get(route.id, []),
                                         "position": row_dict(positions[vehicle.id]) if vehicle and vehicle.id in positions else None})
    return result


@router.get("/transport/routes/{route_id}/students", tags=TAG, dependencies=[require("transport.read")])
def riders(route_id: uuid.UUID, db: Db) -> list[dict[str, Any]]:
    year, names = current_year(db), section_names(db)
    return [row_dict(a) | {"student": name, "stop": stop, "position": position, "section": names.get(section)} for a, name, stop, position, section in db.execute(
        select(TransportAllocation, Student.full_name, RouteStop.name, RouteStop.position, Enrolment.section_id).join(Student, Student.id == TransportAllocation.student_id).join(RouteStop, RouteStop.id == TransportAllocation.stop_id)
        .outerjoin(Enrolment, (Enrolment.student_id == Student.id) & (Enrolment.academic_year_id == year.id)).where(TransportAllocation.route_id == route_id, TransportAllocation.academic_year_id == year.id, TransportAllocation.is_active)
        .order_by(RouteStop.position, Student.full_name))]


@router.post("/transport/allocations", tags=TAG, status_code=201, dependencies=[require("transport.write")])
def allocate(body: Allocate, db: Db, ctx: Member) -> dict[str, Any]:
    """Gives a student a seat. The route is locked so the last seat can't be given twice."""
    year = current_year(db)
    route = db.scalars(select(Route).where(Route.id == body.route_id, Route.is_active).with_for_update()).first()
    stop, student = db.get(RouteStop, body.stop_id), db.get(Student, body.student_id)
    if route is None or stop is None or stop.route_id != route.id:
        raise invalid("Choose a stop on this route.", stop_id="Not on this route.")
    if student is None or student.status != "active":
        raise not_found("Student")
    existing = db.scalars(select(TransportAllocation).where(TransportAllocation.student_id == body.student_id, TransportAllocation.academic_year_id == year.id)).first()
    if route.vehicle_id:
        seats = db.get_one(Vehicle, route.vehicle_id).seats
        taken = db.scalar(select(func.count()).where(TransportAllocation.route_id == route.id, TransportAllocation.academic_year_id == year.id, TransportAllocation.is_active, TransportAllocation.student_id != body.student_id)) or 0
        if taken >= seats:
            raise conflict(f"All {seats} seats on this route are taken.", "route_full")
    row = existing or TransportAllocation(academic_year_id=year.id, student_id=body.student_id)
    row.route_id, row.stop_id, row.direction, row.starts_on, row.ends_on, row.is_active = route.id, stop.id, body.direction, body.starts_on or date.today(), None, True
    db.add(row)
    db.flush()
    audit(db, ctx, "transport.allocate", "transport_allocations", row.id, summary=f"{student.full_name} travels on {route.name} from {stop.name}")
    return row_dict(row)


@router.post("/transport/allocations/{allocation_id}/end", tags=TAG, status_code=204, dependencies=[require("transport.write")])
def end_allocation(allocation_id: uuid.UUID, db: Db, ctx: Member) -> None:
    row = db.get(TransportAllocation, allocation_id)
    if row is None or not row.is_active:
        raise not_found("Allocation")
    row.is_active, row.ends_on = False, date.today()
    audit(db, ctx, "transport.end", "transport_allocations", row.id, summary="Ended transport")


@router.post("/transport/bill", tags=TAG, dependencies=[require("fees.configure", "transport.write")])
def bill(body: Bill, db: Db, ctx: Member) -> dict[str, int]:
    """Invoices one month's transport for every rider. Running it twice adds nothing."""
    head, title, issued = fees.head_for(db, "transport", "Transport"), f"Transport, {body.month:%B %Y}", 0
    end = (body.month.replace(day=28) + timedelta(days=4)).replace(day=1)
    for student_id, amount in db.execute(select(TransportAllocation.student_id, RouteStop.monthly_fee_paise).join(RouteStop, RouteStop.id == TransportAllocation.stop_id).where(
            TransportAllocation.is_active, TransportAllocation.starts_on < end, TransportAllocation.academic_year_id == current_year(db).id)).all():
        if amount and fees.charge(db, ctx, student_id, head, title, amount, body.due_on):
            issued += 1
    audit(db, ctx, "transport.bill", "fee_invoices", summary=f"Issued {issued} invoices for {title}")
    return {"issued": issued}


@router.get("/transport/alerts", tags=TAG, dependencies=[require("transport.read")])
def alerts(db: Db) -> list[dict[str, Any]]:
    """Papers and services that are due within 30 days, or late."""
    soon, today = date.today() + timedelta(days=30), date.today()
    names = {v.id: v.name for v in db.scalars(select(Vehicle).where(Vehicle.status != "retired"))}
    rows = [{"what": f"{d.kind.capitalize()} of {names[d.vehicle_id]}", "on": d.expires_on} for d in db.scalars(select(VehicleDocument).where(VehicleDocument.expires_on <= soon)) if d.vehicle_id in names]
    rows += [{"what": f"Licence of {d.full_name}", "on": d.licence_expires_on} for d in db.scalars(select(Driver).where(Driver.is_active, Driver.licence_expires_on <= soon))]
    latest: dict[uuid.UUID, VehicleService] = {}
    for s in db.scalars(select(VehicleService).order_by(VehicleService.serviced_on)):
        latest[s.vehicle_id] = s
    rows += [{"what": f"Service of {names[v]}", "on": s.next_due_on} for v, s in latest.items() if v in names and s.next_due_on and s.next_due_on <= soon]
    return sorted(({**r, "late": r["on"] < today} for r in rows), key=lambda r: r["on"])


@router.post("/transport/positions/simulate", tags=TAG, dependencies=[require("transport.write")])
def simulate_positions(db: Db) -> dict[str, int]:
    """Local stand-in for a GPS provider. Every position it writes is marked as simulated."""
    count = 0
    for vehicle in db.scalars(select(Vehicle).where(Vehicle.status == "active", Vehicle.gps_device_id.is_not(None))):
        row = db.scalars(select(VehiclePosition).where(VehiclePosition.vehicle_id == vehicle.id)).first() or VehiclePosition(vehicle_id=vehicle.id)
        row.latitude, row.longitude = Decimal(str(round(18.52 + random.uniform(-0.05, 0.05), 6))), Decimal(str(round(73.85 + random.uniform(-0.05, 0.05), 6)))
        row.speed_kmh, row.reported_at, row.is_simulated = random.randint(0, 45), datetime.now(UTC), True
        db.add(row)
        count += 1
    return {"vehicles": count}


def _stop_delete(db: Session, ctx: Ctx, obj: RouteStop) -> None:
    if db.scalar(select(TransportAllocation.id).where(TransportAllocation.stop_id == obj.id, TransportAllocation.is_active).limit(1)):
        raise conflict("Students board at this stop. Move them first.")


R, W = "transport.read", "transport.write"
register(router, Resource("vehicles", Vehicle, "Vehicle", "/transport/vehicles", R, W, search=("name", "registration_no"), order="name", filters=("status",), columns=("name", "registration_no", "kind", "seats", "status")))
register(router, Resource("drivers", Driver, "Driver or attendant", "/transport/drivers", R, W, plural="Drivers and attendants", search=("full_name", "phone"), order="full_name", filters=("role",),
                          columns=("full_name", "role", "phone", "licence_no", "licence_expires_on", "is_active")))
register(router, Resource("routes", Route, "Route", "/transport/routes", R, W, search=("name",), order="name", columns=("name", "vehicle_id", "driver_id", "attendant_id", "is_active")))
register(router, Resource("route_stops", RouteStop, "Stop", "/transport/stops", R, W, search=("name",), order="position", before_delete=_stop_delete, columns=("route_id", "position", "name", "pickup_at", "drop_at", "monthly_fee_paise")))
register(router, Resource("vehicle_documents", VehicleDocument, "Vehicle document", "/transport/documents", R, W, order="expires_on", filters=("kind",), columns=("vehicle_id", "kind", "number", "expires_on")))
register(router, Resource("vehicle_services", VehicleService, "Vehicle service", "/transport/services", R, W, order="-serviced_on", filters=("kind",), columns=("vehicle_id", "serviced_on", "kind", "cost_paise", "next_due_on")))
