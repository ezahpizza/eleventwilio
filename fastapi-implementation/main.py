"""
FastAPI implementation of Twilio-ElevenLabs voice calling assistant.

This is a reimplementation of the Node.js/Fastify application that connects
Twilio phone calls to ElevenLabs Conversational AI agents.
"""
import logging
import uvicorn
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from config import Config
from inbound_calls import register_inbound_routes
from outbound_calls import register_outbound_routes


# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] %(levelname)s - %(name)s - %(message)s',
    datefmt='%Y-%m-%d %H:%M:%S'
)
logger = logging.getLogger(__name__)


# Initialize FastAPI application
app = FastAPI(
    title="Twilio-ElevenLabs Voice Assistant",
    description="Connect Twilio phone calls to ElevenLabs Conversational AI",
    version="1.0.0"
)


@app.get("/")
async def root():
    """Health check endpoint."""
    return JSONResponse(content={"message": "Server is running"})


# Register route handlers
register_inbound_routes(app)
register_outbound_routes(app)


if __name__ == "__main__":
    logger.info(f"[Server] Starting on port {Config.PORT}")
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=Config.PORT,
        reload=False,
        log_level="info"
    )
