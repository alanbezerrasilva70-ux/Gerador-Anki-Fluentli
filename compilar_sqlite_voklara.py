"""Compile clean TSV + cache_traducoes.json into normalized assets/voklara_content.sqlite."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import os
import re
import sqlite3
import sys

DIRETORIO_BASE = os.path.dirname(os.path.abspath(__file__))
if DIRETORIO_BASE not in sys.path:
    sys.path.insert(0, DIRETORIO_BASE)

import gerador_muti as g

RAIZ_PROJETO = os.path.dirname(DIRETORIO_BASE)
TSV_PADRAO = os.path.join(DIRETORIO_BASE, 'anki_principal_v2.tsv')
CACHE_PADRAO = os.path.join(DIRETORIO_BASE, 'cache_traducoes.json')
SAIDA_SQLITE_PADRAO = os.path.join(RAIZ_PROJETO, 'assets', 'voklara_content.sqlite')
CONTENT_VERSION = '2'
SCHEMA_VERSION = '1'

_RE_AUDIO_HASH = re.compile(r'^([a-z]{2}_(?:\d+|palavra_\d+))-[a-f0-9]{40}(\.[^.]+)$', re.I)

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS app_meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS voklara_blocks (
    block_id INTEGER PRIMARY KEY,
    tema TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS voklara_cards (
    id TEXT PRIMARY KEY,
    stable_content_id TEXT NOT NULL UNIQUE,
    language_code TEXT NOT NULL,
    block_id INTEGER NOT NULL,
    source_number INTEGER NOT NULL,
    card_order INTEGER NOT NULL,
    tema TEXT NOT NULL,
    palavra_foco TEXT NOT NULL,
    palavra_foco_pt TEXT NOT NULL,
    frase_alvo TEXT NOT NULL,
    frase_ingles TEXT NOT NULL,
    traducao_base TEXT NOT NULL,
    transliteracao TEXT NOT NULL DEFAULT '',
    romanizacao_palavra TEXT NOT NULL DEFAULT '',
    romanizacao_frase TEXT NOT NULL DEFAULT '',
    audio_filename TEXT NOT NULL,
    audio_palavra_filename TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_voklara_cards_lang_source
    ON voklara_cards(language_code, source_number);

CREATE INDEX IF NOT EXISTS idx_voklara_cards_lang_block
    ON voklara_cards(language_code, block_id, card_order);

CREATE TABLE IF NOT EXISTS user_schedule (
    card_id TEXT PRIMARY KEY,
    next_review TEXT
);

CREATE TABLE IF NOT EXISTS user_new_card_introductions (
    card_id TEXT PRIMARY KEY,
    language_code TEXT NOT NULL,
    introduced_on TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_review_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    card_id TEXT NOT NULL,
    language_code TEXT NOT NULL,
    rating TEXT NOT NULL,
    reviewed_at TEXT NOT NULL,
    next_review TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS user_beginner_card_progress (
    language_code TEXT NOT NULL,
    card_id TEXT NOT NULL,
    lesson_id TEXT NOT NULL,
    sentence_order_completed INTEGER NOT NULL DEFAULT 0,
    listening_completed INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (language_code, card_id)
);

CREATE TABLE IF NOT EXISTS user_beginner_attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    language_code TEXT NOT NULL,
    card_id TEXT NOT NULL,
    lesson_id TEXT NOT NULL,
    activity_type TEXT NOT NULL,
    is_correct INTEGER NOT NULL,
    attempted_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_user_review_history_language_time
    ON user_review_history(language_code, reviewed_at);

CREATE INDEX IF NOT EXISTS idx_user_introductions_language_day
    ON user_new_card_introductions(language_code, introduced_on);

CREATE INDEX IF NOT EXISTS idx_user_beginner_attempts_language_time
    ON user_beginner_attempts(language_code, attempted_at);
"""


def normalizar_nome_audio(nome: str) -> str:
    return _RE_AUDIO_HASH.sub(r'\1\2', (nome or '').strip())


def _coletar_mp3s_validos(pasta: str) -> set[str]:
    if not os.path.isdir(pasta):
        return set()
    encontrados: set[str] = set()
    with os.scandir(pasta) as entradas:
        for entrada in entradas:
            if entrada.is_file() and entrada.name.lower().endswith('.mp3'):
                if entrada.stat().st_size > 0:
                    encontrados.add(entrada.name)
    return encontrados


def _indice_audios_frases(diretorio_base: str) -> dict[str, set[str]]:
    indice: dict[str, set[str]] = {
        'en': _coletar_mp3s_validos(os.path.join(diretorio_base, 'audios')),
    }
    for lang in g.IDIOMAS_CONFIG:
        indice[lang] = _coletar_mp3s_validos(
            os.path.join(diretorio_base, 'audios_poliglota', lang)
        )
    return indice


def _indice_audios_palavras(diretorio_base: str) -> dict[str, set[str]]:
    return {
        lang: _coletar_mp3s_validos(
            os.path.join(diretorio_base, 'audios_poliglota', 'palavras', lang)
        )
        for lang in g.IDIOMAS_CONFIG
    }


def compilar_sqlite_voklara(
    *,
    caminho_tsv: str = TSV_PADRAO,
    caminho_cache: str = CACHE_PADRAO,
    caminho_saida: str = SAIDA_SQLITE_PADRAO,
    diretorio_audios: str = DIRETORIO_BASE,
    ate_id: int | None = None,
    somente_com_audio: bool = True,
    content_version: str = CONTENT_VERSION,
) -> dict[str, object]:
    with open(caminho_tsv, 'r', encoding='utf-8') as f:
        linhas_tsv = f.readlines()
    registros = g.validar_base_anki(linhas_tsv)
    ipa_por_id = {}
    for linha in linhas_tsv:
        partes = g.extrair_partes_linha(linha)
        if len(partes) >= 9 and partes[0].isdigit():
            ipa_por_id[int(partes[0])] = partes[8].strip()

    import json
    with open(caminho_cache, 'r', encoding='utf-8') as f:
        cache = json.load(f)

    if ate_id is not None:
        registros = [r for r in registros if r['ID'] <= ate_id]

    blocos: dict[int, str] = {}
    linhas_cards: list[tuple] = []
    contagens_por_idioma: dict[str, int] = {'en': 0}
    for lang in g.IDIOMAS_CONFIG:
        contagens_por_idioma[lang] = 0
    audios_frases = _indice_audios_frases(diretorio_audios) if somente_com_audio else {}
    audios_palavras = _indice_audios_palavras(diretorio_audios)

    for reg in registros:
        numero = int(reg['ID'])
        block_id = (numero - 1) // 10 + 1
        card_order = (numero - 1) % 10 + 1
        tema = reg['Tema'].strip()
        blocos.setdefault(block_id, tema)

        # 1. Inglês (en)
        audio_en = f'en_{numero}.mp3'
        if not somente_com_audio or audio_en in audios_frases.get('en', set()):
            linhas_cards.append((
                audio_en,
                f'en:{numero}',
                'en',
                block_id,
                numero,
                card_order,
                tema,
                reg['Palavra_EN'].strip(),
                reg['Palavra_PT'].strip(),
                reg['Frase_EN'].strip(),
                reg['Frase_EN'].strip(),
                reg['Frase_PT'].strip(),
                ipa_por_id.get(numero, ''),
                '',
                '',
                audio_en,
                '',
            ))
            contagens_por_idioma['en'] += 1

        # 2. Os 8 idiomas poliglotas
        for lang, cfg in g.IDIOMAS_CONFIG.items():
            ck = cfg.get('cache_key', lang)
            chave_frase = f"{numero}_{reg['Frase_EN']}_{ck}"
            chave_palavra = g.chave_cache_palavra(numero, reg['Palavra_EN'], ck)
            frase_alvo = cache.get(chave_frase, '')
            palavra_alvo = cache.get(chave_palavra, '')
            if not (g.valor_cache_traducao_valido(frase_alvo) and g.valor_cache_traducao_valido(palavra_alvo)):
                continue

            audio_lang = f'{lang}_{numero}.mp3'
            if somente_com_audio and audio_lang not in audios_frases.get(lang, set()):
                continue

            translit_frase = ''
            rom_palavra = ''
            rom_frase = ''
            if lang in g.IDIOMAS_COM_FONETICA:
                translit_frase = cache.get(f'translit_{chave_frase}', '') or ''
                rom_palavra = cache.get(f'romanizacao_{chave_palavra}', '')
                rom_frase = cache.get(f'romanizacao_{chave_frase}', '')
                if not rom_frase.strip():
                    continue

            audio_palavra = (
                f'{lang}_palavra_{numero}.mp3'
                if f'{lang}_palavra_{numero}.mp3' in audios_palavras.get(lang, set())
                else ''
            )
            linhas_cards.append((
                audio_lang,
                f'{lang}:{numero}',
                lang,
                block_id,
                numero,
                card_order,
                tema,
                palavra_alvo.strip(),
                reg['Palavra_PT'].strip(),
                frase_alvo.strip(),
                reg['Frase_EN'].strip(),
                reg['Frase_PT'].strip(),
                translit_frase.strip(),
                rom_palavra.strip(),
                rom_frase.strip(),
                audio_lang,
                audio_palavra,
            ))
            contagens_por_idioma[lang] += 1

    os.makedirs(os.path.dirname(os.path.abspath(caminho_saida)), exist_ok=True)
    caminho_tmp = caminho_saida + '.tmp'
    if os.path.exists(caminho_tmp):
        os.remove(caminho_tmp)

    conn = sqlite3.connect(caminho_tmp)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.executemany(
            'INSERT INTO voklara_blocks (block_id, tema) VALUES (?, ?)',
            sorted(blocos.items()),
        )
        conn.executemany(
            """
            INSERT INTO voklara_cards (
                id, stable_content_id, language_code, block_id, source_number,
                card_order, tema, palavra_foco, palavra_foco_pt, frase_alvo,
                frase_ingles, traducao_base, transliteracao,
                romanizacao_palavra, romanizacao_frase, audio_filename,
                audio_palavra_filename
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            linhas_cards,
        )
        agora_iso = datetime.now(timezone.utc).isoformat()
        conn.executemany(
            'INSERT INTO app_meta (key, value) VALUES (?, ?)',
            [
                ('schema_version', SCHEMA_VERSION),
                ('content_version', str(content_version)),
                ('built_at', agora_iso),
            ],
        )
        conn.commit()
        integridade = conn.execute('PRAGMA integrity_check').fetchone()[0]
        if integridade != 'ok':
            raise RuntimeError(f'Falha na integridade do SQLite gerado: {integridade}')
        conn.execute('VACUUM')
    finally:
        conn.close()

    os.replace(caminho_tmp, caminho_saida)
    tamanho_bytes = os.path.getsize(caminho_saida)
    return {
        'saida': caminho_saida,
        'tamanho_bytes': tamanho_bytes,
        'total_blocos': len(blocos),
        'total_cards': len(linhas_cards),
        'por_idioma': contagens_por_idioma,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(
        description='Compila TSV + cache_traducoes.json no banco SQLite normalizado do Voklara.'
    )
    parser.add_argument('--tsv', default=TSV_PADRAO)
    parser.add_argument('--cache', default=CACHE_PADRAO)
    parser.add_argument('--saida', default=SAIDA_SQLITE_PADRAO)
    parser.add_argument('--ate-id', type=int, default=None)
    parser.add_argument(
        '--incluir-sem-audio',
        action='store_true',
        help='Inclui tambem cards ja traduzidos mesmo sem MP3 local.',
    )
    args = parser.parse_args()

    resumo = compilar_sqlite_voklara(
        caminho_tsv=args.tsv,
        caminho_cache=args.cache,
        caminho_saida=args.saida,
        ate_id=args.ate_id,
        somente_com_audio=not args.incluir_sem_audio,
    )
    print(
        f"[SQLITE] Gerado {resumo['saida']} ({resumo['tamanho_bytes']} bytes): "
        f"{resumo['total_blocos']} blocos, {resumo['total_cards']} cards -> {resumo['por_idioma']}"
    )
