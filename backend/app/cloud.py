"""Optional per-request Groq credentials. No key is written to database or browser storage."""
from pathlib import Path
from time import monotonic
from .asr import TranscriptResult, ASRError
from .extract import OpenAICompatClient, extract, ExtractionFailed

URL="https://api.groq.com/openai/v1"

MODEL="openai/gpt-oss-120b"

class GroqFailure(ExtractionFailed):
    """Only safe messages from this adapter may reach the UI."""

def cloud_extract(text, key):
    try:
        client=OpenAICompatClient(key.strip(),URL,45)
        return extract(text,client=client,model=MODEL)
    except Exception as exc:
        cause=exc.__context__ if isinstance(exc, ExtractionFailed) else exc
        status=getattr(cause,"status_code",None)
        messages={
            400:"Groq rejected the model request.",
            401:"Groq rejected the API key.",
            403:"Groq denied access to this model.",
            404:"Groq could not find the configured model.",
            429:"Groq rate limit reached. Try again later.",
        }
        message=messages.get(status,"Groq request failed. Check connectivity and model access.")
        if isinstance(exc,ExtractionFailed) and exc.kind=="invalid":
            message="Groq returned an invalid extraction. Please rephrase the request."
        raise GroqFailure(message,"api") from None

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
