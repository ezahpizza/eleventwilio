"""
Simple outbound call handler without authentication.
Makes basic outbound calls without custom parameters.
"""
import asyncio
import json
import logging
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import Response, JSONResponse
from pydantic import BaseModel
import websockets
from twilio.rest import Client as TwilioClient
from config import Config


logger = logging.getLogger(__name__)
app = FastAPI()


class OutboundCallRequest(BaseModel):
    number: str


# Initialize Twilio client
Config.validate_twilio_config()
twilio_client = TwilioClient(Config.TWILIO_ACCOUNT_SID, Config.TWILIO_AUTH_TOKEN)


@app.post("/outbound-call-simple")
async def initiate_simple_outbound_call(request_data: OutboundCallRequest, request: Request):
    """Initiate a simple outbound call."""
    try:
        base_url = Config.NGROK_URL or f"https://{request.headers.get('host')}"
        twiml_url = f"{base_url}/outbound-twiml-simple"
        
        call = twilio_client.calls.create(
            from_=Config.TWILIO_PHONE_NUMBER,
            to=request_data.number,
            url=twiml_url
        )
        
        return JSONResponse(content={
            "success": True,
            "callSid": call.sid
        })
    except Exception as e:
        logger.error(f"Error: {e}")
        return JSONResponse(status_code=500, content={"error": str(e)})


@app.api_route("/outbound-twiml-simple", methods=["GET", "POST"])
async def outbound_twiml_simple(request: Request):
    """Return TwiML for simple outbound calls."""
    base_url = Config.NGROK_URL or f"https://{request.headers.get('host')}"
    ws_url = base_url.replace("https://", "")
    
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="wss://{ws_url}/outbound-stream-simple" />
    </Connect>
</Response>"""
    
    return Response(content=twiml, media_type="text/xml")


@app.websocket("/outbound-stream-simple")
async def outbound_stream_simple(websocket: WebSocket):
    """WebSocket handler for simple outbound calls."""
    await websocket.accept()
    logger.info("[Server] Outbound call connected (simple)")
    
    Config.validate_elevenlabs_config()
    stream_sid = None
    elevenlabs_ws = None
    
    try:
        # Connect to ElevenLabs (unauthenticated)
        elevenlabs_url = f"wss://api.elevenlabs.io/v1/convai/conversation?agent_id={Config.ELEVENLABS_AGENT_ID}"
        elevenlabs_ws = await websockets.connect(elevenlabs_url)
        logger.info("[ElevenLabs] Connected")
        
        async def handle_elevenlabs():
            async for message in elevenlabs_ws:
                data = json.loads(message)
                
                if data.get("type") == "audio":
                    audio = data.get("audio_event", {}).get("audio_base_64")
                    if audio and stream_sid:
                        await websocket.send_text(json.dumps({
                            "event": "media",
                            "streamSid": stream_sid,
                            "media": {"payload": audio}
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
        logger.error(f"Error: {e}")
    finally:
        if elevenlabs_ws:
            await elevenlabs_ws.close()
        await websocket.close()
