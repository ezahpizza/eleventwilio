"""Data models for the application."""
from .call_models import OutboundCallRequest
from .lead_models import Lead, LeadCreate

__all__ = ["OutboundCallRequest", "Lead", "LeadCreate"]
