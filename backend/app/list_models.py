"""Print the model names your API key can use.
Run: python -m app.list_models
Then put a model name in .env (GEMINI_MODEL=... or LLM_MODEL=...).
"""
from .config import settings

if settings.llm_provider == "openai_compatible":
    if not (settings.llm_api_key and settings.llm_base_url):
        raise SystemExit("Set LLM_API_KEY and LLM_BASE_URL in .env first")
    from openai import OpenAI

    client = OpenAI(api_key=settings.llm_api_key, base_url=settings.llm_base_url)
    for m in sorted(client.models.list(), key=lambda m: m.id):
        print(m.id)
else:
    if not settings.gemini_api_key:
        raise SystemExit("Set GEMINI_API_KEY in .env first")
    from google import genai

    client = genai.Client(api_key=settings.gemini_api_key)
    for m in client.models.list():
        if "generateContent" in (m.supported_actions or []):
            print(m.name.replace("models/", ""))
