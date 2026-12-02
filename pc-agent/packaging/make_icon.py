"""Gera o jarvis.ico (orb ciano) usado no JarvisAgent.exe. Uso: python make_icon.py saida.ico"""
import sys

from PIL import Image, ImageDraw


def orb(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    c = size / 2
    for i in range(size // 2, 0, -1):
        t = i / c
        d.ellipse([c - i, c - i, c + i, c + i],
                  fill=(int(200 * (1 - t)), int(229 * (0.55 + 0.45 * (1 - t))), int(255 * (0.7 + 0.3 * (1 - t))), 255))
    return img


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else "jarvis.ico"
    orb(256).save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print("ícone:", out)
