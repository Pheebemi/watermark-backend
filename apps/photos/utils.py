import io

from PIL import Image, ImageOps


def add_church_watermark(photo_file, logo_path) -> bytes:
    """Stamp the logo on a photo and return the result as JPEG bytes."""
    photo = ImageOps.exif_transpose(Image.open(photo_file)).convert("RGBA")
    logo = Image.open(logo_path).convert("RGBA")

    # Resize logo to 40% of photo width, preserve aspect ratio
    logo_width = max(1, photo.width * 2 // 5)
    ratio = logo_width / logo.width
    logo = logo.resize((logo_width, max(1, int(logo.height * ratio))), Image.LANCZOS)

    # Center bottom with 20px padding
    x = (photo.width - logo.width) // 2
    y = photo.height - logo.height - 20

    photo.paste(logo, (x, y), logo)  # logo alpha acts as mask

    output = io.BytesIO()
    photo.convert("RGB").save(output, "JPEG", quality=90)
    return output.getvalue()
