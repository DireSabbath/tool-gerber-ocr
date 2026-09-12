"""Parse dropped file lists (WinForms DragDrop / URI lists). No Tk."""

from __future__ import annotations

from urllib.parse import unquote


def split_drop_data(data: str, widget=None) -> list[str]:
    raw = (data or "").strip()
    if not raw:
        return []
    parts = _split_braces(raw)
    out: list[str] = []
    for item in parts:
        s = str(item).strip().strip("{}")
        out.extend(uris_to_paths(s) or ([s] if s else []))
    return out


def uris_to_paths(text) -> list[str]:
    if isinstance(text, (list, tuple)):
        text = "\n".join(str(x) for x in text)
    out: list[str] = []
    for line in (text or "").replace("\0", "\n").splitlines():
        s = line.strip().strip("{}")
        if not s or s.startswith("#"):
            continue
        if s.startswith("file://"):
            s = unquote(s[7:])
            if s.startswith("localhost/"):
                s = s[9:]
            elif len(s) >= 3 and s[0] == "/" and s[2] == ":":
                s = s[1:]
        if s:
            out.append(s)
    return out


def _split_braces(text: str) -> list[str]:
    out: list[str] = []
    buf: list[str] = []
    depth = 0
    for ch in text.replace("\r", "\n"):
        if ch == "{":
            if depth > 0:
                buf.append(ch)
            depth += 1
            continue
        if ch == "}":
            depth = max(0, depth - 1)
            if depth == 0:
                piece = "".join(buf).strip()
                if piece:
                    out.append(piece)
                buf = []
            else:
                buf.append(ch)
            continue
        if ch.isspace() and depth == 0:
            piece = "".join(buf).strip()
            if piece:
                out.append(piece)
            buf = []
            continue
        buf.append(ch)
    piece = "".join(buf).strip()
    if piece:
        out.append(piece)
    return out
