# app/schemas/report.py
"""Schemas for the calculation usage report (GET /reports/summary)."""
from datetime import datetime
from typing import Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class RecentCalculation(BaseModel):
    id: UUID
    type: str
    inputs: List[float]
    result: Optional[float]
    created_at: datetime


class CalculationSummary(BaseModel):
    total_calculations: int = Field(..., description="Number of calculations the user has saved")
    counts_by_type: Dict[str, int] = Field(..., description="How many calculations of each type")
    most_used_type: Optional[str] = Field(None, description="Most frequent operation (ties: alphabetical)")
    average_operands: Optional[float] = Field(None, description="Average number of inputs per calculation")
    average_operand_value: Optional[float] = Field(None, description="Mean of every input value used")
    average_result: Optional[float] = Field(None, description="Mean result")
    min_result: Optional[float] = None
    max_result: Optional[float] = None
    first_calculation_at: Optional[datetime] = None
    last_calculation_at: Optional[datetime] = None
    recent: List[RecentCalculation] = Field(default_factory=list, description="Up to 5 most recent calculations")
