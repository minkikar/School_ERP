import datetime as dt
import uuid
from decimal import Decimal

from sqlalchemy import Boolean, Date, Integer, Numeric, Time, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, moment, money, string


class Vehicle(TenantEntity):
    __tablename__ = "vehicles"
    __table_args__ = (UniqueConstraint("tenant_id", "registration_no"),)

    registration_no: Mapped[str] = string(20, label="Registration number")
    name: Mapped[str] = string(60, label="Bus name or number")
    kind: Mapped[str] = choice("bus", "van", "car", default="bus")
    seats: Mapped[int] = mapped_column(Integer, default=40)
    model: Mapped[str] = string(80, default="")
    status: Mapped[str] = choice("active", "maintenance", "retired", default="active")
    gps_device_id: Mapped[str | None] = string(60, null=True, label="GPS device ID")


class Driver(TenantEntity):
    __tablename__ = "drivers"

    full_name: Mapped[str] = string(120)
    phone: Mapped[str] = string(20, kind="phone")
    role: Mapped[str] = choice("driver", "attendant", default="driver")
    licence_no: Mapped[str] = string(40, default="", label="Licence number")
    licence_expires_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    police_verified_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    employee_id: Mapped[uuid.UUID | None] = fk("employees", null=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class Route(TenantEntity):
    __tablename__ = "routes"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    name: Mapped[str] = string(80)
    vehicle_id: Mapped[uuid.UUID | None] = fk("vehicles", null=True)
    driver_id: Mapped[uuid.UUID | None] = fk("drivers", null=True)
    attendant_id: Mapped[uuid.UUID | None] = fk("drivers", null=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class RouteStop(TenantEntity):
    __tablename__ = "route_stops"
    __table_args__ = (UniqueConstraint("route_id", "name"),)

    route_id: Mapped[uuid.UUID] = fk("routes", ondelete="CASCADE")
    name: Mapped[str] = string(120)
    position: Mapped[int] = mapped_column(Integer, default=0)
    pickup_at: Mapped[dt.time | None] = mapped_column(Time, nullable=True)
    drop_at: Mapped[dt.time | None] = mapped_column(Time, nullable=True)
    monthly_fee_paise: Mapped[int] = money(label="Monthly fee")


class TransportAllocation(TenantEntity):
    __tablename__ = "transport_allocations"
    __table_args__ = (UniqueConstraint("academic_year_id", "student_id"),)

    academic_year_id: Mapped[uuid.UUID] = fk("academic_years")
    student_id: Mapped[uuid.UUID] = fk("students", ondelete="CASCADE")
    route_id: Mapped[uuid.UUID] = fk("routes")
    stop_id: Mapped[uuid.UUID] = fk("route_stops")
    direction: Mapped[str] = choice("both", "pickup", "drop", default="both")
    starts_on: Mapped[dt.date] = mapped_column(Date)
    ends_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class VehicleDocument(TenantEntity):
    __tablename__ = "vehicle_documents"

    vehicle_id: Mapped[uuid.UUID] = fk("vehicles", ondelete="CASCADE")
    kind: Mapped[str] = choice("registration", "insurance", "fitness", "permit", "pollution", "tax", default="insurance")
    number: Mapped[str] = string(60, default="")
    expires_on: Mapped[dt.date] = mapped_column(Date, index=True)


class VehicleService(TenantEntity):
    __tablename__ = "vehicle_services"

    vehicle_id: Mapped[uuid.UUID] = fk("vehicles", ondelete="CASCADE")
    serviced_on: Mapped[dt.date] = mapped_column(Date)
    kind: Mapped[str] = choice("routine", "repair", "breakdown", "tyres", "fuel", default="routine")
    odometer_km: Mapped[int] = mapped_column(Integer, default=0, info={"label": "Odometer (km)"})
    cost_paise: Mapped[int] = money(label="Cost")
    details: Mapped[str] = string(300, default="")
    next_due_on: Mapped[dt.date | None] = mapped_column(Date, nullable=True)


class VehiclePosition(TenantEntity):
    """Latest known position. Filled by a GPS adapter; the local one is a simulator."""

    __tablename__ = "vehicle_positions"
    __table_args__ = (UniqueConstraint("vehicle_id"),)

    vehicle_id: Mapped[uuid.UUID] = fk("vehicles", ondelete="CASCADE")
    latitude: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    longitude: Mapped[Decimal] = mapped_column(Numeric(9, 6))
    speed_kmh: Mapped[int] = mapped_column(Integer, default=0)
    reported_at: Mapped[dt.datetime] = moment(null=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, default=True)
