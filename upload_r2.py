"""Sincronizacao automatizada de audios do Voklara/Fluentli para Cloudflare R2.

Mapeia as pastas locais para o layout esperado por services/AudioService.ts:
  - audios/en_*.mp3 (ou audios/en/*.mp3)          -> audios/en/<arquivo>.mp3
  - audios_poliglota/<lang>/<arquivo>.mp3          -> audios/<lang>/<arquivo>.mp3
  - audios_poliglota/palavras/<lang>/<arquivo>.mp3 -> audios/palavras/<lang>/<arquivo>.mp3

Configuracao via variaveis de ambiente (ou Fluentli_Automacao/.env):
  R2_ENDPOINT (ou R2_ACCOUNT_ID), R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET_NAME
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
import json
import os
import re
import threading
from dotenv import load_dotenv

try:
    import boto3
    from botocore.config import Config as BotoConfig
except ImportError:
    boto3 = None
    BotoConfig = None

DIRETORIO_BASE = os.path.dirname(os.path.abspath(__file__))
MANIFEST_PADRAO = os.path.join(DIRETORIO_BASE, '.r2_upload_manifest.json')
IDIOMAS_POLIGLOTA = ('ar', 'de', 'es', 'fr', 'it', 'ja', 'ru', 'zh')
IDIOMAS_SUPORTADOS = ('en', *IDIOMAS_POLIGLOTA, 'pt')
_RE_AUDIO_RAIZ = re.compile(r'^(en|pt)_(\d+)\.mp3$', re.IGNORECASE)


@dataclass(frozen=True)
class ItemUploadAudio:
    caminho_local: str
    chave_remota: str
    lang: str
    categoria: str
    tamanho: int
    mtime_ns: int


def carregar_configuracao_r2() -> dict[str, str]:
    load_dotenv(os.path.join(DIRETORIO_BASE, '.env'))
    load_dotenv()

    endpoint = os.getenv('R2_ENDPOINT', '').strip()
    account_id = os.getenv('R2_ACCOUNT_ID', '').strip()
    if not endpoint and account_id:
        endpoint = f'https://{account_id}.r2.cloudflarestorage.com'

    config = {
        'endpoint': endpoint,
        'access_key_id': os.getenv('R2_ACCESS_KEY_ID', '').strip(),
        'secret_access_key': os.getenv('R2_SECRET_ACCESS_KEY', '').strip(),
        'bucket': os.getenv('R2_BUCKET_NAME', '').strip(),
    }
    faltando = [chave for chave, valor in config.items() if not valor]
    if faltando:
        nomes_env = {
            'endpoint': 'R2_ENDPOINT (ou R2_ACCOUNT_ID)',
            'access_key_id': 'R2_ACCESS_KEY_ID',
            'secret_access_key': 'R2_SECRET_ACCESS_KEY',
            'bucket': 'R2_BUCKET_NAME',
        }
        faltantes_txt = ', '.join(nomes_env[k] for k in faltando)
        raise RuntimeError(
            f'Configuracao do Cloudflare R2 incompleta. Defina no .env: {faltantes_txt}'
        )
    return config


def coletar_arquivos_para_upload(
    diretorio_base: str = DIRETORIO_BASE,
    *,
    idiomas: set[str] | None = None,
    incluir_frases: bool = True,
    incluir_palavras: bool = True,
    incluir_pt: bool = False,
) -> list[ItemUploadAudio]:
    """Discover local phrase and isolated-word MP3 files mapped to R2 keys."""
    itens: list[ItemUploadAudio] = []
    chaves_vistas: set[str] = set()

    def adicionar_se_valido(
        caminho: str,
        chave_remota: str,
        lang: str,
        categoria: str,
    ) -> None:
        if idiomas is not None and lang not in idiomas:
            return
        if chave_remota in chaves_vistas:
            return
        try:
            st = os.stat(caminho)
        except OSError:
            return
        if st.st_size <= 0:
            return
        chaves_vistas.add(chave_remota)
        itens.append(
            ItemUploadAudio(
                caminho_local=caminho,
                chave_remota=chave_remota,
                lang=lang,
                categoria=categoria,
                tamanho=st.st_size,
                mtime_ns=st.st_mtime_ns,
            )
        )

    if incluir_frases:
        pasta_audios_raiz = os.path.join(diretorio_base, 'audios')
        if os.path.isdir(pasta_audios_raiz):
            # Prefere subpastas audios/<lang>/ se ja estiverem organizadas, depois arquivos planos en_*.mp3.
            for sub_lang in ('en', 'pt'):
                if sub_lang == 'pt' and not incluir_pt:
                    continue
                subpasta = os.path.join(pasta_audios_raiz, sub_lang)
                if os.path.isdir(subpasta):
                    for entrada in sorted(os.scandir(subpasta), key=lambda e: e.name):
                        if entrada.is_file() and entrada.name.lower().endswith('.mp3'):
                            adicionar_se_valido(
                                entrada.path,
                                f'audios/{sub_lang}/{entrada.name}',
                                sub_lang,
                                'frase',
                            )
            for entrada in sorted(os.scandir(pasta_audios_raiz), key=lambda e: e.name):
                if not entrada.is_file():
                    continue
                correspondencia = _RE_AUDIO_RAIZ.match(entrada.name)
                if not correspondencia:
                    continue
                lang = correspondencia.group(1).lower()
                if lang == 'pt' and not incluir_pt:
                    continue
                adicionar_se_valido(
                    entrada.path,
                    f'audios/{lang}/{entrada.name}',
                    lang,
                    'frase',
                )

        pasta_poliglota = os.path.join(diretorio_base, 'audios_poliglota')
        for lang in IDIOMAS_POLIGLOTA:
            pasta_lang = os.path.join(pasta_poliglota, lang)
            if not os.path.isdir(pasta_lang):
                continue
            for entrada in sorted(os.scandir(pasta_lang), key=lambda e: e.name):
                if entrada.is_file() and entrada.name.lower().endswith('.mp3'):
                    adicionar_se_valido(
                        entrada.path,
                        f'audios/{lang}/{entrada.name}',
                        lang,
                        'frase',
                    )

    if incluir_palavras:
        for base_palavras in (
            os.path.join(diretorio_base, 'audios_poliglota', 'palavras'),
            os.path.join(diretorio_base, 'audios', 'palavras'),
        ):
            if not os.path.isdir(base_palavras):
                continue
            for entrada_lang in sorted(os.scandir(base_palavras), key=lambda e: e.name):
                if not entrada_lang.is_dir():
                    continue
                lang = entrada_lang.name.lower()
                if lang == 'pt' and not incluir_pt:
                    continue
                if lang not in IDIOMAS_SUPORTADOS:
                    continue
                for entrada in sorted(os.scandir(entrada_lang.path), key=lambda e: e.name):
                    if entrada.is_file() and entrada.name.lower().endswith('.mp3'):
                        adicionar_se_valido(
                            entrada.path,
                            f'audios/palavras/{lang}/{entrada.name}',
                            lang,
                            'palavra',
                        )

    return itens


def carregar_manifesto(caminho_manifesto: str) -> dict[str, dict[str, int]]:
    if not os.path.isfile(caminho_manifesto):
        return {}
    with open(caminho_manifesto, 'r', encoding='utf-8') as f:
        dados = json.load(f)
    if not isinstance(dados, dict):
        return {}
    return dados


def salvar_manifesto(caminho_manifesto: str, manifesto: dict[str, dict[str, int]]) -> None:
    pasta = os.path.dirname(os.path.abspath(caminho_manifesto))
    if pasta:
        os.makedirs(pasta, exist_ok=True)
    tmp = f'{caminho_manifesto}.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(manifesto, f, ensure_ascii=False, indent=2)
    os.replace(tmp, caminho_manifesto)


def listar_chaves_remotas_r2(cliente_s3, bucket: str, prefixo: str = 'audios/') -> dict[str, int]:
    remotos: dict[str, int] = {}
    paginator = cliente_s3.get_paginator('list_objects_v2')
    for pagina in paginator.paginate(Bucket=bucket, Prefix=prefixo):
        for obj in pagina.get('Contents', []):
            remotos[obj['Key']] = int(obj.get('Size', 0))
    return remotos


def criar_cliente_r2(config: dict[str, str]):
    if boto3 is None:
        raise RuntimeError(
            'Dependencia "boto3" nao instalada nesta venv. '
            'Instale com: pip install boto3'
        )
    return boto3.client(
        's3',
        endpoint_url=config['endpoint'],
        aws_access_key_id=config['access_key_id'],
        aws_secret_access_key=config['secret_access_key'],
        region_name='auto',
        config=BotoConfig(
            max_pool_connections=64,
            retries={'max_attempts': 5, 'mode': 'standard'},
        ),
    )


def executar_upload_r2(
    *,
    diretorio_base: str = DIRETORIO_BASE,
    caminho_manifesto: str = MANIFEST_PADRAO,
    idiomas: set[str] | None = None,
    incluir_frases: bool = True,
    incluir_palavras: bool = True,
    incluir_pt: bool = False,
    dry_run: bool = False,
    forcar: bool = False,
    verificar_remoto: bool = False,
    workers: int = 16,
    cliente_s3=None,
    config_r2: dict[str, str] | None = None,
) -> dict[str, int]:
    itens = coletar_arquivos_para_upload(
        diretorio_base,
        idiomas=idiomas,
        incluir_frases=incluir_frases,
        incluir_palavras=incluir_palavras,
        incluir_pt=incluir_pt,
    )
    manifesto = {} if forcar else carregar_manifesto(caminho_manifesto)

    pendentes: list[ItemUploadAudio] = []
    pulados_manifesto = 0
    for item in itens:
        registro = manifesto.get(item.chave_remota)
        if (
            not forcar
            and isinstance(registro, dict)
            and registro.get('size') == item.tamanho
            and registro.get('mtime_ns') == item.mtime_ns
        ):
            pulados_manifesto += 1
            continue
        pendentes.append(item)

    resumo = {
        'total_descobertos': len(itens),
        'pulados_manifesto': pulados_manifesto,
        'pulados_remoto': 0,
        'enviados': 0,
        'falhas': 0,
    }

    if dry_run:
        por_categoria: dict[str, int] = {}
        por_idioma: dict[str, int] = {}
        for item in pendentes:
            por_categoria[item.categoria] = por_categoria.get(item.categoria, 0) + 1
            por_idioma[item.lang] = por_idioma.get(item.lang, 0) + 1
        print(
            f'[DRY-RUN] Descobertos: {len(itens)} MP3s | '
            f'Ja no manifesto: {pulados_manifesto} | '
            f'Pendentes de envio: {len(pendentes)}'
        )
        if pendentes:
            print(f'[DRY-RUN] Por categoria: {por_categoria}')
            print(f'[DRY-RUN] Por idioma: {dict(sorted(por_idioma.items()))}')
            print('[DRY-RUN] Exemplos de chaves R2:')
            for item in pendentes[:5]:
                print(f'  - {item.caminho_local} -> {item.chave_remota}')
        return resumo

    if not pendentes:
        print(
            f'[i] Todos os {len(itens)} arquivos descobertos ja constam no manifesto local.'
        )
        return resumo

    cfg = config_r2 or carregar_configuracao_r2()
    s3 = cliente_s3 or criar_cliente_r2(cfg)
    bucket = cfg['bucket']

    if verificar_remoto:
        print('[i] Listando objetos existentes no bucket R2 para pular ja enviados...')
        remotos = listar_chaves_remotas_r2(s3, bucket, prefixo='audios/')
        novos_pendentes = []
        for item in pendentes:
            if remotos.get(item.chave_remota) == item.tamanho:
                manifesto[item.chave_remota] = {
                    'size': item.tamanho,
                    'mtime_ns': item.mtime_ns,
                }
                resumo['pulados_remoto'] += 1
            else:
                novos_pendentes.append(item)
        pendentes = novos_pendentes
        salvar_manifesto(caminho_manifesto, manifesto)

    if not pendentes:
        print('[i] Nenhum upload pendente apos reconciliacao com o bucket R2.')
        return resumo

    lock = threading.Lock()
    erros: list[str] = []

    def enviar_um(item: ItemUploadAudio) -> tuple[ItemUploadAudio, str | None]:
        try:
            s3.upload_file(
                item.caminho_local,
                bucket,
                item.chave_remota,
                ExtraArgs={
                    'ContentType': 'audio/mpeg',
                    'CacheControl': 'public, max-age=31536000, immutable',
                },
            )
            return item, None
        except Exception as exc:
            return item, f'{item.chave_remota}: {type(exc).__name__}: {exc}'

    print(
        f'[*] Enviando {len(pendentes)} audios para s3://{bucket}/ '
        f'com {workers} workers...'
    )
    completados_desde_save = 0
    try:
        with ThreadPoolExecutor(max_workers=max(1, workers)) as executor:
            futuros = [executor.submit(enviar_um, item) for item in pendentes]
            for futuro in as_completed(futuros):
                item, erro = futuro.result()
                if erro:
                    resumo['falhas'] += 1
                    erros.append(erro)
                    continue
                resumo['enviados'] += 1
                with lock:
                    manifesto[item.chave_remota] = {
                        'size': item.tamanho,
                        'mtime_ns': item.mtime_ns,
                    }
                    completados_desde_save += 1
                    if completados_desde_save >= 250:
                        salvar_manifesto(caminho_manifesto, manifesto)
                        completados_desde_save = 0
                        print(
                            f"    [progresso] {resumo['enviados']}/{len(pendentes)} enviados..."
                        )
    finally:
        salvar_manifesto(caminho_manifesto, manifesto)

    print(
        f"[i] Upload finalizado: enviados={resumo['enviados']}, "
        f"pulados_manifesto={resumo['pulados_manifesto']}, "
        f"pulados_remoto={resumo['pulados_remoto']}, falhas={resumo['falhas']}."
    )
    if erros:
        amostra = '\n'.join(erros[:10])
        raise RuntimeError(
            f"Falharam {len(erros)} uploads para o R2. Primeiros erros:\n{amostra}"
        )
    return resumo


def _normalizar_idiomas_arg(idiomas_csv: str | None) -> set[str] | None:
    if not idiomas_csv:
        return None
    selecionados = {token.strip().lower() for token in idiomas_csv.split(',') if token.strip()}
    invalidos = selecionados - set(IDIOMAS_SUPORTADOS)
    if invalidos:
        raise ValueError(
            f'Idioma(s) desconhecido(s) em --idiomas: {", ".join(sorted(invalidos))}'
        )
    return selecionados


if __name__ == '__main__':
    parser = argparse.ArgumentParser(
        description='Sincroniza MP3s de Fluentli_Automacao para o bucket Cloudflare R2.'
    )
    parser.add_argument(
        '--dry-run',
        action='store_true',
        help='Simula e lista os caminhos/chaves R2 sem realizar envios.',
    )
    parser.add_argument(
        '--idiomas',
        type=str,
        help='Lista separada por virgula dos idiomas a sincronizar (ex: en,ar,zh,ja,ru).',
    )
    parser.add_argument(
        '--apenas-frases',
        action='store_true',
        help='Sincroniza apenas audios de frases.',
    )
    parser.add_argument(
        '--apenas-palavras',
        action='store_true',
        help='Sincroniza apenas audios de palavras soltas.',
    )
    parser.add_argument(
        '--incluir-pt',
        action='store_true',
        help='Inclui tambem audios pt_*.mp3 (nao utilizados pelo player de estudo do Voklara).',
    )
    parser.add_argument(
        '--forcar',
        action='store_true',
        help='Ignora o manifesto local e reenvia os arquivos selecionados.',
    )
    parser.add_argument(
        '--verificar-remoto',
        action='store_true',
        help='Lista os objetos do bucket antes de enviar para pular chaves ja existentes.',
    )
    parser.add_argument(
        '--workers',
        type=int,
        default=16,
        help='Numero de uploads simultaneos (padrao: 16).',
    )
    args = parser.parse_args()
    if args.apenas_frases and args.apenas_palavras:
        parser.error('Nao combine --apenas-frases e --apenas-palavras.')

    executar_upload_r2(
        idiomas=_normalizar_idiomas_arg(args.idiomas),
        incluir_frases=not args.apenas_palavras,
        incluir_palavras=not args.apenas_frases,
        incluir_pt=args.incluir_pt,
        dry_run=args.dry_run,
        forcar=args.forcar,
        verificar_remoto=args.verificar_remoto,
        workers=args.workers,
    )
