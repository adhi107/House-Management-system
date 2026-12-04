import base64
import binascii
import re
from io import BytesIO
from typing import Annotated

from PIL import Image, UnidentifiedImageError
from pydantic import AfterValidator

MAX_LOGO_BYTES = 256 * 1024
LOGO_PATTERN = re.compile(r"data:image/(png|jpeg|webp);base64,([A-Za-z0-9+/=]+)")


def validate_logo(image: str) -> str:
    if len(image) > ((MAX_LOGO_BYTES + 2) // 3) * 4 + 32:
        raise ValueError("Upload a logo no larger than 256 KB")
    match = LOGO_PATTERN.fullmatch(image)
    if not match:
        raise ValueError("Upload a PNG, JPEG, or WebP image")

    try:
        raw = base64.b64decode(match[2], validate=True)
        if len(raw) > MAX_LOGO_BYTES:
            raise ValueError("Upload a logo no larger than 256 KB")
        with Image.open(BytesIO(raw)) as uploaded:
            if uploaded.format != match[1].upper() or max(uploaded.size) > 1200:
                raise ValueError("Upload a matching image no larger than 1200 × 1200 pixels")
            uploaded.verify()
    except (binascii.Error, UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValueError("The logo image could not be read") from error
    return image


LogoImage = Annotated[str, AfterValidator(validate_logo)]
