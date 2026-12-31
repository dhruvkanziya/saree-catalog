"""Makes the studio and on-model images from the raw photos."""
import io

from google import genai
from google.genai import types
from PIL import Image as PILImage
from PIL import ImageDraw, ImageFont, ImageOps

from .config import AI_MODE, IMAGE_MODEL
from .storage import clean_photo

KEEP_SAME = """The saree must stay the same product as in the reference photos:
same colours, same border width and pattern, same motifs, same pallu.
Copy only what the photos show. Do not invent motifs, figures, animals, buildings, embroidery or
tassels. If a part of the saree is hidden or unclear in the photos, keep that part plain.
Keep the scene clean and simple: no price tag, no clutter, no lettering."""

PROMPTS = {
    "studio": "Create a studio product photo of this saree, neatly folded as a flat lay with the visible border facing up, on a plain "
              "off-white background with soft, even light. " + KEEP_SAME,
    "on_model": "Create a catalogue photo of an adult Indian woman wearing this saree in a classic Nivi "
                "drape, full length, standing, on a plain light studio background. "
                "The photos are a reference for the saree only. If they show a person, use a clearly different "
                "woman: different face, hairstyle and jewellery. She is not a real or famous person. " + KEEP_SAME,
}


def make_image(kind: str, photos: list[bytes], note: str = "") -> bytes:
    if AI_MODE == "mock":
        return _mock(kind, photos[0])

    prompt = PROMPTS[kind]
    if note:
        prompt += f"\nReviewer's correction: {note}"
    contents = [types.Part.from_bytes(data=p, mime_type="image/jpeg") for p in photos] + [prompt]
    # Keep the client in a variable: if Python cleans it up mid-call, the connection closes.
    client = genai.Client()
    reason = ""
    for _ in range(2):  # the model sometimes answers without an image, so try once more
        response = client.models.generate_content(
            model=IMAGE_MODEL,
            contents=contents,
            config=types.GenerateContentConfig(response_modalities=["TEXT", "IMAGE"]),
        )
        for part in response.parts or []:
            if part.inline_data and part.inline_data.data:
                return clean_photo(part.inline_data.data)
        reason = _why_no_image(response)
    raise RuntimeError(f"The AI did not return the {kind} image. Reason: {reason}")


def _why_no_image(response) -> str:
    """Collect whatever the model said about not making an image."""
    notes = []
    if response.prompt_feedback and response.prompt_feedback.block_reason:
        notes.append(f"blocked: {response.prompt_feedback.block_reason.name}")
    for candidate in response.candidates or []:
        if candidate.finish_reason:
            notes.append(candidate.finish_reason.name)
        if candidate.finish_message:
            notes.append(candidate.finish_message)
    notes += [p.text for p in response.parts or [] if p.text and not p.thought]
    return " | ".join(notes)[:300] or "none given"


def _mock(kind: str, photo: bytes) -> bytes:
    """Zero-cost stand-in: the raw photo on a coloured card with a MOCK label."""
    card = PILImage.new("RGB", (900, 1200), "#f4efe6" if kind == "studio" else "#e3e9e6")
    picture = ImageOps.contain(PILImage.open(io.BytesIO(photo)).convert("RGB"), (740, 940))
    card.paste(picture, ((900 - picture.width) // 2, 60))
    label = "MOCK - STUDIO" if kind == "studio" else "MOCK - ON MODEL"
    ImageDraw.Draw(card).text((450, 1110), label, fill="#444444", anchor="mm",
                              font=ImageFont.load_default(size=44))
    out = io.BytesIO()
    card.save(out, "JPEG", quality=88)
    return out.getvalue()
