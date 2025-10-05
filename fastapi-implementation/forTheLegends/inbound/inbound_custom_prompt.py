"""
Authenticated inbound call handler with custom prompt support.
Allows passing custom parameters to personalize the conversation.
"""
import asyncio
import json
import logging
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request
from fastapi.responses import Response
import websockets
import httpx
from config import Config


logger = logging.getLogger(__name__)
app = FastAPI()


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


@app.api_route("/incoming-call-custom", methods=["GET", "POST"])
async def incoming_call_custom(request: Request):
    """
    Handle incoming calls with custom parameters support.
    Accepts query parameters like ?prompt=xxx&firstMessage=xxx
    """
    host = request.headers.get("host", "localhost")
    query_params = dict(request.query_params)
    
    # Extract custom parameters from query string
    prompt = query_params.get("prompt", "")
    first_message = query_params.get("firstMessage", "")
    
    twiml_response = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="wss://{host}/media-stream-custom">
            <Parameter name="prompt" value="{prompt}" />
            <Parameter name="firstMessage" value="{first_message}" />
        </Stream>
    </Connect>
</Response>"""
    
    return Response(content=twiml_response, media_type="text/xml")


@app.websocket("/media-stream-custom")
async def media_stream_custom(websocket: WebSocket):
    """
    WebSocket handler for authenticated calls with custom parameters.
    Supports custom prompts and first messages.
    """
    await websocket.accept()
    logger.info("[Server] Twilio connected (custom prompt)")
    
    stream_sid = None
    elevenlabs_ws = None
    custom_params = None
    
    try:
        # Get signed URL for authenticated connection
        signed_url = await get_signed_url()
        elevenlabs_ws = await websockets.connect(signed_url)
        logger.info("[ElevenLabs] Connected (authenticated)")
        
        async def handle_elevenlabs():
            async for message in elevenlabs_ws:
                data = json.loads(message)
                msg_type = data.get("type")
                
                if msg_type == "conversation_initiation_metadata":
                    logger.info("[ElevenLabs] Conversation initiated with custom params")
                
                elif msg_type == "audio":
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
            nonlocal stream_sid, custom_params
            
            while True:
                message = await websocket.receive_text()
                data = json.loads(message)
                
                if data["event"] == "start":
                    stream_sid = data["start"]["streamSid"]
                    custom_params = data["start"].get("customParameters", {})
                    
                    logger.info(f"[Twilio] Stream started: {stream_sid}")
                    logger.info(f"[Twilio] Custom params: {custom_params}")
                    
                    # Send initial configuration with custom prompt
                    if custom_params:
                        initial_config = {
                            "type": "conversation_initiation_client_data",
                            "conversation_config_override": {
                                "agent": {
                                    "prompt": {
                                        "prompt": custom_params.get("prompt", "")
                                    },
                                    "first_message": custom_params.get("firstMessage", "")
                                }
                            }
                        }
                        await elevenlabs_ws.send(json.dumps(initial_config))
                        logger.info(f"[ElevenLabs] Sent custom config: {custom_params.get('prompt', '')}")
                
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
