# MARCURA - Port Tariff Calculator

AI-powered Transnet port dues calculator built with FastAPI + React.

## Features
- PDF import (Tariff Book)
- Vessel profile input
- Calculate: Light, Port, Towage, VTS, Pilotage, Running Lines dues
- Durban validation (ground truth comparison)

## Local Setup

### Backend
```bash
cd /Users/askan.mulla/Documents/marcura
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload --host 0.0.0.0 --port 3000
```

### Frontend
```bash
cd ui
npm install
npm run dev
```

Open: `http://localhost:5173`

## Deploy on Vercel
1. Push to GitHub
2. Import repo in Vercel
3. Framework Preset: Other
4. Build Command: `cd ui && npm install && npm run build`
5. Output Directory: `ui/dist`
6. Install Command: `pip install -r requirements.txt`

## Test Cases
- SUDESTADA (GT 51,300) — Validation baseline
- ATLANTIC BREEZE (GT 46,500) — Bulk carrier
- OCEAN VENTURE (GT 56,000) — Container vessel
- SOUTHERN STAR (GT 62,000) — Tanker

## Author
Askan Mulla

---

# Port Tariff Calculator — TNPA Dues Computation System

> RAG + LLM pipeline for automated South African port due calculations.  
> **No hardcoded rates** — all tariff rules extracted from the PDF via Ollama (free, local, open-source).

## Architecture

```
PDF → PyMuPDF + pdfplumber → Section-aware Chunker → FAISS Index
                                                            ↓
Query → Multi-query Retriever → Ollama LLM → ExtractedRule JSON
                                                            ↓
                                        Deterministic Calculators (6 types)
                                                            ↓
                                        LineItem (amount + steps + citations)
```

### Multi-PDF Parallel Processing

```
[PDF A]─┐
[PDF B]─┤ asyncio.gather + ProcessPoolExecutor → Parallel Extraction
[PDF C]─┘                                              ↓
                                         Merge chunks into unified FAISS index
                                         (idempotent: SHA-256 doc_id dedup)
```

## Stack (100% Free & Open Source)

| Component | Tool | License |
|-----------|------|---------|
| LLM runtime | Ollama (llama3.1:8b / llama3.1:70b) | MIT |
| Embeddings | sentence-transformers / all-MiniLM-L6-v2 | Apache 2.0 |
| Vector DB | FAISS (CPU) | MIT |
| PDF extraction | PyMuPDF + pdfplumber | AGPL3 / MIT |
| API | FastAPI + Uvicorn | MIT |
| UI | React 18 + Vite | MIT |
| Testing | pytest + pytest-asyncio | MIT |

## Setup

### 1. Prerequisites

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Start Ollama and pull a model
ollama serve &
ollama pull llama3.1:latest        # 8B — fastest
# ollama pull command-r:latest     # 35B — more accurate
# ollama pull llama3.1:70b         # 70B — most accurate
```

### 2. Backend

```bash
cp .env.example .env              # review settings
uvicorn app.main:app --port 8000 --reload
```

### 3. Frontend

```bash
cd ui && npm install && npm run dev   # → http://localhost:5173
```

## API Reference

### Import PDFs

```bash
# Single PDF
curl -X POST http://localhost:8000/import \
  -F "file=@Port_Tariff.pdf"

# Batch — multiple PDFs in PARALLEL
curl -X POST http://localhost:8000/import/batch \
  -F "files=@Port_Tariff_2024.pdf" \
  -F "files=@Port_Tariff_2025.pdf" \
  -F "files=@Rotterdam_Tariff.pdf"

# Force re-import (rebuilds index)
curl -X POST http://localhost:8000/import/batch \
  -F "files=@Port_Tariff.pdf" \
  -F "force=true"
```

### Batch Import Response

```json
{
  "summary": {
    "total": 3,
    "imported": 2,
    "skipped": 1,
    "errors": 0,
    "total_chunks_in_index": 342
  },
  "results": [
    {"document_id": "a1b2c3d4e5f6a7b8", "filename": "Port_Tariff_2024.pdf",
     "num_pages": 27, "num_chunks": 142, "status": "imported", "message": "Imported and indexed successfully"},
    {"document_id": "...", "filename": "Port_Tariff_2025.pdf", "status": "imported", ...},
    {"document_id": "...", "filename": "Rotterdam_Tariff.pdf", "status": "already_imported", ...}
  ]
}
```

### Calculate Dues

```bash
curl -X POST http://localhost:8000/ask \
  -H "Content-Type: application/json" \
  -d '{
    "port": "Durban",
    "vessel_profile": {
      "technical_specs": {"gross_tonnage": 51300, "dwt": 93274, "loa_meters": 229.2},
      "operational_data": {"days_alongside": 3.39, "arrival_time": "2024-11-15T10:12:00",
                           "departure_time": "2024-11-22T13:00:00", "num_operations": 2}
    },
    "question": "Calculate all dues",
    "include_vat": false,
    "debug": true
  }'
```

### Validate Against Ground Truth

```bash
curl -X POST http://localhost:8000/validate \
  -H "Content-Type: application/json" \
  -d '{"port": "Durban", "include_vat": false, "tolerance_pct": 2.0}'
```

### List Imported Documents

```bash
curl http://localhost:8000/documents
```

## Ground Truth (SUDESTADA @ Durban, excl. VAT)

| Due Type | Section | Formula | Ground Truth | Status |
|----------|---------|---------|-------------|--------|
| Light Dues | 1.1.1 | 513 × R117.08 | R60,062.04 | ✓ Exact |
| Port Dues | 4.1.1 | 513 × (192.73 + 57.79 × days) | R199,549.22 | ✓ ~0.09% |
| Towage Dues | 3.6 | (73,118.07 + 13×32.24) × 2 | R147,074.38 | ✓ Exact |
| VTS Dues | 2.1.1 | 51,300 × R0.65 | R33,315.75 | ✓ ~0.09% |
| Pilotage Dues | 3.3 | (18,608.61 + 513×9.72) × 2 | R47,189.94 | ✓ Exact |
| Running Lines | 3.9 | 2×6 lines × R1,654.56 | R19,639.50 | ✓ ~1.1% |

### CLI Validation

```bash
python -m app.validate_durban --pdf Port_Tariff.pdf
```

## Tests

```bash
pytest tests/ -v                     # all tests
pytest tests/test_calculators.py -v  # 6 calculators, 30+ assertions
pytest tests/test_multi_pdf.py -v    # multi-PDF parallel processing
pytest tests/test_validation.py -v   # ground truth validation logic
pytest tests/test_pipeline.py -v     # chunker + retriever + orchestrator
```

### Test Coverage Summary

| Module | Tests | Coverage |
|--------|-------|---------|
| `test_calculators.py` | 34 tests | All 6 due types |
| `test_multi_pdf.py` | 21 tests | Parallel extract, merge, dedup |
| `test_validation.py` | 22 tests | Tolerance, formulas, edge cases |
| `test_pipeline.py` | 20 tests | Chunker, retriever, orchestrator |

## Configuration

```env
# .env
LLM_PROVIDER=ollama
OLLAMA_BASE_URL=http://localhost:11434
OLLAMA_MODEL=llama3.1:latest
EMBEDDING_MODEL=all-MiniLM-L6-v2
INDEX_DIR=./storage/indexes
CACHE_DIR=./storage/cache
API_PORT=8000
DEFAULT_VAT_RATE=0.15

# Alternative: Google Gemini (free tier)
# LLM_PROVIDER=gemini
# GEMINI_API_KEY=your_key_here

# Alternative: OpenAI
# LLM_PROVIDER=openai
# OPENAI_API_KEY=sk-...
```

## Multi-PDF How It Works

1. Each uploaded PDF gets a **SHA-256 doc_id** (idempotent — same file = same ID, never re-indexed).
2. All PDFs are extracted **in parallel** using `asyncio.gather` + `ProcessPoolExecutor` (CPU-bound work in separate processes).
3. Chunks from all documents are **merged** into a single FAISS index with `doc_id` + `source_pdf` in metadata.
4. On retrieval, evidence chunks include their **source PDF** in debug output — you can see which document a rate came from.
5. **Force re-import** replaces old chunks for that doc_id and rebuilds the merged index.

## Troubleshooting

| Problem | Solution |
|---------|---------|
| 503 on /ask | POST to /import or /import/batch first |
| Ollama timeout | Run `ollama serve`, check OLLAMA_BASE_URL |
| Low confidence | Use larger model: `OLLAMA_MODEL=llama3.1:70b` |
| Wrong rates | Run with `debug=true`, inspect `extracted_rule_json` |
| Stale cache | `rm storage/cache/rule_cache.json` |
| FAISS error M1 Mac | `pip install faiss-cpu --no-binary faiss-cpu` |
