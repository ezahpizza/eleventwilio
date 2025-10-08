"""Service for managing leads."""
import logging
from typing import Optional
from datetime import datetime, timezone
from sqlmodel import Session, select
from models.lead_models import Lead, LeadCreate

logger = logging.getLogger(__name__)


class LeadService:
    """Service for lead management operations."""
    
    @staticmethod
    async def create_lead(session: Session, lead_data: LeadCreate) -> Lead:
        """
        Create a new lead in the database.
        
        Args:
            session: Database session
            lead_data: Lead data to create
            
        Returns:
            Created lead
        """
        try:
            lead = Lead(**lead_data.model_dump())
            session.add(lead)
            session.commit()
            session.refresh(lead)
            logger.info(f"[LeadService] Created lead: {lead.caller_name} ({lead.caller_number})")
            return lead
        except Exception as e:
            session.rollback()
            logger.error(f"[LeadService] Error creating lead: {e}")
            raise
    
    @staticmethod
    async def get_lead_by_call_sid(session: Session, call_sid: str) -> Optional[Lead]:
        """
        Get a lead by Twilio call SID.
        
        Args:
            session: Database session
            call_sid: Twilio call SID
            
        Returns:
            Lead if found, None otherwise
        """
        try:
            statement = select(Lead).where(Lead.call_sid == call_sid)
            lead = session.exec(statement).first()
            return lead
        except Exception as e:
            logger.error(f"[LeadService] Error getting lead: {e}")
            return None
    
    @staticmethod
    async def update_lead(session: Session, lead_id: int, **kwargs) -> Optional[Lead]:
        """
        Update a lead with new information.
        
        Args:
            session: Database session
            lead_id: Lead ID
            **kwargs: Fields to update
            
        Returns:
            Updated lead if found, None otherwise
        """
        try:
            statement = select(Lead).where(Lead.id == lead_id)
            lead = session.exec(statement).first()
            
            if not lead:
                return None
            
            for key, value in kwargs.items():
                if hasattr(lead, key):
                    setattr(lead, key, value)
            
            lead.updated_at = datetime.now(timezone.utc)
            session.add(lead)
            session.commit()
            session.refresh(lead)
            logger.info(f"[LeadService] Updated lead: {lead.id}")
            return lead
        except Exception as e:
            session.rollback()
            logger.error(f"[LeadService] Error updating lead: {e}")
            raise
