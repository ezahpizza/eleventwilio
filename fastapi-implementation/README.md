# Twilio-ElevenLabs Voice Assistant - FastAPI Implementation

This is a **FastAPI reimplementation** of the Node.js/Fastify Twilio-ElevenLabs voice calling assistant. It connects **Twilio** phone calls to **ElevenLabs Conversational AI** agents for both inbound and outbound calls.

## 🎯 Overview

This system enables you to:

- Handle **inbound calls** from users with real-time voice AI
- Initiate **outbound calls** programmatically
- Pass **custom parameters** (e.g., user names, prompts) to personalize conversations
- Track conversation history and send webhooks
- Authenticate requests for enhanced security

## 📁 Project Structure

```
fastapi-implementation/
├── main.py                    # Main FastAPI application
├── config.py                  # Configuration management
├── elevenlabs_client.py       # ElevenLabs API utilities
├── inbound_calls.py           # Inbound call handlers
├── outbound_calls.py          # Outbound call handlers
├── requirements.txt           # Python dependencies
├── .env.example              # Environment variables template
├── README.md                 # This file
└── forTheLegends/            # Example implementations
    ├── inbound/
    │   ├── inbound_normal.py           # Basic inbound calls
    │   ├── inbound_authenticated.py    # Authenticated inbound calls
    │   └── inbound_custom_prompt.py    # Inbound with custom prompts
    └── outbound/
        ├── outbound_normal.py          # Basic outbound calls
        ├── outbound_authenticated.py   # Authenticated outbound calls
        └── outbound_custom_prompt.py   # Outbound with custom prompts & webhooks
```

## 🚀 Features

### Main Implementation (`main.py`)

- **Full-featured inbound and outbound call handling**
- **WebSocket connections** for real-time audio streaming
- **Custom parameter support** for personalized conversations
- **Webhook notifications** for call events
- **Conversation history tracking**
- **Error handling and logging**

### Example Implementations (`forTheLegends/`)

The `forTheLegends` directory contains simplified examples showing different implementation patterns:

#### Inbound Call Variants:
1. **inbound_normal.py** - Basic inbound calls without authentication
2. **inbound_authenticated.py** - Secure inbound calls with signed URLs
3. **inbound_custom_prompt.py** - Inbound calls with custom prompts and first messages

#### Outbound Call Variants:
1. **outbound_normal.py** - Basic outbound calls without authentication
2. **outbound_authenticated.py** - Secure outbound calls with signed URLs
3. **outbound_custom_prompt.py** - Full-featured outbound calls with custom parameters, webhooks, and conversation tracking

## 📋 Prerequisites

- Python 3.8 or higher
- Twilio account with phone number
- ElevenLabs account with Conversational AI agent
- ngrok or similar tunneling service (for local development)

## ⚙️ Setup

### 1. Install Dependencies

**Note**: This README assumes you'll set up the environment yourself. To install dependencies:

```bash
pip install -r requirements.txt
```

### 2. Configure Environment Variables

Copy `.env.example` to `.env` and fill in your credentials:

```bash
cp .env.example .env
```

Edit `.env`:

```env
# ElevenLabs Configuration
ELEVENLABS_API_KEY=your_elevenlabs_api_key_here
ELEVENLABS_AGENT_ID=your_elevenlabs_agent_id_here

# Twilio Configuration
TWILIO_ACCOUNT_SID=your_twilio_account_sid_here
TWILIO_AUTH_TOKEN=your_twilio_auth_token_here
TWILIO_PHONE_NUMBER=your_twilio_phone_number_here

# Server Configuration
PORT=8000
NGROK_URL=https://your-ngrok-url.ngrok.io
```

### 3. Configure ElevenLabs Agent

Your ElevenLabs agent must be configured for:

1. **Twilio integration** - Follow: [ElevenLabs Twilio Guide](https://elevenlabs.io/docs/conversational-ai/guides/conversational-ai-twilio)
2. **Authenticated requests** (for custom parameters) - Follow: [ElevenLabs Authentication Guide](https://elevenlabs.io/docs/conversational-ai/customization/conversation-configuration)

**Important**: Enable "Authentication" in your ElevenLabs agent settings to use custom prompts.

### 4. Configure Twilio

1. Set up a Twilio phone number
2. Configure the webhook URL for incoming calls to point to your server:
   - `https://your-ngrok-url.ngrok.io/incoming-call-eleven`

### 5. Start the Server

```bash
python main.py
```

Or with uvicorn directly:

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

## 🔌 API Endpoints

### Health Check
```
GET /
```
Returns server status.

### Inbound Calls

#### TwiML Endpoint
```
GET/POST /incoming-call-eleven
```
Returns TwiML to connect incoming calls to the media stream.

#### Media Stream WebSocket
```
WS /media-stream
```
Handles bidirectional audio streaming between Twilio and ElevenLabs.

### Outbound Calls

#### Initiate Call
```
POST /outbound-call
Content-Type: application/json

{
  "number": "+1234567890",
  "prompt": "You are a friendly assistant calling about...",
  "firstMessage": "Hi! This is a call from...",
  "webhook": "https://your-webhook-url.com/events",
  "externalId": "unique-call-id"
}
```

#### TwiML Endpoint
```
GET/POST /outbound-call-twiml
```
Returns TwiML with custom parameters for outbound calls.

#### Media Stream WebSocket
```
WS /outbound-media-stream
```
Handles bidirectional audio streaming with custom parameter support.

#### Webhook Receiver
```
POST /webhook
Content-Type: application/json
```
Receives webhook events from your application.

## 🎭 How It Works

### Inbound Call Flow

1. User calls your Twilio number
2. Twilio requests TwiML from `/incoming-call-eleven`
3. TwiML tells Twilio to open WebSocket connection to `/media-stream`
4. Server connects to ElevenLabs Conversational AI
5. Audio streams bidirectionally:
   - Twilio → Server → ElevenLabs (user speech)
   - ElevenLabs → Server → Twilio (AI response)

### Outbound Call Flow

1. Your application POSTs to `/outbound-call` with phone number and parameters
2. Server initiates Twilio call with custom TwiML URL
3. Twilio connects and requests TwiML from `/outbound-call-twiml`
4. TwiML includes custom parameters in WebSocket connection
5. Server connects to ElevenLabs with signed URL
6. Server sends custom configuration (prompt, first message)
7. Audio streams bidirectionally with conversation tracking
8. Webhooks sent for events (call_ended, error)

## 🔐 Authentication

### Unauthenticated Calls
- Basic connection to ElevenLabs agent
- No custom parameters
- Direct WebSocket URL: `wss://api.elevenlabs.io/v1/convai/conversation?agent_id={AGENT_ID}`

### Authenticated Calls
- Secure connection using signed URLs
- Supports custom prompts, first messages, and parameters
- API call to get signed URL: `GET /v1/convai/conversation/get_signed_url`
- Requires `xi-api-key` header

## 📊 Custom Parameters

Pass custom data to personalize conversations:

```json
{
  "prompt": "You are calling John Smith about his appointment tomorrow at 3 PM.",
  "firstMessage": "Hi John! This is a reminder call about your appointment.",
  "webhook": "https://your-server.com/webhook",
  "externalId": "call-12345"
}
```

The agent will use:
- **prompt**: Override system prompt for this specific conversation
- **firstMessage**: AI speaks this first when call connects
- **webhook**: URL to receive call events
- **externalId**: Your internal tracking ID

## 📡 Webhook Events

If you provide a webhook URL, you'll receive these events:

### call_ended
```json
{
  "event": "call_ended",
  "externalId": "call-12345",
  "callSid": "CA123...",
  "conversationId": "conv-456...",
  "conversationHistory": [
    {"role": "Agent", "text": "Hi John! This is..."},
    {"role": "Customer", "text": "Hi, yes..."},
    ...
  ]
}
```

### error
```json
{
  "event": "error",
  "externalId": "call-12345",
  "error": "Connection failed",
  "conversationHistory": [...]
}
```

## 🧪 Testing

### Test Inbound Call
1. Call your Twilio number
2. You should hear the AI agent respond

### Test Outbound Call
```bash
curl -X POST http://localhost:8000/outbound-call \
  -H "Content-Type: application/json" \
  -d '{
    "number": "+1234567890",
    "prompt": "You are a friendly assistant.",
    "firstMessage": "Hello! This is a test call."
  }'
```

### Test with Custom Parameters
```python
import requests

response = requests.post("http://localhost:8000/outbound-call", json={
    "number": "+1234567890",
    "prompt": "You are calling Sarah about her order #12345. Be helpful and professional.",
    "firstMessage": "Hi Sarah! This is a call from Acme Store about your recent order.",
    "webhook": "https://your-webhook-url.com/events",
    "externalId": "order-12345"
})

print(response.json())
```

## 🔄 Differences from Node.js Version

### Architecture
- **FastAPI** instead of Fastify
- **websockets** library instead of ws
- **httpx** for async HTTP instead of axios/fetch
- **Pydantic** for request validation instead of manual validation

### Code Structure
- Async/await patterns using Python's asyncio
- Type hints with Pydantic models
- Decorator-based routing (`@app.post`, `@app.websocket`)
- Proper async context managers

### WebSocket Handling
- Uses `websockets` library for ElevenLabs connection
- FastAPI's native WebSocket support for Twilio connection
- `asyncio.gather()` for concurrent message handling
- Python's async generators for message streaming

### Environment & Config
- `python-dotenv` for environment variables
- Class-based configuration in `config.py`
- Validation methods for required variables

## 📝 Notes

### Port Configuration
- Default port: 8000 (configurable via PORT env variable)
- Make sure your ngrok tunnel points to this port

### WebSocket URLs
- The system automatically converts HTTPS URLs to WSS for WebSocket connections
- Make sure your NGROK_URL uses `https://` (not `wss://`)

### Logging
- Built-in Python logging throughout
- Set log level in main.py or via environment variables
- All major events are logged (connections, messages, errors)

### Error Handling
- Comprehensive try/catch blocks throughout
- Proper WebSocket cleanup on errors
- Webhook notifications for failures

## 🛠️ Troubleshooting

### "Missing required environment variables"
- Check your `.env` file exists and is loaded
- Verify all required variables are set

### WebSocket connection fails
- Ensure ngrok is running and URL is correct
- Check ElevenLabs API key and agent ID are valid
- Verify agent is configured for Twilio

### Audio doesn't flow
- Check that ElevenLabs agent has proper audio settings
- Verify Twilio phone number is configured correctly
- Ensure WebSocket connections are established (check logs)

### Custom parameters not working
- Enable "Authentication" in ElevenLabs agent settings
- Use authenticated endpoints (not the simple ones)
- Verify signed URL generation is successful

## 📚 Additional Resources

- [ElevenLabs Conversational AI Docs](https://elevenlabs.io/docs/conversational-ai)
- [Twilio Media Streams](https://www.twilio.com/docs/voice/media-streams)
- [FastAPI Documentation](https://fastapi.tiangolo.com/)
- [websockets Library](https://websockets.readthedocs.io/)

## 🤝 Contributing

This is a reimplementation of the original Node.js version. Feel free to submit issues or pull requests for improvements.

## 📄 License

ISC License (same as original implementation)

---

**Original Node.js Implementation**: See the parent directory for the Node.js/Fastify version this was based on.
