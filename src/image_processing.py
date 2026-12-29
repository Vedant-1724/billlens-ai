"""Secure image validation and preprocessing for BillLens AI."""

import base64
import hashlib
import warnings

from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from src.config import Settings, get_settings


SUPPORTED_FORMATS = {
    "JPEG": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
}


class ImageProcessingError(ValueError):
    """Image-processing failure with a machine-readable code."""

    def __init__(self, code: str, message: str):

        self.code = code
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class PreparedImage:

    data: bytes = field(repr=False)

    source_mime_type: str
    mime_type: str

    source_width: int
    source_height: int

    width: int
    height: int

    source_size_bytes: int

    source_sha256: str
    processed_sha256: str

    orientation_applied: bool
    alpha_flattened: bool

    encoding: str

    @property
    def processed_size_bytes(self) -> int:

        return len(self.data)

    def to_gemini_part(self) -> dict:

        return {
            "type": "image",
            "mime_type": self.mime_type,
            "data": base64.b64encode(
                self.data
            ).decode("ascii"),
        }


def _sha256(data: bytes) -> str:

    return hashlib.sha256(data).hexdigest()


def _encode_png(image: Image.Image) -> bytes:

    output = BytesIO()

    image.save(
        output,
        format="PNG",
        compress_level=6,
    )

    return output.getvalue()


def _encode_jpeg(
    image: Image.Image,
    quality: int,
) -> bytes:

    output = BytesIO()

    image.save(
        output,
        format="JPEG",
        quality=quality,
        subsampling=0,
        optimize=True,
    )

    return output.getvalue()


def prepare_image(
    data: bytes,
    settings: Settings | None = None,
) -> PreparedImage:

    settings = settings or get_settings()

    if not isinstance(data, (bytes, bytearray)):

        raise ImageProcessingError(
            "INVALID_INPUT",
            "Image input must contain bytes.",
        )

    if not data:

        raise ImageProcessingError(
            "EMPTY_IMAGE",
            "The uploaded image is empty.",
        )

    if len(data) > settings.max_image_size_bytes:

        raise ImageProcessingError(
            "FILE_TOO_LARGE",
            "Image exceeds the configured file-size limit.",
        )

    data = bytes(data)

    try:

        with warnings.catch_warnings():

            warnings.simplefilter(
                "error",
                Image.DecompressionBombWarning,
            )

            with Image.open(BytesIO(data)) as image:

                source_format = image.format

                if source_format not in SUPPORTED_FORMATS:

                    raise ImageProcessingError(
                        "UNSUPPORTED_FORMAT",
                        "Only JPEG, PNG and WebP are supported.",
                    )

                source_width, source_height = image.size

                if (
                    source_width * source_height
                    > settings.max_image_pixels
                ):

                    raise ImageProcessingError(
                        "PIXEL_LIMIT_EXCEEDED",
                        "Image exceeds the configured pixel limit.",
                    )

                if getattr(image, "n_frames", 1) != 1:

                    raise ImageProcessingError(
                        "MULTI_FRAME_IMAGE",
                        "Animated or multi-frame images are not supported.",
                    )

                image.verify()

            # Reopen after verification before decoding.

            with Image.open(BytesIO(data)) as image:

                image.load()

                orientation = image.getexif().get(274, 1)

                orientation_applied = orientation in {
                    2, 3, 4, 5, 6, 7, 8
                }

                oriented = ImageOps.exif_transpose(image)

                alpha_flattened = (
                    "A" in oriented.getbands()
                    or "transparency" in oriented.info
                )

                # A new RGB canvas prevents source metadata
                # from being carried into the processed image.

                clean = Image.new(
                    "RGB",
                    oriented.size,
                    "white",
                )

                if alpha_flattened:

                    rgba = oriented.convert("RGBA")

                    clean.paste(
                        rgba,
                        (0, 0),
                        rgba.getchannel("A"),
                    )

                else:

                    clean.paste(
                        oriented.convert("RGB")
                    )

    except ImageProcessingError:

        raise

    except (
        Image.DecompressionBombError,
        Image.DecompressionBombWarning,
    ) as exc:

        raise ImageProcessingError(
            "PIXEL_LIMIT_EXCEEDED",
            "Image dimensions are unsafe.",
        ) from exc

    except (
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        ValueError,
        EOFError,
    ) as exc:

        raise ImageProcessingError(
            "INVALID_IMAGE",
            "The image is corrupted or unreadable.",
        ) from exc

    # Prefer lossless encoding to preserve receipt text.

    processed = _encode_png(clean)

    mime_type = "image/png"
    encoding = "png_lossless"

    if len(processed) > settings.max_image_size_bytes:

        for quality in (95, 90, 85):

            candidate = _encode_jpeg(
                clean,
                quality,
            )

            if len(candidate) <= settings.max_image_size_bytes:

                processed = candidate
                mime_type = "image/jpeg"
                encoding = f"jpeg_quality_{quality}"
                break

        else:

            raise ImageProcessingError(
                "PROCESSED_IMAGE_TOO_LARGE",
                "Processed image exceeds the size limit. "
                "Please provide a smaller image.",
            )

    return PreparedImage(
        data=processed,
        source_mime_type=SUPPORTED_FORMATS[source_format],
        mime_type=mime_type,
        source_width=source_width,
        source_height=source_height,
        width=clean.width,
        height=clean.height,
        source_size_bytes=len(data),
        source_sha256=_sha256(data),
        processed_sha256=_sha256(processed),
        orientation_applied=orientation_applied,
        alpha_flattened=alpha_flattened,
        encoding=encoding,
    )


def prepare_image_file(
    path: str | Path,
    settings: Settings | None = None,
) -> PreparedImage:

    settings = settings or get_settings()

    try:

        with Path(path).open("rb") as file:

            data = file.read(
                settings.max_image_size_bytes + 1
            )

    except OSError as exc:

        raise ImageProcessingError(
            "FILE_READ_ERROR",
            "Unable to read the selected image file.",
        ) from exc

    return prepare_image(
        data,
        settings,
    )
