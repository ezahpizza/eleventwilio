"""Outbound call handlers for Twilio-ElevenLabs integration."""
import asyncio
import json
import logging
from typing import Dict, Any, Optional
from urllib.parse import urlencode
from fastapi import WebSocket, WebSocketDisconnect, Request
from fastapi.responses import Response, JSONResponse
from pydantic import BaseModel
import websockets
import httpx
from twilio.rest import Client as TwilioClient
from config import Config
from elevenlabs_client import get_signed_url


logger = logging.getLogger(__name__)


class OutboundCallRequest(BaseModel):
    """Request model for initiating outbound calls."""
    number: str
    webhook: Optional[str] = ""
    externalId: Optional[str] = ""


def register_outbound_routes(app):
    """Register outbound call routes."""
    Config.validate_twilio_config()
    Config.validate_elevenlabs_config()
    
    # Initialize Twilio client
    twilio_client = TwilioClient(Config.TWILIO_ACCOUNT_SID, Config.TWILIO_AUTH_TOKEN)
    
    @app.post("/outbound-call")
    async def initiate_outbound_call(request_data: OutboundCallRequest, request: Request):
        """
        Initiate an outbound call using Twilio.
        
        Args:
            request_data: Call parameters including phone number and custom parameters
            request: FastAPI request object
            
        Returns:
            JSON response with call status
        """
        if not request_data.number:
            return JSONResponse(
                status_code=400,
                content={"error": "Phone number is required"}
            )
        
        try:
            # Build TwiML URL with parameters
            base_url = Config.NGROK_URL or f"https://{request.headers.get('host', 'localhost')}"
            twiml_url = f"{base_url}/outbound-call-twiml"
            
            # Add query parameters (only webhook and externalId)
            params = {
                "webhook": request_data.webhook or "",
                "id": request_data.externalId or ""
            }
            twiml_url_with_params = f"{twiml_url}?{urlencode(params)}"
            
            # Initiate the call with Twilio
            call = twilio_client.calls.create(
                from_=Config.TWILIO_PHONE_NUMBER,
                to=request_data.number,
                url=twiml_url_with_params
            )
            
            logger.info(f"[Twilio] Call initiated: {call.sid}")
            
            return JSONResponse(content={
                "success": True,
                "message": "Call initiated",
                "externalId": request_data.externalId,
                "callSid": call.sid
            })
        
        except Exception as e:
            logger.error(f"[Twilio] Error initiating outbound call: {e}")
            return JSONResponse(
                status_code=500,
                content={
                    "success": False,
                    "error": "Failed to initiate call"
                }
            )
    
    @app.post("/outbound-call-twiml", operation_id="outbound_call_twiml_post")
    @app.get("/outbound-call-twiml", operation_id="outbound_call_twiml_get")
    async def outbound_call_twiml(request: Request):
        """
        Return TwiML for outbound calls with custom parameters.
        
        Args:
            request: FastAPI request object with query parameters
            
        Returns:
            TwiML XML response
        """
        # Get query parameters
        query_params = dict(request.query_params)
        webhook = query_params.get("webhook", "")
        external_id = query_params.get("id", "")
        
        # Build base URL
        base_url = Config.NGROK_URL or f"https://{request.headers.get('host', 'localhost')}"
        ws_url = base_url.replace("https://", "").replace("http://", "")
        
        # Create TwiML with Stream parameters
        twiml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="wss://{ws_url}/outbound-media-stream">
            <Parameter name="webhook" value="{webhook}" />
            <Parameter name="id" value="{external_id}" />
        </Stream>
    </Connect>
</Response>"""
        
        return Response(content=twiml_response, media_type="text/xml")
    
    @app.websocket("/outbound-media-stream")
    async def outbound_media_stream_handler(websocket: WebSocket):
        """
        WebSocket handler for outbound call media streams.
        Connects Twilio audio to ElevenLabs with custom parameters.
        
        Args:
            websocket: WebSocket connection from Twilio
        """
        await websocket.accept()
        logger.info("[Server] Twilio connected to outbound media stream")
        
        # State variables
        stream_sid = None
        call_sid = None
        conversation_id = None
        elevenlabs_ws = None
        custom_parameters = None
        conversation_history = []
        
        try:
            # Connect to ElevenLabs immediately (before Twilio start event)
            try:
                signed_url = await get_signed_url()
                logger.info(f"[ElevenLabs] Connecting to: {signed_url[:50]}...")
                
                elevenlabs_ws = await asyncio.wait_for(
                    websockets.connect(
                        signed_url,
                        ping_interval=20,
                        ping_timeout=20,
                        close_timeout=10
                    ),
                    timeout=10.0
                )
                logger.info("[ElevenLabs] Connected to Conversational AI")
                logger.info("[ElevenLabs] Using agent default configuration (managed in console)")
            except asyncio.TimeoutError:
                logger.error("[ElevenLabs] Connection timeout - check API key and agent ID")
                await websocket.close()
                return
            except Exception as e:
                logger.error(f"[ElevenLabs] Connection failed: {e}")
                await websocket.close()
                return
            
            # Create tasks for bidirectional communication
            async def handle_elevenlabs_messages():
                """Handle messages from ElevenLabs and forward to Twilio."""
                nonlocal conversation_id
                
                try:
                    async for message in elevenlabs_ws:
                        try:
                            data = json.loads(message)
                            
                            # Handle ping/pong immediately
                            if data.get("type") == "ping":
                                event_id = data.get("ping_event", {}).get("event_id")
                                if event_id:
                                    pong_response = {
                                        "type": "pong",
                                        "event_id": event_id
                                    }
                                    await elevenlabs_ws.send(json.dumps(pong_response))
                                    continue
                            
                            await process_elevenlabs_outbound_message(
                                data, websocket, stream_sid, conversation_history
                            )
                            
                            # Track conversation ID
                            if data.get("type") == "conversation_initiation_metadata":
                                metadata = data.get("conversation_initiation_metadata_event", {})
                                if metadata.get("conversation_id"):
                                    conversation_id = metadata["conversation_id"]
                        
                        except json.JSONDecodeError as e:
                            logger.error(f"[ElevenLabs] JSON decode error: {e}")
                        except Exception as e:
                            logger.error(f"[ElevenLabs] Error processing message: {e}")
                
                except websockets.exceptions.ConnectionClosed:
                    logger.info("[ElevenLabs] Connection closed")
                    
                    # Send webhook notification
                    if custom_parameters and custom_parameters.get("webhook"):
                        await send_webhook(
                            custom_parameters["webhook"],
                            "call_ended",
                            {
                                "externalId": custom_parameters.get("id"),
                                "callSid": call_sid,
                                "conversationId": conversation_id,
                                "conversationHistory": conversation_history
                            }
                        )
                    
                    # Give Twilio time to flush audio
                    await asyncio.sleep(2)
                    try:
                        await websocket.send_text(json.dumps({"event": "stop"}))
                        await websocket.close()
                    except:
                        pass
                
                except Exception as e:
                    logger.error(f"[ElevenLabs] Error: {e}")
                    if custom_parameters and custom_parameters.get("webhook"):
                        await send_webhook(
                            custom_parameters["webhook"],
                            "error",
                            {
                                "externalId": custom_parameters.get("id"),
                                "error": str(e),
                                "conversationHistory": conversation_history
                            }
                        )
            
            async def handle_twilio_messages():
                """Handle messages from Twilio and forward to ElevenLabs."""
                nonlocal stream_sid, call_sid, custom_parameters, elevenlabs_ws
                
                try:
                    while True:
                        message = await websocket.receive_text()
                        data = json.loads(message)
                        
                        event = data.get("event")
                        
                        if event == "start":
                            stream_sid = data["start"]["streamSid"]
                            call_sid = data["start"]["callSid"]
                            custom_parameters = data["start"].get("customParameters", {})
                            
                            logger.info(f"[Twilio] Stream started - StreamSid: {stream_sid}, CallSid: {call_sid}")
                            logger.info(f"[Twilio] Custom parameters: {custom_parameters}")
                            
                            # Start handling ElevenLabs messages now that we have stream info
                            asyncio.create_task(handle_elevenlabs_messages())
                        
                        elif event == "media":
                            if elevenlabs_ws:
                                try:
                                    # Forward audio to ElevenLabs
                                    audio_payload = data["media"]["payload"]
                                    audio_message = {
                                        "user_audio_chunk": audio_payload
                                    }
                                    await elevenlabs_ws.send(json.dumps(audio_message))
                                    logger.debug(f"[Twilio->ElevenLabs] Sent audio chunk (length: {len(audio_payload)})")
                                except Exception as e:
                                    logger.error(f"[ElevenLabs] Failed to send audio: {e}")
                        
                        elif event == "stop":
                            logger.info(f"[Twilio] Stream {stream_sid} ended")
                            if elevenlabs_ws:
                                try:
                                    await elevenlabs_ws.close()
                                except:
                                    pass
                            break
                        
                        else:
                            logger.debug(f"[Twilio] Unhandled event: {event}")
                
                except WebSocketDisconnect:
                    logger.info("[Twilio] Client disconnected")
                except Exception as e:
                    logger.error(f"[Twilio] Error: {e}")
            
            # Start with Twilio message handler
            await handle_twilio_messages()
        
        except Exception as e:
            logger.error(f"[Server] Error in outbound media stream: {e}")
        
        finally:
            # Cleanup
            if elevenlabs_ws:
                try:
                    await elevenlabs_ws.close()
                except:
                    pass
            try:
                await websocket.close()
            except:
                pass
            logger.info("[Server] Outbound connections closed")
    
    @app.post("/webhook")
    async def webhook_handler(request: Request):
        """
        Receive webhook events from the application.
        
        Args:
            request: FastAPI request with webhook data
            
        Returns:
            JSON response confirming receipt
        """
        try:
            event_data = await request.json()
            logger.info(f"[Webhook] Received event: {event_data}")
            return JSONResponse(content={"success": True})
        except Exception as e:
            logger.error(f"[Webhook] Error processing event: {e}")
            return JSONResponse(
                status_code=500,
                content={"success": False, "error": str(e)}
            )


async def process_elevenlabs_outbound_message(
    message: Dict[str, Any],
    websocket: WebSocket,
    stream_sid: str,
    conversation_history: list
):
    """
    Process messages from ElevenLabs for outbound calls.
    
    Args:
        message: Message from ElevenLabs
        websocket: WebSocket connection to Twilio
        stream_sid: Twilio stream SID
        conversation_history: List to track conversation
    """
    msg_type = message.get("type")
    
    if msg_type == "conversation_initiation_metadata":
        logger.info("[ElevenLabs] Received initiation metadata")
    
    elif msg_type == "audio":
        # Handle different audio formats
        audio_base64 = None
        if message.get("audio", {}).get("chunk"):
            audio_base64 = message["audio"]["chunk"]
            logger.debug(f"[ElevenLabs] Received audio chunk (length: {len(audio_base64)})")
        elif message.get("audio_event", {}).get("audio_base_64"):
            audio_base64 = message["audio_event"]["audio_base_64"]
            logger.debug(f"[ElevenLabs] Received audio_base_64 (length: {len(audio_base64)})")
        
        if audio_base64 and stream_sid:
            audio_data = {
                "event": "media",
                "streamSid": stream_sid,
                "media": {
                    "payload": audio_base64
                }
            }
            await websocket.send_text(json.dumps(audio_data))
    
    elif msg_type == "interruption":
        if stream_sid:
            clear_message = {
                "event": "clear",
                "streamSid": stream_sid
            }
            await websocket.send_text(json.dumps(clear_message))
    
    elif msg_type == "ping":
        event_id = message.get("ping_event", {}).get("event_id")
        if event_id:
            # Pong is handled in the WebSocket connection context
            pass
    
    elif msg_type == "user_transcript":
        user_text = message.get("user_transcription_event", {}).get("user_transcript", "")
        conversation_history.append({
            "role": "Cliente",
            "text": user_text
        })
        logger.info(f"[User] {user_text}")
    
    elif msg_type == "agent_response":
        agent_text = message.get("agent_response_event", {}).get("agent_response", "")
        conversation_history.append({
            "role": "Atendente",
            "text": agent_text
        })
        logger.info(f"[Agent] {agent_text}")
    
    else:
        logger.debug(f"[ElevenLabs] Unhandled message type: {msg_type}")


async def send_webhook(webhook_url: str, event: str, data: Dict[str, Any]):
    """
    Send webhook notification to external URL.
    
    Args:
        webhook_url: URL to send webhook to
        event: Event type
        data: Event data
    """
    if not webhook_url:
        return
    
    try:
        async with httpx.AsyncClient() as client:
            payload = {"event": event, **data}
            response = await client.post(
                webhook_url,
                json=payload,
                headers={"Content-Type": "application/json"}
            )
            
            if response.status_code == 200:
                logger.info(f"[Webhook] Sent event: {event}")
            else:
                logger.error(f"[Webhook] Failed to send webhook: {response.status_code}")
    
    except Exception as e:
        logger.error(f"[Webhook] Error sending webhook: {e}")
