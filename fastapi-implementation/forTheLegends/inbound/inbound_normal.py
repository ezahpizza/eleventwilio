"""
Simple inbound call handler without authentication.
Connects directly to ElevenLabs using the public agent URL.
"""
import asyncio
import json
import logging
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import Response
import websockets
from config import Config


logger = logging.getLogger(__name__)
app = FastAPI()


@app.api_route("/incoming-call", methods=["GET", "POST"])
async def incoming_call(request: Request):
    """Handle incoming calls and return TwiML."""
    host = request.headers.get("host", "localhost")
    
    twiml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="wss://{host}/media-stream-unauthenticated" />
    </Connect>
</Response>"""
    
    return Response(content=twiml_response, media_type="text/xml")


@app.websocket("/media-stream-unauthenticated")
async def media_stream_unauthenticated(websocket: WebSocket):
    """
    WebSocket handler for unauthenticated calls.
    Uses direct agent connection without custom parameters.
    """
    await websocket.accept()
    logger.info("[Server] Twilio connected (unauthenticated)")
    
    Config.validate_elevenlabs_config()
    
    stream_sid = None
    elevenlabs_ws = None
    
    try:
        # Connect directly to ElevenLabs agent (unauthenticated)
        elevenlabs_url = f"wss://api.elevenlabs.io/v1/convai/conversation?agent_id={Config.ELEVENLABS_AGENT_ID}"
        elevenlabs_ws = await websockets.connect(elevenlabs_url)
        logger.info("[ElevenLabs] Connected")
        
        async def handle_elevenlabs():
            async for message in elevenlabs_ws:
                data = json.loads(message)
                msg_type = data.get("type")
                
                if msg_type == "audio":
                    audio = data.get("audio_event", {}).get("audio_base_64")
                    if audio and stream_sid:
                        await websocket.send_text(json.dumps({
                            "event": "media",
                            "streamSid": stream_sid,
                            "media": {"payload": audio}
                        }))
                
                elif msg_type == "interruption":
                    if stream_sid:
                        await websocket.send_text(json.dumps({
                            "event": "clear",
                            "streamSid": stream_sid
                        }))
        
        async def handle_twilio():
            nonlocal stream_sid
            while True:
                message = await websocket.receive_text()
                data = json.loads(message)
                
                if data["event"] == "start":
                    stream_sid = data["start"]["streamSid"]
                    logger.info(f"[Twilio] Stream started: {stream_sid}")
                
                elif data["event"] == "media":
                    if elevenlabs_ws:
                        await elevenlabs_ws.send(json.dumps({
                            "user_audio_chunk": data["media"]["payload"]
                        }))
                
                elif data["event"] == "stop":
                    break
        
        await asyncio.gather(handle_elevenlabs(), handle_twilio())
    
    except Exception as e:
        logger.error(f"[Error] {e}")
    finally:
        if elevenlabs_ws:
            await elevenlabs_ws.close()
        await websocket.close()
