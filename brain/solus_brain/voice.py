"""Voice / speech-to-text interface. Phase 2 implements a real backend.

Phase 1 ships a no-op so the rest of the brain can depend on a stable type.
"""

from __future__ import annotations

from typing import Protocol


class SpeechToText(Protocol):
    def transcribe(self, audio: bytes, *, sample_rate: int = 16000) -> str:
        """Return recognized text. Empty string if nothing was heard."""
        ...


class VoiceNotEnabled:
    """Phase 1 stub. Typed tasks are the only input."""

    def transcribe(self, audio: bytes, *, sample_rate: int = 16000) -> str:
        raise NotImplementedError("Voice and STT land in Phase 2")
