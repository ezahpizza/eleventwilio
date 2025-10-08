"""Webhook handlers for ElevenLabs integration."""
import json
import logging
from datetime import datetime, timezone
from typing import Dict, Any
from fastapi import Request, HTTPException, Depends
from fastapi.responses import JSONResponse
from sqlmodel import Session

from config import Config
from database import get_session
from models.lead_models import LeadCreate
from services.lead_service import LeadService
from utils.webhook_security import verify_hmac_signature

logger = logging.getLogger(__name__)


def register_webhook_routes(app):
    """Register webhook routes."""
    
    @app.post("/elevenlabs-webhook")
    async def elevenlabs_webhook_handler(
        request: Request,
        session: Session = Depends(get_session)
    ):
        """
        Handle webhooks from ElevenLabs with HMAC signature verification.
        Saves lead information to the database.
        
        Args:
            request: FastAPI request object
            session: Database session
            
        Returns:
            JSON response confirming receipt
        """
        try:
            # Get raw body for signature verification
            body = await request.body()
            
            # Verify HMAC signature if secret is configured
            if Config.ELEVENLABS_WEBHOOK_SECRET:
                signature = request.headers.get("ElevenLabs-Signature", "")
                
                if not signature:
                    logger.warning("[Webhook] Missing ElevenLabs-Signature header")
                    raise HTTPException(status_code=401, detail="Missing signature")
                
                is_valid = verify_hmac_signature(
                    body,
                    signature,
                    Config.ELEVENLABS_WEBHOOK_SECRET
                )
                
                if not is_valid:
                    logger.error("[Webhook] Invalid signature")
                    raise HTTPException(status_code=401, detail="Invalid signature")
                
                logger.info("[Webhook] Signature verified successfully")
            else:
                logger.warning("[Webhook] No webhook secret configured - skipping signature verification")
            
            # Parse webhook data
            try:
                data = json.loads(body)
            except json.JSONDecodeError as e:
                logger.error(f"[Webhook] Invalid JSON: {e}")
                raise HTTPException(status_code=400, detail="Invalid JSON")
            
            logger.info(f"[Webhook] Received event type: {data.get('type', 'unknown')}")
            
            # Process conversation end event
            if data.get("type") == "conversation.end":
                await process_conversation_end(data, session)
            else:
                logger.info(f"[Webhook] Unhandled event type: {data.get('type')}")
            
            return JSONResponse(content={"success": True, "message": "Webhook received"})
        
        except HTTPException:
            raise
        except Exception as e:
            logger.error(f"[Webhook] Error processing webhook: {e}")
            raise HTTPException(status_code=500, detail="Internal server error")


async def process_conversation_end(data: Dict[str, Any], session: Session):
    """
    Process conversation end event and save lead data.
    
    Args:
        data: Webhook payload
        session: Database session
    """
    try:
        # Extract conversation data
        conversation = data.get("conversation", {})
        conversation_id = conversation.get("conversation_id", "")
        
        # Extract metadata
        metadata = conversation.get("metadata", {})
        call_sid = metadata.get("call_sid", "")
        
        # Extract transcript
        transcript = conversation.get("transcript", [])
        
        # Extract analysis (if available)
        analysis = conversation.get("analysis", {})
        
        # Parse caller information from transcript or metadata
        caller_name = extract_caller_name(transcript, analysis)
        caller_number = metadata.get("caller_number", "")
        
        # Parse call start time
        call_start_time_str = conversation.get("start_time_utc", "")
        try:
            call_start_time = datetime.fromisoformat(call_start_time_str.replace('Z', '+00:00'))
        except:
            call_start_time = datetime.now(timezone.utc)
        
        # Extract lead information from analysis/transcript
        enquired_property = extract_field(analysis, transcript, "property")
        requirements = extract_field(analysis, transcript, "requirements")
        site_visit_date = extract_field(analysis, transcript, "site_visit")
        follow_up_date = extract_field(analysis, transcript, "follow_up")
        special_notes = extract_special_notes(transcript, analysis)
        
        # Create lead
        lead_data = LeadCreate(
            caller_name=caller_name,
            caller_number=caller_number,
            call_start_time=call_start_time,
            enquired_property=enquired_property,
            requirements=requirements,
            site_visit_date=site_visit_date,
            follow_up_date=follow_up_date,
            special_notes=special_notes,
            conversation_id=conversation_id,
            call_sid=call_sid
        )
        
        lead = await LeadService.create_lead(session, lead_data)
        logger.info(f"[Webhook] Lead created: ID={lead.id}, Name={lead.caller_name}")
    
    except Exception as e:
        logger.error(f"[Webhook] Error processing conversation end: {e}")
        raise


def extract_caller_name(transcript: list, analysis: dict) -> str:
    """
    Extract caller name from transcript or analysis.
    
    Args:
        transcript: Conversation transcript
        analysis: Conversation analysis
        
    Returns:
        Caller name or "Unknown"
    """
    # Try to get from analysis first
    if analysis and "caller_name" in analysis:
        return analysis["caller_name"]
    
    # Try to extract from transcript
    # Look for patterns like "मेरा नाम [name] है" or introduction patterns
    for entry in transcript:
        role = entry.get("role", "")
        text = entry.get("text", "")
        
        if role == "user":
            # Simple pattern matching - can be enhanced
            if "नाम" in text or "name" in text.lower():
                # Extract name (this is simplified)
                words = text.split()
                for i, word in enumerate(words):
                    if word in ["नाम", "name"] and i + 1 < len(words):
                        return words[i + 1]
    
    return "Unknown"


def extract_field(analysis: dict, transcript: list, field_type: str) -> str:
    """
    Extract specific field from analysis or transcript.
    
    Args:
        analysis: Conversation analysis
        transcript: Conversation transcript
        field_type: Type of field to extract
        
    Returns:
        Extracted field value or empty string
    """
    # Try analysis first
    if analysis and field_type in analysis:
        return str(analysis[field_type])
    
    # Fallback to empty string
    return ""


def extract_special_notes(transcript: list, analysis: dict) -> str:
    """
    Extract special notes from conversation.
    
    Args:
        transcript: Conversation transcript
        analysis: Conversation analysis
        
    Returns:
        Special notes string
    """
    notes = []
    
    # Add analysis summary if available
    if analysis and "summary" in analysis:
        notes.append(f"Summary: {analysis['summary']}")
    
    # Add transcript summary (last few user messages)
    user_messages = [
        entry.get("text", "")
        for entry in transcript
        if entry.get("role") == "user"
    ]
    
    if user_messages:
        notes.append(f"Key points: {' | '.join(user_messages[-3:])}")
    
    return " ".join(notes) if notes else ""
