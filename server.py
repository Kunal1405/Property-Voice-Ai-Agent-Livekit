import os
import json
import logging
from typing import List, Optional
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

from livekit.api import AccessToken, VideoGrants

# Configure Logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")
logger = logging.getLogger("server")

# Load Env
load_dotenv(".env.local")

app = FastAPI()

# CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Paths
BASE_DIR = Path(__file__).parent
FRONTEND_DIR = BASE_DIR / "frontend"
PUBLIC_DIR = FRONTEND_DIR / "public"
USERS_FILE = FRONTEND_DIR / "users.json"

# Models
class LoginRequest(BaseModel):
    username: str
    password: str

# Helper to load users
def load_users():
    try:
        if USERS_FILE.exists():
            with open(USERS_FILE, "r") as f:
                data = json.load(f)
                return data.get("users", [])
    except Exception as e:
        logger.error(f"Error loading users: {e}")
    return []

@app.middleware("http")
async def log_requests(request: Request, call_next):
    logger.info(f"Request: {request.method} {request.url}")
    response = await call_next(request)
    return response

@app.post("/login")
async def login(req: LoginRequest):
    users = load_users()
    user = next((u for u in users if u["username"] == req.username and u["password"] == req.password), None)
    
    if not user:
        logger.warning(f"Failed login attempt for user: {req.username}")
        return JSONResponse(status_code=401, content={"success": False, "message": "Invalid credentials"})
    
    return {"success": True, "username": req.username}

class TokenRequest(BaseModel):
    username: str

@app.post("/token")
async def get_token(req: TokenRequest):
    import uuid
    
    api_key = os.getenv("LIVEKIT_API_KEY")
    api_secret = os.getenv("LIVEKIT_API_SECRET")
    livekit_url = os.getenv("LIVEKIT_URL")

    if not api_key or not api_secret or not livekit_url:
        raise HTTPException(status_code=500, detail="Server configuration error")

    # Generate unique room name for every session to ensure fresh agent dispatch
    room_name = f"call-{req.username}-{uuid.uuid4().hex[:6]}"
    participant_name = req.username

    token = AccessToken(api_key, api_secret) \
        .with_identity(participant_name) \
        .with_name(participant_name) \
        .with_grants(VideoGrants(
            room_join=True,
            room=room_name,
            # Audio only grants
            can_publish=True,
            can_subscribe=True,
            can_publish_data=True
        )).to_jwt()

    logger.info(f"Token generated for {req.username} in {room_name}")
    return {"token": token, "url": livekit_url, "room": room_name}

# Serves index.html at root
@app.get("/")
async def serve_index():
    return FileResponse(PUBLIC_DIR / "index.html")

# Serves dashboard.html
@app.get("/dashboard.html")
async def serve_dashboard():
    return FileResponse(PUBLIC_DIR / "dashboard.html")

# Serve other static files (js, css, etc.)
app.mount("/", StaticFiles(directory=PUBLIC_DIR), name="static")

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("server:app", host="0.0.0.0", port=3000, reload=True)
