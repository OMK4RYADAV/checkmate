# list_models.py
import os
from dotenv import load_dotenv

load_dotenv()
API_KEY = os.getenv("GENAI_API_KEY") or os.getenv("GEMINI_API_KEY")
if not API_KEY:
    raise RuntimeError("Set GENAI_API_KEY or GEMINI_API_KEY in .env")

# Import the modern GenAI SDK client
try:
    from google import genai
except Exception:
    raise RuntimeError("Install google-genai SDK: pip install google-genai")

client = genai.Client(api_key=API_KEY)

print("Listing models available to your key (this may page through results):\n")
models = client.models.list()   # returns iterable
for m in models:
    # different SDK versions expose different attrs; print repr
    try:
        print(f"{m.name}  |  {getattr(m, 'id', None) or getattr(m, 'name', None)}  |  {getattr(m, 'display_name', '')}")
    except Exception:
        print(m)
