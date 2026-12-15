"""Audit theme coverage, everyday/professional domains, and slang risks across anki_principal_v2.tsv."""

from __future__ import annotations

import argparse
import json
import re
from collections import defaultdict
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DEFAULT_TSV = BASE_DIR / "anki_principal_v2.tsv"

# Macro-domains used to measure practical fluency coverage (everyday life + professions + academic/C2)
DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "Cotidiano, Casa & Rotina": (
        "casa", "residência", "apartamento", "cozinha", "rotina", "manhã", "limpeza",
        "compras", "supermercado", "mercado", "restaurante", "café", "comida", "culinária",
        "roupa", "moda", "clima", "tempo", "família", "vizinh", "móveis", "interior",
        "domingo", "lazer", "academia", "esporte", "pet", "animal", "jardim", "lavanderia",
    ),
    "Trabalho, Carreira & Profissões": (
        "trabalho", "escritório", "reunião", "emprego", "entrevista", "carreira", "chefe",
        "empresa", "rh", "projeto", "equipe", "cliente", "vendas", "marketing", "contrato",
        "salário", "profiss", "médic", "enferm", "advog", "engenheir", "programador",
        "mecânic", "professor", "garçom", "chef", "cozinheir", "arquiteto", "designer",
        "juiz", "polic", "bombeiro", "pintor", "eletricista", "encanador", "carpinteir",
    ),
    "Saúde, Bem-Estar & Emergências": (
        "saúde", "hospital", "médic", "clínica", "farmácia", "remédio", "emergência",
        "acidente", "dor", "dentista", "psicolog", "terapia", "exame", "cirurgia",
        "doença", "consulta", "sintoma", "ambulância", "socorro", "sono", "nutrição",
    ),
    "Viagens, Transporte, Cidade & Imigração": (
        "viagem", "aeroporto", "voo", "hotel", "passaporte", "imigração", "alfândega",
        "táxi", "ônibus", "metrô", "trem", "carro", "trânsito", "direção", "rua",
        "turismo", "reserva", "bagagem", "fronteira", "visto", "mudança",
    ),
    "Finanças, Bancos, Direito & Burocracia": (
        "banco", "dinheiro", "conta", "cartão", "empréstimo", "investimento", "imposto",
        "aluguel", "hipoteca", "seguro", "orçamento", "economia", "finanç", "tribunal",
        "lei", "processo", "justiça", "contrato", "documento", "burocracia", "cidadania",
    ),
    "Tecnologia, Programação & IA": (
        "tecnologia", "computador", "internet", "software", "código", "programa", "rede",
        "servidor", "banco de dados", "segurança", "privacidade", "celular", "aplicativo",
        "ia", "inteligência artificial", "nuvem", "hardware", "sistema", "bug",
    ),
    "Social, Emoções, Vida Noturna & Relacionamentos": (
        "amigo", "encontro", "namoro", "casamento", "divórcio", "festa", "bar", "balada",
        "noite", "humor", "emoç", "sentimento", "conflito", "desculpa", "cumprimento",
        "opinião", "conversa", "wingman", "relacionamento", "convite",
    ),
    "Educação, Ciência, Filosofia & Debates (C1/C2)": (
        "escola", "universidade", "mestrado", "estudo", "pesquisa", "ciência", "biologia",
        "física", "história", "política", "arte", "filosofia", "ética", "debate",
        "argument", "literatura", "astronomia", "meio ambiente", "sustentabilidade",
    ),
}

# Everyday & professional checklist to verify real-world student readiness across all 608 blocks
ESSENTIAL_LIFE_TOPICS: dict[str, tuple[str, ...]] = {
    "Supermercado & Hortifrúti": ("supermarket", "grocery", "aisle", "receipt", "cashier", "checkout"),
    "Banco, Impostos & Aluguel": ("bank", "mortgage", "lease", "landlord", "deposit", "tax", "invoice"),
    "Saúde, Farmácia & Dentista": ("pharmacy", "prescription", "symptoms", "appointment", "dentist", "clinic"),
    "Aeroporto, Alfândega & Hotel": ("boarding", "customs", "passport", "baggage", "reservation", "check-in"),
    "Manutenção Doméstica (Encanador/Eletricista)": ("plumber", "electrician", "leak", "fuse", "pipe", "repair"),
    "Mecânico & Transporte Diário": ("mechanic", "brake", "tire", "engine", "traffic", "subway", "commute"),
    "Entrevista de Emprego & Reunião": ("interview", "resume", "deadline", "meeting", "salary", "promotion"),
    "Tecnologia & Trabalho Remoto": ("software", "server", "database", "password", "update", "bandwidth"),
    "Jurídico, Polícia & Seguros": ("lawyer", "attorney", "contract", "insurance", "deductible", "claim", "police"),
    "Atendimento em Restaurante/Café": ("waiter", "menu", "bill", "tip", "allergic", "reservation", "coffee"),
    "Academia & Esportes": ("workout", "gym", "muscle", "coach", "marathon", "stretch"),
    "Escola, Faculdade & Mestrado": ("tuition", "scholarship", "thesis", "professor", "semester", "degree"),
}

SLANG_AND_CONTRACTED_PATTERNS = re.compile(
    r"\b(wanna|gonna|gotta|kinda|sorta|ain't|y'all|bro|dude|wingman|vibe|chill out|"
    r"hang out|hook up|freak out|screw up|pissed|bummer|sketchy|legit|noob)\b",
    re.IGNORECASE,
)


def parse_tsv(tsv_path: Path) -> tuple[dict[int, dict], list[str]]:
    """Parse all 608 blocks and 6,080 cards from anki_principal_v2.tsv."""
    blocks: dict[int, dict] = {}
    malformed: list[str] = []
    for line_no, raw in enumerate(tsv_path.read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip():
            continue
        cols = raw.split("\t")
        if len(cols) < 9:
            malformed.append(f"L{line_no}: cols={len(cols)}")
            continue
        try:
            card_id = int(cols[0].strip())
        except ValueError:
            malformed.append(f"L{line_no}: invalid id {cols[0]!r}")
            continue
        tema_raw = cols[1].strip()
        m_blk = re.search(r"Bloco\s+(\d+)\s+[–-]\s+Tema:\s*(.+)$", tema_raw)
        block_num = int(m_blk.group(1)) if m_blk else ((card_id - 1) // 10 + 1)
        topic_name = m_blk.group(2).strip() if m_blk else tema_raw

        blk = blocks.setdefault(
            block_num,
            {
                "block": block_num,
                "tema_full": tema_raw,
                "topic": topic_name,
                "cards": [],
            },
        )
        blk["cards"].append(
            {
                "id": card_id,
                "word": cols[2].strip(),
                "word_pt": cols[3].strip(),
                "sentence_en": cols[4].strip(),
                "sentence_pt": cols[6].strip(),
                "ipa": cols[8].strip(),
            }
        )
    return blocks, malformed


def classify_block(topic: str, cards: list[dict]) -> list[str]:
    """Match a block to one or more macro-domains based on topic name + card content."""
    blob = (topic + " " + " ".join(f"{c['word']} {c['word_pt']}" for c in cards)).casefold()
    matched = []
    for domain, kws in DOMAIN_KEYWORDS.items():
        for kw in kws:
            if len(kw) <= 3:
                if re.search(rf"(?<![a-zà-ú]){re.escape(kw)}(?![a-zà-ú])", blob):
                    matched.append(domain)
                    break
            elif kw in blob:
                matched.append(domain)
                break
    return matched or ["Outros / Vocabulário & Expressões Gerais"]


def audit_tsv(tsv_path: Path) -> dict:
    """Compute complete statistical, thematic, proficiency, and slang analysis."""
    blocks, malformed = parse_tsv(tsv_path)
    total_cards = sum(len(b["cards"]) for b in blocks.values())

    domain_blocks: dict[str, list[dict]] = defaultdict(list)
    slang_hits: list[dict] = []
    ish_word_blocks: list[int] = []
    topic_counts: dict[str, int] = defaultdict(int)

    all_text_lower: list[tuple[int, str, str]] = []

    for blk_num in sorted(blocks):
        b = blocks[blk_num]
        topic_counts[b["topic"]] += 1
        domains = classify_block(b["topic"], b["cards"])
        for d in domains:
            domain_blocks[d].append({"block": blk_num, "topic": b["topic"]})

        ish_cnt = sum(1 for c in b["cards"] if c["word"].casefold().endswith("ish"))
        if ish_cnt >= 4:
            ish_word_blocks.append(blk_num)

        for c in b["cards"]:
            en_sent = c["sentence_en"]
            all_text_lower.append((blk_num, c["id"], f"{c['word']} {en_sent}".casefold()))
            matches = SLANG_AND_CONTRACTED_PATTERNS.findall(en_sent)
            if matches:
                slang_hits.append(
                    {
                        "id": c["id"],
                        "block": blk_num,
                        "topic": b["topic"],
                        "terms": sorted({m.lower() for m in matches}),
                        "sentence_en": en_sent,
                    }
                )

    essential_coverage = {}
    for label, kws in ESSENTIAL_LIFE_TOPICS.items():
        hit_cards = 0
        hit_blocks = set()
        for blk_num, _cid, txt in all_text_lower:
            if any(re.search(rf"\b{re.escape(kw)}\b", txt) for kw in kws):
                hit_cards += 1
                hit_blocks.add(blk_num)
        essential_coverage[label] = {
            "cards": hit_cards,
            "blocks": len(hit_blocks),
            "sample_blocks": sorted(hit_blocks)[:10],
        }

    # Check block size consistency and sample themes across levels (early / mid / late C1-C2)
    incomplete_blocks = [n for n, b in blocks.items() if len(b["cards"]) != 10]
    stage_samples = {
        "Inicial (Blocos 1–100 | A1–B1)": [
            f"B{n}: {blocks[n]['topic']}" for n in range(1, 101, 12) if n in blocks
        ],
        "Intermediário (Blocos 101–300 | B1–B2)": [
            f"B{n}: {blocks[n]['topic']}" for n in range(105, 301, 22) if n in blocks
        ],
        "Avançado / C1–C2 (Blocos 301–608)": [
            f"B{n}: {blocks[n]['topic']}" for n in range(310, 609, 25) if n in blocks
        ],
    }

    return {
        "tsv_path": str(tsv_path),
        "total_blocks": len(blocks),
        "total_cards": total_cards,
        "unique_topics": len(topic_counts),
        "malformed_lines": malformed,
        "incomplete_blocks": incomplete_blocks,
        "domain_counts": {d: len(lst) for d, lst in sorted(domain_blocks.items(), key=lambda x: -len(x[1]))},
        "essential_coverage": essential_coverage,
        "slang_hits_count": len(slang_hits),
        "slang_hits_sample": slang_hits[:25],
        "ish_heavy_blocks": ish_word_blocks,
        "stage_samples": stage_samples,
        "last_20_blocks": [
            f"B{n}: {blocks[n]['topic']}" for n in sorted(blocks)[-20:]
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Audita cobertura de temas e gírias no anki_principal_v2.tsv.")
    parser.add_argument("--tsv", type=Path, default=DEFAULT_TSV)
    parser.add_argument("--json-out", type=Path, default=None)
    args = parser.parse_args()

    res = audit_tsv(args.tsv)
    print("=== AUDITORIA ANKI_PRINCIPAL_V2.TSV ===")
    print(f"Total blocos: {res['total_blocks']} | Total cards: {res['total_cards']} | Temas únicos: {res['unique_topics']}")
    print(f"Linhas malformadas: {len(res['malformed_lines'])} | Blocos != 10 cards: {res['incomplete_blocks']}")
    print("\n--- Cobertura por Macro-Domínio (blocos podem aparecer em >1 área) ---")
    for dom, cnt in res["domain_counts"].items():
        print(f"  {dom}: {cnt} blocos")
    print("\n--- Cobertura de Situações Reais (Cotidiano + Profissões) ---")
    for topic, info in res["essential_coverage"].items():
        print(f"  {topic}: {info['cards']} frases em {info['blocks']} blocos (ex.: {info['sample_blocks'][:5]})")
    print(f"\n--- Expressões Informais / Gírias Encontradas: {res['slang_hits_count']} frases ---")
    print("  Blocos com >=4 palavras terminadas em '-ish':", res["ish_heavy_blocks"])
    print("  Primeiros exemplos:", [(x['id'], x['terms']) for x in res["slang_hits_sample"][:10]])
    print("\n--- Últimos 20 Blocos (Faixa Final C2) ---")
    for b in res["last_20_blocks"]:
        print(" ", b)

    if args.json_out:
        args.json_out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"\nJSON salvo em: {args.json_out}")


if __name__ == "__main__":
    main()
