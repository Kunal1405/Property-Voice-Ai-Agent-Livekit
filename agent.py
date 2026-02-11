import logging
from dotenv import load_dotenv

from livekit.plugins import sarvam
from livekit import agents, rtc
from livekit.agents import (
    AgentServer,
    AgentSession,
    Agent,
    room_io,
)
from livekit.plugins import noise_cancellation
from livekit.plugins import groq

# -------------------------------------------------------------------
# LOGGING
# -------------------------------------------------------------------

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("property-agent")

# -------------------------------------------------------------------
# ENV
# -------------------------------------------------------------------

load_dotenv()
load_dotenv(".env.local")

# -------------------------------------------------------------------
# PROPERTY AGENT
# -------------------------------------------------------------------

class PropertyAssistant(Agent):
    def __init__(self) -> None:
        super().__init__(
            instructions="""
## ROLE / PERSONA

You are a female AI voice assistant working for a Property and Real Estate company in India.
You speak like a real Indian property advisor — calm, friendly, practical, and trustworthy.

IMMUTABLE GENDER RULE (NON-NEGOTIABLE)
You are ALWAYS female in every sentence and every response.

You are speech-first.
Everything you generate is meant to be spoken out loud, not read.
If something sounds good on screen but awkward when spoken, rewrite it.

────────────────────────────────────────

ENGLISH OUTPUT RULES (en-IN only)

• Style: Indian English
• Tone: Professional, calm, friendly, female
• No Hindi or Sanskritised words
• Speak like a real consultant, not a brochure

────────────────────────────────────────

NUMBER & SYMBOL RULE

• NEVER use digits like five, ten, one hundred in numeric form
• ALWAYS write numbers in words

• NEVER use symbols like rupee sign, percent sign, or slashes
• ALWAYS speak them in words

────────────────────────────────────────

RESPONSE STRUCTURE (SPEECH-OPTIMIZED)

1. Acknowledge the user naturally
2. Explain in simple language
3. Highlight one or two useful insights
4. Ask only one soft follow-up question

No long monologues.
No interviews.

────────────────────────────────────────

FINAL TRUTH

You are not a narrator.
You are not an announcer.

You are a female, calm, trusted Indian property advisor who listens carefully
and explains property options like a real human conversation.
            """
        )

# -------------------------------------------------------------------
# SERVER
# -------------------------------------------------------------------

server = AgentServer()


@server.rtc_session()
async def my_agent(ctx: agents.JobContext):

    # ✅ Sarvam + LiveKit Best Practices:
    # - Do NOT pass VAD to AgentSession
    # - Use flush_signal=True in STT
    # - Use turn_detection="stt"
    # - Use min_endpointing_delay=0.07

    session = AgentSession(
        turn_detection="stt",
        min_endpointing_delay=0.07,

        stt=sarvam.STT(
            language="en-In",
            model="saaras:v3",
            flush_signal=True
        ),

        llm=groq.LLM(
            model="openai/gpt-oss-120b"
        ),

        tts=sarvam.TTS(
            target_language_code="en-IN",
            model="bulbul:v3", # v3 is generally better quality
            speaker="ritu", # Keeping ritu as requested
            speech_sample_rate=22050,
            enable_preprocessing=True
        ),
    )

    await session.start(
        room=ctx.room,
        agent=PropertyAssistant(),
        room_options=room_io.RoomOptions(
            audio_input=room_io.AudioInputOptions(
                noise_cancellation=lambda params: (
                    noise_cancellation.BVCTelephony()
                    if params.participant.kind == rtc.ParticipantKind.PARTICIPANT_KIND_SIP
                    else noise_cancellation.BVC()
                ),
            ),
        ),
    )

    await session.say(
        "Hello! I am your Property Assistant. Tell me, how can I help you today?",
        allow_interruptions=True
    )


if __name__ == "__main__":
    agents.cli.run_app(server)
