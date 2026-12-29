"""Offline tests for the BillLens AI image pipeline."""

import base64
import hashlib

from io import BytesIO
from random import Random

import pytest

from PIL import Image

from src.config import Settings

from src.image_processing import (
    ImageProcessingError,
    prepare_image,
    prepare_image_file,
)


def make_image(format="PNG", size=(32, 24)):

    output = BytesIO()

    Image.new(
        "RGB",
        size,
        (25, 100, 200),
    ).save(output, format=format)

    return output.getvalue()


@pytest.mark.parametrize(
    "image_format,mime_type",
    [
        ("JPEG", "image/jpeg"),
        ("PNG", "image/png"),
        ("WEBP", "image/webp"),
    ],
)
def test_supported_formats(image_format, mime_type):

    result = prepare_image(
        make_image(image_format),
        Settings(),
    )

    assert result.source_mime_type == mime_type
    assert result.mime_type == "image/png"
    assert (result.width, result.height) == (32, 24)


def test_empty_image():

    with pytest.raises(ImageProcessingError) as exc:

        prepare_image(b"", Settings())

    assert exc.value.code == "EMPTY_IMAGE"


def test_invalid_input_type():

    with pytest.raises(ImageProcessingError) as exc:

        prepare_image("invalid", Settings())

    assert exc.value.code == "INVALID_INPUT"


def test_invalid_image():

    with pytest.raises(ImageProcessingError) as exc:

        prepare_image(b"not an image", Settings())

    assert exc.value.code == "INVALID_IMAGE"


def test_corrupted_jpeg():

    data = make_image("JPEG")

    with pytest.raises(ImageProcessingError) as exc:

        prepare_image(
            data[:len(data) // 2],
            Settings(),
        )

    assert exc.value.code == "INVALID_IMAGE"


def test_unsupported_format():

    with pytest.raises(ImageProcessingError) as exc:

        prepare_image(
            make_image("GIF"),
            Settings(),
        )

    assert exc.value.code == "UNSUPPORTED_FORMAT"


def test_file_size_limit():

    settings = Settings(max_image_size_mb=1)

    with pytest.raises(ImageProcessingError) as exc:

        prepare_image(
            b"x" * (settings.max_image_size_bytes + 1),
            settings,
        )

    assert exc.value.code == "FILE_TOO_LARGE"


def test_pixel_limit():

    settings = Settings(max_image_pixels=100)

    with pytest.raises(ImageProcessingError) as exc:

        prepare_image(make_image(), settings)

    assert exc.value.code == "PIXEL_LIMIT_EXCEEDED"


def test_actual_format_detection(tmp_path):

    path = tmp_path / "incorrect_extension.jpg"

    path.write_bytes(make_image("PNG"))

    result = prepare_image_file(path, Settings())

    assert result.source_mime_type == "image/png"


def test_missing_file(tmp_path):

    with pytest.raises(ImageProcessingError) as exc:

        prepare_image_file(
            tmp_path / "missing.png",
            Settings(),
        )

    assert exc.value.code == "FILE_READ_ERROR"


def test_image_orientation_and_metadata_removal():

    image = Image.new(
        "RGB",
        (24, 12),
        "white",
    )

    exif = Image.Exif()
    exif[274] = 6
    exif[315] = "Private test metadata"

    output = BytesIO()

    image.save(
        output,
        format="JPEG",
        exif=exif,
    )

    result = prepare_image(
        output.getvalue(),
        Settings(),
    )

    assert result.orientation_applied
    assert (result.width, result.height) == (12, 24)

    with Image.open(BytesIO(result.data)) as processed:

        assert len(processed.getexif()) == 0


def test_transparency_flattening():

    image = Image.new(
        "RGBA",
        (20, 20),
        (255, 0, 0, 0),
    )

    output = BytesIO()

    image.save(output, format="PNG")

    result = prepare_image(
        output.getvalue(),
        Settings(),
    )

    assert result.alpha_flattened

    with Image.open(BytesIO(result.data)) as processed:

        assert processed.mode == "RGB"
        assert processed.getpixel((0, 0)) == (255, 255, 255)


def test_animated_image_rejected():

    first = Image.new("RGB", (20, 20), "red")
    second = Image.new("RGB", (20, 20), "blue")

    output = BytesIO()

    first.save(
        output,
        format="PNG",
        save_all=True,
        append_images=[second],
        duration=100,
        loop=0,
    )

    with pytest.raises(ImageProcessingError) as exc:

        prepare_image(
            output.getvalue(),
            Settings(),
        )

    assert exc.value.code == "MULTI_FRAME_IMAGE"


def test_original_file_unchanged(tmp_path):

    path = tmp_path / "image.png"

    original = make_image("PNG")
    path.write_bytes(original)

    result = prepare_image_file(
        path,
        Settings(),
    )

    assert path.read_bytes() == original

    assert result.source_sha256 == hashlib.sha256(
        original
    ).hexdigest()

    assert result.processed_sha256 == hashlib.sha256(
        result.data
    ).hexdigest()


def test_gemini_payload():

    result = prepare_image(
        make_image(),
        Settings(),
    )

    part = result.to_gemini_part()

    assert part["type"] == "image"
    assert part["mime_type"] == result.mime_type

    assert base64.b64decode(
        part["data"]
    ) == result.data


def test_jpeg_fallback_preserves_dimensions():

    noise = Random(7).randbytes(
        800 * 800 * 3
    )

    image = Image.frombytes(
        "RGB",
        (800, 800),
        noise,
    )

    original = BytesIO()

    image.save(
        original,
        format="JPEG",
        quality=70,
    )

    settings = Settings(max_image_size_mb=1)

    result = prepare_image(
        original.getvalue(),
        settings,
    )

    assert result.mime_type == "image/jpeg"

    assert result.encoding.startswith("jpeg_quality_")

    assert (result.width, result.height) == (800, 800)

    assert (
        result.processed_size_bytes
        <= settings.max_image_size_bytes
    )
