"""Split the GerView UI out of yuhua-smt-install.zip and publish yuhua-ui.zip.

The installer zip stays on refs-media. This asset is only the viewer chrome
(shell, GerView, rulers, control libraries, icons, coordinate-layer colors).
YHBomCad.ini and machine/BOM databases are left behind. Does not touch
windows-portable.
"""

from __future__ import annotations

import hashlib
import sys
import zipfile
from pathlib import Path

from pack.publish_github_release import (
    delete_asset,
    find_named_asset,
    get_release_by_tag,
    resolve_repo,
    resolve_token,
    update_release,
    upload_asset,
    _request,
)

REPO = "DireSabbath/gerber-ocr-export"
REFS_TAG = "refs-media"
UI_ASSET = "yuhua-ui.zip"
SOURCE_SHA256 = "9d7c65ec3a6a286a9fdf0a9c9eef1c87a026d470cc8bd09e685bbcbaa2edce4c"
MANIFEST_NAME = "MANIFEST.txt"

UI_ENTRIES = frozenset(
    {
        "GerView.dll",
        "DSControls.DLL",
        "SunnyUI.dll",
        "SunnyUI.Common.dll",
        "HZH_Controls.dll",
        "CustomColorDialog.dll",
        "Ruler.dll",
        "FileListBox.dll",
        "Changelog.dll",
        "favicon.ico",
        "羽华SMT快速编程系统.exe",
        "羽华SMT快速编程系统.exe.config",
        "config/GerViewConfig_Config.xml",
    }
)

ICON_SOURCES = frozenset(
    {
        "GerView.dll",
        "DSControls.DLL",
        "Ruler.dll",
        "FileListBox.dll",
    }
)

SECRET_MARKERS = (
    b"qpxolfdktdrtvqqcoymixdowoxhbyvjhohkkxpqr",
    b"t-admin123!",
)

VISUAL_TAGS = (
    "坐标字体",
    "MyColorSerialized",
    "坐标层默认颜色透明度",
    "是否显示坐标矩形外框",
    "是否显示基板尺寸外框",
    "是否显示基板备注框",
    "选中的坐标十字架大小",
    "坐标极性默认位置",
    "打印位号图自动居中",
)

UI_ROW = (
    "| `yuhua-ui.zip` | 从 `yuhua-smt-install.zip` 拆出的 GerView 界面 | "
    "壳程序、GerView、标尺与控件库、工具栏图标、坐标层颜色。"
    "**不是产品，不要打进便携包。** 不含 SQL ini。 |"
)

LAYOUT_TEXT = """GerView 界面结构（从 GerView.dll 类型名整理，供对照风格）

顶栏
- menuStrip1：文件 / 编辑 / 工具 / 视图 / 图层
- toolStrip1：打开、保存、新建

画布
- splitContainer1
- horizonalRuler / verticleRuler（Ruler.dll，毫米刻度）
- pcbImagePanel：黑底光绘，滚轮缩放，右键平移，全屏十字

左侧
- fileListBox + fileListToolStrip（图层上移、下移、添加、卸载）

右侧
- splitContainer2 / tabControl1
- 坐标表 DGV、面别、坐标点数

底栏 statusStrip1
- xLocationToolStripStatusLabel
- yLocationToolStripStatusLabel
- scaleToolStripStatusLabel
- LayerNameToolStripStatusLabel

位号 OCR（SmtOcrForm）
- pictureBox1 预览，listBox1 位号，trackBar1 缩放
- textBox1 位号，StartButton / StopButton

本仓库桌面窗口只沿用查看、框选、位号 OCR、导出的外观（深色条、黄字标题、微软雅黑、红色半透明坐标框）。
不包含机台程序、BOM、元件库菜单。
"""

README_TEXT = """羽华 GerView 界面（从安装包拆出，不是产品）

来源：refs-media 上的 yuhua-smt-install.zip。
本包只保留查看器界面，便于对照 UI 风格。不要打进 GerberOCR 便携包，不要覆盖 windows-portable。

包含
- ui/羽华SMT快速编程系统.exe：主窗口壳（Windows，.NET Framework 4.5.2，需同目录 DLL）
- ui/GerView.dll：GerberForm / SmtOcrForm
- ui/Ruler.dll、FileListBox.dll、DSControls.DLL、SunnyUI、HZH_Controls、Changelog
- ui/config/GerViewConfig_Config.xml：坐标层颜色与字体
- style/layout.txt：窗口分区
- style/visual.txt：坐标字体、颜色、透明度
- style/controls.txt：GerView 控件名
- style/icons/：从 GerView / 标尺 / 图层列表抽出的图标，以及 favicon.ico

不含
- config/YHBomCad.ini（SQL 账号口令）
- BOM、元件库、机台程序 DLL、卸载器

桌面窗口的深色条颜色在仓库 desktop_win/UiChrome.cs。坐标字体按本包 visual.txt 使用微软雅黑。
"""


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def _norm(name: str) -> str:
    return name.replace("\\", "/").lstrip("/")


def assert_no_secrets(blob: bytes, label: str) -> None:
    for mark in SECRET_MARKERS:
        if mark in blob:
            raise RuntimeError(f"{label} contains secret marker {mark!r}")


def visual_text(xml: bytes) -> str:
    text = xml.decode("utf-8", "replace")
    lines = ["GerViewConfig 里和界面有关的项", ""]
    for tag in VISUAL_TAGS:
        start = text.find(f"<{tag}>")
        end = text.find(f"</{tag}>")
        if start < 0 or end < start:
            lines.append(f"{tag}: （安装包里没有这项）")
            continue
        value = text[start + len(tag) + 2 : end].strip()
        lines.append(f"{tag}: {value or '（空）'}")
    lines.append("")
    lines.append("坐标层默认色 MyColorSerialized=FFFF0000 即不透明红；透明度 50 画在黑底上。")
    lines.append("桌面窗口色条：栏 #1C1C1C，状态栏 #111111，标题黄 #F2E14A，缩放绿 #7DFF7D。")
    return "\n".join(lines) + "\n"


def control_names(blob: bytes) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    buf = bytearray()

    def flush() -> None:
        if not buf or len(buf) > 80:
            buf.clear()
            return
        try:
            text = bytes(buf).decode("utf-8")
        except UnicodeDecodeError:
            buf.clear()
            return
        buf.clear()
        if any(ch.isspace() for ch in text):
            return
        if text in {"Form", "ToolStripMenuItem", "ToolStripButton", "ToolStripStatusLabel"}:
            return
        keep = (
            text.endswith("ToolStripMenuItem")
            or text.endswith("ToolStripButton")
            or text.endswith("ToolStripStatusLabel")
            or text.endswith("Form")
            or text
            in {
                "pcbImagePanel",
                "fileListBox",
                "menuStrip1",
                "statusStrip1",
                "toolStrip1",
                "horizonalRuler",
                "verticleRuler",
                "splitContainer1",
                "splitContainer2",
            }
        )
        if keep and text not in seen:
            seen.add(text)
            found.append(text)

    for byte in blob:
        if byte == 0:
            flush()
        elif byte >= 32:
            buf.append(byte)
        else:
            buf.clear()
    flush()
    return found


def _pngs(data: bytes) -> list[bytes]:
    sig = b"\x89PNG\r\n\x1a\n"
    out: list[bytes] = []
    i = 0
    while True:
        j = data.find(sig, i)
        if j < 0:
            break
        end = data.find(b"IEND", j + 8)
        if end < 0 or end - j > 2_000_000:
            i = j + 8
            continue
        blob = data[j : end + 8]
        if len(blob) >= 64 and blob[-8:-4] == b"IEND":
            out.append(blob)
        i = end + 8
    return out


def _bmps(data: bytes) -> list[bytes]:
    out: list[bytes] = []
    i = 0
    while True:
        j = data.find(b"BM", i)
        if j < 0:
            break
        if j + 26 > len(data):
            break
        size = int.from_bytes(data[j + 2 : j + 6], "little")
        dib = int.from_bytes(data[j + 14 : j + 18], "little")
        width = int.from_bytes(data[j + 18 : j + 22], "little", signed=True)
        height = int.from_bytes(data[j + 22 : j + 26], "little", signed=True)
        if (
            54 <= size <= 2_000_000
            and j + size <= len(data)
            and dib in (40, 108, 124)
            and 1 <= abs(width) <= 4000
            and 1 <= abs(height) <= 4000
        ):
            out.append(data[j : j + size])
            i = j + size
        else:
            i = j + 2
    return out


def iter_icons(name: str, blob: bytes) -> list[tuple[str, bytes]]:
    if name not in ICON_SOURCES:
        return []
    stem = Path(name).stem
    icons: list[tuple[str, bytes]] = []
    seen: set[str] = set()
    n = 0
    for kind, chunks in (("png", _pngs(blob)), ("bmp", _bmps(blob))):
        for chunk in chunks:
            digest = sha256_bytes(chunk)
            if digest in seen:
                continue
            seen.add(digest)
            n += 1
            if n > 80:
                return icons
            icons.append((f"style/icons/{stem}-{n:03d}.{kind}", chunk))
    return icons


def read_ui_entries(src: Path) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    with zipfile.ZipFile(src) as zin:
        for info in zin.infolist():
            name = _norm(info.filename)
            if name not in UI_ENTRIES:
                continue
            blob = zin.read(info)
            assert_no_secrets(blob, name)
            found[name] = blob
    missing = sorted(UI_ENTRIES - set(found))
    if missing:
        raise RuntimeError(f"installer missing UI entries: {missing}")
    return found


def build_ui_zip(src: Path, dest: Path) -> Path:
    entries = read_ui_entries(src)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        dest.unlink()
    xml = entries["config/GerViewConfig_Config.xml"]
    controls = control_names(entries["GerView.dll"])
    control_body = (
        "GerView.dll 控件与窗体名\n\n" + "\n".join(controls) + ("\n" if controls else "（未解析到控件名）\n")
    )
    with zipfile.ZipFile(dest, "w", compression=zipfile.ZIP_DEFLATED) as zout:
        for name in sorted(entries):
            zout.writestr(f"ui/{name}", entries[name])
        zout.writestr("README.txt", README_TEXT)
        zout.writestr("style/layout.txt", LAYOUT_TEXT)
        zout.writestr("style/visual.txt", visual_text(xml))
        zout.writestr("style/controls.txt", control_body)
        zout.writestr("style/icons/favicon.ico", entries["favicon.ico"])
        for name, blob in entries.items():
            for arc, icon in iter_icons(name, blob):
                assert_no_secrets(icon, arc)
                zout.writestr(arc, icon)
    assert_zip_clean(dest)
    return dest


def assert_zip_clean(path: Path) -> None:
    with zipfile.ZipFile(path) as zf:
        for info in zf.infolist():
            name = info.filename.replace("\\", "/")
            lowered = name.lower()
            if (
                "yhbomcad.ini" in lowered
                or lowered.endswith(".mdb")
                or lowered.endswith(".db")
                or "unins000" in lowered
                or "bommerger" in lowered
                or "libger" in lowered
            ):
                raise RuntimeError(f"UI zip includes {name}")
            if name.startswith("ui/") or name.startswith("style/icons/"):
                assert_no_secrets(zf.read(info), name)


def patch_release_body(body: str) -> str:
    text = (body or "").replace("\r\n", "\n")
    if "`yuhua-ui.zip`" in text:
        return text if text.endswith("\n") else text + "\n"
    lines = text.split("\n")
    out: list[str] = []
    inserted = False
    for line in lines:
        out.append(line)
        if (not inserted) and "| `yuhua-smt-install.zip` |" in line:
            out.append(UI_ROW)
            inserted = True
    if not inserted:
        if out and out[-1] != "":
            out.append("")
        out.append(UI_ROW)
    return "\n".join(out).rstrip() + "\n"


def patch_ui_manifest(old: str, *, size: int, digest: str) -> str:
    lines = old.replace("\r\n", "\n").split("\n")
    out: list[str] = []
    skip_assets = False
    inserted_asset = False
    inserted_orig = False
    asset_line = f"  {UI_ASSET}\t{size}\tsha256:{digest}"
    for line in lines:
        if line.startswith("Release assets:"):
            out.append(line)
            out.append(asset_line)
            skip_assets = True
            inserted_asset = True
            continue
        if skip_assets and line.startswith("  ") and "\t" in line:
            if UI_ASSET in line:
                continue
            out.append(line)
            continue
        skip_assets = False
        if line.startswith("Original paths:") and not inserted_orig:
            out.append(line)
            out.append(
                f"  {UI_ASSET}\t{size}\tsha256:{digest}\t-> {UI_ASSET} (UI slice of yuhua-smt-install.zip)"
            )
            inserted_orig = True
            continue
        if inserted_orig and UI_ASSET in line and "\t" in line:
            continue
        out.append(line)
    text = "\n".join(out).rstrip() + "\n"
    if not inserted_asset:
        text += asset_line + "\n"
    return text


REQUIRED_MANIFEST_ASSETS = (
    "yuhua-smt-install.zip",
    "smt-mes.zip",
    "business-gerber-data.zip",
    "Pick.Place.for.DS2L02196A.csv",
)


def manifest_has_existing_assets(text: str) -> bool:
    return all(name in text for name in REQUIRED_MANIFEST_ASSETS)


def _load_manifest(assets: list, token: str) -> str:
    man = find_named_asset(assets, MANIFEST_NAME)
    url = ""
    if man:
        url = str(man.get("url") or man.get("browser_download_url") or "")
    if url:
        status, raw = _request(
            "GET",
            url,
            token,
            extra_headers={"Accept": "application/octet-stream"},
        )
        if status == 200 and raw and manifest_has_existing_assets(raw.decode("utf-8", "replace")):
            return raw.decode("utf-8", "replace")
    raise RuntimeError("refusing to replace MANIFEST; existing asset list was not downloaded")


def publish_ui(zip_path: Path, *, token: str, repo: str = REPO) -> None:
    digest = sha256_file(zip_path)
    rel = get_release_by_tag(repo, token, REFS_TAG)
    if rel is None:
        raise RuntimeError("missing refs-media release")
    rid = int(rel["id"])
    assets = rel.get("assets") or []
    existing = find_named_asset(assets, UI_ASSET)
    remote_digest = str((existing or {}).get("digest") or "")
    if existing and remote_digest == f"sha256:{digest}":
        print(f"keep existing {UI_ASSET} id={existing.get('id')}")
    else:
        if existing:
            delete_asset(repo, token, int(existing["id"]))
        upload_asset(repo, token, rid, zip_path, UI_ASSET)
        rel = get_release_by_tag(repo, token, REFS_TAG) or rel
        assets = rel.get("assets") or []
        rid = int(rel["id"])
    old = _load_manifest(assets, token)
    if not manifest_has_existing_assets(old):
        raise RuntimeError("refusing to replace MANIFEST; existing assets are missing from the text")
    new_man = patch_ui_manifest(old, size=zip_path.stat().st_size, digest=digest)
    if not manifest_has_existing_assets(new_man) or UI_ASSET not in new_man:
        raise RuntimeError("patched MANIFEST dropped an existing asset")
    tmp = zip_path.with_name("refs-media-" + MANIFEST_NAME)
    tmp.write_text(new_man, encoding="utf-8")
    man = find_named_asset(assets, MANIFEST_NAME)
    if man:
        delete_asset(repo, token, int(man["id"]))
    upload_asset(
        repo,
        token,
        rid,
        tmp,
        MANIFEST_NAME,
        content_type="text/plain; charset=utf-8",
        min_size=20,
    )
    body = patch_release_body(str(rel.get("body") or ""))
    update_release(repo, token, rid, name=str(rel.get("name") or "参考资料 / 大文件（非产品）"), body=body)
    print(f"published {UI_ASSET} sha256:{digest} on {REFS_TAG}")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    publish = "--publish" in argv
    args = [item for item in argv if not item.startswith("-")]
    src = Path(args[0] if args else "yuhua-smt-install.zip")
    dest = Path(args[1] if len(args) > 1 else "dist/yuhua-ui.zip")
    if not src.is_file():
        print(f"missing {src}", file=sys.stderr)
        return 2
    digest = sha256_file(src)
    if digest != SOURCE_SHA256:
        print(f"unexpected installer sha256 {digest}", file=sys.stderr)
        return 2
    build_ui_zip(src, dest)
    print(f"wrote {dest} size={dest.stat().st_size} sha256:{sha256_file(dest)}")
    if not publish:
        return 0
    token = resolve_token()
    repo = resolve_repo() or REPO
    if not token:
        print("need gh auth token", file=sys.stderr)
        return 2
    publish_ui(dest, token=token, repo=repo)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
