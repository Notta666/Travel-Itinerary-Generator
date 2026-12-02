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


def gb2312_hanzi() -> str:
    """GB2312 一级 + 二级汉字（区 0xB0–0xF7，约 6763 字）。二级字含婺 / 泸 / 崂 / 阆 / 嵊 等常见地名用字。"""
    chars = []
    for r in range(0xB0, 0xF8):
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
    return "".join(sorted(set(gb2312_hanzi() + ascii_chars + PUNCT + EXTRA + template_chars())))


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


OFL_TEXT = """\
-----------------------------------------------------------
SIL OPEN FONT LICENSE Version 1.1 - 26 February 2007
-----------------------------------------------------------

PREAMBLE
The goals of the Open Font License (OFL) are to stimulate worldwide
development of collaborative font projects, to support the font creation
efforts of academic and linguistic communities, and to provide a free and
open framework in which fonts may be shared and improved in partnership
with others.

The OFL allows the licensed fonts to be used, studied, modified and
redistributed freely as long as they are not sold by themselves. The
fonts, including any derivative works, can be bundled, embedded,
redistributed and/or sold with any software provided that any reserved
names are not used by derivative works. The fonts and derivatives,
however, cannot be released under any other type of license. The
requirement for fonts to remain under this license does not apply
to any document created using the fonts or their derivatives.

DEFINITIONS
"Font Software" refers to the set of files released by the Copyright
Holder(s) under this license and clearly marked as such. This may
include source files, build scripts and documentation.

"Reserved Font Name" refers to any names specified as such after the
copyright statement(s).

"Original Version" refers to the collection of Font Software components as
distributed by the Copyright Holder(s).

"Modified Version" refers to any derivative made by adding to, deleting,
or substituting -- in part or in whole -- any of the components of the
Original Version, by changing formats or by porting the Font Software to a
new environment.

"Author" refers to any designer, engineer, programmer, technical
writer or other person who contributed to the Font Software.

PERMISSION & CONDITIONS
Permission is hereby granted, free of charge, to any person obtaining
a copy of the Font Software, to use, study, copy, merge, embed, modify,
redistribute, and sell modified and unmodified copies of the Font
Software, subject to the following conditions:

1) Neither the Font Software nor any of its individual components,
in Original or Modified Versions, may be sold by itself.

2) Original or Modified Versions of the Font Software may be bundled,
redistributed and/or sold with any software, provided that each copy
contains the above copyright notice and this license. These can be
included either as stand-alone text files, human-readable headers or
in the appropriate machine-readable metadata fields within text or
binary files as long as those fields can be easily viewed by the user.

3) No Modified Version of the Font Software may use the Reserved Font
Name(s) unless explicit written permission is granted by the corresponding
Copyright Holder. This restriction only applies to the primary font name as
presented to the users.

4) The name(s) of the Copyright Holder(s) or the Author(s) of the Font
Software shall not be used to promote, endorse or advertise any
Modified Version, except to acknowledge the contribution(s) of the
Copyright Holder(s) and the Author(s) or with their explicit written
permission.

5) The Font Software, modified or unmodified, in part or in whole,
must be distributed entirely under this license, and must not be
distributed under any other license. The requirement for fonts to
remain under this license does not apply to any document created
using the Font Software.

TERMINATION
This license becomes null and void if any of the above conditions are
not met.

DISCLAIMER
THE FONT SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND,
EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO ANY WARRANTIES OF
MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT
OF COPYRIGHT, PATENT, TRADEMARK, OR OTHER RIGHT. IN NO EVENT SHALL THE
COPYRIGHT HOLDER BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
INCLUDING ANY GENERAL, SPECIAL, INDIRECT, INCIDENTAL, OR CONSEQUENTIAL
DAMAGES, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF THE USE OR INABILITY TO USE THE FONT SOFTWARE OR FROM
OTHER DEALINGS IN THE FONT SOFTWARE.
"""


def write_ofl(src: str):
    name = TTFont(src)["name"]

    def get(i):
        rec = name.getName(i, 3, 1, 0x409) or name.getName(i, 1, 0, 0)
        return rec.toUnicode() if rec else ""

    text = (
        "本目录字体子集化自 Noto Serif SC，保留 SIL Open Font License 1.1。\n\n"
        f"版权 (name ID 0):\n{get(0)}\n\n"
        f"许可描述 (name ID 13):\n{get(13)}\n\n"
        f"许可 URL (name ID 14):\n{get(14)}\n\n"
        + OFL_TEXT
    )
    (OUT_DIR / "OFL.txt").write_text(text, encoding="utf-8", newline="\n")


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
