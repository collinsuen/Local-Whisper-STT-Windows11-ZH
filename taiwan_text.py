"""Offline Taiwan Traditional Chinese conversion at the client output boundary."""
from functools import lru_cache
from pathlib import Path
import re


class ConversionError(RuntimeError):
    """Do not publish the unconverted transcript if conversion fails."""


# Keep literal arguments and URLs out of the dictionaries. A command must start
# the line or follow a shell prompt or colon. Quote other code with backticks.
_LITERAL = re.compile(
    r"```[\s\S]*?```|`[^`\r\n]*`"
    r"|(?:^|(?<=[：:]))[ \t]*(?:(?:[$>] |PS [^>\n]+> )|"
    r"(?:git|gh|pip[\d.]*|npm|npx|docker|conda)(?=[ \t]+[-a-z])|"
    r"(?:py|python[\d.]*|node|powershell|pwsh|cmd)(?=[ \t]+(?:[-/]|\S+\.(?:py|js|ps1|bat)\b))|"
    r"(?:curl|wget|ssh|scp|cd|dir|echo|ffmpeg|[a-z][\w.-]*\.exe|"
    r"(?:Get|Set|New|Remove|Copy|Move|Invoke|Start|Stop)-[a-z]+)(?=[ \t]))[^\r\n]*"
    r"|(?:[a-z][a-z\d+.-]{0,15}://|www\.|mailto:|[a-z]:[\\/]|\\\\)"
    r"[^\s，。！？；、<>「」『』`]+"
    r"|(?<![\w.+-])[\w.+-]+@[\w.-]+\.[a-z]{2,}"
    r"|(?<![\w])(?:\.{0,2}/|~/)[^\s，。！？；、]+"
    r"|(?<!\w)--?[\w-]+(?:=(?:\"[^\"\n]*\"|'[^'\n]*'|[^\s，。！？；、]+))?",
    re.IGNORECASE | re.MULTILINE,
)

# General localization can change intent (e.g. 支持 -> 支援). Restrict the
# regional vocabulary dictionary to unambiguous computing terms. Leave other
# phrases to OpenCC's contextual STPhrases + Taiwan glyph conversion.
_TECH = re.compile(
    r"程序代码|頭发|应用程序|应用软件|数据库|互联网|文件夹|打印机|服务器|人工智能|智能手机|"
    r"鼠标|软件|硬件|网络|硬盘|内存|视频|音频|屏幕|代码|默认|"
    r"软體|網络|网絡"
)
# Avoid a partial match of 代码 in 程序代码, and a wrong 發 in mixed 頭发.
_PHRASE_INPUT = {"程序代码": "代码", "頭发": "头发"}
_HAN = re.compile(r"[\u3400-\u9fff\uf900-\ufaff\U00020000-\U000323af]+")


@lru_cache(maxsize=1)
def _converters():
    import opencc

    config = Path(opencc.__file__).resolve().parent / "clib" / "share" / "opencc"
    standard = opencc.OpenCC(str(config / "s2tw.json"))
    terms = opencc.OpenCC(str(config / "s2twp.json"))
    if (standard.convert("怎么使用，头发与发展") != "怎麼使用，頭髮與發展"
            or terms.convert("软件和鼠标") != "軟體和滑鼠"):
        raise ConversionError("OpenCC dictionary self-test failed")
    return standard, terms


def to_taiwan(text: str) -> str:
    """Convert prose once per segment, preserving punctuation and literal spans."""
    try:
        standard, terms = _converters()

        def convert_run(match):
            parts = []
            pos = 0
            run = match.group()
            for word in _TECH.finditer(run):
                if word.start() > pos:
                    parts.append(standard.convert(run[pos:word.start()]))
                key = word.group()
                parts.append(terms.convert(_PHRASE_INPUT.get(key, key)))
                pos = word.end()
            if pos < len(run):
                parts.append(standard.convert(run[pos:]))
            if not all(parts):
                raise ConversionError("Empty converted span")
            return "".join(parts)

        pieces = []
        pos = 0
        for literal in _LITERAL.finditer(text):
            pieces.append(_HAN.sub(convert_run, text[pos:literal.start()]))
            pieces.append(literal.group())
            pos = literal.end()
        pieces.append(_HAN.sub(convert_run, text[pos:]))
        return "".join(pieces)
    except Exception as exc:
        raise ConversionError("Taiwan conversion unavailable. Check OpenCC and dictionaries.") from exc


if __name__ == "__main__":
    if to_taiwan("我要怎么使用这个软件") != "我要怎麼使用這個軟體":
        raise SystemExit(1)
    print("OpenCC Taiwan conversion OK")
