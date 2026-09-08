# Gerber 丝印位号 OCR 导出

按演示流程把钢网/丝印 Gerber 做成可运行程序：

1. **导入 Gerber**（RS-274X，含无扩展名的 `to`/`ts`）
2. **抓取坐标**：从锡膏/焊盘层聚类元件中心与旋转
3. **AI OCR**：识别丝印层上的位号（R12、C10、U1…）
4. **校正**：网页里按 F1/F2 逐个核对
5. **导出** CSV、Excel、位号图 PDF

仓库里的 `DS2L02196A/` 是验证用示例（钢网、丝印 SY、焊盘 TP）。

## 安装

系统需有 Tesseract（用于位号识别备份引擎）：

```bash
sudo apt-get install -y tesseract-ocr
pip install -r requirements.txt
```

## 命令行

```bash
python -m gerber_ocr run DS2L02196A -o out
```

只抓坐标、跳过 OCR：

```bash
python -m gerber_ocr run DS2L02196A -o out --no-ocr
```

输出：

- `out/DS2L02196A.csv` / `.xlsx`：位号、X(mm)、Y(mm)、旋转、焊盘数
- `out/DS2L02196A_位号图.pdf`：红焊盘 + 青丝印 + 位号标注（对应演示里的「导出位号图」）
- `out/DS2L02196A_preview.png`：预览

## 网页

```bash
python -m gerber_ocr serve --host 0.0.0.0 --port 8765
```

打开 http://127.0.0.1:8765 ，选择示例工程或上传 Gerber，处理完成后可校正并导出。

## 层名约定

程序会按文件名/层名自动分类：

| 角色 | 识别线索 |
|------|----------|
| 丝印 | `SY`、`silk`、`gto`、`to`、层名 overlay |
| 钢网坐标 | `SolderPaste`、`钢网`、`paste`、`gtp` |
| 焊盘 | `TP`、铜皮闪烁较多的层 |

示例 `DS2L02196A钢网-SY.GBR` 为丝印，`DS2L02196A钢网-.GBR` 为锡膏坐标，`…TP.GBR` 为补充焊盘。

## 测试

```bash
python -m pytest tests -q
```
