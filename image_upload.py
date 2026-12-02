
from io import BytesIO
from uuid import uuid4
from PIL import Image, ImageOps, UnidentifiedImageError


def prepare_image(upload, max_size):
    if upload is None or not upload.filename:
        return None, None

    data = upload.stream.read(max_size + 1)

    if len(data) > max_size:
        raise ValueError("Image must be 5 MB or smaller.")

    try:
        with Image.open(BytesIO(data)) as image:
            if image.format not in ("JPEG", "PNG"):
                raise ValueError("Only JPEG and PNG images are supported.")

            if image.width * image.height > 20_000_000:
                raise ValueError("Image dimensions are too large.")

            image.load()
            image = ImageOps.exif_transpose(image)
            image = image.convert("RGB")
            image.thumbnail((1600, 1600))

            output = BytesIO()
            image.save(output, format="JPEG", quality=85)

    except (
        UnidentifiedImageError,
        OSError,
        Image.DecompressionBombError,
    ) as exc:
        raise ValueError("Upload a valid image file.") from exc

    filename = f"{uuid4().hex}.jpg"

    return filename, output.getvalue()