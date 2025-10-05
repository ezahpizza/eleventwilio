"""
Authenticated outbound call handler with custom prompt support.
Makes outbound calls with custom parameters like prompt and first message.
Includes webhook support and conversation history tracking.
"""
import asyncio
import json
import logging
from typing import Optional
from urllib.parse import urlencode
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
    prompt: Optional[str] = ""
    firstMessage: Optional[str] = ""
    webhook: Optional[str] = ""
    externalId: Optional[str] = ""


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


async def send_webhook(webhook_url: str, event: str, data: dict):
    """Send webhook notification."""
    if not webhook_url:
        return
    
    try:
        async with httpx.AsyncClient() as client:
            await client.post(webhook_url, json={"event": event, **data})
            logger.info(f"[Webhook] Sent event: {event}")
    except Exception as e:
        logger.error(f"[Webhook] Error: {e}")


# Initialize Twilio client
Config.validate_twilio_config()
twilio_client = TwilioClient(Config.TWILIO_ACCOUNT_SID, Config.TWILIO_AUTH_TOKEN)


@app.post("/outbound-call-custom")
async def initiate_custom_outbound_call(request_data: OutboundCallRequest, request: Request):
    """Initiate an outbound call with custom parameters."""
    try:
        base_url = Config.NGROK_URL or f"https://{request.headers.get('host')}"
        twiml_url = f"{base_url}/outbound-twiml-custom"
        
        # Add parameters to TwiML URL
        params = {
            "prompt": request_data.prompt,
            "firstMessage": request_data.firstMessage,
            "webhook": request_data.webhook,
            "id": request_data.externalId
        }
        twiml_url_with_params = f"{twiml_url}?{urlencode(params)}"
        
        call = twilio_client.calls.create(
            from_=Config.TWILIO_PHONE_NUMBER,
            to=request_data.number,
            url=twiml_url_with_params
        )
        
        return JSONResponse(content={
            "success": True,
            "message": "Call initiated",
            "externalId": request_data.externalId,
            "callSid": call.sid
        })
    except Exception as e:
        logger.error(f"Error: {e}")
        return JSONResponse(status_code=500, content={"error": str(e)})


@app.api_route("/outbound-twiml-custom", methods=["GET", "POST"])
async def outbound_twiml_custom(request: Request):
    """Return TwiML for outbound calls with custom parameters."""
    query_params = dict(request.query_params)
    prompt = query_params.get("prompt", "")
    first_message = query_params.get("firstMessage", "")
    webhook = query_params.get("webhook", "")
    external_id = query_params.get("id", "")
    
    base_url = Config.NGROK_URL or f"https://{request.headers.get('host')}"
    ws_url = base_url.replace("https://", "")
    
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
    <Connect>
        <Stream url="wss://{ws_url}/outbound-stream-custom">
            <Parameter name="prompt" value="{prompt}" />
            <Parameter name="firstMessage" value="{first_message}" />
            <Parameter name="webhook" value="{webhook}" />
            <Parameter name="id" value="{external_id}" />
        </Stream>
    </Connect>
</Response>"""
    
    return Response(content=twiml, media_type="text/xml")


@app.websocket("/outbound-stream-custom")
async def outbound_stream_custom(websocket: WebSocket):
    """
    WebSocket handler for outbound calls with custom parameters.
    Supports custom prompts, first messages, webhooks, and conversation tracking.
    """
    await websocket.accept()
    logger.info("[Server] Outbound call connected (custom)")
    
    stream_sid = None
    call_sid = None
    conversation_id = None
    elevenlabs_ws = None
    custom_params = None
    conversation_history = []
    
    try:
        async def handle_elevenlabs():
            nonlocal conversation_id
            
            async for message in elevenlabs_ws:
                data = json.loads(message)
                msg_type = data.get("type")
                
                if msg_type == "conversation_initiation_metadata":
                    logger.info("[ElevenLabs] Conversation initiated")
                    metadata = data.get("conversation_initiation_metadata_event", {})
                    conversation_id = metadata.get("conversation_id")
                
                elif msg_type == "audio":
                    audio = data.get("audio_event", {}).get("audio_base_64") or data.get("audio", {}).get("chunk")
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
                
                elif msg_type == "user_transcript":
                    user_text = data.get("user_transcription_event", {}).get("user_transcript", "")
                    conversation_history.append({"role": "Customer", "text": user_text})
                    logger.info(f"[User] {user_text}")
                
                elif msg_type == "agent_response":
                    agent_text = data.get("agent_response_event", {}).get("agent_response", "")
                    conversation_history.append({"role": "Agent", "text": agent_text})
                    logger.info(f"[Agent] {agent_text}")
            
            # Connection closed - send webhook
            if custom_params and custom_params.get("webhook"):
                await send_webhook(
                    custom_params["webhook"],
                    "call_ended",
                    {
                        "externalId": custom_params.get("id"),
                        "callSid": call_sid,
                        "conversationId": conversation_id,
                        "conversationHistory": conversation_history
                    }
                )
            
            # Wait before closing Twilio connection
            await asyncio.sleep(2)
            await websocket.send_text(json.dumps({"event": "stop"}))
        
        async def handle_twilio():
            nonlocal stream_sid, call_sid, custom_params, elevenlabs_ws
            
            while True:
                message = await websocket.receive_text()
                data = json.loads(message)
                
                if data["event"] == "start":
                    stream_sid = data["start"]["streamSid"]
                    call_sid = data["start"]["callSid"]
                    custom_params = data["start"].get("customParameters", {})
                    
                    logger.info(f"[Twilio] Stream started: {stream_sid}")
                    logger.info(f"[Twilio] Custom params: {custom_params}")
                    
                    # Connect to ElevenLabs and configure
                    signed_url = await get_signed_url()
                    elevenlabs_ws = await websockets.connect(signed_url)
                    logger.info("[ElevenLabs] Connected (custom)")
                    
                    # Send initial configuration
                    initial_config = {
                        "type": "conversation_initiation_client_data",
                        "conversation_config_override": {
                            "agent": {
                                "prompt": {"prompt": custom_params.get("prompt", "")},
                                "first_message": custom_params.get("firstMessage", "")
                            }
                        }
                    }
                    await elevenlabs_ws.send(json.dumps(initial_config))
                    logger.info(f"[ElevenLabs] Sent custom config")
                    
                    # Start ElevenLabs handler
                    asyncio.create_task(handle_elevenlabs())
                
                elif data["event"] == "media":
                    if elevenlabs_ws:
                        await elevenlabs_ws.send(json.dumps({
                            "user_audio_chunk": data["media"]["payload"]
                        }))
                
                elif data["event"] == "stop":
                    logger.info("[Twilio] Stream stopped")
                    if elevenlabs_ws:
                        await elevenlabs_ws.close()
                    break
        
        await handle_twilio()
    
    except Exception as e:
        logger.error(f"Error: {e}")
        if custom_params and custom_params.get("webhook"):
            await send_webhook(
                custom_params["webhook"],
                "error",
                {
                    "externalId": custom_params.get("id"),
                    "error": str(e),
                    "conversationHistory": conversation_history
                }
            )
    finally:
        if elevenlabs_ws:
            await elevenlabs_ws.close()
        await websocket.close()


@app.post("/webhook")
async def webhook_receiver(request: Request):
    """Receive webhook events."""
    try:
        data = await request.json()
        logger.info(f"[Webhook] Received: {data}")
        return JSONResponse(content={"success": True})
    except Exception as e:
        return JSONResponse(status_code=500, content={"error": str(e)})
