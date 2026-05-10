# RAG Pipeline per Documentazione K8s

Sistema di chunking + classificazione per documentazione operativa di cluster Kubernetes multivendor.

## Setup

```bash
python -m venv rag-npu
# Windows:
.\rag-npu\Scripts\Activate.ps1
# Linux:
source rag-npu/bin/activate

pip install -r requirements.txt
```

## Componenti

| File | Scopo |
|------|-------|
| `chunker_v2.py` | Parser PDF → record strutturati (1 riga tabella = 1 record) |
| `classifier.py` | Classificatore anchor-based con self-normalization e feedback loop |
| `generate_test_pdf.py` | Genera PDF di test con dati K8s finti |

## Architettura

```
[PDF/DOC/XLS] → Parser deterministico → Chunk grezzi
                                            ↓
                                Embedding (bge-small-en-v1.5)
                                            ↓
                                Anchor classifier (self-normalized)
                                            ↓
                                Chunk classificati con layer + metadati
                                            ↓
                                Qdrant (vector store con metadata filtering)
```

## Layer di classificazione

- `load_balancer` — MetalLB, AVI, VIP, service type LB
- `network` — BGP, CNI, CIDR, routing
- `ingress` — Envoy, HTTPProxy, Contour, TLS
- `backend` — Cassandra, Kafka, application services
- `storage` — PV, PVC, StorageClass, LPV, shared block
- `kernel` — sysctl, OS tuning, kernel params
- `security` — NetworkPolicy, RBAC, certificates
- `scheduling` — affinity, taints, HPA, eviction
- `monitoring` — Prometheus, alerts, logging
- `dns` — CoreDNS, resolution, service discovery
- `infrastructure_inventory` — node IP, hostname, AZ, topology

## Feedback loop

Il classificatore evolve in 3 stadi:
1. **Cold start**: anchor-based (funziona subito)
2. **Warm up**: operatore corregge chunk "unclassified" → training samples
3. **Dinamico**: LogisticRegression sostituisce anchor (dopo 50+ correzioni)

## Test

```bash
python generate_test_pdf.py   # genera PDF di test
python chunker_v2.py          # testa il chunker
python classifier.py          # testa il classificatore (10/10 accuracy)
```
