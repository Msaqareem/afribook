import io

import pytest
from PIL import Image

from app.services.photo_service import _normalise_image
from app.services.errors import ValidationError


def image_bytes(fmt="PNG", size=(40, 30)):
    stream = io.BytesIO()
    Image.new("RGB", size, "teal").save(stream, format=fmt)
    return stream.getvalue()


@pytest.mark.parametrize("fmt", ["PNG", "JPEG", "WEBP"])
def test_supported_images_are_normalised_to_jpeg(fmt):
    result = _normalise_image(image_bytes(fmt))
    with Image.open(io.BytesIO(result)) as image:
        assert image.format == "JPEG"
        assert image.size == (40, 30)


def test_large_image_is_resized_for_mobile_delivery():
    result = _normalise_image(image_bytes("PNG", (2400, 1200)))
    with Image.open(io.BytesIO(result)) as image:
        assert image.size == (1600, 800)


def test_invalid_image_is_rejected():
    with pytest.raises(ValidationError):
        _normalise_image(b"this is not an image")
