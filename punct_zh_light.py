# -*- coding: utf-8 -*-
import re
from pathlib import Path
from uuid import uuid4

from taiwan_text import to_taiwan

OUT = Path(__file__).with_name("out.txt")

def add_punct_zh_light(text: str) -> str:
    t = to_taiwan(text.strip())
    # Preserve existing punctuation, literal arguments and mixed-language text.
    # Only the original unpunctuated Chinese prose gets light punctuation.
    if not re.fullmatch(r"[\u3400-\u9fff ]+", t):
        return t

    t = re.sub(r"(所以|因此|但是|可是|不過|然後|接著|另外|同時|其實|因為|如果|雖然|而且|例如|比方說)(?=[^\s，。！？!?])", r"\1，", t)

    t = re.sub(r"(我問你|你覺得|我覺得|你看|你懂嗎|對不對|好不好|可以嗎)(?=[^\s，。！？!?])", r"\1，", t)

    return t + "。"

def main():
    if not OUT.exists():
        raise SystemExit(2)

    raw = OUT.read_text(encoding="utf-8")
    cooked = add_punct_zh_light(raw)
    temporary = OUT.with_suffix(f".{uuid4().hex}.tmp")
    try:
        temporary.write_text(cooked, encoding="utf-8")
        temporary.replace(OUT)
    finally:
        temporary.unlink(missing_ok=True)

if __name__ == "__main__":
    main()
