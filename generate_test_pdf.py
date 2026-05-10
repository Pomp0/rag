"""
Genera un PDF di test che simula documentazione di un cluster Kubernetes.
Include: tabelle IP, annotations, kernel parameters, lesson learned, testo misto.
"""
from fpdf import FPDF

pdf = FPDF()
pdf.set_auto_page_break(auto=True, margin=15)

# === PAGINA 1: Overview del cluster ===
pdf.add_page()
pdf.set_font("Helvetica", "B", 16)
pdf.cell(0, 10, "Cluster Kubernetes - Documentazione Operativa", ln=True)
pdf.set_font("Helvetica", "", 10)
pdf.ln(5)
pdf.multi_cell(0, 5,
    "Questo documento descrive la configurazione del cluster Kubernetes "
    "in produzione (cluster-prod-eu-west-1). Il cluster e' composto da "
    "3 master nodes e 12 worker nodes distribuiti su 3 availability zones. "
    "La versione di Kubernetes e' 1.28.4 con container runtime containerd 1.7.2."
)

pdf.ln(5)
pdf.set_font("Helvetica", "B", 13)
pdf.cell(0, 8, "1. Network Configuration", ln=True)
pdf.set_font("Helvetica", "", 10)
pdf.multi_cell(0, 5,
    "Il cluster utilizza Calico come CNI plugin (v3.26.1) con IPIP encapsulation "
    "in modalita' CrossSubnet. Il pod CIDR e' 10.244.0.0/16 e il service CIDR "
    "e' 10.96.0.0/12. Il cluster supporta dual-stack IPv4/IPv6."
)

# Tabella IP dei nodi
pdf.ln(5)
pdf.set_font("Helvetica", "B", 11)
pdf.cell(0, 7, "1.1 Indirizzi IP dei Nodi", ln=True)
pdf.set_font("Helvetica", "", 9)

# Header
pdf.set_fill_color(200, 200, 200)
pdf.cell(40, 6, "Hostname", border=1, fill=True)
pdf.cell(30, 6, "IP Interna", border=1, fill=True)
pdf.cell(30, 6, "IP Esterna", border=1, fill=True)
pdf.cell(25, 6, "Ruolo", border=1, fill=True)
pdf.cell(25, 6, "AZ", border=1, fill=True)
pdf.cell(40, 6, "Pod CIDR", border=1, fill=True, ln=True)

nodes = [
    ("master-01", "10.0.1.10", "52.18.100.10", "master", "eu-west-1a", "10.244.0.0/24"),
    ("master-02", "10.0.2.10", "52.18.100.11", "master", "eu-west-1b", "10.244.1.0/24"),
    ("master-03", "10.0.3.10", "52.18.100.12", "master", "eu-west-1c", "10.244.2.0/24"),
    ("worker-01", "10.0.1.20", "52.18.101.20", "worker", "eu-west-1a", "10.244.10.0/24"),
    ("worker-02", "10.0.1.21", "52.18.101.21", "worker", "eu-west-1a", "10.244.11.0/24"),
    ("worker-03", "10.0.2.20", "52.18.101.30", "worker", "eu-west-1b", "10.244.12.0/24"),
    ("worker-04", "10.0.2.21", "52.18.101.31", "worker", "eu-west-1b", "10.244.13.0/24"),
    ("worker-05", "10.0.3.20", "52.18.101.40", "worker", "eu-west-1c", "10.244.14.0/24"),
    ("worker-06", "10.0.3.21", "52.18.101.41", "worker", "eu-west-1c", "10.244.15.0/24"),
]

for row in nodes:
    pdf.cell(40, 5, row[0], border=1)
    pdf.cell(30, 5, row[1], border=1)
    pdf.cell(30, 5, row[2], border=1)
    pdf.cell(25, 5, row[3], border=1)
    pdf.cell(25, 5, row[4], border=1)
    pdf.cell(40, 5, row[5], border=1, ln=True)

# === PAGINA 2: Annotations e Labels ===
pdf.add_page()
pdf.set_font("Helvetica", "B", 13)
pdf.cell(0, 8, "2. Node Annotations e Labels", ln=True)
pdf.set_font("Helvetica", "", 10)
pdf.multi_cell(0, 5,
    "I nodi del cluster utilizzano annotations personalizzate per gestire "
    "il scheduling dei workload e il monitoraggio. Le annotations sono "
    "applicate tramite il tool di provisioning Terraform."
)

pdf.ln(5)
pdf.set_font("Helvetica", "B", 11)
pdf.cell(0, 7, "2.1 Annotations Standard", ln=True)
pdf.set_font("Helvetica", "", 9)

# Tabella annotations
pdf.set_fill_color(200, 200, 200)
pdf.cell(70, 6, "Annotation Key", border=1, fill=True)
pdf.cell(60, 6, "Valore Esempio", border=1, fill=True)
pdf.cell(60, 6, "Descrizione", border=1, fill=True, ln=True)

annotations = [
    ("node.kubernetes.io/instance-type", "m5.2xlarge", "Tipo istanza AWS"),
    ("topology.kubernetes.io/zone", "eu-west-1a", "Availability Zone"),
    ("cluster.local/maintenance-window", "sun-02:00-06:00", "Finestra manutenzione"),
    ("cluster.local/cost-center", "platform-team", "Centro di costo"),
    ("cluster.local/gpu-enabled", "false", "Presenza GPU"),
    ("node.kubernetes.io/exclude-disruption", "true", "Escludi da disruption"),
    ("cluster.local/max-pods", "110", "Max pods per nodo"),
]

for row in annotations:
    pdf.cell(70, 5, row[0], border=1)
    pdf.cell(60, 5, row[1], border=1)
    pdf.cell(60, 5, row[2], border=1, ln=True)

# === Kernel Parameters ===
pdf.ln(8)
pdf.set_font("Helvetica", "B", 13)
pdf.cell(0, 8, "3. Kernel Parameters (sysctl)", ln=True)
pdf.set_font("Helvetica", "", 10)
pdf.multi_cell(0, 5,
    "I seguenti parametri kernel sono applicati su tutti i nodi worker "
    "tramite il DaemonSet sysctl-tuner. Questi parametri sono critici "
    "per le performance di rete e la stabilita' del cluster sotto carico."
)

pdf.ln(5)
pdf.set_font("Helvetica", "", 9)
pdf.set_fill_color(200, 200, 200)
pdf.cell(70, 6, "Parametro", border=1, fill=True)
pdf.cell(30, 6, "Valore", border=1, fill=True)
pdf.cell(90, 6, "Motivazione", border=1, fill=True, ln=True)

params = [
    ("net.core.somaxconn", "65535", "Aumenta backlog connessioni per ingress"),
    ("net.ipv4.ip_local_port_range", "1024 65535", "Espande range porte effimere"),
    ("net.ipv4.tcp_tw_reuse", "1", "Riuso socket TIME_WAIT"),
    ("net.ipv4.tcp_fin_timeout", "15", "Riduce timeout FIN per rilascio rapido"),
    ("net.core.netdev_max_backlog", "5000", "Buffer pacchetti in ingresso"),
    ("vm.max_map_count", "262144", "Richiesto da Elasticsearch"),
    ("fs.inotify.max_user_watches", "524288", "Per monitoring file-based"),
    ("net.ipv4.conf.all.rp_filter", "0", "Disabilita reverse path per Calico"),
    ("kernel.panic", "10", "Reboot automatico dopo kernel panic"),
    ("kernel.panic_on_oops", "1", "Panic su oops per evitare stato corrotto"),
]

for row in params:
    pdf.cell(70, 5, row[0], border=1)
    pdf.cell(30, 5, row[1], border=1)
    pdf.cell(90, 5, row[2], border=1, ln=True)

# === PAGINA 3: Lesson Learned ===
pdf.add_page()
pdf.set_font("Helvetica", "B", 13)
pdf.cell(0, 8, "4. Lesson Learned", ln=True)

pdf.ln(3)
pdf.set_font("Helvetica", "B", 11)
pdf.cell(0, 7, "4.1 Incident: Pod Eviction Storm (2024-03-15)", ln=True)
pdf.set_font("Helvetica", "", 10)
pdf.multi_cell(0, 5,
    "Durante un picco di traffico, il nodo worker-03 ha raggiunto il 95% di "
    "memoria utilizzata. Il kubelet ha iniziato ad evictare pods in modo "
    "aggressivo, causando un effetto cascata sugli altri nodi. "
    "Root cause: il parametro eviction-hard era impostato al default (100Mi) "
    "che e' troppo basso per nodi con 64GB RAM. "
    "Soluzione: impostato eviction-hard memory.available a 2Gi e aggiunto "
    "eviction-soft con grace period di 30s. Inoltre aggiunto PodDisruptionBudget "
    "su tutti i deployment critici con minAvailable: 50%."
)

pdf.ln(5)
pdf.set_font("Helvetica", "B", 11)
pdf.cell(0, 7, "4.2 Incident: DNS Resolution Timeout (2024-05-22)", ln=True)
pdf.set_font("Helvetica", "", 10)
pdf.multi_cell(0, 5,
    "I pods nel namespace payment-service riportavano timeout intermittenti "
    "nella risoluzione DNS. Il problema si manifestava solo durante le ore "
    "di punta (14:00-18:00). "
    "Root cause: CoreDNS era configurato con 2 repliche per un cluster di "
    "12 nodi e 800+ pods. Il rate limiting di conntrack stava droppando "
    "pacchetti UDP sulla porta 53. "
    "Soluzione: scalato CoreDNS a 6 repliche con HPA (min 4, max 10), "
    "aggiunto NodeLocal DNSCache come DaemonSet, e aumentato "
    "net.netfilter.nf_conntrack_max a 1048576."
)

pdf.ln(5)
pdf.set_font("Helvetica", "B", 11)
pdf.cell(0, 7, "4.3 Incident: Certificate Expiry (2024-07-01)", ln=True)
pdf.set_font("Helvetica", "", 10)
pdf.multi_cell(0, 5,
    "Il certificato TLS del webhook di admission controller e' scaduto "
    "causando il rifiuto di tutte le richieste di creazione pod. "
    "Il cluster era funzionante ma nessun nuovo pod poteva essere schedulato. "
    "Root cause: cert-manager era configurato per rinnovare 30 giorni prima "
    "della scadenza, ma il ClusterIssuer aveva un rate limit che impediva "
    "il rinnovo. L'alert sul certificato in scadenza era configurato a 7 giorni "
    "ma il canale Slack di destinazione era stato archiviato. "
    "Soluzione: configurato cert-manager con renewBefore: 60d, aggiunto "
    "alert ridondante su PagerDuty a 14 giorni dalla scadenza, e creato "
    "runbook per il rinnovo manuale di emergenza."
)

# === PAGINA 4: Configurazione Storage ===
pdf.add_page()
pdf.set_font("Helvetica", "B", 13)
pdf.cell(0, 8, "5. Storage Configuration", ln=True)
pdf.set_font("Helvetica", "", 10)
pdf.multi_cell(0, 5,
    "Il cluster utilizza EBS CSI Driver (v1.25.0) per il provisioning "
    "dinamico dei volumi. Sono definite 3 StorageClass per diversi use case."
)

pdf.ln(5)
pdf.set_font("Helvetica", "", 9)
pdf.set_fill_color(200, 200, 200)
pdf.cell(35, 6, "StorageClass", border=1, fill=True)
pdf.cell(25, 6, "Tipo EBS", border=1, fill=True)
pdf.cell(20, 6, "IOPS", border=1, fill=True)
pdf.cell(25, 6, "Throughput", border=1, fill=True)
pdf.cell(25, 6, "Encryption", border=1, fill=True)
pdf.cell(60, 6, "Use Case", border=1, fill=True, ln=True)

storage = [
    ("standard", "gp3", "3000", "125 MB/s", "AES-256", "Workload generici"),
    ("fast-ssd", "io2", "10000", "500 MB/s", "AES-256", "Database (PostgreSQL, Redis)"),
    ("bulk", "st1", "500", "40 MB/s", "AES-256", "Log aggregation, backup"),
]

for row in storage:
    pdf.cell(35, 5, row[0], border=1)
    pdf.cell(25, 5, row[1], border=1)
    pdf.cell(20, 5, row[2], border=1)
    pdf.cell(25, 5, row[3], border=1)
    pdf.cell(25, 5, row[4], border=1)
    pdf.cell(60, 5, row[5], border=1, ln=True)

pdf.output("test_k8s_doc.pdf")
print("PDF generato: test_k8s_doc.pdf")
