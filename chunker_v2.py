"""
Chunker v2 - Knowledge Retrieval per documentazione K8s.

Approccio: ogni riga di tabella diventa un record autonomo.
Il contesto (sezione, sottosezione, sito) viene iniettato nel record.
Il testo narrativo viene associato come contesto ai record vicini.

Output: lista di record pronti per embedding.
"""
import pdfplumber
import json
import re
from dataclasses import dataclass, field, asdict
from typing import Optional


@dataclass
class Record:
    """Un record atomico pronto per embedding."""
    text: str           # testo completo per embedding
    record_type: str    # "node_ip", "annotation", "kernel_param", "storage", "fact"
    source: str         # file di origine
    page: int
    section: str
    subsection: str = ""
    metadata: dict = field(default_factory=dict)  # campi strutturati per filtering


def extract_page_structure(page) -> list[dict]:
    """
    Estrae la struttura della pagina: heading e le loro posizioni verticali.
    Ritorna lista di {text, top, level}.
    """
    # Usa le word con info di posizione
    words = page.extract_words(keep_blank_chars=False, extra_attrs=["size"])
    if not words:
        return []

    # Raggruppa per riga (stesso top approssimato)
    lines = []
    current_line = []
    current_top = None

    for w in words:
        if current_top is None or abs(w["top"] - current_top) < 3:
            current_line.append(w)
            current_top = w["top"] if current_top is None else current_top
        else:
            if current_line:
                lines.append(current_line)
            current_line = [w]
            current_top = w["top"]
    if current_line:
        lines.append(current_line)

    # Identifica heading basandosi su font size
    headings = []
    for line_words in lines:
        text = " ".join(w["text"] for w in line_words)
        avg_size = sum(w.get("size", 10) for w in line_words) / len(line_words)
        top = line_words[0]["top"]

        # Heading se font > 11 o pattern numerico
        is_heading = avg_size > 11 or re.match(r'^\d+(\.\d+)*\s+\S', text)
        if is_heading and len(text) < 100:
            level = 1 if avg_size > 13 else 2
            headings.append({"text": text.strip(), "top": top, "level": level})

    return headings


def get_section_at_position(headings: list[dict], top: float) -> tuple[str, str]:
    """Dato un punto verticale, ritorna (section, subsection) attiva."""
    section = ""
    subsection = ""

    for h in headings:
        if h["top"] <= top:
            if h["level"] == 1:
                section = h["text"]
                subsection = ""
            else:
                subsection = h["text"]
        else:
            break

    return section, subsection


def table_rows_to_records(
    table_data: list[list],
    section: str,
    subsection: str,
    page: int,
    source: str
) -> list[Record]:
    """
    Converte ogni riga di tabella in un Record autonomo.
    La prima riga è l'header, ogni riga successiva diventa un record.
    """
    if not table_data or len(table_data) < 2:
        return []

    headers = [str(h).strip() if h else f"col_{i}" for i, h in enumerate(table_data[0])]
    records = []

    for row in table_data[1:]:
        cells = [str(c).strip() if c else "" for c in row]

        # Skip righe vuote
        if not any(cells):
            continue

        # Costruisci dizionario della riga
        row_dict = {}
        for h, c in zip(headers, cells):
            if c:
                row_dict[h] = c

        if not row_dict:
            continue

        # Determina il tipo di record
        record_type = classify_row(row_dict, headers, section)

        # Costruisci testo per embedding
        # Formato: "Contesto | campo1: valore1 | campo2: valore2"
        context_parts = []
        if section:
            context_parts.append(section)
        if subsection:
            context_parts.append(subsection)

        field_parts = [f"{k}: {v}" for k, v in row_dict.items()]

        text = " | ".join(context_parts + field_parts) if context_parts else " | ".join(field_parts)

        records.append(Record(
            text=text,
            record_type=record_type,
            source=source,
            page=page,
            section=section,
            subsection=subsection,
            metadata=row_dict,
        ))

    return records


def classify_row(row_dict: dict, headers: list[str], section: str) -> str:
    """Classifica il tipo di record basandosi sui campi."""
    all_text = " ".join(str(v) for v in row_dict.values()).lower()
    headers_lower = " ".join(headers).lower()
    section_lower = section.lower()

    # IP / nodo
    if any(kw in headers_lower for kw in ["ip", "hostname", "nodo", "node", "address"]):
        return "node_ip"
    if re.search(r'\b(?:\d{1,3}\.){3}\d{1,3}\b', all_text):
        if any(kw in headers_lower for kw in ["host", "ruolo", "role", "az"]):
            return "node_ip"

    # Annotation
    if any(kw in headers_lower for kw in ["annotation", "label", "key"]):
        return "annotation"
    if "kubernetes.io" in all_text or "cluster.local" in all_text:
        return "annotation"

    # Kernel param
    if any(kw in headers_lower for kw in ["parametro", "parameter", "sysctl"]):
        return "kernel_param"
    if re.search(r'(net|vm|fs|kernel)\.', all_text):
        return "kernel_param"

    # Storage
    if any(kw in headers_lower for kw in ["storage", "volume", "ebs", "iops"]):
        return "storage"

    return "fact"


def narrative_to_records(
    text: str,
    section: str,
    subsection: str,
    page: int,
    source: str
) -> list[Record]:
    """
    Converte testo narrativo in record.
    Ogni paragrafo significativo diventa un record di tipo "fact".
    Paragrafi con entità specifiche vengono arricchiti.
    """
    records = []
    paragraphs = re.split(r'\n{2,}', text)

    for para in paragraphs:
        para = para.strip()
        if not para or len(para) < 30:
            continue

        # Skip se è solo un heading
        if re.match(r'^\d+(\.\d+)*\s+\S', para) and len(para) < 80:
            continue

        # Costruisci testo con contesto
        context_parts = []
        if section:
            context_parts.append(section)
        if subsection:
            context_parts.append(subsection)

        if context_parts:
            full_text = " | ".join(context_parts) + "\n" + para
        else:
            full_text = para

        # Estrai metadata
        metadata = {}
        ips = re.findall(r'\b(?:\d{1,3}\.){3}\d{1,3}(?:/\d{1,2})?\b', para)
        if ips:
            metadata["ip_addresses"] = ips

        kernel_params = re.findall(r'((?:net|vm|fs|kernel)\.[a-z0-9_.]+)', para, re.I)
        if kernel_params:
            metadata["kernel_params"] = kernel_params

        # Tipo
        record_type = "fact"
        if any(kw in section.lower() for kw in ["lesson", "incident"]):
            record_type = "lesson_learned"
        elif kernel_params:
            record_type = "kernel_param"
        elif ips and len(ips) >= 2:
            record_type = "network_fact"

        records.append(Record(
            text=full_text,
            record_type=record_type,
            source=source,
            page=page,
            section=section,
            subsection=subsection,
            metadata=metadata,
        ))

    return records


def chunk_pdf(pdf_path: str) -> list[Record]:
    """
    Estrae record dal PDF.
    Ogni riga di tabella = 1 record.
    Ogni paragrafo narrativo significativo = 1 record.
    """
    all_records = []

    with pdfplumber.open(pdf_path) as pdf:
        for page_num, page in enumerate(pdf.pages, 1):
            # 1. Estrai struttura heading
            headings = extract_page_structure(page)

            # 2. Estrai tabelle
            tables = page.find_tables()
            table_bboxes = [t.bbox for t in tables]

            for table_obj in tables:
                table_data = table_obj.extract()
                if not table_data or len(table_data) < 2:
                    continue

                # Determina sezione basandosi sulla posizione della tabella
                table_top = table_obj.bbox[1]
                section, subsection = get_section_at_position(headings, table_top)

                records = table_rows_to_records(
                    table_data, section, subsection, page_num, pdf_path
                )
                all_records.extend(records)

            # 3. Estrai testo escludendo tabelle
            if table_bboxes:
                filtered_page = page
                for bbox in table_bboxes:
                    filtered_page = filtered_page.filter(
                        lambda obj, b=bbox: not (
                            obj.get("top", 0) >= b[1] and
                            obj.get("top", 0) <= b[3] and
                            obj.get("x0", 0) >= b[0] and
                            obj.get("x0", 0) <= b[2]
                        )
                    )
                text = filtered_page.extract_text(layout=False) or ""
            else:
                text = page.extract_text(layout=False) or ""

            # 4. Converti testo narrativo in record
            # Splitta per heading per avere il contesto giusto
            current_section = ""
            current_subsection = ""
            current_text = ""

            for line in text.split("\n"):
                # Check heading
                is_h = False
                for h in headings:
                    if line.strip() and line.strip() in h["text"]:
                        # Flush
                        if current_text.strip():
                            recs = narrative_to_records(
                                current_text, current_section, current_subsection,
                                page_num, pdf_path
                            )
                            all_records.extend(recs)
                            current_text = ""

                        if h["level"] == 1:
                            current_section = h["text"]
                            current_subsection = ""
                        else:
                            current_subsection = h["text"]
                        is_h = True
                        break

                if not is_h:
                    current_text += line + "\n"

            # Flush finale
            if current_text.strip():
                recs = narrative_to_records(
                    current_text, current_section, current_subsection,
                    page_num, pdf_path
                )
                all_records.extend(recs)

    return all_records


if __name__ == "__main__":
    records = chunk_pdf("test_k8s_doc.pdf")

    print(f"\n{'='*60}")
    print(f"Totale records: {len(records)}")
    print(f"{'='*60}\n")

    # Statistiche per tipo
    from collections import Counter
    types = Counter(r.record_type for r in records)
    print("Per tipo:")
    for t, count in types.most_common():
        print(f"  {t}: {count}")

    print(f"\n{'='*60}\n")

    # Mostra record per tipo
    for rtype in ["node_ip", "annotation", "kernel_param", "lesson_learned", "fact"]:
        recs = [r for r in records if r.record_type == rtype]
        if recs:
            print(f"\n--- {rtype.upper()} ({len(recs)} records) ---")
            for r in recs[:3]:  # mostra max 3 per tipo
                print(f"  [{r.page}] {r.text[:120]}")
                if r.metadata:
                    print(f"       meta: {json.dumps(r.metadata, ensure_ascii=False)[:100]}")
            if len(recs) > 3:
                print(f"  ... e altri {len(recs)-3}")
            print()
