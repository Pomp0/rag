"""
Classificatore anchor-based con self-normalization e feedback loop.

Architettura a 3 stadi:
1. Cold start: anchor-based + self-normalization + backtracking
2. Warm up: operatore corregge chunk "unclassified" → training samples
3. Dinamico: learned head (LogisticRegression) sostituisce anchor

Il sistema evolve da solo man mano che lo usi.
"""
import time
import json
import hashlib
import numpy as np
from pathlib import Path
from dataclasses import dataclass, field
from sentence_transformers import SentenceTransformer
from typing import Optional


# === ANCHOR SENTENCES PER LAYER ===
LAYER_ANCHORS = {
    "load_balancer": [
        "configure VIP address for LoadBalancer service",
        "MetalLB address pool BGP advertisement",
        "AVI annotation to force service external IP",
        "service type LoadBalancer external IP assignment",
        "L4 load balancing health check probe",
        "metallb speaker pod crashloop BGP session",
        "load balancer controller crashing restarting",
    ],
    "network": [
        "BGP peering session established with neighbor",
        "CIDR block routing table update",
        "CNI plugin pod network connectivity",
        "node-to-node mesh configuration routing",
        "IP address assignment pod CIDR range",
    ],
    "ingress": [
        "Envoy proxy upstream connection timeout",
        "HTTPProxy virtualhost TLS termination",
        "Contour ingress controller route delegation",
        "L7 HTTP routing path prefix header matching",
        "ingress class annotation backend service",
    ],
    "backend": [
        "Cassandra cluster node gossip failure",
        "Kafka broker partition replication lag",
        "database connection pool exhausted",
        "application service health endpoint",
        "message queue consumer group rebalance",
    ],
    "storage": [
        "PersistentVolume PVC StorageClass binding",
        "local persistent volume node affinity",
        "shared block storage IOPS throughput",
        "volume mount filesystem resize expand",
        "CSI driver provisioner attachment",
    ],
    "kernel": [
        "sysctl kernel parameter tuning net.core",
        "tcp connection timeout reuse socket",
        "memory hugepages vm.max_map_count",
        "file descriptor limit inotify watches",
        "OS kernel panic oops reboot configuration",
    ],
    "security": [
        "NetworkPolicy ingress egress pod selector",
        "RBAC role binding service account permission",
        "TLS certificate expiry renewal webhook",
        "secrets encryption admission controller",
        "pod security context capabilities",
    ],
    "scheduling": [
        "node affinity taint toleration pod placement",
        "pod eviction memory pressure disk pressure",
        "resource request limit CPU memory quota",
        "topology spread constraint zone distribution",
        "priority class preemption scheduling",
        "HPA scaled deployment replicas CPU threshold",
        "autoscaler vertical horizontal pod scaling",
    ],
    "monitoring": [
        "Prometheus alert firing metric threshold",
        "logging aggregation fluentd elasticsearch",
        "dashboard Grafana panel query",
        "health check liveness readiness probe failed",
    ],
    "dns": [
        "CoreDNS resolution timeout NXDOMAIN",
        "service discovery cluster.local lookup",
        "ndots search domain resolv.conf",
        "NodeLocal DNSCache daemonset",
        "DNS UDP packet drop conntrack",
        "CoreDNS pod OOMKilled memory limit DNS resolution failing",
        "headless service DNS lookup failure CoreDNS",
    ],
    "infrastructure_inventory": [
        "worker node hostname IP address cluster topology",
        "node IP address infrastructure inventory",
        "cluster node list availability zone assignment",
        "server hardware specification datacenter rack",
        "annotation maintenance window node scheduling",
    ],
}

LAYERS = list(LAYER_ANCHORS.keys())

# Soglie
CONFIDENCE_THRESHOLD = 1.5      # z-score: layer deve vincere di almeno 1.5σ
AMBIGUITY_STD_THRESHOLD = 0.03  # se std dei raw scores < questo → distribuzione piatta → backtrack
SECONDARY_RELATIVE_GAP = 0.08   # gap relativo per secondary layer (su raw scores)
SECONDARY_ABSOLUTE_MIN = 0.55   # score assoluto minimo per secondary layer

# File per feedback loop
CORRECTIONS_FILE = "corrections.jsonl"


@dataclass
class Classification:
    """Risultato della classificazione."""
    layer: str
    confidence: float               # z-score normalizzato
    raw_confidence: float = 0.0     # score grezzo (cosine sim)
    secondary_layer: str = ""
    secondary_confidence: float = 0.0
    top_scores: dict = field(default_factory=dict)
    needs_review: bool = False
    backtracked: bool = False       # True se ha usato contesto sezione


def make_chunk_id(source_file: str, content: str) -> str:
    """ID deterministico per deduplicazione idempotente."""
    payload = f"{source_file}::{content.strip()}"
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


class AnchorClassifier:
    """
    Classificatore a 3 stadi:
    - Stadio 1 (cold start): anchor + self-normalization
    - Stadio 2 (warm): anchor + backtracking
    - Stadio 3 (learned): LogisticRegression su embedding
    """

    def __init__(self, model_name: str = "BAAI/bge-small-en-v1.5",
                 device: str = "cpu", cache_dir: str = "./models",
                 corrections_file: str = CORRECTIONS_FILE):
        self.device = device
        self.corrections_file = Path(corrections_file)
        self.learned_model = None

        print(f"Loading embedding model: {model_name}...")
        t0 = time.time()
        self.model = SentenceTransformer(
            model_name, cache_folder=cache_dir, device=device,
        )
        print(f"  Model loaded in {time.time()-t0:.1f}s")

        # Pre-computa anchor embeddings
        print("  Computing anchor embeddings...")
        t0 = time.time()
        self.anchor_embeddings = {}
        for layer, sentences in LAYER_ANCHORS.items():
            self.anchor_embeddings[layer] = self.model.encode(
                sentences, normalize_embeddings=True
            )
        total = sum(len(v) for v in LAYER_ANCHORS.values())
        print(f"  Anchors computed in {time.time()-t0:.1f}s ({total} sentences)")

        # Prova a caricare learned model se ci sono abbastanza correzioni
        self._try_load_learned_model()

    def _try_load_learned_model(self):
        """Carica o addestra il modello learned se ci sono abbastanza correzioni."""
        if not self.corrections_file.exists():
            return

        corrections = self._load_corrections()
        if len(corrections) >= 50:  # minimo per un modello decente
            self._train_learned_model(corrections)

    def _load_corrections(self) -> list[dict]:
        """Carica le correzioni dal file JSONL."""
        corrections = []
        if self.corrections_file.exists():
            with open(self.corrections_file, "r") as f:
                for line in f:
                    line = line.strip()
                    if line:
                        corrections.append(json.loads(line))
        return corrections

    def _train_learned_model(self, corrections: list[dict]):
        """Addestra una LogisticRegression sulle correzioni."""
        from sklearn.linear_model import LogisticRegression

        texts = [c["text"] for c in corrections]
        labels = [c["correct_layer"] for c in corrections]

        # Embedding batch
        embeddings = self.model.encode(texts, normalize_embeddings=True,
                                        batch_size=32, show_progress_bar=False)

        # Train
        self.learned_model = LogisticRegression(
            max_iter=1000, C=1.0, multi_class="multinomial"
        )
        self.learned_model.fit(embeddings, labels)
        print(f"  Learned model trained on {len(corrections)} samples "
              f"({len(set(labels))} classes)")

    def add_correction(self, text: str, correct_layer: str,
                       chunk_id: str = "", source: str = ""):
        """Salva una correzione per il feedback loop."""
        correction = {
            "text": text,
            "correct_layer": correct_layer,
            "chunk_id": chunk_id,
            "source": source,
            "timestamp": time.time(),
        }
        with open(self.corrections_file, "a") as f:
            f.write(json.dumps(correction) + "\n")

        # Retrain se abbiamo raggiunto la soglia
        corrections = self._load_corrections()
        if len(corrections) >= 50 and len(corrections) % 10 == 0:
            self._train_learned_model(corrections)

    def _raw_scores(self, text_emb: np.ndarray) -> dict[str, float]:
        """Calcola raw cosine similarity con ogni layer."""
        scores = {}
        for layer, anchor_embs in self.anchor_embeddings.items():
            similarities = np.dot(anchor_embs, text_emb.T).flatten()
            scores[layer] = float(np.max(similarities))
        return scores

    def _self_normalize(self, raw_scores: dict[str, float]) -> dict[str, float]:
        """Z-score interno: normalizza la distribuzione degli score del chunk."""
        scores_array = np.array(list(raw_scores.values()))
        mean = scores_array.mean()
        std = scores_array.std() + 1e-8
        normalized = (scores_array - mean) / std
        return dict(zip(raw_scores.keys(), normalized))

    def _assign_layers(self, raw_scores: dict, norm_scores: dict) -> Classification:
        """Assegna layer primario e secondario con AND condition."""
        sorted_norm = sorted(norm_scores.items(), key=lambda x: -x[1])
        sorted_raw = sorted(raw_scores.items(), key=lambda x: -x[1])

        best_layer = sorted_norm[0][0]
        best_norm_score = sorted_norm[0][1]
        best_raw_score = raw_scores[best_layer]

        # Confidence check: il winner deve emergere chiaramente
        needs_review = best_norm_score < CONFIDENCE_THRESHOLD

        # Secondary layer: AND condition
        secondary_layer = ""
        secondary_confidence = 0.0
        if len(sorted_raw) > 1:
            second_layer = sorted_raw[1][0]
            second_raw = sorted_raw[1][1]
            gap = sorted_raw[0][1] - second_raw

            is_secondary = (
                gap < SECONDARY_RELATIVE_GAP and
                second_raw > SECONDARY_ABSOLUTE_MIN
            )
            if is_secondary:
                secondary_layer = second_layer
                secondary_confidence = second_raw

        if needs_review:
            best_layer = "unclassified"

        return Classification(
            layer=best_layer,
            confidence=best_norm_score,
            raw_confidence=best_raw_score,
            secondary_layer=secondary_layer,
            secondary_confidence=secondary_confidence,
            top_scores=dict(sorted_raw[:3]),
            needs_review=needs_review,
        )

    def classify(self, text: str, section_context: str = "") -> Classification:
        """
        Classifica un testo.

        Flusso:
        1. Se learned model disponibile → usa quello
        2. Altrimenti: anchor + self-normalization
        3. Se ambiguo (distribuzione piatta) → backtrack con contesto sezione
        """
        text_emb = self.model.encode([text], normalize_embeddings=True)

        # Stadio 3: learned model (se disponibile)
        if self.learned_model is not None:
            predicted = self.learned_model.predict(text_emb)[0]
            proba = self.learned_model.predict_proba(text_emb)[0]
            confidence = float(np.max(proba))

            # Fallback ad anchor se confidence bassa
            if confidence > 0.5:
                sorted_proba = sorted(
                    zip(self.learned_model.classes_, proba),
                    key=lambda x: -x[1]
                )
                secondary = ""
                if len(sorted_proba) > 1 and sorted_proba[1][1] > 0.3:
                    secondary = sorted_proba[1][0]

                return Classification(
                    layer=predicted,
                    confidence=confidence,
                    raw_confidence=confidence,
                    secondary_layer=secondary,
                    top_scores=dict(sorted_proba[:3]),
                    needs_review=False,
                )

        # Stadio 1-2: anchor-based
        raw_scores = self._raw_scores(text_emb)
        norm_scores = self._self_normalize(raw_scores)

        # Check ambiguità: distribuzione piatta?
        raw_std = np.std(list(raw_scores.values()))

        if raw_std < AMBIGUITY_STD_THRESHOLD and section_context:
            # Backtrack: riclassifica con contesto
            enriched = f"[Section: {section_context}]\n{text}"
            text_emb = self.model.encode([enriched], normalize_embeddings=True)
            raw_scores = self._raw_scores(text_emb)
            norm_scores = self._self_normalize(raw_scores)

            result = self._assign_layers(raw_scores, norm_scores)
            result.backtracked = True

            # Se ancora piatto → unclassified
            if np.std(list(raw_scores.values())) < AMBIGUITY_STD_THRESHOLD:
                result.layer = "unclassified"
                result.needs_review = True

            return result

        return self._assign_layers(raw_scores, norm_scores)

    def classify_batch(self, texts: list[str],
                       section_contexts: list[str] = None) -> list[Classification]:
        """Classifica batch di testi."""
        if not texts:
            return []

        if section_contexts is None:
            section_contexts = [""] * len(texts)

        # Learned model: batch prediction
        if self.learned_model is not None:
            embeddings = self.model.encode(texts, normalize_embeddings=True,
                                           batch_size=32, show_progress_bar=False)
            predictions = self.learned_model.predict(embeddings)
            probas = self.learned_model.predict_proba(embeddings)

            results = []
            for i, (pred, proba) in enumerate(zip(predictions, probas)):
                confidence = float(np.max(proba))
                if confidence > 0.5:
                    sorted_proba = sorted(
                        zip(self.learned_model.classes_, proba),
                        key=lambda x: -x[1]
                    )
                    secondary = ""
                    if len(sorted_proba) > 1 and sorted_proba[1][1] > 0.3:
                        secondary = sorted_proba[1][0]
                    results.append(Classification(
                        layer=pred,
                        confidence=confidence,
                        raw_confidence=confidence,
                        secondary_layer=secondary,
                        top_scores=dict(sorted_proba[:3]),
                    ))
                else:
                    # Fallback ad anchor per questo chunk
                    results.append(self.classify(texts[i], section_contexts[i]))
            return results

        # Anchor-based: batch embedding poi classify singolo
        embeddings = self.model.encode(texts, normalize_embeddings=True,
                                       batch_size=32, show_progress_bar=False)

        results = []
        for i, text_emb in enumerate(embeddings):
            text_emb = text_emb.reshape(1, -1)
            raw_scores = self._raw_scores(text_emb)
            norm_scores = self._self_normalize(raw_scores)

            raw_std = np.std(list(raw_scores.values()))

            if raw_std < AMBIGUITY_STD_THRESHOLD and section_contexts[i]:
                # Backtrack per questo chunk
                results.append(self.classify(texts[i], section_contexts[i]))
            else:
                results.append(self._assign_layers(raw_scores, norm_scores))

        return results


if __name__ == "__main__":
    test_texts = [
        "metallb speaker pod in crashloop, BGP session not established with peer 10.0.0.1",
        "envoy upstream connection timeout to backend service payment-api on port 8080",
        "cassandra node gossip failure, cannot reach seed node 10.244.3.15",
        "PersistentVolume stuck in Pending state, no matching node for nodeAffinity",
        "net.core.somaxconn = 65535, net.ipv4.tcp_tw_reuse = 1",
        "CoreDNS pods OOMKilled, DNS resolution timeout for kafka-headless.default.svc",
        "certificate expired for webhook admission controller, all pod creation rejected",
        "node worker-05 has IP 10.0.3.20 in availability zone eu-west-1c",
        "annotation cluster.local/maintenance-window: sun-02:00-06:00 applied to node",
        "HPA scaled deployment from 3 to 10 replicas due to CPU > 80%",
    ]

    expected = [
        "load_balancer",
        "ingress",
        "backend",
        "storage",
        "kernel",
        "dns",
        "security",
        "infrastructure_inventory",
        "infrastructure_inventory",
        "scheduling",
    ]

    # Contesti sezione (per backtracking)
    sections = [
        "Load Balancer Configuration",
        "Ingress Controller",
        "Backend Services",
        "Storage Configuration",
        "Kernel Parameters",
        "DNS Configuration",
        "Security and Certificates",
        "Node Inventory",
        "Node Annotations",
        "Autoscaling",
    ]

    clf = AnchorClassifier()

    print(f"\n{'='*70}")
    print(f"Classifying {len(test_texts)} texts (self-normalized + backtracking)")
    print(f"{'='*70}\n")

    t0 = time.time()
    results = clf.classify_batch(test_texts, sections)
    elapsed = time.time() - t0

    correct = 0
    for text, result, exp in zip(test_texts, results, expected):
        match = "✓" if result.layer == exp else "✗"
        flags = ""
        if result.needs_review:
            flags += " [REVIEW]"
        if result.backtracked:
            flags += " [BACKTRACK]"
        if result.secondary_layer:
            flags += f" +{result.secondary_layer}"
        if result.layer == exp:
            correct += 1
        print(f"  {match} [{result.layer:22s} z={result.confidence:.2f} "
              f"raw={result.raw_confidence:.3f}] "
              f"(exp: {exp:22s}) {text[:45]}{flags}")

    print(f"\n  Accuracy: {correct}/{len(test_texts)} ({100*correct/len(test_texts):.0f}%)")
    print(f"  Total: {elapsed:.3f}s | Avg: {elapsed/len(test_texts)*1000:.1f}ms/text")
    print(f"  Needs review: {sum(1 for r in results if r.needs_review)}/{len(results)}")
    print(f"  Multi-layer: {sum(1 for r in results if r.secondary_layer)}/{len(results)}")
    print(f"  Backtracked: {sum(1 for r in results if r.backtracked)}/{len(results)}")

    # Demo feedback loop
    print(f"\n{'='*70}")
    print("Demo: adding a correction")
    print(f"{'='*70}")
    clf.add_correction(
        text="CoreDNS pods OOMKilled, DNS resolution timeout for kafka-headless",
        correct_layer="dns",
        source="manual_review"
    )
    print(f"  Correction saved to {CORRECTIONS_FILE}")
    print(f"  Total corrections: {len(clf._load_corrections())}")
    print(f"  (Need 50+ for learned model to activate)")
