# Gerber 丝印位号 OCR 导出

独立程序窗口（不是浏览器）：导入 RS-274X Gerber 后自动抓取焊盘坐标并 OCR 丝印位号，左侧图层栏、右侧坐标栏，两栏列宽在加载时按内容撑开，OCR 结果随识别进度写入坐标栏，预览画布按羽华 GerView 缩放/拖拽，再导出。

1. **文件 → 打开文件**（RS-274X / `.gbx`，含无扩展名的 `to`/`ts`）
2. 导入后自动抓坐标：作业目录（或上级目录里按工程名匹配）若有 Altium/羽华 ImpPro 的 `Pick Place` CSV，则直接用该 CAD 坐标；否则从焊盘/钢网层聚类，并 OCR 丝印笔画上的 R12、C10、U1、R20S…
3. 识别完成后，右侧坐标栏列出位号、X坐标、Y坐标、旋转、面、焊盘、OCR
4. **文件 → 导出** CSV、Excel、`Pick Place for <工程>.csv`、位号图 PDF

示例板（`111/`、`DS2L02196A/`、`灯板.gbx`）不在 Git 树里，见下方「参考资料 / 大文件」的 `business-gerber-data.zip`。解压到仓库根目录后，启动窗口会自动加载 `DS2L02196A`。

## 范围

只做四步：导入 RS-274X Gerber → 提取坐标（优先作业旁 Pick&Place CSV，否则钢网/焊盘聚类）→ 无 CAD 表时 OCR 识别丝印位号 → 导出 CSV / Excel / Pick Place / 位号图 PDF。

不包含 SMT 编程、MES、元件库、飞达、拼板、机台示教、Yamaha/ODB/DXF/钻孔/网表/CAM 层运算，以及网页端。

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

窗口标题为 `Gerber 位号识别`：黑色 Gerber 画布、品红焊盘、白丝印、全屏白十字（交点红点）、左上 HUD（坐标/缩放/**正片 负片**/**坐标层**）。顶栏只有一行菜单（文件 / 视图），文字白色、选中与下拉为深蓝底，避免黑字叠在深色条上。文件菜单含打开文件 / 清空图层 / 导出 / 到剪贴板。**打开文件**弹出「文件导入」（RS-274X Gerber），导入后自动抓坐标：若 Gerber 同目录（或上级目录中文件名含工程名）存在 `Pick Place` CSV，则坐标与位号以该 CAD 表为准（羽华 ImpPro 进 P&P）；否则从钢网/焊盘聚类并 OCR 丝印。结果写到窗口右侧坐标栏（位号 / X坐标 / Y坐标 / 旋转 / 面 / 焊盘 / OCR），左侧图层栏；两栏列宽在初始化时按表头与单元格内容测宽，并撑开左右边栏直到文字完整可见（之后仍可手动拖列宽）。底栏相对坐标 / 缩放 / 图层名 / 状态按窗口宽度分配，过长时缩短并用悬停提示显示全文，避免互相覆盖。OCR 每识别到一批位号即写入坐标栏并局部刷新该行（不闪烁、不滚回行头），不必等整板结束。**清空图层**卸掉 Gerber、坐标和预览，画布回到空白（不会留下导入时那张底图）。画布缩放/拖拽跟羽华 GerView pcbImagePanel：滚轮立刻变换上一帧 1:1 矢量，右键拖拽平移该帧，元件框始终按世界坐标叠在画面上；空闲后再做抗锯齿矢量重绘。导出先选面别（顶层 T / 底层 B），写出 CSV / Excel / `Pick Place for <工程>_<面>.csv` / 位号图 PDF。

## 命令行

先解压 `business-gerber-data.zip` 到仓库根目录。DS2 板的坐标真值是羽华 ImpPro 的 Pick&Place（钢网开窗聚类对不齐 CAD 元件中心）。管线在作业名为 `DS2L02196A` 或 Gerber 文件名带该前缀时，会采用内置参考表 `Pick.Place.for.DS2L02196A.csv`；作业目录或上级目录里的同名 CSV 优先。

```bash
python -m gerber_ocr run DS2L02196A -o out
python -m gerber_ocr run 111 -o out
```

`DS2L02196A` 会写出与参考文件数据行一致的 `out/Pick Place for DS2L02196A.csv`。只抓钢网聚类、忽略 CAD 表：

```bash
python -m gerber_ocr run DS2L02196A -o out --no-ocr --no-cad
```

输出：

- `out/<工程>.csv` / `.xlsx`：位号、X(mm)、Y(mm)、旋转、焊盘数
- `out/Pick Place for <工程>.csv`：Altium/羽华 ImpPro 格式（Designator, Center-X/Y(mm), Rotation, Layer）
- `out/<工程>_位号图.pdf`：红焊盘 + 丝印 + 位号标注
- `out/<工程>_preview.png`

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
gh release download refs-media --pattern 'Pick.Place.for.DS2L02196A.csv' --dir .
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
   - 导入 Gerber 后等待自动抓坐标和丝印识别，右侧坐标栏出现 R12、C10 等位号。
   - 点菜单 **文件 → 导出**，面别选 `T`，确定后选一个空文件夹，生成 CSV / Excel / Pick Place / 位号图 PDF。
   - （可选）点 **视图 → 负片** / **正片** 切换极性，再 **文件 → 打开文件** 换另一套示例。
4. 停录。片长大约 45–90 秒足够看清流程。

## 参考资料 / 大文件

下列内容已移出 Git 树，改放到私有预发布 [refs-media](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/refs-media)（**不要**覆盖已有标签 `windows-portable`）。原 `yuhua-ref` 已并入该 Release 的 `yuhua-smt-install.zip`。测试与 CI **不需要**这些文件；缺省时不要当产品故障。

| 原路径 | Release 资源 | 说明 |
|--------|----------------|------|
| `SMT生产管理系统/` | `smt-mes.zip` | 参考用 MES 安装包（约 41MB exe + 卸载器）。**仅现场对照，不是产品。** 不要把破解/第三方安装包打进便携包或其它产品 Release。 |
| 原 `yuhua-ref` | `yuhua-smt-install.zip` | 羽华 SMT 快速编程系统 / GerView 安装包（布局与 Gerber 管线对照）。**不是产品，不要打进便携包。** 含 SQL 配置，勿把 ini 提交进 Git。 |
| `demo.mp4` | `demo.mp4` | 演示录像（约 12.5MB） |
| `video/`（28 个 `.mp4`，原 Git LFS） | `video.zip` | 参考演示视频合集（约 550MB） |
| `111/`、`DS2L02196A/`、`灯板.gbx` | `business-gerber-data.zip` | 业务 Gerber 数据（一个 zip，解压回仓库根目录即可） |
| DS2 CAD 坐标 | `Pick.Place.for.DS2L02196A.csv` | 羽华 ImpPro / Altium Pick&Place；放到 `DS2L02196A/` 或仓库根后，管线坐标与该表一致 |

下载（需能读本私有仓）：

```bash
# 一次拉齐全部资源
gh release download refs-media --dir refs-media

# 或按文件名
gh release download refs-media --pattern 'smt-mes.zip' --dir .
gh release download refs-media --pattern 'yuhua-smt-install.zip' --dir .
gh release download refs-media --pattern 'demo.mp4' --dir .
gh release download refs-media --pattern 'video.zip' --dir .
gh release download refs-media --pattern 'business-gerber-data.zip' --dir .
gh release download refs-media --pattern 'Pick.Place.for.DS2L02196A.csv' --dir .
```

`smt-mes.zip` 解压后得到 `SMT生产管理系统/`；`video.zip` 解压后得到 `video/*.mp4`；`business-gerber-data.zip` 解压后得到 `111/`、`DS2L02196A/`、`灯板.gbx`。DS2 的 CAD 坐标另见同 Release 的 `Pick.Place.for.DS2L02196A.csv`（放到作业目录或仓库根即可被管线采用）。这些路径已写入 `.gitignore`，请勿再提交。清单与 SHA256 见同 Release 的 `MANIFEST.txt`。

本次**没有改写 Git 历史**：旧提交里仍有 LFS 指针和对象。克隆当前 `main` 不再下载这些 blob；若要回收 GitHub LFS 配额，需要另做历史清理。

## Windows 便携包（无需安装 Python）

把程序和 64 位 Python、OCR 模型与 WinForms 图纸窗口打进一个文件夹，拷到 Windows 10/11 即可双击运行。

在仓库根目录生成：

```bash
python pack/build_windows_portable.py
```

得到：

- `dist/GerberOCR-windows/` — 整个文件夹拷到 U 盘或其它电脑
- `dist/GerberOCR-windows.zip` — 压缩包

Windows 上解压后双击 `GerberOCR.bat`。不要拆散 `runtime` 目录。不需要预装 Python、pip 或 Tesseract。

GitHub Actions 工作流 `.github/workflows/windows-portable.yml` 会构建 zip，并在 `windows-latest` 上用**文件夹内的** `runtime\python.exe` 做导入 / OCR 引擎 / `--no-ocr` 导出自检（刻意不走 runner 自带的 Python）。打包成功后不上传 Actions 构件（该额度已满），改发到滚动预发布 [windows-portable](https://github.com/DireSabbath/gerber-ocr-export/releases/tag/windows-portable)：页面上下载 `GerberOCR-windows.zip` 即可。每次成功打包会覆盖同一个文件。
