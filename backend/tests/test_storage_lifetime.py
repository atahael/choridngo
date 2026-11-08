"""Object-store range requests retain the configured practice-session window."""
import pytest

from backend.config import Settings
from backend.services.storage import audio_url


@pytest.mark.parametrize("lifetime", [900, 3600, 7200])
def test_s3_playback_uses_the_configured_private_ticket_lifetime(monkeypatch, lifetime):
    calls = []

    class PrivateS3:
        def generate_presigned_url(self, operation, **options):
            calls.append((operation, options))
            return "https://objects.example/private-audio?signature=test"

    monkeypatch.setattr("backend.services.storage.client", lambda settings: PrivateS3())
    settings = Settings(_env_file=None, s3_bucket="private-recordings", playback_ticket_seconds=lifetime)
    result = audio_url(settings, "audio/original.playback.wav")
    assert result.startswith("https://objects.example/")
    assert calls == [("get_object", {
        "Params": {"Bucket": "private-recordings", "Key": "audio/original.playback.wav"},
        "ExpiresIn": lifetime,
    })]
