"""
Static Image to WebP Converter Module

Converts static images (PNG, JPG, etc.) to WebP format.
"""

import argparse
import io
import os
import sys
import logging
from typing import Optional
from PIL import Image

logger = logging.getLogger(__name__)


def compress_image_to_webp_buffer(
    img: Image.Image,
    quality: int = 80,
    max_size: Optional[int] = None,
    compress_faster: bool = False,
) -> Optional[io.BytesIO]:
    """
    Encode a PIL Image to an in-memory WebP buffer, compressing via binary
    search on quality when max_size (in KB) is specified.

    Returns None if max_size cannot be satisfied even at quality 0.
    """
    if not isinstance(quality, int) or not (0 <= quality <= 100):
        raise ValueError(f"Quality must be an integer between 0 and 100. Got: {quality}")
    if max_size is not None and (not isinstance(max_size, int) or max_size <= 0):
        raise ValueError(f"Max size must be a positive integer or None. Got: {max_size}")
    if not isinstance(compress_faster, bool):
        raise TypeError(f"'compress_faster' must be strictly a boolean. Got: {type(compress_faster).__name__}")

    if img.mode not in ('RGB', 'RGBA'):
        img = img.convert('RGBA')

    def _encode(q: int, method: int = 4) -> io.BytesIO:
        buf = io.BytesIO()
        img.save(buf, format='WEBP', quality=q, method=method)
        buf.seek(0)
        return buf

    buffer = _encode(quality, method=4)
    if max_size is None:
        return buffer

    max_bytes = max_size * 1024
    current_size = buffer.getbuffer().nbytes
    if current_size <= max_bytes:
        return buffer

    min_target = int(max_bytes * 0.75) if compress_faster else max_bytes
    logger.info("Static WebP too big (%.1fKB > %dKB). Compressing...", current_size / 1024, max_size)

    low, high = 0, quality - 1
    best_buf = None
    best_q = None

    while low <= high:
        mid = (low + high) // 2
        candidate = _encode(mid, method=4)
        size = candidate.getbuffer().nbytes

        if min_target <= size <= max_bytes:
            logger.info("Compressed static WebP to %.1fKB at Q=%d.", size / 1024, mid)
            return candidate
        elif size < min_target:
            best_buf = candidate
            best_q = mid
            low = mid + 1
        else:
            high = mid - 1

    if best_buf is not None:
        logger.info("Compressed static WebP to %.1fKB at Q=%d.", best_buf.getbuffer().nbytes / 1024, best_q)
        return best_buf

    logger.error("Could not compress static WebP under %dKB even at Q=0.", max_size)
    return None


def recompress_webp_file(
    filepath: str,
    quality: int = 80,
    max_size: Optional[int] = None,
    compress_faster: bool = False,
) -> bool:
    """Re-encode an existing WebP file in-place to satisfy max_size (in KB)."""
    temp_path = f"{filepath}.tmp.webp"
    try:
        with Image.open(filepath) as img:
            img.load()
            buf = compress_image_to_webp_buffer(
                img,
                quality=quality,
                max_size=max_size,
                compress_faster=compress_faster,
            )

        if buf is None:
            return False

        with open(temp_path, 'wb') as f:
            f.write(buf.getvalue())
        os.replace(temp_path, filepath)
        return True
    except Exception as e:
        logger.error("Failed to recompress %s: %s", filepath, e)
        return False
    finally:
        if os.path.exists(temp_path):
            try:
                os.remove(temp_path)
            except Exception:
                pass


def convert_image_to_webp(
    input_path: str,
    output_path: str,
    width: int = 512,
    height: int = 512,
    quality: int = 80,
    max_size: Optional[int] = None,
    compress_faster: bool = False,
) -> bool:
    """
    Convert a static image to WebP with resizing, padding, and optional max_size compression.
    """
    try:
        if not isinstance(width, int) or width <= 0:
            raise ValueError(f"Width must be a positive integer. Got: {width}")
        if not isinstance(height, int) or height <= 0:
            raise ValueError(f"Height must be a positive integer. Got: {height}")

        with Image.open(input_path) as img:
            if img.mode != 'RGBA':
                img = img.convert('RGBA')

            # Calculate target dimensions
            target_size = (width, height)

            # Resize image maintaining aspect ratio
            img.thumbnail(target_size, Image.Resampling.LANCZOS)

            # Create a new transparent image with the target dimensions
            new_img = Image.new('RGBA', target_size, (0, 0, 0, 0))

            # Calculate position to center the image
            x = (target_size[0] - img.width) // 2
            y = (target_size[1] - img.height) // 2

            # Paste the resized image onto the center of the canvas
            new_img.paste(img, (x, y), img)

            buf = compress_image_to_webp_buffer(
                new_img,
                quality=quality,
                max_size=max_size,
                compress_faster=compress_faster,
            )

        if buf is None:
            logger.error("Could not produce a WebP file under %sKB for %s", max_size, input_path)
            return False

        output_dir = os.path.dirname(output_path)
        if output_dir and not os.path.exists(output_dir):
            os.makedirs(output_dir, exist_ok=True)

        with open(output_path, 'wb') as f:
            f.write(buf.getvalue())

        logger.info("Successfully converted %s to %s", input_path, output_path)
        return True
    except Exception as e:
        logger.error("Failed to convert %s: %s", input_path, e)
        return False

if __name__ == "__main__":
    import pathlib
    
    # Configure logging
    logging.basicConfig(
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
        level=logging.INFO,
        stream=sys.stdout
    )
    logger_name = pathlib.Path(__file__).stem
    logger = logging.getLogger(logger_name)

    parser = argparse.ArgumentParser(
        description="Convert static images to WebP.",
        formatter_class=argparse.RawTextHelpFormatter
    )

    # Required positional arguments
    parser.add_argument("input_file", help="Path to the input image file.")
    parser.add_argument("output_file", help="Path for the output WebP file.")

    # Optional arguments with default values
    parser.add_argument("--width", type=int, default=512, help="Output width in pixels. Default: 512.")
    parser.add_argument("--height", type=int, default=512, help="Output height in pixels. Default: 512.")
    parser.add_argument("--quality", type=int, default=80, help="WebP quality (0-100). Default: 80.")
    parser.add_argument("--max-size", type=int, default=None,
                        help="Maximum file size in kilobytes. Default: None.\n(Note: This will compress the WebP file to meet the target size by reducing quality).")
    parser.add_argument("--fast", dest="compress_faster", action="store_true",
                        help="Enable faster compression by using a range target of 75%% to max size. Disabled by default.")

    args = parser.parse_args()

    success = convert_image_to_webp(
        input_path=args.input_file,
        output_path=args.output_file,
        width=args.width,
        height=args.height,
        quality=args.quality,
        max_size=args.max_size,
        compress_faster=args.compress_faster,
    )

    if not success:
        sys.exit(1)
