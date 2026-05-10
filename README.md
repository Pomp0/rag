# RAG Pipeline — Documentazione Operativa K8s

Sistema di chunking + classificazione per documentazione operativa di cluster Kubernetes multivendor.

Estrae informazioni strutturate (IP, annotations, kernel params, lesson learned) da PDF/DOC/XLS e le classifica per layer dello stack (network, load_balancer, ingress, backend, storage, etc.).

---

## Requisiti

- Python 3.10+
- Qualsiasi OS (Windows, Linux, macOS)
- Nessuna GPU o NPU richiesta — tutto gira su CPU

---

## Installazione

### 1. Clona il repo

```bash
git clone https://github.com/Pomp0/rag.git
cd rag
```

### 2. Crea virtual environment

**Linux/macOS:**
```bash
python3 -m venv venv
source venv/bin/activate
```

**Windows PowerShell:**
```powershell
python -m venv venv
Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned -Force
.\venv\Scripts\Activate.ps1
```

**Windows CMD:**
```cmd
python -m venv venv
venv\Scripts\activate.bat
```

### 3. Installa dipendenze

```bash
pip install --upgrade pip
pip install -r requirements-core.txt
```

> **Nota PyTorch**: `sentence-transformers` installa PyTorch automaticamente.
> Se vuoi evitare il download di ~2GB con CUDA (inutile senza GPU), installa prima la versione CPU-only:
> ```bash
> pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu
> pip install -r requirements-core.txt
> ```

### 4. Primo run (scarica il modello embedding)

```bash
python classifier.py
```

Al primo avvio scarica `BAAI/bge-small-en-v1.5` (~133MB). Dopo resta in cache locale.

Output atteso:
```
Loading embedding model: BAAI/bge-small-en-v1.5...
  Model loaded in 3.0s
  Computing anchor embeddings...
  Anchors computed in 0.2s (60 sentences)

Classifying 10 texts (self-normalized + backtracking)

  ✓ [load_balancer          z=2.93] metallb speaker pod in crashloop...
  ✓ [ingress                z=2.78] envoy upstream connection timeout...
  ...
  Accuracy: 10/10 (100%)
  Total: 0.056s | Avg: 5.6ms/text
```

---

## Struttura del progetto

```
rag/
├── classifier.py          # Classificatore anchor-based con self-normalization
├── chunker_v2.py          # Parser PDF → record strutturati
├── generate_test_pdf.py   # Genera PDF di test con dati K8s finti
├── prompt_review.md       # Prompt usato per review architettura
├── requirements-core.txt  # Dipendenze minime (CPU-only)
├── requirements.txt       # Dipendenze complete (include OpenVINO per NPU)
├── .gitignore
└── README.md
```

---

## Uso rapido

### Testare il chunker su un PDF

```bash
# Genera un PDF di test
python generate_test_pdf.py

# Chunka il PDF
python chunker_v2.py
```

### Testare il classificatore

```bash
python classifier.py
```

### Usare nel tuo codice

```python
from classifier import AnchorClassifier
from chunker_v2 import chunk_pdf

# 1. Chunka un PDF
records = chunk_pdf("documento.pdf")

# 2. Classifica ogni record
clf = AnchorClassifier()
for record in records:
    result = clf.classify(record.text, section_context=record.section)
    print(f"{result.layer} ({result.confidence:.2f}): {record.text[:80]}")
```

---

## Architettura

```
[PDF/DOC/XLS]
     ↓
[Parser deterministico]
  - Tabelle → 1 riga = 1 record (pdfplumber)
  - Testo narrativo → paragrafi con contesto sezione
     ↓
[Embedding: bge-small-en-v1.5]
  - 384 dimensioni, 5ms/chunk su CPU
     ↓
[Classificatore anchor-based]
  - Self-normalization (z-score interno)
  - Backtracking con contesto sezione per chunk ambigui
  - Secondary layer per chunk multi-layer
     ↓
[Vector Store: Qdrant]
  - Metadata filtering: layer + site + vendor + cluster
  - Parent-child indexing per testo narrativo
```

---

## Layer di classificazione

| Layer | Cosa cattura |
|-------|-------------|
| `load_balancer` | MetalLB, AVI, VIP, service type LB |
| `network` | BGP, CNI, CIDR, routing, connectivity |
| `ingress` | Envoy, HTTPProxy, Contour, TLS, L7 routing |
| `backend` | Cassandra, Kafka, application services |
| `storage` | PV, PVC, StorageClass, LPV, shared block |
| `kernel` | sysctl, OS tuning, kernel parameters |
| `security` | NetworkPolicy, RBAC, certificates, secrets |
| `scheduling` | affinity, taints, HPA, eviction, autoscaling |
| `monitoring` | Prometheus, alerts, logging, Grafana |
| `dns` | CoreDNS, resolution, service discovery |
| `infrastructure_inventory` | node IP, hostname, AZ, topology |

---

## Feedback loop

Il classificatore evolve in 3 stadi senza intervento:

1. **Cold start** (ora): anchor-based, funziona subito con 0 dati
2. **Warm up** (dopo uso): operatore corregge chunk `unclassified` → salvati in `corrections.jsonl`
3. **Dinamico** (50+ correzioni): LogisticRegression sostituisce anchor automaticamente

Per aggiungere una correzione:
```python
clf.add_correction(
    text="il testo del chunk",
    correct_layer="dns",
    source="manual_review"
)
```

---

## Troubleshooting installazione

| Problema | Soluzione |
|----------|-----------|
| `pip install` scarica 2GB di CUDA | Installa prima `torch` CPU-only (vedi sopra) |
| `ModuleNotFoundError: sentence_transformers` | Assicurati di aver attivato il venv |
| Primo run lento (scarica modello) | Normale, ~133MB da HuggingFace. Dopo è in cache |
| `PermissionError` su Windows | Esegui `Set-ExecutionPolicy RemoteSigned` |
| Errore SSL su download modello | Prova: `pip install certifi` e riprova |

---

## Prossimi step

- [ ] Pipeline completo: chunker + classificatore + ingest in Qdrant
- [ ] Rule engine per troubleshooting (matrice protocollo × errore → tool)
- [ ] Containerizzazione (Dockerfile)
- [ ] Test su documenti reali
