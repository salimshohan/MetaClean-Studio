"""Generate multi-resolution Windows .ico and .png icons for MetaClean Studio."""

from pathlib import Path
import sys

from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def generate_icons() -> Path:
    """Create a crisp multi-size Windows .ico and PNG preview in app/resources/icons."""
    icons_dir = REPO_ROOT / "app" / "resources" / "icons"
    icons_dir.mkdir(parents=True, exist_ok=True)
    ico_path = icons_dir / "metaclean_studio.ico"
    png_path = icons_dir / "metaclean_studio.png"

    # Draw high-res 256x256 icon using Pillow supersampling (4x -> 1024x1024 -> 256x256)
    size = 1024
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded navy background card
    draw.rounded_rectangle(
        [32, 32, size - 32, size - 32],
        radius=220,
        fill=(11, 27, 56, 255),
        outline=(42, 79, 143, 255),
        width=20,
    )

    # Orange shield outline
    shield_pts = [
        (512, 160),
        (800, 265),
        (800, 515),
        (760, 660),
        (650, 790),
        (512, 872),
        (374, 790),
        (264, 660),
        (224, 515),
        (224, 265),
    ]
    draw.polygon(shield_pts, fill=(16, 40, 82, 255), outline=(255, 122, 24, 255), width=36)

    # White camera lens ring
    draw.ellipse([362, 345, 662, 645], outline=(244, 247, 251, 255), width=34)

    # Orange checkmark inside lens
    draw.line([(442, 498), (496, 554), (594, 444)], fill=(255, 122, 24, 255), width=40, joint="curve")

    master = img.resize((256, 256), Image.Resampling.LANCZOS)
    master.save(png_path, format="PNG")
    master.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Generated icons: {ico_path} and {png_path}")
    return ico_path


if __name__ == "__main__":
    generate_icons()
