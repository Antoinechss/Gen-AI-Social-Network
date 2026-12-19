"""An offline voice-note assistant: the same answer for any audio, so that tests and
development need no model."""

from genai_social.vision.schema import Suggestions, VisionAnswer


class FakeVisionAssistant:
    async def listen(self, audio: bytes, content_type: str) -> VisionAnswer:
        return VisionAnswer(
            transcript="She is called Mochi, she is twenty nine and lives in Tokyo.",
            suggestions=Suggestions(
                name="Mochi",
                age=29,
                gender="woman",
                look=None,
                personality=None,
                voice=None,
                story=None,
                home_city="Tokyo, Japan",
            ),
        )
