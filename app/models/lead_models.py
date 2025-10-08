"""Database models for lead management."""
from datetime import datetime, timezone
from typing import Optional
from sqlmodel import SQLModel, Field


class Lead(SQLModel, table=True):
    """Lead information captured from calls."""
    __tablename__ = "leads"
    
    id: Optional[int] = Field(default=None, primary_key=True)
    caller_name: str = Field(max_length=255)
    caller_number: str = Field(max_length=20, index=True)
    call_start_time: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    enquired_property: Optional[str] = Field(default="", max_length=500)
    requirements: Optional[str] = Field(default="", max_length=1000)
    site_visit_date: Optional[str] = Field(default="", max_length=100)
    follow_up_date: Optional[str] = Field(default="", max_length=100)
    special_notes: Optional[str] = Field(default="", max_length=2000)
    conversation_id: Optional[str] = Field(default="", max_length=255)
    call_sid: Optional[str] = Field(default="", max_length=255)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    updated_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class LeadCreate(SQLModel):
    """Model for creating a new lead from webhook data."""
    caller_name: str
    caller_number: str
    call_start_time: datetime
    enquired_property: Optional[str] = ""
    requirements: Optional[str] = ""
    site_visit_date: Optional[str] = ""
    follow_up_date: Optional[str] = ""
    special_notes: Optional[str] = ""
    conversation_id: Optional[str] = ""
    call_sid: Optional[str] = ""
