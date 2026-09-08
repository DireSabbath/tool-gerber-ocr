const $ = (id) => document.getElementById(id);
let rows = [];
let cursor = 0;

async function loadSamples() {
  const data = await (await fetch("/api/samples")).json();
  const sel = $("sample");
  sel.innerHTML = '<option value="">（不使用示例，改上传文件）</option>';
  for (const s of data) {
    const o = document.createElement("option");
    o.value = s.name;
    o.textContent = `${s.name}  (${s.files.join(", ")})`;
    sel.appendChild(o);
  }
  if (data.length) sel.value = data[0].name;
}

function renderTable() {
  const tb = $("tbody");
  tb.innerHTML = "";
  rows.forEach((r, i) => {
    const tr = document.createElement("tr");
    if (i === cursor) tr.className = "active";
    tr.innerHTML = `<td>${i + 1}</td><td>${r["位号"] || ""}</td><td>${r["X(mm)"]}</td>
      <td>${r["Y(mm)"]}</td><td>${r["旋转"]}</td><td>${r["焊盘数"]}</td>
      <td>${r["置信度"]}</td><td>${r["匹配"]}</td>`;
    tr.onclick = () => { cursor = i; syncEditor(); renderTable(); };
    tb.appendChild(tr);
  });
  $("pos").textContent = rows.length ? `${cursor + 1} / ${rows.length}` : "";
}

function syncEditor() {
  if (!rows.length) { $("editRef").value = ""; return; }
  $("editRef").value = rows[cursor]["位号"] || "";
}

async function saveRef() {
  if (!rows.length) return;
  const val = $("editRef").value.trim().toUpperCase();
  const res = await fetch("/api/update", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ index: cursor, 位号: val }),
  });
  if (!res.ok) return;
  rows[cursor] = await res.json();
  renderTable();
  $("preview").src = "/api/preview.png?t=" + Date.now();
}

async function run() {
  const st = $("status");
  $("btnRun").disabled = true;
  st.textContent = "正在导入 Gerber、抓取坐标并 OCR，请稍候…";
  const fd = new FormData();
  if ($("sample").value) fd.append("sample", $("sample").value);
  for (const f of $("files").files) fd.append("files", f);
  fd.append("ocr", $("doOcr").checked ? "1" : "0");
  try {
    const res = await fetch("/api/process", { method: "POST", body: fd });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || "处理失败");
    rows = data.rows || [];
    cursor = 0;
    const s = data.stats;
    $("stats").hidden = false;
    $("stats").innerHTML = `元件 ${s.components}　已识别位号 ${s.named}　未识别 ${s.unnamed}<br/>范围 ${s.bounds_mm.join(" ~ ")} mm`;
    st.textContent = "完成。可在表格中校正位号后导出。";
    $("preview").src = "/api/preview.png?t=" + Date.now();
    renderTable();
    syncEditor();
  } catch (e) {
    st.textContent = "失败：" + e.message;
  } finally {
    $("btnRun").disabled = false;
  }
}

$("btnRun").onclick = run;
$("btnPrev").onclick = () => { if (cursor > 0) { cursor--; syncEditor(); renderTable(); } };
$("btnNext").onclick = () => { if (cursor < rows.length - 1) { cursor++; syncEditor(); renderTable(); } };
$("editRef").addEventListener("keydown", (e) => {
  if (e.key === "Enter") saveRef();
});
document.addEventListener("keydown", (e) => {
  if (e.key === "F1") { e.preventDefault(); $("btnPrev").click(); }
  if (e.key === "F2") { e.preventDefault(); $("btnNext").click(); }
});
$("btnCsv").onclick = () => { window.location = "/api/export.csv"; };
$("btnXlsx").onclick = () => { window.location = "/api/export.xlsx"; };
$("btnPdf").onclick = () => { window.location = "/api/export.pdf"; };

loadSamples();
fetch("/api/result").then(async (res) => {
  if (!res.ok) return;
  const data = await res.json();
  rows = data.rows || [];
  cursor = 0;
  const s = data.stats;
  $("stats").hidden = false;
  $("stats").innerHTML = `元件 ${s.components}　已识别位号 ${s.named}　未识别 ${s.unnamed}<br/>范围 ${s.bounds_mm.join(" ~ ")} mm`;
  $("status").textContent = "已有处理结果，可校正后导出，或重新处理。";
  $("preview").src = "/api/preview.png?t=" + Date.now();
  renderTable();
  syncEditor();
});
