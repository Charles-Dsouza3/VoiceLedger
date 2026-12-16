"""Optional per-request Groq credentials. No key is written to database or browser storage."""
from pathlib import Path
from time import monotonic
from .asr import TranscriptResult, ASRError
from .extract import OpenAICompatClient, extract, ExtractionFailed

URL="https://api.groq.com/openai/v1"

def cloud_extract(text, key):
    try:
        client=OpenAICompatClient(key,URL,45)
        return extract(text,client=client,model="llama-3.3-70b-versatile")
    except Exception:
        raise ExtractionFailed("Cloud extraction failed","api") from None

def cloud_speech(path, language, key):
    import httpx
    start=monotonic()
    fields={"model":"whisper-large-v3","response_format":"verbose_json","temperature":"0"}
    if language in {"hi","en"}:
        fields["language"]=language
    try:
        with open(path,"rb") as audio:
            response=httpx.post(URL+"/audio/transcriptions",headers={"Authorization":"Bearer "+key},
                                files={"file":(Path(path).name,audio)},data=fields,timeout=100)
        response.raise_for_status()
        data=response.json()
        return TranscriptResult(data["text"].strip(),data.get("language","auto"),0,
                                data.get("duration",0),monotonic()-start,fields["model"],[])
    except Exception:
        raise ASRError("Groq transcription failed. Check your key and quota or disable cloud mode.") from None
