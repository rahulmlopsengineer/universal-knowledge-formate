# Local engine setup

UKF processes documents on the computer running the browser. The website connects to the local Python service on that computer. A hosted Worker serves the interface and does not run PDF extraction or store document contents.

## Start the engine

Install Python 3.11 or newer. From the repository in PowerShell, run

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m ukf_engine
```

Leave this terminal open. Start the website separately with `npm ci` and `npm run dev`, then open http://localhost:3000/convert. The converter reports whether it can reach the local engine. If it is unavailable, check that the terminal is still running and that the configured engine address matches the local service.

## Process a document

Choose a PDF, select Lightweight mode, and acknowledge the local processing consent. Generate the package and follow its stage updates. Open the preview or download the validated package when processing finishes. Cancellation is available during supported early stages. Some third-party operations cannot be interrupted mid-operation.

For scanned pages, install the optional OCR dependencies with `python -m pip install -e ".[ocr]"` in the same environment. For semantic indexing, install `python -m pip install -e ".[semantic]"` and choose Semantic mode. Its first use may download the Qwen model and require substantial disk space, memory and time. The interface asks for consent before model use. Lightweight mode needs no model.

## Hosted prototype

Open the hosted site on the same computer as the running engine. Browser local-network permissions and support vary. A public HTTPS origin can behave differently from localhost development, so test the actual deployed origin in each supported browser. The engine remains a local process and is not included in the Worker deployment.

Generated packages are kept in the local temporary package folder until deleted. Package downloads and previews require the computer holding the package. Large documents, OCR and semantic indexing may take longer. A hosted page alone cannot process a document without the local service.
