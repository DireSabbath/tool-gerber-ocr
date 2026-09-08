# Gerber 丝印位号 OCR 导出

按演示视频里的 **cad与bom升级版** 做成独立程序窗口（不是浏览器）：

1. **打开 Gerber**（RS-274X / `.gbx`，含无扩展名的 `to`/`ts`）
2. **抓取坐标**：从锡膏/焊盘/铜皮层聚类元件中心与旋转
3. **识别**：AI OCR 读丝印笔画上的位号（R12、C10、U1、R20S…）
4. **位号 OCR 实时校正**：浮窗左放大、右列表，F1/F2 切换，可改位号
5. **导出** CSV、Excel、位号图 PDF

示例：

- `DS2L02196A/` 钢网 + 丝印 SY + 焊盘 TP（位号画在 SY 的 D01 笔画里）
- `111/` `LV46260` 铜皮 GTL + 阻焊 GTS + 外形 GKO

## 安装

```bash
sudo apt-get install -y tesseract-ocr python3-tk
pip install -r requirements.txt
```

## 独立程序窗口（与演示视频同一套界面）

```bash
python -m gerber_ocr
# 或
python -m gerber_ocr serve --samples .
```

窗口标题为 `cad与bom升级版 by_QQ:791492921`：黑色 Gerber 画布、品红焊盘、白丝印、全屏白十字（交点红点）、左上 HUD（坐标/缩放/**文件 正片 负片 模式**/**坐标层**/打开·抓坐标·识别·导出）。**打开**弹出「文件导入」；识别后弹出 **位号OCR实时校正**（左放大、右列表、F1/F2）；导出先选面别 T/B。

## 命令行

```bash
python -m gerber_ocr run DS2L02196A -o out
python -m gerber_ocr run 111 -o out
```

只抓坐标、跳过 OCR：

```bash
python -m gerber_ocr run DS2L02196A -o out --no-ocr
```

输出：

- `out/<工程>.csv` / `.xlsx`：位号、X(mm)、Y(mm)、旋转、焊盘数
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
