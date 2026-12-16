"use client";

import { ChangeEvent, DragEvent, useEffect, useRef, useState } from "react";
import { AlertTriangle, FileText, FileUp, HardDrive, LockKeyhole, X } from "lucide-react";
import { getEngineHealth, createPackage, deleteSemanticModel } from "@/lib/ukf/client";
import type { EngineHealth } from "@/lib/ukf/types";

type LocalFile = { id: string; file: File };
const MAX_FILES = 3;
const fmt = (n: number) => n < 1024 * 1024 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;

export default function Convert() {
  const [files, setFiles] = useState<LocalFile[]>([]);
  const [errors, setErrors] = useState<string[]>([]);
  const [mode, setMode] = useState<"lightweight" | "semantic">("lightweight");
  const [ocr, setOcr] = useState(false);
  const [consent, setConsent] = useState(false);
  const [modelConsent, setModelConsent] = useState(false);
  const [health, setHealth] = useState<EngineHealth | null>(null);
  const [healthError, setHealthError] = useState("");
  const [processing, setProcessing] = useState(false);
  const [modelManaging, setModelManaging] = useState(false);
  const [chunkSize, setChunkSize] = useState(350);
  const [chunkOverlap, setChunkOverlap] = useState(50);
  const [title, setTitle] = useState("");
  const [storageProfile, setStorageProfile] = useState<"standard" | "compact">("standard");
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => { getEngineHealth().then(setHealth).catch((error) => setHealthError(error.message)); }, []);

  function add(list: FileList | null) {
    if (!list) return;
    const messages: string[] = [];
    const next = [...files];
    const maxBytes = health?.max_file_bytes ?? 10 * 1024 * 1024;
    for (const file of Array.from(list)) {
      if (!file.name.toLowerCase().endsWith(".pdf") || (file.type && file.type !== "application/pdf")) { messages.push(`${file.name}: select a PDF file.`); continue; }
      if (file.size === 0) { messages.push(`${file.name}: the file is empty.`); continue; }
      if (file.size > maxBytes) { messages.push(`${file.name}: exceeds the ${fmt(maxBytes)} per-file limit.`); continue; }
      if (next.some((item) => item.file.name.toLowerCase() === file.name.toLowerCase())) { messages.push(`${file.name}: duplicate filename.`); continue; }
      if (next.length >= MAX_FILES) { messages.push(`Maximum ${MAX_FILES} files per conversion.`); continue; }
      next.push({ id: `${file.name}-${file.size}-${file.lastModified}`, file });
    }
    setFiles(next); setErrors(messages);
  }

  function onDrop(event: DragEvent<HTMLDivElement>) { event.preventDefault(); event.currentTarget.classList.remove("over"); add(event.dataTransfer.files); }
  function onChange(event: ChangeEvent<HTMLInputElement>) { add(event.target.files); event.target.value = ""; }
  const total = files.reduce((sum, item) => sum + item.file.size, 0);

  async function generate() {
    if (!health || !consent || !files.length || processing) return;
    setProcessing(true); setErrors([]);
    try {
      let reservationId: string | null = null;
      if (process.env.NEXT_PUBLIC_ACCOUNT_FEATURES_ENABLED === "true") {
        const reservationResponse = await fetch("/api/usage/reservations", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ feature: "ukf_generation", amount: 1, idempotency_key: crypto.randomUUID(), resource_bytes: total }) });
        const reservation = await reservationResponse.json();
        if (!reservationResponse.ok) throw new Error(reservation.error || "Account quota could not be reserved.");
        reservationId = reservation.reservation_id;
      }
      const { job_id } = await createPackage(files.map((item) => item.file), { mode, ocr, semanticConsent: modelConsent, chunkSize, chunkOverlap, storageProfile, title });
      window.location.href = `/workspace?job=${job_id}${reservationId ? `&reservation=${encodeURIComponent(reservationId)}` : ""}`;
    } catch (error) { setErrors([error instanceof Error ? error.message : String(error)]); setProcessing(false); }
  }

  async function removeModel() {
    if (!window.confirm("Delete the pinned Qwen model from this computer's Hugging Face cache? Semantic processing will download it again next time.")) return;
    setModelManaging(true);
    try { await deleteSemanticModel(); setHealth(await getEngineHealth()); }
    catch (error) { setErrors([error instanceof Error ? error.message : String(error)]); }
    finally { setModelManaging(false); }
  }

  const engineReady = health?.status === "ready";
  return <main className="shell page">
    <div className="page-title"><div className="eyebrow">Create a package · Local processing</div><h1 className="display">Create Your Knowledge Package</h1><p>Process PDF files with the UKF engine running on this computer. Source files are sent to that local service only.</p></div>
    {!engineReady && <div className="info-banner" style={{ marginBottom: 18 }}><AlertTriangle size={15} style={{ verticalAlign: "middle", marginRight: 7 }} />{healthError || "Checking for the local processing engine…"}{healthError && <span> Start it with <code>python -m ukf_engine</code>.</span>}</div>}
    {engineReady && <div className="notice" style={{ marginBottom: 18 }}>Local engine {health.engine_version} · {health.pdf_extraction} extraction · {health.keyword_index} search · no cloud service is used.</div>}
    <div className="workspace-grid"><div className="stack">
      <section className="panel"><h2>1. Add PDF documents</h2><p className="sub">Up to {health?.max_files ?? MAX_FILES} files · {fmt(health?.max_file_bytes ?? 10 * 1024 * 1024)} each · PDF only</p>
        <div className="dropzone" onDragOver={(event) => { event.preventDefault(); event.currentTarget.classList.add("over"); }} onDragLeave={(event) => event.currentTarget.classList.remove("over")} onDrop={onDrop} onClick={() => input.current?.click()} role="button" tabIndex={0} onKeyDown={(event) => event.key === "Enter" && input.current?.click()}>
          <div><FileUp className="dropicon"/><div style={{ fontWeight: 700, fontSize: 13 }}>Drop your PDFs here, or <span style={{ color: "#315df5" }}>browse files</span></div><div className="small">Files are processed by your local UKF service and are not sent to a cloud server.</div><input ref={input} className="fileinput" type="file" accept="application/pdf,.pdf" multiple onChange={onChange}/></div>
        </div>
        {errors.map((message, index) => <div className="error" key={`${message}-${index}`}>{message}</div>)}
        {files.map(({ id, file }) => <div className="file-row" key={id}><FileText size={18} color="#315df5"/><div className="fileinfo"><div className="filename">{file.name}</div><div className="small">{fmt(file.size)} · selected in this tab</div></div><button className="btn" aria-label={`Remove ${file.name}`} onClick={() => setFiles(files.filter((item) => item.id !== id))}><X size={14}/></button></div>)}
      </section>
      <section className="panel"><h2>2. Choose processing mode</h2><p className="sub">The engine reports actual model availability; Lightweight mode does not require a model.</p>
        <div className="choice-grid"><button type="button" className={`choice ${mode === "lightweight" ? "active" : ""}`} aria-pressed={mode === "lightweight"} onClick={() => setMode("lightweight")}><h3>LIGHTWEIGHT MODE</h3><p>Extract, normalize, chunk, create metadata and build a SQLite FTS5 keyword index.</p><ul className="check-list"><li>Local PDF extraction</li><li>Page-linked chunks</li><li>Package integrity checks</li></ul></button>
          <button type="button" className={`choice ${mode === "semantic" ? "active" : ""}`} aria-pressed={mode === "semantic"} onClick={() => setMode("semantic")} disabled={!health?.semantic.available}><h3>SEMANTIC MODE {health?.semantic.cached ? <span className="tag live">Model cached</span> : <span className="tag">{health?.semantic.available ? "First use downloads model" : "Install required"}</span>}</h3><p>Add Qwen3-Embedding-0.6B vectors to the same validated package.</p><ul className="check-list"><li>Lightweight processing plus embeddings</li><li>Actual model revision and dimensions stored</li><li>Local model execution</li></ul>{health?.semantic.message&&<div className="small">{health.semantic.message}</div>}</button></div>
      </section>
      <section className="panel"><h2>3. Scanned page handling</h2><p className="sub">Text extraction detects pages with little extractable text. PaddleOCR runs only for those pages when requested.</p>
        {health?.ocr.available ? <label style={{ display: "flex", alignItems: "center", gap: 9, fontSize: 12, marginTop: 15 }}><input type="checkbox" checked={ocr} onChange={(event) => setOcr(event.target.checked)}/> Run PaddleOCR on pages detected as scanned. PaddleOCR may fetch its weights on first use.</label> : <div className="notice">PaddleOCR is not installed. Scanned pages will be reported and excluded from extracted text; text-based pages continue to process. Install the optional OCR dependencies to enable OCR.</div>}
      </section>
      <section className="panel"><details><summary>Advanced settings</summary><div className="detailsbody"><div className="field"><label htmlFor="chunk-size">Chunk size · tokens</label><input id="chunk-size" type="number" min={100} max={500} step={50} value={chunkSize} onChange={(event) => setChunkSize(Number(event.target.value))}/></div><div className="field"><label htmlFor="chunk-overlap">Chunk overlap · tokens</label><input id="chunk-overlap" type="number" min={0} max={100} step={10} value={chunkOverlap} onChange={(event) => setChunkOverlap(Number(event.target.value))}/></div><div className="field"><label htmlFor="storage-profile">Package storage</label><select id="storage-profile" value={storageProfile} onChange={(event) => setStorageProfile(event.target.value as "standard" | "compact")}><option value="standard">Standard · readable JSONL</option><option value="compact">Compact · gzip and deduplicated chunks</option></select></div><div className="field" style={{ gridColumn: "1 / -1" }}><label htmlFor="package-title">Package title (optional)</label><input id="package-title" value={title} maxLength={160} onChange={(event) => setTitle(event.target.value)}/></div></div><div className="notice">Chunk size and overlap are configurable defaults, not universal optimal settings. Token counts use the documented UKF regex tokenizer.</div></details></section>
    </div><aside className="stack"><section className="panel"><h2>Package summary</h2><div className="summaryrow"><span>Documents</span><b>{files.length} / {health?.max_files ?? MAX_FILES}</b></div><div className="summaryrow"><span>Total input size</span><b>{fmt(total)}</b></div><div className="summaryrow"><span>Processing mode</span><b>{mode === "lightweight" ? "Lightweight" : "Semantic"}</b></div><div className="summaryrow"><span>Embedding model</span><b>{mode === "semantic" ? health?.semantic.model_id : "None"}</b></div><div className="summaryrow"><span>Expected package</span><b className="mono">.ukf / ZIP</b></div>
        {health?.semantic.cached && <><div className="notice">Pinned revision {health.semantic.revision} · Apache-2.0 · {fmt(health.semantic.download_bytes)} weights</div><button className="btn" style={{width:"100%",marginTop:8}} disabled={modelManaging||processing} onClick={removeModel}>{modelManaging?"Removing cached model…":"Delete cached semantic model"}</button></>}
        <div className="notice"><LockKeyhole size={13} style={{ verticalAlign: "middle", marginRight: 6 }}/>Files go to a loopback service on this computer. The engine does not expose a cloud endpoint.</div><div className="notice"><HardDrive size={13} style={{ verticalAlign: "middle", marginRight: 6 }}/>The engine stores generated packages in a local temporary folder until you download or delete them.</div>
        <label style={{ display: "flex", gap: 9, alignItems: "start", fontSize: 11, lineHeight: 1.5, marginTop: 16 }}><input type="checkbox" checked={consent} onChange={(event) => setConsent(event.target.checked)}/> I agree to send these selected files to the UKF processing service running on this computer.</label>
        {mode === "semantic" && <label style={{ display: "flex", gap: 9, alignItems: "start", fontSize: 11, lineHeight: 1.5, marginTop: 12 }}><input type="checkbox" checked={modelConsent} onChange={(event) => setModelConsent(event.target.checked)}/> I agree to download the pinned Qwen model from Hugging Face if needed (about 1.2 GB) and use local CPU/GPU resources to create embeddings. License: Apache-2.0.</label>}
        <button className="btn btn-primary" style={{ width: "100%", marginTop: 17 }} disabled={!engineReady || !consent || (mode === "semantic" && !modelConsent) || !files.length || processing || chunkOverlap >= chunkSize || chunkSize < 100 || chunkSize > 2000 || chunkOverlap < 0 || chunkOverlap > 400} onClick={generate}>{processing ? "Starting local job…" : "Generate UKF"}</button><div className="small" style={{ textAlign: "center", marginTop: 8 }}>Processing stages and validation results will come from the engine.</div>
      </section></aside></div>
  </main>;
}
