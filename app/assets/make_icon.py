"""Generates icon.ico (all Windows sizes), icon.icns (macOS) and icon.png to match logo.svg: sound bars forming a play button."""
import os

from PIL import Image, ImageChops, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
S = 1024                      # master canvas; downscaled for each icon size
START, END = (0x6D, 0x8C, 0xFF), (0x14, 0xC9, 0xB0)


def gradient(size):
    """Diagonal gradient, top-left START to bottom-right END."""
    n = 256
    g = Image.new('L', (n, n))
    g.putdata([(x + y) * 255 // (2 * (n - 1)) for y in range(n) for x in range(n)])
    g = g.resize((size, size), Image.BILINEAR)
    return Image.composite(Image.new('RGB', (size, size), END),
                           Image.new('RGB', (size, size), START), g)


def master():
    pad = int(S * 0.04)
    tile = Image.new('L', (S, S), 0)
    ImageDraw.Draw(tile).rounded_rectangle((pad, pad, S - pad, S - pad), radius=int(S * 0.22), fill=255)

    img = Image.new('RGBA', (S, S), (0, 0, 0, 0))
    img.paste(gradient(S), (0, 0), tile)

    # Same geometry as logo.svg, on its 48-unit grid: (x, half height) of each bar
    bars = Image.new('L', (S, S), 0)
    d, unit = ImageDraw.Draw(bars), S / 48
    for x, half in ((15, 13.5), (21.5, 10), (28, 6.5), (34.5, 3)):
        d.rounded_rectangle(((x - 2) * unit, (24 - half) * unit, (x + 2) * unit, (24 + half) * unit),
                            radius=2 * unit, fill=255)

    white = Image.new('RGBA', (S, S), (255, 255, 255, 255))
    img.paste(white, (0, 0), ImageChops.multiply(bars, tile))
    return img


def main():
    img = master()
    img.resize((256, 256), Image.LANCZOS).save(os.path.join(HERE, 'icon.png'))
    sizes = [16, 20, 24, 32, 40, 48, 64, 128, 256]
    frames = [img.resize((n, n), Image.LANCZOS) for n in sizes]
    frames[-1].save(os.path.join(HERE, 'icon.ico'), sizes=[(n, n) for n in sizes],
                    append_images=frames[:-1])
    # macOS icons leave a wider margin around the tile
    mac, n = Image.new('RGBA', (S, S), (0, 0, 0, 0)), int(S * 0.875)
    mac.paste(img.resize((n, n), Image.LANCZOS), ((S - n) // 2,) * 2)
    mac.save(os.path.join(HERE, 'icon.icns'))
    print('wrote icon.ico, icon.icns and icon.png')


if __name__ == '__main__':
    main()
