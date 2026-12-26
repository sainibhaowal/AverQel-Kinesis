"""API routes for DeepSpace voice dictation / audio transcription."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.core.config import Settings, get_settings
from app.deepspace.api.sessions.chats import (
    _authenticate_websocket_auth_context,
    _require_websocket_permissions,
)
from app.deepspace.services.integrations.media.voice import (
    MAX_VOICE_AUDIO_BYTES,
    VoiceError,
    get_voice_status,
    transcribe_audio,
)
from app.deepspace.services.integrations.media.voice_sherpa import (
    SherpaStreamingSession,
    SherpaVoiceError,
    ensure_sherpa_model,
    get_sherpa_recognizer,
)
from app.platform.database.session import get_db

router = APIRouter(prefix="/deepspace/voice", tags=["deepspace-voice"])


@router.get("/status")
def voice_status(
    auth: Annotated[AuthContext, Depends(get_auth_context)],
    _perm: Annotated[None, Depends(require_permissions("conversations:read"))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """Return voice dictation provider availability."""
    return get_voice_status(
        settings,
        db=db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
    )


@router.post("/transcribe")
async def voice_transcribe(
    auth: Annotated[AuthContext, Depends(get_auth_context)],
    _perm: Annotated[None, Depends(require_permissions("conversations:write"))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
    file: Annotated[UploadFile, File(...)],
    language: Annotated[str | None, Form()] = None,
    prompt: Annotated[str | None, Form()] = None,
) -> dict[str, Any]:
    """Transcribe an uploaded audio clip into prompt text."""
    audio_bytes = await file.read(MAX_VOICE_AUDIO_BYTES + 1)
    try:
        return await transcribe_audio(
            audio_bytes,
            filename=file.filename or "audio.webm",
            content_type=file.content_type or "audio/webm",
            language=language,
            prompt=prompt,
            settings=settings,
            db=db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
        )
    except VoiceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error_code": exc.code, "message": exc.message},
        ) from exc


@router.post("/setup")
async def voice_setup(
    _auth: Annotated[AuthContext, Depends(get_auth_context)],
    _perm: Annotated[None, Depends(require_permissions("conversations:write"))],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    """Ensure the local sherpa-onnx streaming model is downloaded and ready."""
    try:
        model_dir = await ensure_sherpa_model(settings)
        return {"ready": True, "provider": "sherpa-onnx", "model_dir": str(model_dir)}
    except SherpaVoiceError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error_code": exc.code, "message": exc.message},
        ) from exc


@router.websocket("/stream")
async def voice_stream_websocket(
    websocket: WebSocket,
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Stream 16 kHz PCM audio frames and return real-time partial/final transcripts."""
    try:
        auth = await _authenticate_websocket_auth_context(websocket, db=db, settings=settings)
        _require_websocket_permissions(auth)
    except Exception:
        await websocket.close(code=1008, reason="Authentication required")
        return

    await websocket.accept()
    try:
        await ensure_sherpa_model(settings)
        recognizer = get_sherpa_recognizer(settings)
    except SherpaVoiceError as exc:
        await websocket.send_json({"type": "error", "code": exc.code, "message": exc.message})
        await websocket.close(code=1011, reason=exc.code)
        return

    sample_format = str(websocket.query_params.get("format") or "f32le").lower()
    if sample_format not in {"f32le", "s16le"}:
        sample_format = "f32le"
    session = SherpaStreamingSession(recognizer, sample_rate=16_000)
    await websocket.send_json({"type": "ready", "provider": "sherpa-onnx"})

    try:
        while True:
            message = await websocket.receive()
            msg_type = message.get("type")
            if msg_type == "websocket.disconnect":
                break
            raw_bytes = message.get("bytes")
            if isinstance(raw_bytes, bytes | bytearray):
                events = session.accept_pcm_bytes(bytes(raw_bytes), sample_format=sample_format)
                for ev in events:
                    await websocket.send_json(ev)
                continue
            raw_text = message.get("text")
            if isinstance(raw_text, str):
                import json

                try:
                    payload = json.loads(raw_text)
                except json.JSONDecodeError:
                    payload = {}
                action = str(payload.get("type") or "").lower()
                if action == "ping":
                    await websocket.send_json({"type": "pong"})
                elif action == "stop":
                    final_ev = session.finish()
                    if final_ev is not None:
                        await websocket.send_json(final_ev)
                    await websocket.send_json({"type": "done"})
                    break
    except WebSocketDisconnect:
        pass
