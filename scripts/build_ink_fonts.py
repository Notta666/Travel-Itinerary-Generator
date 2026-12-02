"""生成手册用思源宋体预子集（InkSerif-Regular/Black.woff2）与 OFL.txt。

可重复执行：python scripts/build_ink_fonts.py [--src NotoSerifSC-VF.ttf]
"""
import argparse
import io
import re
import sys
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.varLib.instancer import instantiateVariableFont
from fontTools.subset import Options, Subsetter

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "utils" / "design" / "static" / "fonts"
DEFAULT_SRC = "C:/Windows/Fonts/NotoSerifSC-VF.ttf"

PUNCT = "，。、；：？！“”‘’（）《》〈〉【】—…·￥％～〇"
EXTRA = "壹贰叁肆伍陆柒捌玖拾宿"
CJK_RE = re.compile(r"[\u3400-\u9fff]")


def gb2312_level1() -> str:
    chars = []
    for r in range(0xB0, 0xD8):
        for c in range(0xA1, 0xFF):
            try:
                chars.append(bytes([r, c]).decode("gb2312"))
            except UnicodeDecodeError:
                continue
    return "".join(chars)


def template_chars() -> str:
    found = set()
    files = []
    tpl = ROOT / "utils" / "brochure" / "templates"
    if tpl.exists():
        files += [p for p in tpl.rglob("*") if p.is_file()]
    for rel in ("webapp/templates/index.html", "utils/brochure/view.py"):
        p = ROOT / rel
        if p.exists():
            files.append(p)
    for p in files:
        try:
            found.update(CJK_RE.findall(p.read_text(encoding="utf-8")))
        except (UnicodeDecodeError, OSError):
            continue
    return "".join(sorted(found))


def build_charset() -> str:
    ascii_chars = "".join(chr(i) for i in range(0x20, 0x7F))
    return "".join(sorted(set(gb2312_level1() + ascii_chars + PUNCT + EXTRA + template_chars())))


def make_instance(src: str, wght: float) -> TTFont:
    font = TTFont(src)
    axis = next(a for a in font["fvar"].axes if a.axisTag == "wght")
    target = wght
    if wght > axis.maxValue:
        print(f"警告: wght={wght} 超出轴上限 {axis.maxValue}，取上限", file=sys.stderr)
        target = axis.maxValue
    return instantiateVariableFont(font, {"wght": target})


def subset_to_woff2(font: TTFont, charset: str) -> bytes:
    opts = Options()
    opts.flavor = "woff2"
    opts.hinting = False
    opts.desubroutinize = True
    opts.layout_features = list(opts.layout_features) + ["vert", "vrt2"]
    opts.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]
    sub = Subsetter(options=opts)
    sub.populate(text=charset)
    sub.subset(font)
    buf = io.BytesIO()
    font.flavor = "woff2"
    font.save(buf)
    return buf.getvalue()


def write_ofl(src: str):
    name = TTFont(src)["name"]

    def get(i):
        rec = name.getName(i, 3, 1, 0x409) or name.getName(i, 1, 0, 0)
        return rec.toUnicode() if rec else ""

    text = (
        "本目录字体子集化自 Noto Serif SC，保留 SIL Open Font License 1.1。\n\n"
        f"版权 (name ID 0):\n{get(0)}\n\n"
        f"许可描述 (name ID 13):\n{get(13)}\n\n"
        f"许可 URL (name ID 14):\n{get(14)}\n"
    )
    (OUT_DIR / "OFL.txt").write_text(text, encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=DEFAULT_SRC)
    args = ap.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    charset = build_charset()
    print(f"字表字数: {len(charset)}")
    for wght, fname in ((400, "InkSerif-Regular.woff2"), (900, "InkSerif-Black.woff2")):
        data = subset_to_woff2(make_instance(args.src, wght), charset)
        (OUT_DIR / fname).write_bytes(data)
        print(f"{fname}: {len(data)} 字节")
    write_ofl(args.src)


if __name__ == "__main__":
    main()
