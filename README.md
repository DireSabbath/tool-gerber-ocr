# Gerber 丝印位号 OCR 导出

> [English](README.en.md) | [简体中文](README.zh-CN.md) | [繁體中文](README.zh-TW.md) | [Español](README.es.md) | [Deutsch](README.de.md) | [Français](README.fr.md) | [日本語](README.ja.md) | [Português](README.pt.md) | [한국어](README.ko.md) | [العربية](README.ar.md) | [Русский](README.ru.md) | [Italiano](README.it.md)

独立程序窗口（不是浏览器）：导入 RS-274X Gerber 后先校验板向、勾选图层，再框选相同焊盘提取坐标，删掉多余拼板只留一块，打开「位号OCR实时校正」识别丝印位号，最后导出。左侧图层栏、右侧坐标栏，两栏列宽在加载时按内容撑开，预览画布按羽华 GerView 缩放/拖拽。

1. **文件 → 打开文件**（RS-274X / `.gbx`，含无扩展名的 `to`/`ts`），确认正面/反面并勾选所需图层
2. 在焊盘/钢网层上**框选相同焊盘**提取坐标；框选一块区域后用右键菜单 **只保留选中拼板**，去掉其它拼板
3. **文件 → 位号OCR** 打开「位号OCR实时校正」：勾选 **自动标注** 扫描丝印（C63、U11…）并贴到器件上；取消勾选则只显示图形，点选后手打位号。F1/F2 上一个/下一个
4. **文件 → 导出** CSV、Excel、位号图 PDF

示例板（`111/`、`DS2L02196A/`、`灯板.gbx`）不在 Git 树里，见下方「参考资料 / 大文件」的 `business-gerber-data.zip`。解压到仓库根目录后，启动窗口会自动加载 `DS2L02196A`。

## 范围

只做四步：导入 RS-274X Gerber 并确认板向/图层 → 框选焊盘提取坐标并只留一块 → 位号OCR实时校正（自动标注可开关）→ 导出 CSV / Excel / 位号图 PDF。

不包含 SMT 编程、MES、元件库、飞达、机台示教、Yamaha/ODB/DXF/钻孔/网表/CAM 层运算，以及网页端。

## 安装

```bash
sudo apt-get install -y tesseract-ocr
pip install -r requirements.txt
```

## 独立程序窗口

```bash
python -m gerber_ocr
# 或
python -m gerber_ocr serve --samples .
```

窗口标题为 `Gerber 位号识别`：黑色 Gerber 画布、品红焊盘、白丝印、全屏白十字（交点红点）、左上 HUD（坐标/缩放/**正片 负片**/**坐标层**）。顶栏菜单为 **文件 / 视图 / 图层 / 编辑 / 位号OCR**。文件菜单含打开文件 / 清空图层 / 位号OCR / 导出 / 到剪贴板。**打开文件**弹出「文件导入」（RS-274X Gerber，可多选多层），导入后只上图层，不自动提坐标、不自动跑 OCR。请先用视图确认正面/反面，在左侧勾选焊盘或钢网层；图层右键可做**单层正片/负片、旋转、镜像、微移**。框选相同焊盘后右键 **选焊盘提坐标**，或用编辑菜单 **选择相同焊盘** / **圆形灯板** / **提取斜角度相同焊盘坐标1/2** / **旋转图层 90°** / **相同物料应用焊盘中心坐标**。**选择相同焊盘**按尺寸（W/H）扩展高亮，不会把整框当成一只封装丢掉大半焊盘；**圆形灯板**按羽华一键提取所有角度灯珠（斜角度2）；图层菜单与右键可 **旋转 90°**。坐标出现后可右键 **删除选中元件**、**只保留选中拼板**、**裁层**、**拼板合成整板**。原点取选中焊盘 AABB 左下。**文件 → 位号OCR** 打开「位号OCR实时校正」：默认勾选自动标注，RapidOCR 扫描丝印并贴到器件上；取消勾选则只显示图形，点器件后在「位号」框输入。F1/F2 切换上一个/下一个。结果写到窗口右侧坐标栏（位号 / X(mm) / Y(mm) / 旋转 / 层），左侧图层栏；两栏列宽在初始化时按表头与单元格内容测宽，并撑开左右边栏直到文字完整可见（之后仍可手动拖列宽）。底栏相对坐标 / 缩放 / 图层名 / 状态按窗口宽度分配，过长时缩短并用悬停提示显示全文，避免互相覆盖。**清空图层**卸掉 Gerber、坐标和预览，画布回到空白（不会留下导入时那张底图）。画布缩放/拖拽跟羽华 GerView pcbImagePanel：滚轮立刻变换上一帧 1:1 矢量，右键拖拽平移该帧，十字交点为红点；元件框始终按世界坐标叠在画面上；空闲后再做抗锯齿矢量重绘。导出先选面别（顶层 T / 底层 B），写出 CSV / Excel / 位号图 PDF。

本程序只有桌面窗口，没有用户面命令行批处理。`python -m gerber_ocr` 即打开窗口。

## 层名约定

| 角色 | 识别线索 |
|------|----------|
| 丝印 | `SY`、`silk`、`gto`、`to`、`.gts` 阻焊笔画（无 overlay 时） |
| 钢网坐标 | `SolderPaste`、`钢网`、`paste`、`gtp` |
| 焊盘/铜皮 | `TP`、`.gtl` / `.gbl` |

## 测试

```bash
python -m pytest tests -q
```

未下载业务 Gerber 时，依赖 `111/`、`DS2L02196A/`、`灯板.gbx` 的用例会 **skip**（不会让 CI 变红），skip 原因里有下载命令。本地要跑完整板级测试：

```bash
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
unzip -o business-gerber-data.zip
python -m pytest tests -q
```

## 如何录一段演示

1. 安装依赖后，在仓库根目录启动桌面窗口：
   ```bash
   python -m gerber_ocr serve --samples .
   ```
   启动后若已解压样例会自动加载 `DS2L02196A`（没有该目录时点「打开」选 Gerber）。
2. 开始屏幕录制（Windows：Win+G 或 OBS；macOS：Cmd+Shift+5；Linux：OBS / `ffmpeg -f x11grab`）。只录程序窗口即可。
3. 按这个顺序操作：
   - 鼠标在黑画布上移动，展示全屏十字和左上角实时坐标、缩放；滚轮立刻放大上一帧矢量（不是台阶 PNG）。
   - 导入 Gerber 后确认板向、勾选焊盘层，框选焊盘提取坐标；需要时只保留选中的一块拼板。
   - 打开 **文件 → 位号OCR**，勾选自动标注，右侧坐标栏出现 C63、U11 等位号。
   - 点菜单 **文件 → 导出**，面别选 `T`，确定后选一个空文件夹，生成 CSV / Excel / 位号图 PDF。
   - （可选）点 **视图 → 负片** / **正片** 切换极性，再 **文件 → 打开文件** 换另一套示例。
4. 停录。片长大约 45–90 秒足够看清流程。

## 参考资料 / 大文件

下列内容已移出 Git 树，改放到私有预发布 [refs-media](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/refs-media)（**不要**覆盖已有标签 `windows-portable`）。原 `yuhua-ref` 已并入该 Release 的 `yuhua-smt-install.zip`。测试与 CI **不需要**这些文件；缺省时不要当产品故障。

| 原路径 | Release 资源 | 说明 |
|--------|----------------|------|
| `SMT生产管理系统/` | `smt-mes.zip` | 参考用 MES 安装包（约 41MB exe + 卸载器）。**仅现场对照，不是产品。** 不要把破解/第三方安装包打进便携包或其它产品 Release。 |
| 原 `yuhua-ref` | `yuhua-smt-install.zip` | 羽华 SMT 快速编程系统 / GerView 安装包（布局与 Gerber 管线对照）。**不是产品，不要打进便携包。** 含 SQL 配置，勿把 ini 提交进 Git。 |
| 从安装包拆出的界面 | `yuhua-ui.zip` | GerView 窗口、标尺、工具栏图标、坐标层颜色。**不是产品，不要打进便携包。** 不含 SQL ini。对照风格用这个，不必解开整包。 |
| `demo.mp4` | `demo.mp4` | 演示录像（约 12.5MB） |
| `video/`（28 个 `.mp4`，原 Git LFS） | `video.zip` | 参考演示视频合集（约 550MB） |
| `111/`、`DS2L02196A/`、`灯板.gbx` | `business-gerber-data.zip` | 业务 Gerber 数据（一个 zip，解压回仓库根目录即可） |

下载（需能读本私有仓）：

```bash
# 一次拉齐全部资源
gh release download refs-media --dir refs-media

# 或按文件名
gh release download refs-media --pattern 'smt-mes.zip' --dir .
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'yuhua-ui.zip' --dir .
gh release download refs-media --pattern 'demo.mp4' --dir .
gh release download refs-media --pattern 'video.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
```

`smt-mes.zip` 解压后得到 `SMT生产管理系统/`；`video.zip` 解压后得到 `video/*.mp4`；`business-gerber-data.zip` 解压后得到 `111/`、`DS2L02196A/`、`灯板.gbx`。这些路径已写入 `.gitignore`，请勿再提交。清单与 SHA256 见同 Release 的 `MANIFEST.txt`。

本次**没有改写 Git 历史**：旧提交里仍有 LFS 指针和对象。克隆当前 `main` 不再下载这些 blob；若要回收 GitHub LFS 配额，需要另做历史清理。

## Windows 便携包（无需安装 Python）

把程序和 64 位 Python、OCR 模型与 WinForms 图纸窗口打进一个文件夹，拷到 Windows 10/11 即可双击运行。

在仓库根目录一条命令打包并覆盖滚动预发布：

```bash
python pack/publish_rolling.py
```

**合进 `main` 之后就会重新发包**，只在云端环境里跑，不走 GitHub Actions。Cursor 托管的 Cloud Agent **不跑 `sessionStart`**，所以 `.cursor/hooks.json` 在 **`stop` 和 `afterAgentResponse`** 对照 **`origin/main`** 与当前滚动包 commit；main 上有未发布的产品改动时，钩子自己在这台机器上跑 `python pack/publish_rolling.py --ref origin/main`（超时 600 秒）。未合进 main 的功能分支不打包。同一 main commit 打过则跳过。打包日志走 stderr，钩子 stdout 只输出 JSON。

得到 `dist/GerberOCR-windows/` 和 `dist/GerberOCR-windows.zip`，并上传到 [windows-portable](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/windows-portable) 覆盖同名 zip。只构建不发布：

```bash
python pack/build_windows_portable.py
```

Windows 上解压后双击 `GerberOCR.bat`。不要拆散 `runtime` 目录。不需要预装 Python、pip 或 Tesseract。页面上下载 `GerberOCR-windows.zip` 即可。每次成功打包会覆盖同一个文件。
