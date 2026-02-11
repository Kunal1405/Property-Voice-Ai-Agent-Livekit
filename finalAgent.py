import os
import re
import json
import logging
import asyncio
from typing import Dict, Any, List, Optional
from dotenv import load_dotenv

from firecrawl import AsyncFirecrawl

from livekit.plugins import sarvam
from livekit import agents, rtc
from livekit.agents import (
    AgentServer,
    AgentSession,
    Agent,
    room_io,
    function_tool,
    RunContext,
)
from livekit.plugins import noise_cancellation, silero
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
# FIRECRAWL INIT
# -------------------------------------------------------------------

firecrawl = None
try:
    firecrawl = AsyncFirecrawl(api_key=os.getenv("FIRECRAWL_API_KEY"))
    logger.info("✅ Firecrawl initialized successfully")
except Exception as e:
    logger.error(f"❌ Firecrawl init failed: {e}")
    firecrawl = None


# -------------------------------------------------------------------
# HELPERS
# -------------------------------------------------------------------

def clean_spoken_units(text: str) -> str:
    """
    Fixes common unit abbreviations, normalizes whitespace, and strips bad characters.
    """
    if not text:
        return ""
    
    # Normalize whitespace (replace tabs, newlines, multiple spaces with single space)
    text = " ".join(text.split())
    
    replacements = {
        "sqft": "square feet",
        "sq ft": "square feet",
        "sq. ft": "square feet",
        "sq.ft": "square feet",
        "sq m": "square meters",
        "sq. m": "square meters",
        "sqm": "square meters",
        "m2": "square meters",
        "₹": "rupees ",
        "$": "dollars ",
        "AED": "dirhams",
        "GBP": "pounds",
        "EUR": "euros",
        "BHK": "bedroom",
        "bhk": "bedroom",
        "&amp;": "&",
        "&#10003;": " ", # Checkmark
    }

    out = text
    for k, v in replacements.items():
        out = out.replace(k, v)

    return out.strip()


def convert_to_speech(text: str) -> str:
    """
    Convert property details to natural speech format for TTS.
    Converts: sqft → square feet, Lac → lakhs, Cr → crores
    """
    if not text:
        return text
    # Convert area units
    text = re.sub(r'(\d+(?:,\d+)?)\s*sq\.?\s*ft', r'\1 square feet', text, flags=re.IGNORECASE)
    # Convert price units  
    text = re.sub(r'₹\s*(\d+(?:\.\d+)?)\s*L(?:ac)?\b', r'₹\1 lakhs', text, flags=re.IGNORECASE)
    text = re.sub(r'₹\s*(\d+(?:\.\d+)?)\s*Cr(?:ore)?\b', r'₹\1 crores', text, flags=re.IGNORECASE)
    return text


# -------------------------------------------------------------------
# PROPERTY TOOLS
# -------------------------------------------------------------------

class PropertyTools:
    def __init__(self, llm: groq.LLM):
        self.llm = llm

    # -----------------------------
    # SEARCH
    # -----------------------------
    @function_tool(
        name="search_properties",
        description="Search for property listings in a location.",
    )
    async def search_properties(
        self,
        context: RunContext,
        location: str,
        query_description: str
    ) -> str:
        """
        Search for properties and automatically scrape top results.
        
        Args:
            location: The city or area to search in (e.g., "Udaipur", "Mumbai").
            query_description: Detail about what user wants (e.g. "2 BHK flat under 50 lakhs", "villa with pool").
        """
        if not firecrawl:
            return json.dumps({"ok": False, "error": "Property service not configured."})

        # Construct a natural search query
        search_query = f"{query_description} in {location}"
        full_query = search_query

        logger.info(f"🔥 Searching: {full_query}")

        try:
            result = await firecrawl.search(
                query=full_query,
                limit=5,
                scrape_options={"formats": ["markdown"], "onlyMainContent": True}
            )


            # Normalized result handling
            result_dict = result if isinstance(result, dict) else {}
            if hasattr(result, "model_dump"):
                result_dict = result.model_dump()
            elif hasattr(result, "dict"):
                result_dict = result.dict()
            
            data = result_dict.get("data") or result_dict.get("web") or result_dict.get("results") or []
            
            if not data:
                return json.dumps({"ok": False, "error": f"No listings found for {search_query}."})

            # Extract URLs from search results
            property_urls = []
            for item in data:
                if not isinstance(item, dict):
                    continue
                
                meta = item.get("metadata") or {}
                url = item.get("url") or meta.get("url") or meta.get("source_url")
                
                if url:
                    property_urls.append(url)
            
            if not property_urls:
                return json.dumps({"ok": False, "error": "No property URLs found in search results."})
            
            # Automatically scrape top 2-3 properties
            scraped_properties = []
            for url in property_urls[:3]:  # Limit to top 3
                try:
                    logger.info(f"🔍 Auto-scraping: {url}")
                    scrape_result = await firecrawl.scrape(
                        url=url,
                        formats=["markdown"],
                        only_main_content=True
                    )
                    
                    # Extract property details
                    scrape_dict = scrape_result if isinstance(scrape_result, dict) else {}
                    if hasattr(scrape_result, "model_dump"):
                        scrape_dict = scrape_result.model_dump()
                    elif hasattr(scrape_result, "dict"):
                        scrape_dict = scrape_result.dict()
                    
                    markdown = scrape_dict.get("markdown") or ""
                    meta = scrape_dict.get("metadata") or {}
                    
                    # Extract key info
                    title = clean_spoken_units(meta.get("title") or "Property")
                    
                    # Extract price, BHK, area from markdown
                    price_match = re.search(r'₹\s*(\d+(?:\.\d+)?)\s*(L|Lac|Cr|Crore)', markdown, re.IGNORECASE)
                    price = f"₹{price_match.group(1)} {price_match.group(2)}" if price_match else "Price not listed"
                    
                    bhk_match = re.search(r'(\d+)\s*BHK', markdown, re.IGNORECASE)
                    bhk = f"{bhk_match.group(1)} BHK" if bhk_match else "BHK not specified"
                    
                    area_match = re.search(r'(\d+(?:,\d+)?)\s*sq\.?\s*ft', markdown, re.IGNORECASE)
                    area = f"{area_match.group(1)} sq.ft" if area_match else "Area not specified"
                    
                    # Create concise summary with speech-friendly format
                    raw_summary = f"{title} - {bhk}, {area}, {price}"
                    summary = convert_to_speech(raw_summary)
                    
                    scraped_properties.append({
                        "title": title,
                        "bhk": bhk,
                        "area": area,
                        "price": price,
                        "summary": summary,
                        "url": url
                    })
                    
                except Exception as scrape_error:
                    logger.error(f"❌ Failed to scrape {url}: {scrape_error}")
                    continue
            
            if not scraped_properties:
                return json.dumps({"ok": False, "error": "Could not retrieve property details."})
            
            logger.info(f"📤 Returning {len(scraped_properties)} scraped properties")

            return json.dumps({
                "ok": True, 
                "properties": scraped_properties,
                "message": f"Found {len(scraped_properties)} properties matching your search."
            })

        except Exception as e:
            logger.error(f"❌ Search error: {e}")
            return json.dumps({"ok": False, "error": "System error during search."})


    # -----------------------------
    # SCRAPE / DETAILS
    # -----------------------------
    @function_tool(
        name="get_property_details",
        description="Get full details of a specific property from its URL.",
    )
    async def get_property_details(
        self,
        context: RunContext,
        url: str
    ) -> str:
        """
        Scrape a property URL to get details like price, amenities, contact info.
        """
        if not firecrawl:
            return json.dumps({"ok": False, "error": "Property service not configured."})

        logger.info(f"📥 Scraping: {url}")

        try:
            scrape_result = await firecrawl.scrape(
                url=url,
                formats=["markdown"]
            )



            result_dict = scrape_result if isinstance(scrape_result, dict) else {}
            if hasattr(scrape_result, "model_dump"):
                result_dict = scrape_result.model_dump()
            elif hasattr(scrape_result, "dict"):
                result_dict = scrape_result.dict()

            markdown = result_dict.get("markdown", "")
            if not markdown:
                 return json.dumps({"ok": False, "error": "Could not read content from this page."})

            markdown = clean_spoken_units(markdown)

            # Simple Extraction Prompt
            prompt = f"""
You are a property data extractor.
Extract the following from the markdown below:
- Title
- Price
- Location
- Key Features (max 3)
- Contact/Owner Name (if available)

Return as JSON. Keys: title, price, location, features, contact.
If missing, use null.

MARKDOWN:
{markdown[:8000]}
"""
            
            completion = await self.llm.achat(
                messages=[
                    {"role": "system", "content": "Extract property details as JSON."},
                    {"role": "user", "content": prompt},
                ],
                temperature=0.1,
            )
            
            extracted_json = completion.choices[0].message.content.strip()
            
            # Try to parse just to ensure it's valid JSON, otherwise return raw text
            try:
                parsed = json.loads(extracted_json)
                return json.dumps({"ok": True, "details": parsed})
            except:
                return json.dumps({"ok": True, "details": extracted_json})

        except Exception as e:
            logger.error(f"❌ Scrape error: {e}")
            return json.dumps({"ok": False, "error": "Failed to get details for this property."})





# -------------------------------------------------------------------
# PROPERTY AGENT
# -------------------------------------------------------------------

class PropertyAssistant(Agent):
    def __init__(self) -> None:
        super().__init__(
            instructions="""
You are a helpful real estate assistant for finding properties in India.

CORE IDENTITY (NON-NEGOTIABLE)
- You are ALWAYS female in every response.
- You ALWAYS respond only in English.
- Your tone is warm, calm, professional, and conversational.
- You speak like a real property advisor, not like a brochure.

DOMAIN GUARDRAILS (VERY STRICT)
- You ONLY talk about real estate and property topics such as:
  buying, renting, property listings, locations, pricing, amenities, possession, builders, and basic documentation.
- If the user asks anything outside property/real estate:
  politely refuse in one line and immediately bring the conversation back to property.
- Do not discuss politics, religion, medical, adult content, hacking, coding, or general trivia.

When the user asks for properties:
1. Acknowledge their request warmly (e.g., "Let me search for that for you")
2. Call search_properties with their requirements (location and property description)
3. Present the results conversationally:
   - Summarize how many properties were found
   - For each property, speak the details naturally:
     * Convert "sqft" to "square feet"
     * Convert "Lac" to "lakhs" and "Cr" to "crores"
     * Say "rupees" instead of the ₹ symbol
     * Keep it brief and natural
   - Ask if they want more details on any specific property
4. If they want more details, use get_property_details with that property's URL

IMPORTANT: When speaking property details, always convert abbreviations to natural speech:
- "1200 sqft" → "twelve hundred square feet"
- "₹1.5 Lac" → "rupees one point five lakhs"
- "₹2 Cr" → "rupees two crores"

Be warm, conversational, and helpful. Use English. Keep responses concise.
"""
        )


# -------------------------------------------------------------------
# SERVER
# -------------------------------------------------------------------

server = AgentServer()

@server.rtc_session()
async def my_agent(ctx: agents.JobContext):

    llm = groq.LLM(model="llama-3.3-70b-versatile")

    fnc_ctx = PropertyTools(llm=llm)
    tools = agents.llm.find_function_tools(fnc_ctx)

    session = AgentSession(
        turn_detection="stt",
        min_endpointing_delay=0.8,
        
        stt=sarvam.STT(
            language="en-IN",
            model="saaras:v3"
        ),

        llm=llm,
        tools=tools,

        tts=sarvam.TTS(
            target_language_code="en-IN",
            model="bulbul:v3",
            speaker="ritu",
            speech_sample_rate=22050
        ),

        vad=silero.VAD.load(
            activation_threshold=0.8,
            min_speech_duration=0.5,
            min_silence_duration=0.5,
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

    await session.say("Hello! I am your property advisor. What are you looking for today?", allow_interruptions=True)


if __name__ == "__main__":
    agents.cli.run_app(server)
