# Prompt per review architettura RAG - K8s chunking + classification

Sto costruendo un pipeline di ingest per un sistema RAG che serve documentazione operativa di cluster Kubernetes multivendor. Ti chiedo di fare review dell'architettura e suggerire miglioramenti concreti.

## Contesto

- **Use case 1**: Knowledge retrieval fattuale ("che IP ha il nodo X del sito Y?", "che annotation serve per forzare l'IP di un service su AVI?")
- **Use case 2**: Troubleshooting automation — un robot testa connettività, quando fallisce deve sapere quale tool lanciare in base a protocollo/errore/layer
- **Stack cluster**: multivendor (Tanzu, OpenShift, Rancher), CNI nativo del CaaS, LB (MetalLB/AVI), Ingress sempre Envoy+HTTPProxy, backend Cassandra/Kafka, storage LPV o shared block
- **Ambiente dev**: Windows con Intel Core Ultra 7 155H (NPU disponibile via OpenVINO)
- **Ambiente prod**: K8s senza GPU, Ollama come LLM

## Architettura attuale

### Chunking (deterministico)
- PDF parsing con pdfplumber (tabelle) + PyMuPDF (testo)
- Ogni riga di tabella → record autonomo con tutti i campi come metadati strutturati
- Testo narrativo → paragrafi con contesto sezione/sottosezione
- Chunk ID deterministico (SHA256 di source_file + content) per ingest idempotente

### Classificazione (anchor-based embedding similarity)
- Per ogni layer (load_balancer, network, ingress, backend, storage, kernel, security, scheduling, monitoring, dns, infrastructure_inventory) definisco 5-8 "anchor sentences" rappresentative
- Embedding con BAAI/bge-small-en-v1.5 (33M params)
- Per ogni chunk: cosine similarity con tutti gli anchor set, il layer con max similarity vince
- Negative anchors con peso 0.4 per penalizzare falsi positivi noti
- Secondary layer se il secondo score è entro 0.08 dal primo (chunk indicizzato su entrambi)
- Confidence threshold a 0.52: sotto → "unclassified" in coda revisione

### Risultati attuali
- 7-8/10 accuracy su test set di 10 frasi K8s
- 5ms per classificazione
- Problemi: testi ambigui multi-layer (es. "CoreDNS OOMKilled, DNS timeout for kafka-headless" → backend vs dns)

### Schema metadati per chunk
```json
{
  "chunk_id": "hash16chars",
  "layer": "load_balancer",
  "secondary_layer": "network",
  "confidence": 0.87,
  "vendor": "avi",
  "site": "site-rome-prod",
  "cluster": "ocp-rome-01",
  "caas": "openshift",
  "record_type": "table_row | narrative | config",
  "source_file": "lb-config-v2.3.pdf",
  "page": 12
}
```

## Domande specifiche

1. **Anchor tuning**: con 11 layer e 5-8 anchor ciascuno, come evito che aggiungere anchor a un layer "rubi" score ad altri? C'è un approccio sistematico per bilanciare gli anchor set senza overfitting su pochi test?

2. **Multi-layer chunks**: il secondary_layer con soglia 0.08 è un buon approccio? O è meglio usare una soglia assoluta (es. tutti i layer con score > 0.6 vengono assegnati)?

3. **Parent-child indexing**: per il testo narrativo (lesson learned, procedure), ha senso indicizzare il chunk piccolo per il retrieval ma passare al LLM il paragrafo padre come contesto? Come implementeresti questo in Qdrant/ChromaDB?

4. **Embedding model**: bge-small-en-v1.5 è la scelta giusta per testo tecnico K8s? O c'è qualcosa di meglio per il dominio infrastrutturale che gira su CPU?

5. **Pipeline end-to-end**: qual è il collo di bottiglia reale? Il parsing PDF, l'embedding, o la classificazione? Come parallelizzare?

6. **Troubleshooting router**: confermi che un rule engine Python (matrice protocollo × errore → tool) è meglio di un RAG per la decisione "quale tool usare"? Il RAG serve solo per "come uso questo tool su questo cluster specifico"?

7. **Vector DB**: Qdrant vs ChromaDB per produzione su K8s? Considerando che devo fare metadata filtering pesante (layer + site + vendor).
