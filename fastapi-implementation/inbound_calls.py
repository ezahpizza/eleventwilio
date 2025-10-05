"""Inbound call handlers for Twilio-ElevenLabs integration."""
import asyncio
import base64
import json
import logging
from typing import Dict, Any
from fastapi import WebSocket, WebSocketDisconnect, Request
from fastapi.responses import Response
import websockets
from config import Config
from elevenlabs_client import get_signed_url


logger = logging.getLogger(__name__)


def register_inbound_routes(app):
    """Register inbound call routes."""
    Config.validate_elevenlabs_config()
    
    @app.post("/incoming-call-eleven", operation_id="incoming_call_eleven_post")
    @app.get("/incoming-call-eleven", operation_id="incoming_call_eleven_get")
    async def incoming_call_eleven(request: Request):
        """
        Handle incoming calls from Twilio and return TwiML to connect to WebSocket.
        
        Args:
            request: FastAPI request object
            
        Returns:
            TwiML XML response
        """
        host = request.headers.get("host", "localhost")
        
        twiml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="wss://{host}/media-stream" />
    </Connect>
</Response>"""
        
        return Response(content=twiml_response, media_type="text/xml")
    
    @app.websocket("/media-stream")
    async def media_stream_handler(websocket: WebSocket):
        """
        WebSocket handler for Twilio media streams.
        Connects Twilio audio to ElevenLabs Conversational AI.
        
        Args:
            websocket: WebSocket connection from Twilio
        """
        await websocket.accept()
        logger.info("[Server] Twilio connected to media stream")
        
        stream_sid = None
        elevenlabs_ws = None
        
        try:
            # Get authenticated WebSocket URL
            signed_url = await get_signed_url()
            
            # Connect to ElevenLabs
            elevenlabs_ws = await websockets.connect(signed_url)
            logger.info("[ElevenLabs] Connected to Conversational AI")
            
            # Create tasks for bidirectional communication
            async def handle_elevenlabs_messages():
                """Handle messages from ElevenLabs and forward to Twilio."""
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
                            
                            await process_elevenlabs_message(data, websocket, stream_sid)
                        except json.JSONDecodeError as e:
                            logger.error(f"[ElevenLabs] JSON decode error: {e}")
                        except Exception as e:
                            logger.error(f"[ElevenLabs] Error processing message: {e}")
                except websockets.exceptions.ConnectionClosed:
                    logger.info("[ElevenLabs] Connection closed")
                except Exception as e:
                    logger.error(f"[ElevenLabs] Error: {e}")
            
            async def handle_twilio_messages():
                """Handle messages from Twilio and forward to ElevenLabs."""
                nonlocal stream_sid
                try:
                    while True:
                        message = await websocket.receive_text()
                        data = json.loads(message)
                        
                        event = data.get("event")
                        
                        if event == "start":
                            stream_sid = data["start"]["streamSid"]
                            logger.info(f"[Twilio] Stream started with ID: {stream_sid}")
                        
                        elif event == "media":
                            if elevenlabs_ws:
                                try:
                                    # Forward audio to ElevenLabs
                                    audio_payload = data["media"]["payload"]
                                    audio_message = {
                                        "user_audio_chunk": audio_payload
                                    }
                                    await elevenlabs_ws.send(json.dumps(audio_message))
                                except Exception as e:
                                    logger.error(f"[ElevenLabs] Failed to send audio: {e}")
                        
                        elif event == "stop":
                            logger.info("[Twilio] Stream stopped")
                            break
                        
                        else:
                            logger.debug(f"[Twilio] Unhandled event: {event}")
                
                except WebSocketDisconnect:
                    logger.info("[Twilio] Client disconnected")
                except Exception as e:
                    logger.error(f"[Twilio] Error: {e}")
            
            # Run both handlers concurrently
            await asyncio.gather(
                handle_elevenlabs_messages(),
                handle_twilio_messages(),
                return_exceptions=True
            )
        
        except Exception as e:
            logger.error(f"[Server] Error initializing conversation: {e}")
        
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
            logger.info("[Server] Connections closed")


async def process_elevenlabs_message(message: Dict[str, Any], websocket: WebSocket, stream_sid: str):
    """
    Process messages from ElevenLabs and forward appropriate data to Twilio.
    
    Args:
        message: Message from ElevenLabs
        websocket: WebSocket connection to Twilio
        stream_sid: Twilio stream SID
    """
    msg_type = message.get("type")
    
    if msg_type == "conversation_initiation_metadata":
        logger.info("[ElevenLabs] Received conversation initiation metadata")
    
    elif msg_type == "audio":
        # Forward audio to Twilio
        audio_base64 = message.get("audio_event", {}).get("audio_base_64")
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
        # Clear Twilio's audio buffer
        if stream_sid:
            clear_message = {
                "event": "clear",
                "streamSid": stream_sid
            }
            await websocket.send_text(json.dumps(clear_message))
    
    elif msg_type == "ping":
        # Respond to ping with pong
        event_id = message.get("ping_event", {}).get("event_id")
        if event_id:
            # This would be sent to ElevenLabs, but we handle it in the calling context
            pass
    
    else:
        logger.debug(f"[ElevenLabs] Unhandled message type: {msg_type}")
