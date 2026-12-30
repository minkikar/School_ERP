import uuid
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Boolean, Date, Index, Integer, Numeric, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.model import TenantEntity, choice, fk, moment, money, string

Days = Numeric(5, 1)


class LeaveType(TenantEntity):
    __tablename__ = "leave_types"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)

    code: Mapped[str] = string(10)
    name: Mapped[str] = string(60)
    days_per_year: Mapped[Decimal] = mapped_column(Days, default=Decimal(12))
    is_paid: Mapped[bool] = mapped_column(Boolean, default=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class LeaveRequest(TenantEntity):
    __tablename__ = "leave_requests"

    employee_id: Mapped[uuid.UUID] = fk("employees", ondelete="CASCADE")
    leave_type_id: Mapped[uuid.UUID] = fk("leave_types")
    from_date: Mapped[date] = mapped_column(Date, index=True)
    to_date: Mapped[date] = mapped_column(Date)
    is_half_day: Mapped[bool] = mapped_column(Boolean, default=False)
    days: Mapped[Decimal] = mapped_column(Days, default=Decimal(1))
    reason: Mapped[str] = string(400)
    status: Mapped[str] = choice("pending", "approved", "rejected", "cancelled", default="pending", index=True)
    decided_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    decided_at: Mapped[datetime | None] = moment()
    decision_note: Mapped[str] = string(300, default="")


class SalaryComponent(TenantEntity):
    """Statutory deductions are set up by the school with its own rates. Satrika does not claim to know
    the current PF, ESI or professional-tax rules."""

    __tablename__ = "salary_components"
    __table_args__ = (UniqueConstraint("tenant_id", "code"),)

    code: Mapped[str] = string(20)
    name: Mapped[str] = string(80)
    kind: Mapped[str] = choice("earning", "deduction", default="earning")
    method: Mapped[str] = choice("fixed", "percent_of_basic", "percent_of_gross", default="fixed")
    is_basic: Mapped[bool] = mapped_column(Boolean, default=False)
    # Reduced in proportion when an employee has unpaid days.
    is_prorated: Mapped[bool] = mapped_column(Boolean, default=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class SalaryStructure(TenantEntity):
    __tablename__ = "salary_structures"
    __table_args__ = (Index("ix_salary_structures_effective", "employee_id", "effective_from"),)

    employee_id: Mapped[uuid.UUID] = fk("employees", ondelete="CASCADE")
    effective_from: Mapped[date] = mapped_column(Date)
    note: Mapped[str] = string(200, default="")


class SalaryLine(TenantEntity):
    __tablename__ = "salary_lines"
    __table_args__ = (UniqueConstraint("structure_id", "component_id"),)

    structure_id: Mapped[uuid.UUID] = fk("salary_structures", ondelete="CASCADE")
    component_id: Mapped[uuid.UUID] = fk("salary_components")
    amount_paise: Mapped[int] = money()
    percent: Mapped[Decimal] = mapped_column(Numeric(6, 3), default=Decimal(0))


class PayrollRun(TenantEntity):
    __tablename__ = "payroll_runs"
    __table_args__ = (UniqueConstraint("tenant_id", "month"),)

    month: Mapped[date] = mapped_column(Date)  # first day of the month
    status: Mapped[str] = choice("draft", "approved", "paid", default="draft")
    gross_paise: Mapped[int] = money()
    deduction_paise: Mapped[int] = money()
    net_paise: Mapped[int] = money()
    processed_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    approved_by: Mapped[uuid.UUID | None] = fk("users", null=True)
    approved_at: Mapped[datetime | None] = moment()
    paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)


class Payslip(TenantEntity):
    __tablename__ = "payslips"
    __table_args__ = (UniqueConstraint("run_id", "employee_id"),)

    run_id: Mapped[uuid.UUID] = fk("payroll_runs", ondelete="CASCADE")
    employee_id: Mapped[uuid.UUID] = fk("employees")
    days_in_month: Mapped[int] = mapped_column(Integer)
    unpaid_days: Mapped[Decimal] = mapped_column(Days, default=Decimal(0))
    gross_paise: Mapped[int] = money()
    deduction_paise: Mapped[int] = money()
    net_paise: Mapped[int] = money()


class PayslipLine(TenantEntity):
    __tablename__ = "payslip_lines"

    payslip_id: Mapped[uuid.UUID] = fk("payslips", ondelete="CASCADE")
    name: Mapped[str] = string(80)
    kind: Mapped[str] = choice("earning", "deduction")
    amount_paise: Mapped[int] = money()
    position: Mapped[int] = mapped_column(Integer, default=0)
