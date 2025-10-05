"""
Authenticated outbound call handler.
Makes outbound calls using signed URLs for secure connections.
"""
import asyncio
import json
import logging
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import Response, JSONResponse
from pydantic import BaseModel
import websockets
import httpx
from twilio.rest import Client as TwilioClient
from config import Config


logger = logging.getLogger(__name__)
app = FastAPI()


class OutboundCallRequest(BaseModel):
    number: str


async def get_signed_url() -> str:
    """Get authenticated signed URL from ElevenLabs."""
    Config.validate_elevenlabs_config()
    
    url = f"https://api.elevenlabs.io/v1/convai/conversation/get_signed_url?agent_id={Config.ELEVENLABS_AGENT_ID}"
    headers = {"xi-api-key": Config.ELEVENLABS_API_KEY}
    
    async with httpx.AsyncClient() as client:
        response = await client.get(url, headers=headers)
        if response.status_code != 200:
            raise Exception(f"Failed to get signed URL: {response.status_code}")
        return response.json()["signed_url"]


# Initialize Twilio client
Config.validate_twilio_config()
twilio_client = TwilioClient(Config.TWILIO_ACCOUNT_SID, Config.TWILIO_AUTH_TOKEN)


@app.post("/outbound-call-authenticated")
async def initiate_authenticated_outbound_call(request_data: OutboundCallRequest, request: Request):
    """Initiate an authenticated outbound call."""
    try:
        base_url = Config.NGROK_URL or f"https://{request.headers.get('host')}"
        twiml_url = f"{base_url}/outbound-twiml-authenticated"
        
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


@app.api_route("/outbound-twiml-authenticated", methods=["GET", "POST"])
async def outbound_twiml_authenticated(request: Request):
    """Return TwiML for authenticated outbound calls."""
    base_url = Config.NGROK_URL or f"https://{request.headers.get('host')}"
    ws_url = base_url.replace("https://", "")
    
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="wss://{ws_url}/outbound-stream-authenticated" />
    </Connect>
</Response>"""
    
    return Response(content=twiml, media_type="text/xml")


@app.websocket("/outbound-stream-authenticated")
async def outbound_stream_authenticated(websocket: WebSocket):
    """WebSocket handler for authenticated outbound calls."""
    await websocket.accept()
    logger.info("[Server] Outbound call connected (authenticated)")
    
    stream_sid = None
    elevenlabs_ws = None
    
    try:
        # Get signed URL and connect
        signed_url = await get_signed_url()
        elevenlabs_ws = await websockets.connect(signed_url)
        logger.info("[ElevenLabs] Connected (authenticated)")
        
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
                
                elif msg_type == "ping":
                    event_id = data.get("ping_event", {}).get("event_id")
                    if event_id:
                        await elevenlabs_ws.send(json.dumps({
                            "type": "pong",
                            "event_id": event_id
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
