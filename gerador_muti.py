import argparse
import asyncio
import hashlib
import json
import os
import random
import re
import shutil
import time
import unicodedata
import zipfile
import genanki
import edge_tts
from deep_translator import GoogleTranslator
import openai
from openai import OpenAI
from pydantic import BaseModel
from dotenv import load_dotenv
from transliterate import translit as transliterate_text

# Força o Python a procurar e carregar o arquivo .env da pasta do script
DIRETORIO_SCRIPT = os.path.dirname(os.path.abspath(__file__))
load_dotenv(os.path.join(DIRETORIO_SCRIPT, '.env'))
load_dotenv()

# Provedor de IA configurável via .env (prioriza Gemini se GEMINI_API_KEY ativa, ou NanoGPT/Custom)
_GEMINI_API_KEY = (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY") or "").strip()
_NANOGPT_API_KEY = (os.getenv("NANOGPT_API_KEY") or "").strip()
_OPENAI_API_KEY = (os.getenv("OPENAI_API_KEY") or "").strip()
_CUSTOM_BASE_URL = (os.getenv("OPENAI_BASE_URL") or "").strip()
_PROVEDOR_FORCADO = os.getenv("PROVEDOR_IA", "").strip().casefold()


def _resolver_config_provedor() -> tuple[str, str, str, str, float]:
    """Resolve provider name, API key, base_url, default model, and inter-batch delay."""
    if _PROVEDOR_FORCADO == 'nanogpt' or (
        _PROVEDOR_FORCADO == '' and _NANOGPT_API_KEY and not _GEMINI_API_KEY
    ):
        return (
            'nanogpt',
            _NANOGPT_API_KEY,
            os.getenv("NANOGPT_BASE_URL", "https://nano-gpt.com/api/v1").strip(),
            os.getenv(
                "NANOGPT_MODEL",
                os.getenv("GEMINI_MODEL", "openai/gpt-5-mini"),
            ).strip(),
            float(os.getenv("PAUSA_LOTE_SEGUNDOS", "0.5")),
        )
    if _PROVEDOR_FORCADO == 'openai_compatible' or (
        _PROVEDOR_FORCADO == '' and _CUSTOM_BASE_URL and _OPENAI_API_KEY and not _GEMINI_API_KEY
    ):
        return (
            'openai_compatible',
            _OPENAI_API_KEY,
            _CUSTOM_BASE_URL,
            os.getenv(
                "OPENAI_MODEL",
                os.getenv("GEMINI_MODEL", "openai/gpt-5-mini"),
            ).strip(),
            float(os.getenv("PAUSA_LOTE_SEGUNDOS", "0.5")),
        )
    return (
        'gemini',
        _GEMINI_API_KEY,
        "https://generativelanguage.googleapis.com/v1beta/openai/",
        os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip(),
        float(os.getenv("PAUSA_LOTE_SEGUNDOS", "5")),
    )


PROVEDOR_IA, _API_KEY_ATIVA, _BASE_URL_ATIVA, modelo_ia, PAUSA_ENTRE_LOTES_SEGUNDOS = (
    _resolver_config_provedor()
)
client = (
    OpenAI(
        api_key=_API_KEY_ATIVA,
        base_url=_BASE_URL_ATIVA,
        timeout=120.0,
    )
    if _API_KEY_ATIVA
    else None
)

MODELOS_HIBRIDOS_NANOGPT = {
    'ar': os.getenv("NANOGPT_MODEL_AR", "gemini-2.5-flash-lite").strip(),
    'ja': os.getenv("NANOGPT_MODEL_JA", "google/gemini-3-flash-preview").strip(),
    'fr': os.getenv("NANOGPT_MODEL_FR", "openai/gpt-4o-mini").strip(),
    'es': os.getenv("NANOGPT_MODEL_ES", "openai/gpt-4o-mini").strip(),
    'zh': os.getenv("NANOGPT_MODEL_ZH", "deepseek/deepseek-v4.1-flash").strip(),
    'ru': os.getenv("NANOGPT_MODEL_RU", "deepseek/deepseek-v4.1-flash").strip(),
    'de': os.getenv("NANOGPT_MODEL_DE", "deepseek/deepseek-v4.1-flash").strip(),
    'it': os.getenv("NANOGPT_MODEL_IT", "deepseek/deepseek-v4.1-flash").strip(),
}


def modelo_para_idioma_hibrido(lang: str) -> str:
    """Return the quality/cost-balanced model ID for a target language."""
    if PROVEDOR_IA == 'nanogpt':
        return MODELOS_HIBRIDOS_NANOGPT.get(lang, modelo_ia)
    return modelo_ia

# REMOVA ESTE BLOCO INTEIRO DO SEU CÓDIGO

LM_STUDIO_FALLBACK = os.getenv(
    'LM_STUDIO_FALLBACK',
    '',
).strip().casefold() in {'1', 'true', 'yes'}
cliente_lmstudio = (
    openai.OpenAI(base_url='http://localhost:1234/v1', api_key='lm-studio')
    if LM_STUDIO_FALLBACK
    else None
)
LM_STUDIO_MODEL = os.getenv('LM_STUDIO_MODEL', 'local-model')


class ErroProvedorPermanente(RuntimeError):
    pass


class ErroCotaProvedor(ErroProvedorPermanente):
    pass


CHAMADAS_GEMINI_NA_EXECUCAO = 0
GEMINI_COTA_ESGOTADA = False


def _segundos_ate_retentativa(detalhes: str) -> float | None:
    espera = re.search(
        r'Please retry in\s+([0-9hms.]+)',
        detalhes,
        flags=re.IGNORECASE,
    )
    if not espera:
        return None

    componentes = re.findall(
        r'(\d+(?:\.\d+)?)([hms])',
        espera.group(1).rstrip('.'),
        flags=re.IGNORECASE,
    )
    if not componentes:
        return None

    fatores = {'h': 3600, 'm': 60, 's': 1}
    return sum(
        float(valor) * fatores[unidade.casefold()]
        for valor, unidade in componentes
    )


class TraducaoCompleta(BaseModel):
    frase_traduzida: str
    palavra_traduzida: str
    frase_vocalizada: str
    palavra_vocalizada: str
    frase_leitura_kana: str
    palavra_leitura_kana: str


class ItemTraducaoLote(BaseModel):
    id: int
    lang: str
    frase_traduzida: str
    palavra_traduzida: str
    frase_vocalizada: str
    palavra_vocalizada: str
    frase_leitura_kana: str
    palavra_leitura_kana: str


class RespostaTraducaoLote(BaseModel):
    traducoes: list[ItemTraducaoLote]


BATCH_SIZE = 10
MAX_TENTATIVAS_CORRECAO_LOTE = 3
IDIOMAS_COM_FONETICA = ('ar', 'zh', 'ja', 'ru')
VERSAO_REVISAO_TRADUCOES = 'v1'
REVISAR_TRADUCOES_IA = os.getenv(
    'REVISAR_TRADUCOES_IA',
    'false',
).strip().casefold() in {'1', 'true', 'yes', 'on'}

# ==========================================
# CHAVE DE CONTROLE DE GERAÇÃO
# ==========================================
APENAS_GERAR_ANKI = False  # Mude para False para voltar a traduzir e gerar áudios
STATUS_PACOTE = 'INTERNO_NAO_REVISADO'

# ==========================================
# IMPORTAÇÃO DOS MOTORES DE TRANSLITERAÇÃO
# ==========================================
from pypinyin import Style, lazy_pinyin
from sudachipy import dictionary
from sudachipy.tokenizer import Tokenizer

# ==========================================
# 1. DICIONÁRIO DE IDIOMAS E VOZES NEURAIS (ALTA QUALIDADE / NATIVAS)
# ==========================================
IDIOMAS_CONFIG = {
    "ar": {"nome": "Árabe padrão moderno", "code": "ar", "target": "Modern Standard Arabic (الفصحى), not a regional dialect", "voz": "ar-SA-HamedNeural", "vozes": ["ar-SA-HamedNeural", "ar-SA-ZariyahNeural"]},
    "zh": {"nome": "Mandarim da China continental", "code": "zh-CN", "locale": "zh-CN", "cache_key": "zh_CN", "target": "Standard Mandarin as used in mainland China, Simplified Chinese characters (zh-CN)", "voz": "zh-CN-XiaoxiaoNeural", "vozes": ["zh-CN-YunxiNeural", "zh-CN-XiaoxiaoNeural", "zh-CN-YunjianNeural", "zh-CN-XiaoyiNeural"]},
    "ja": {"nome": "Japonês do Japão", "code": "ja", "locale": "ja-JP", "target": "Standard Japanese as used in Japan (ja-JP / Hyōjungo), not a regional dialect", "voz": "ja-JP-NanamiNeural", "vozes": ["ja-JP-KeitaNeural", "ja-JP-NanamiNeural"]},
    "ru": {"nome": "Russo", "code": "ru", "locale": "ru-RU", "target": "Standard Russian as used in Russia (ru-RU)", "voz": "ru-RU-SvetlanaNeural", "vozes": ["ru-RU-DmitryNeural", "ru-RU-SvetlanaNeural"]},
    "de": {"nome": "Alemão", "code": "de", "locale": "de-DE", "target": "Standard German as used in Germany (de-DE, Bundesdeutsch with ß), not Austrian or Swiss German", "voz": "de-DE-KillianNeural", "vozes": ["de-DE-ChristophNeural", "de-DE-TanjaNeural"]},
    "fr": {"nome": "Francês da França", "code": "fr", "locale": "fr-FR", "cache_key": "fr_FR", "target": "French as used in France (fr-FR), not Canadian French", "voz": "fr-FR-DeniseNeural", "vozes": ["fr-FR-YvesNeural", "fr-FR-YvetteNeural"]},
    "es": {"nome": "Espanhol da Espanha", "code": "es", "locale": "es-ES", "cache_key": "es_ES", "target": "Spanish as used in Spain (es-ES), not Latin American Spanish", "voz": "es-ES-ElviraNeural", "vozes": ["es-ES-AlvaroNeural", "es-ES-ElviraNeural"]},
    "it": {"nome": "Italiano", "code": "it", "locale": "it-IT", "target": "Standard Italian as used in Italy (it-IT), not Swiss Italian or regional dialect", "voz": "it-IT-IsabellaNeural", "vozes": ["it-IT-DiegoNeural", "it-IT-IsabellaNeural"]},
}

VOZES_INGLES_EUA = (
    "en-US-BrianMultilingualNeural",
    "en-US-AvaMultilingualNeural",
    "en-US-ChristopherNeural",
    "en-US-EmmaMultilingualNeural",
    "en-US-AndrewMultilingualNeural",
    "en-US-JennyNeural",
)


def selecionar_voz_bloco(numero_registro, config, frases_por_bloco=10):
    """Alterna vozes masculina e feminina de forma determinística a cada bloco de 10 cartas."""
    vozes = config.get("vozes") or [config["voz"]]
    try:
        indice_cartao = max(1, int(numero_registro)) - 1
    except (TypeError, ValueError):
        indice_cartao = 0
    bloco_idx = indice_cartao // max(1, int(frases_por_bloco))
    return vozes[bloco_idx % len(vozes)]


def normalizar_codigo_idioma(lang: str) -> str:
    """Map provider locale variants to the generator's canonical language key."""
    if not isinstance(lang, str):
        raise ValueError(f'Código de idioma inválido na resposta: {lang!r}')
    if lang in IDIOMAS_CONFIG:
        return lang
    codigo_normalizado = lang.replace('-', '_').casefold()
    for codigo, config in IDIOMAS_CONFIG.items():
        candidatos = {
            codigo.casefold(),
            config.get('code', '').replace('-', '_').casefold(),
            config.get('cache_key', '').casefold(),
        }
        if codigo_normalizado in candidatos:
            return codigo
    raise ValueError(f'Código de idioma não suportado na resposta: {lang!r}')


# ==========================================
# 2. TEMPLATE DO CARD ANKI (FRENTE E VERSO EXATOS)
# ==========================================
MODELO_POLIGLOTA = genanki.Model(
    1987392401,
    'Modelo Fluentli Multi-Idiomas Romanizacao Frase',
    fields=[
        {'name': 'Numero'},
        {'name': 'Tema'},
        {'name': 'PalavraIngles'},
        {'name': 'FraseIngles'},
        {'name': 'IdiomaAlvo'},          # Nome do idioma (ex: Árabe padrão moderno)
        {'name': 'FraseAlvo'},           # Frase traduzida no idioma de destino
        {'name': 'PalavraAlvo'},         # Palavra foco no idioma de destino
        {'name': 'TransliteracaoPalavra'},
        {'name': 'Transliteracao'},
        {'name': 'RomanizacaoPalavra'},
        {'name': 'Romanizacao'},
        {'name': 'AudioAlvo'},
        {'name': 'PalavraPortugues'},
        {'name': 'FrasePortugues'},
    ],
    templates=[{
        'name': 'Card Poliglota Direto',
        'qfmt': '''
            <div style="font-family: Arial; text-align: center; margin-top: 20px;">
                <div style="font-size: 12px; color: #b03a2e; font-weight: bold; margin-bottom: 12px;">MATERIAL INTERNO — CONTEÚDO GERADO POR IA, NÃO REVISADO</div>
                <div style="font-size: 14px; color: #7f8c8d; margin-bottom: 15px; font-weight: bold;">{{Tema}} - {{IdiomaAlvo}}</div>
                <div style="font-size: 24px; margin-bottom: 15px; color: #2c3e50;">{{FraseAlvo}}</div>
                <div style="font-size: 18px; font-weight: bold; color: #e67e22; margin-bottom: 15px;">{{PalavraAlvo}}</div>
                <br>
                {{#RomanizacaoPalavra}}
                    <div style="color: #7f8c8d; font-size: 12px; margin-bottom: 4px;">Como ler a palavra</div>
                    <div style="color: #7f8c8d; font-style: italic; font-size: 18px; margin-bottom: 12px;">{{RomanizacaoPalavra}}</div>
                {{/RomanizacaoPalavra}}
                {{#Romanizacao}}
                    <div style="color: #7f8c8d; font-size: 12px; margin-bottom: 4px;">Como ler a frase</div>
                    <div style="color: #7f8c8d; font-style: italic; font-size: 22px; margin-bottom: 20px;">{{Romanizacao}}</div>
                {{/Romanizacao}}
                <div>{{AudioAlvo}}</div>
            </div>
        ''',
        'afmt': '''
            {{FrontSide}}
            <hr id="answer" style="border-top: 1px solid #ccc; margin: 25px 0;">
            <div style="font-size: 22px; color: #2ecc71; text-align: center;">{{FrasePortugues}}</div>
            <br>
            <div style="font-size: 18px; color: #e65729; text-align: center;">Tradução Foco: {{PalavraPortugues}}</div>
        ''',
    }],
    css='''
        .card {
            font-family: arial;
            font-size: 20px;
            line-height: 1.5;
            text-align: center;
            color: black;
            background-color: white;
        }
    '''
)

MODELO_POLIGLOTA_COM_PALAVRAS = genanki.Model(
    1987392402,
    'Modelo Fluentli Multi-Idiomas com Audio Palavra',
    fields=[
        *MODELO_POLIGLOTA.fields[:12],
        {'name': 'AudioPalavra'},
        *MODELO_POLIGLOTA.fields[12:],
    ],
    templates=[{
        'name': 'Card Poliglota Direto',
        'qfmt': '''
            <div style="font-family: Arial; text-align: center; margin-top: 20px;">
                <div style="font-size: 12px; color: #b03a2e; font-weight: bold; margin-bottom: 12px;">MATERIAL INTERNO — CONTEÚDO GERADO POR IA, NÃO REVISADO</div>
                <div style="font-size: 14px; color: #7f8c8d; margin-bottom: 15px; font-weight: bold;">{{Tema}} - {{IdiomaAlvo}}</div>
                <div style="font-size: 24px; margin-bottom: 15px; color: #2c3e50;">{{FraseAlvo}}</div>
                <div style="font-size: 18px; font-weight: bold; color: #e67e22; margin-bottom: 15px;">{{PalavraAlvo}}</div>
                <br>
                {{#RomanizacaoPalavra}}
                    <div style="color: #7f8c8d; font-size: 12px; margin-bottom: 4px;">Como ler a palavra</div>
                    <div style="color: #7f8c8d; font-style: italic; font-size: 18px; margin-bottom: 12px;">{{RomanizacaoPalavra}}</div>
                {{/RomanizacaoPalavra}}
                {{#Romanizacao}}
                    <div style="color: #7f8c8d; font-size: 12px; margin-bottom: 4px;">Como ler a frase</div>
                    <div style="color: #7f8c8d; font-style: italic; font-size: 22px; margin-bottom: 20px;">{{Romanizacao}}</div>
                {{/Romanizacao}}
                <div>{{AudioAlvo}}</div>
                {{#AudioPalavra}}
                    <div style="color: #7f8c8d; font-size: 12px; margin-top: 10px;">Áudio da palavra: {{AudioPalavra}}</div>
                {{/AudioPalavra}}
            </div>
        ''',
        'afmt': MODELO_POLIGLOTA.templates[0]['afmt'],
    }],
    css=MODELO_POLIGLOTA.css,
)

# ==========================================
# 3. LIMPEZA E ROMANIZAÇÃO
# ==========================================

def limpar_texto(texto: str) -> str:
    if not texto: return ""
    texto = texto.replace('"', '').replace('“', '').replace('”', '')
    return re.sub(r'\s+', ' ', texto).strip()


def _substituir_forma(texto: str, origem: str, destino: str) -> str:
    padrao = re.compile(rf'(?<!\w){re.escape(origem)}(?!\w)', re.IGNORECASE)

    def substituir(match):
        encontrado = match.group(0)
        if encontrado.isupper():
            return destino.upper()
        if encontrado[:1].isupper():
            return destino[:1].upper() + destino[1:]
        return destino

    return padrao.sub(substituir, texto)


def aplicar_variante_regional(texto: str, lang: str, texto_origem: str = '') -> str:
    """Prefer France/French and Spain/Spanish vocabulary where variants are explicit."""
    origem_normalizada = texto_origem.casefold()
    def capitalizar_como_match(match, replacement: str) -> str:
        if match.group(0)[:1].isupper():
            return replacement[:1].upper() + replacement[1:]
        return replacement

    if lang == 'fr':
        if re.search(r'\bweek[\s-]?end\b', origem_normalizada):
            texto = re.sub(
                r'\b(en|cette)\s+fin de semaine\b',
                lambda m: capitalizar_como_match(m, 'ce week-end'),
                texto,
                flags=re.IGNORECASE,
            )
            texto = re.sub(
                r'\b(à la|la|une)\s+fin de semaine\b',
                lambda m: capitalizar_como_match(
                    m,
                    'un week-end' if m.group(1).casefold() == 'une' else 'le week-end',
                ),
                texto,
                flags=re.IGNORECASE,
            )
            texto = re.sub(r'\bfin de semaine\b', 'week-end', texto, flags=re.IGNORECASE)
        texto = re.sub(
            r'\b(un|le)\s+dépanneur\b',
            lambda m: 'une supérette' if m.group(1).casefold() in {'un', 'le'} else m.group(0),
            texto,
            flags=re.IGNORECASE,
        )
        substituicoes = (
            ('magasinage', 'shopping'),
            ('magasiner', 'faire du shopping'),
            ('dépanneur', 'supérette'),
            ('tuque', 'bonnet'),
            ('cellulaire', 'portable'),
        )
    elif lang == 'es':
        regras_concordancia = (
            (r'\bde la computadora\b', 'del ordenador'),
            (r'\ba la computadora\b', 'al ordenador'),
            (r'\bla computadora\b', 'el ordenador'),
            (r'\buna computadora\b', 'un ordenador'),
            (r'\besta computadora\b', 'este ordenador'),
            (r'\besa computadora\b', 'ese ordenador'),
            (r'\baquella computadora\b', 'aquel ordenador'),
            (r'\bde las computadoras\b', 'de los ordenadores'),
            (r'\ba las computadoras\b', 'a los ordenadores'),
            (r'\blas computadoras\b', 'los ordenadores'),
            (r'\bunas computadoras\b', 'unos ordenadores'),
        )
        for padrao_conc, substituto_conc in regras_concordancia:
            texto = re.sub(
                padrao_conc,
                lambda m, rep=substituto_conc: capitalizar_como_match(m, rep),
                texto,
                flags=re.IGNORECASE,
            )
        substituicoes = (
            ('computadoras', 'ordenadores'),
            ('celulares', 'móviles'),
            ('celular', 'móvil'),
            ('albercas', 'piscinas'),
            ('alberca', 'piscina'),
            ('desempacando', 'desembalando'),
            ('desempacaron', 'desembalaron'),
            ('desempacaba', 'desembalaba'),
            ('desempacan', 'desembalan'),
            ('desempaca', 'desembala'),
            ('desempacar', 'desembalar'),
            ('platicando', 'charlando'),
            ('platicaron', 'charlaron'),
            ('platicaba', 'charlaba'),
            ('platican', 'charlan'),
            ('platicó', 'charló'),
            ('platicar', 'charlar'),
            ('chamarras', 'chaquetas'),
            ('chamarra', 'chaqueta'),
        )
    else:
        return texto

    resultado = texto
    if lang == 'es':
        resultado = re.sub(
            r'\b(las|unas|estas|esas)\s+computadoras\b',
            lambda m: capitalizar_como_match(
                m,
                {
                    'las': 'los ordenadores',
                    'unas': 'unos ordenadores',
                    'estas': 'estos ordenadores',
                    'esas': 'esos ordenadores',
                }[m.group(1).casefold()],
            ),
            resultado,
            flags=re.IGNORECASE,
        )
        resultado = re.sub(
            r'\b(la|una|esta|esa)\s+computadora\b',
            lambda m: capitalizar_como_match(
                m,
                {
                    'la': 'el ordenador',
                    'una': 'un ordenador',
                    'esta': 'este ordenador',
                    'esa': 'ese ordenador',
                }[m.group(1).casefold()],
            ),
            resultado,
            flags=re.IGNORECASE,
        )
        resultado = _substituir_forma(resultado, 'computadora', 'ordenador')
    for origem, destino in substituicoes:
        resultado = _substituir_forma(resultado, origem, destino)

    if lang == 'es':
        if re.search(r'\b(?:juice|juices)\b', origem_normalizada):
            resultado = re.sub(r'\bjugos?\b', lambda m: 'zumos' if m.group(0).endswith('s') else 'zumo', resultado, flags=re.IGNORECASE)
        if re.search(r'\b(?:car|cars|vehicle|vehicles|driving|drive)\b', origem_normalizada):
            resultado = re.sub(r'\bcarros?\b', lambda m: 'coches' if m.group(0).endswith('s') else 'coche', resultado, flags=re.IGNORECASE)
        if re.search(r'\b(?:parking lot|parking space|car park|parking)\b', origem_normalizada):
            resultado = re.sub(r'\bestacionamientos?\b', lambda m: 'aparcamientos' if m.group(0).endswith('s') else 'aparcamiento', resultado, flags=re.IGNORECASE)
    elif lang == 'fr' and re.search(r'\b(?:car|cars|vehicle|vehicles)\b', origem_normalizada):
        resultado = re.sub(r'\bchars?\b', lambda m: 'voitures' if m.group(0).endswith('s') else 'voiture', resultado, flags=re.IGNORECASE)

    return limpar_texto(resultado)


def limpar_palavra_unica(texto: str, palavra_en: str) -> str:
    """
    Garante que traduções de palavras soltas fiquem limpas (ex: 'masivo' em vez de 'masivo / masiva').
    Mantém expressões compostas intactas (ex: 'banco de dados').
    """
    if not texto:
        return ""

    # Preserve valid alternatives; punctuation alone does not prove duplication.
    return texto.strip()


def normalizar_cache_variantes_genero(
    cache: dict,
    registros: list[dict] | None = None,
) -> int:
    alteracoes = 0
    for chave, valor in cache.items():
        if not chave.startswith('palavra_') or not isinstance(valor, str):
            continue
        lang = chave.rsplit('_', 1)[-1]
        atualizado = normalizar_variantes_genero(valor, lang)
        if atualizado != valor:
            cache[chave] = atualizado
            alteracoes += 1
    return alteracoes

def normalizar_variantes_genero(texto: str, lang: str) -> str:
    """Separate a small set of unambiguous adjacent gender-form pairs."""
    if not texto:
        return ""
    partes = texto.strip().split()
    if len(partes) != 2 or lang not in {'es', 'fr', 'it'}:
        return texto

    primera, segunda = partes
    primera_cf = primera.casefold()
    segunda_cf = segunda.casefold()
    coincide_genero = False

    if lang in {'es', 'it'}:
        coincide_genero = (
            len(primera_cf) > 2
            and primera_cf[:-1] == segunda_cf[:-1]
            and {primera_cf[-1:], segunda_cf[-1:]} == {'a', 'o'}
        )
    elif lang == 'fr':
        coincide_genero = (
            (primera_cf.endswith('e') and primera_cf[:-1] == segunda_cf)
            or (segunda_cf.endswith('e') and segunda_cf[:-1] == primera_cf)
        )

    if coincide_genero:
        return f'{primera} / {segunda}'
    return texto

def normalizar_cache_variantes_regionais(cache: dict, registros: list[dict]) -> int:
    frases_por_id = {str(registro['ID']): registro['Frase_EN'] for registro in registros}
    alteracoes = 0
    for chave, valor in cache.items():
        if not isinstance(valor, str):
            continue
        sufixo_idioma = next(
            (
                sufixo
                for sufixo in ('fr_FR', 'es_ES', 'fr', 'es')
                if chave.endswith(f'_{sufixo}')
            ),
            None,
        )
        lang = {'fr_FR': 'fr', 'es_ES': 'es'}.get(
            sufixo_idioma,
            sufixo_idioma,
        )
        if lang not in {'fr', 'es'}:
            continue
        correspondencia = re.match(r'(?:palavra_)?(\d+)_', chave)
        if not correspondencia:
            continue
        texto_origem = frases_por_id.get(correspondencia.group(1), '')
        atualizado = aplicar_variante_regional(valor, lang, texto_origem)
        if chave.startswith('palavra_'):
            atualizado = normalizar_variantes_genero(atualizado, lang)
        if atualizado != valor:
            cache[chave] = atualizado
            alteracoes += 1
    return alteracoes


def extrair_partes_linha(linha: str):
    if not linha:
        return []
    linha = linha.rstrip('\r\n')
    if '\t' in linha:
        return [parte.strip() for parte in linha.split('\t')]
    if ';' in linha:
        return [parte.strip() for parte in linha.split(';')]
    return [linha.strip()]


_RU_ISO9 = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e',
    'ё': 'ë', 'ж': 'ž', 'з': 'z', 'и': 'i', 'й': 'j', 'к': 'k',
    'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r',
    'с': 's', 'т': 't', 'у': 'u', 'ф': 'f', 'х': 'h', 'ц': 'c',
    'ч': 'č', 'ш': 'š', 'щ': 'ŝ', 'ъ': 'ʺ', 'ы': 'y', 'ь': 'ʹ',
    'э': 'è', 'ю': 'û', 'я': 'â',
}

_KANA_ROMANIZACAO = {
    'あ': 'a', 'い': 'i', 'う': 'u', 'え': 'e', 'お': 'o',
    'か': 'ka', 'き': 'ki', 'く': 'ku', 'け': 'ke', 'こ': 'ko',
    'さ': 'sa', 'し': 'shi', 'す': 'su', 'せ': 'se', 'そ': 'so',
    'た': 'ta', 'ち': 'chi', 'つ': 'tsu', 'て': 'te', 'と': 'to',
    'な': 'na', 'に': 'ni', 'ぬ': 'nu', 'ね': 'ne', 'の': 'no',
    'は': 'ha', 'ひ': 'hi', 'ふ': 'fu', 'へ': 'he', 'ほ': 'ho',
    'ま': 'ma', 'み': 'mi', 'む': 'mu', 'め': 'me', 'も': 'mo',
    'や': 'ya', 'ゆ': 'yu', 'よ': 'yo',
    'ら': 'ra', 'り': 'ri', 'る': 'ru', 'れ': 're', 'ろ': 'ro',
    'わ': 'wa', 'ゐ': 'wi', 'ゑ': 'we', 'を': 'o', 'ん': 'n',
    'が': 'ga', 'ぎ': 'gi', 'ぐ': 'gu', 'げ': 'ge', 'ご': 'go',
    'ざ': 'za', 'じ': 'ji', 'ず': 'zu', 'ぜ': 'ze', 'ぞ': 'zo',
    'だ': 'da', 'ぢ': 'ji', 'づ': 'zu', 'で': 'de', 'ど': 'do',
    'ば': 'ba', 'び': 'bi', 'ぶ': 'bu', 'べ': 'be', 'ぼ': 'bo',
    'ぱ': 'pa', 'ぴ': 'pi', 'ぷ': 'pu', 'ぺ': 'pe', 'ぽ': 'po',
    'ゔ': 'vu', 'ぁ': 'a', 'ぃ': 'i', 'ぅ': 'u', 'ぇ': 'e', 'ぉ': 'o',
    'ゃ': 'ya', 'ゅ': 'yu', 'ょ': 'yo', 'っ': '',
}

_KANA_CONTRACTED = {
    f'{base}{small}': f'{onset}{vowel}'
    for base, onset in (
        ('き', 'ky'), ('ぎ', 'gy'), ('し', 'sh'), ('じ', 'j'),
        ('ち', 'ch'), ('ぢ', 'j'), ('に', 'ny'), ('ひ', 'hy'),
        ('び', 'by'), ('ぴ', 'py'), ('み', 'my'), ('り', 'ry'),
    )
    for small, vowel in (('ゃ', 'a'), ('ゅ', 'u'), ('ょ', 'o'))
}
_KANA_CONTRACTED.update({
    'てぃ': 'ti', 'でぃ': 'di', 'とぅ': 'tu', 'どぅ': 'du',
    'てゅ': 'tyu', 'でゅ': 'dyu',
    'ふぁ': 'fa', 'ふぃ': 'fi', 'ふぇ': 'fe', 'ふぉ': 'fo', 'ふゅ': 'fyu',
    'うぁ': 'wa', 'うぃ': 'wi', 'うぇ': 'we', 'うぉ': 'wo',
    'しぇ': 'she', 'じぇ': 'je', 'ちぇ': 'che', 'いぇ': 'ye',
    'つぁ': 'tsa', 'つぃ': 'tsi', 'つぇ': 'tse', 'つぉ': 'tso',
    'くぁ': 'kwa', 'ぐぁ': 'gwa',
    'ゔぁ': 'va', 'ゔぃ': 'vi', 'ゔぇ': 've', 'ゔぉ': 'vo', 'ゔゅ': 'vyu',
})

# ==========================================
# TABELAS E MOTORES DE TRANSLITERAÇÃO / ROMANIZAÇÃO DO ÁRABE
# ==========================================

# Tabela oficial de transliteração técnica DIN 31635 (Árabe -> Latim estrito)
_AR_DIN31635 = {
    'ء': 'ʾ', 'آ': 'ā', 'أ': 'ʾ', 'ؤ': 'ʾ', 'إ': 'ʾ', 'ئ': 'ʾ',
    'ا': 'a', 'ب': 'b', 'ة': 'a', 'ت': 't', 'ث': 'ṯ', 'ج': 'ǧ',
    'ح': 'ḥ', 'خ': 'ḫ', 'د': 'd', 'ذ': 'ḏ', 'ر': 'r', 'ز': 'z',
    'س': 's', 'ش': 'š', 'ص': 'ṣ', 'ض': 'ḍ', 'ط': 'ṭ', 'ظ': 'ẓ',
    'ع': 'ʿ', 'غ': 'ġ', 'ف': 'f', 'ق': 'q', 'ك': 'k', 'ل': 'l',
    'م': 'm', 'ن': 'n', 'ه': 'h', 'و': 'w', 'ى': 'ā', 'ي': 'y',
    'ٱ': 'a',
}

# Tabela oficial de romanização prática ALA-LC / ONU (Árabe -> Latim de leitura)
_AR_ROMANIZACAO = {
    'ء': 'ʾ', 'آ': 'ā', 'أ': 'ʾ', 'ؤ': 'ʾ', 'إ': 'ʾ', 'ئ': 'ʾ',
    'ا': 'a', 'ب': 'b', 'ة': 'a', 'ت': 't', 'ث': 'th', 'ج': 'j',
    'ح': 'ḥ', 'خ': 'kh', 'د': 'd', 'ذ': 'dh', 'ر': 'r', 'ز': 'z',
    'س': 's', 'ش': 'sh', 'ص': 'ṣ', 'ض': 'ḍ', 'ط': 'ṭ', 'ظ': 'ẓ',
    'ع': 'ʿ', 'غ': 'gh', 'ف': 'f', 'ق': 'q', 'ك': 'k', 'ل': 'l',
    'م': 'm', 'ن': 'n', 'ه': 'h', 'و': 'w', 'ى': 'ā', 'ي': 'y',
    'ٱ': 'a',
}

_AR_DIACRITICOS = {
    '\u064b': 'an',
    '\u064c': 'un',
    '\u064d': 'in',
    '\u064e': 'a',
    '\u064f': 'u',
    '\u0650': 'i',
    '\u0652': '',
    '\u0670': 'ā',
}


def _romanizar_kana_japones(texto_kana: str) -> str:
    kana = unicodedata.normalize('NFKC', texto_kana)
    kana = ''.join(
        chr(ord(char) - 0x60) if '\u30a1' <= char <= '\u30f6' else char
        for char in kana
    )
    resultado = []
    indice = 0
    while indice < len(kana):
        atual = kana[indice]
        par = kana[indice:indice + 2]
        if par in _KANA_CONTRACTED:
            silaba = _KANA_CONTRACTED[par]
            indice += 2
        elif atual == 'っ':
            proxima = kana[indice + 1:indice + 3]
            proxima_silaba = _KANA_CONTRACTED.get(
                proxima,
                _KANA_ROMANIZACAO.get(kana[indice + 1:indice + 2], ''),
            )
            consoante = 't' if proxima_silaba.startswith('ch') else (
                proxima_silaba[:1]
                if proxima_silaba and proxima_silaba[0] not in 'aeiou'
                else ''
            )
            resultado.append(consoante)
            indice += 1
            continue
        elif atual == 'ー':
            if resultado and resultado[-1][-1:] in 'aiueo':
                macrons = {'a': 'ā', 'i': 'ī', 'u': 'ū', 'e': 'ē', 'o': 'ō'}
                ultima = resultado[-1]
                resultado[-1] = ultima[:-1] + macrons[ultima[-1]]
            indice += 1
            continue
        else:
            silaba = _KANA_ROMANIZACAO.get(atual)
            if silaba is None:
                if atual.isascii() or unicodedata.category(atual).startswith(('P', 'N')):
                    resultado.append(atual)
                    indice += 1
                    continue
                raise ValueError(f'Kana japonês não reconhecido: {atual!r}')
            indice += 1
        if atual == 'ん' and indice < len(kana):
            seguinte = kana[indice:indice + 1]
            proxima_silaba = _KANA_ROMANIZACAO.get(seguinte, '')
            if proxima_silaba.startswith(('a', 'i', 'u', 'e', 'o', 'y')):
                silaba = "n'"
        resultado.append(silaba)

    romaji = ''.join(resultado)
    for sequencia, vogal_longa in (
        ('aa', 'ā'),
        ('ii', 'ī'),
        ('uu', 'ū'),
        ('ee', 'ē'),
        ('oo', 'ō'),
        ('ou', 'ō'),
    ):
        romaji = romaji.replace(sequencia, vogal_longa)
    return romaji


_SUDACHI_TOKENIZER: Tokenizer | None = None


def _get_sudachi_tokenizer() -> Tokenizer:
    global _SUDACHI_TOKENIZER
    if _SUDACHI_TOKENIZER is None:
        _SUDACHI_TOKENIZER = dictionary.Dictionary().create()
    return _SUDACHI_TOKENIZER


_JA_COUNTER_SUFFIXES = {
    '人': 'nin',
    '日': 'nichi',
    '月': 'gatsu',
    '年': 'nen',
    '時': 'ji',
    '分': 'fun',
    '秒': 'byō',
    '円': 'en',
    '万': 'man',
    '億': 'oku',
    '回': 'kai',
    '階': 'kai',
    '番': 'ban',
    '歳': 'sai',
    '才': 'sai',
    '個': 'ko',
    '本': 'hon',
    '枚': 'mai',
    '冊': 'satsu',
    '台': 'dai',
    '匹': 'hiki',
    '件': 'ken',
    '軒': 'ken',
    '週間': 'shūkan',
    'ヶ月': 'kagetsu',
    'か月': 'kagetsu',
    '時間': 'jikan',
    '年間': 'nenkan',
    '時半': 'jihan',
}

_JA_IRREGULAR_NUMBERS = {
    '1人': 'hitori',
    '一人': 'hitori',
    '2人': 'futari',
    '二人': 'futari',
    '1日': 'tsuitachi',
    '2日': 'futsuka',
    '3日': 'mikka',
    '4日': 'yokka',
    '5日': 'itsuka',
    '6日': 'muika',
    '7日': 'nanoka',
    '8日': 'yōka',
    '9日': 'kokonoka',
    '10日': 'tōka',
    '14日': 'jūyokka',
    '20日': 'hatsuka',
    '24日': 'nijūyokka',
    '1つ': 'hitotsu',
    '2つ': 'futatsu',
    '3つ': 'mittsu',
    '4つ': 'yottsu',
    '5つ': 'itsutsu',
    '6つ': 'muttsu',
    '7つ': 'nanatsu',
    '8つ': 'yattsu',
    '9つ': 'kokonotsu',
}


def _romanizar_token_com_digito(superficie: str, leitura_token: str) -> str:
    if superficie in _JA_IRREGULAR_NUMBERS:
        return _JA_IRREGULAR_NUMBERS[superficie]
    if re.fullmatch(r'[\d,.:/\-+%]+', superficie):
        return superficie
    match = re.fullmatch(r'([\d,.\-]+)(.+)', superficie)
    if match:
        numero, resto = match.groups()
        if resto in _JA_COUNTER_SUFFIXES:
            return f'{numero}-{_JA_COUNTER_SUFFIXES[resto]}'
        if re.fullmatch(r'[\u3040-\u30ff]+', resto):
            return f'{numero}-{_romanizar_kana_japones(resto)}'
    if leitura_token and leitura_token != '*' and re.fullmatch(r'[\u3040-\u30ff]+', leitura_token):
        return _romanizar_kana_japones(leitura_token)
    return superficie


def _normalizar_katakana_simples(texto: str) -> str:
    texto = unicodedata.normalize('NFKC', texto)
    return ''.join(
        chr(ord(c) + 0x60) if '\u3041' <= c <= '\u3096' else c
        for c in texto
    )


def _romanizar_japones(texto: str, texto_kana: str = '') -> str:
    if not texto or re.search(r'[\u3400-\u9fff]', texto_kana):
        raise ValueError(
            'A leitura japonesa precisa estar integralmente em kana antes '
            'da conversão para romaji.'
        )

    kana_aux = _normalizar_katakana_simples(texto_kana) if texto_kana else ''
    tokenizer = _get_sudachi_tokenizer()
    resultado = []
    capitalizar_proximo = True
    colar_proximo = False
    categoria_ultima_palavra = ''
    tokens = tokenizer.tokenize(texto, Tokenizer.SplitMode.C)
    indice_token = 0
    while indice_token < len(tokens):
        token = tokens[indice_token]
        superficie = token.surface()
        leitura_token = token.reading_form()
        classes_gramaticais = token.part_of_speech()

        # Correções contextuais de leitura onde Sudachi escolhe variante rara/incorreta
        if '中央' in superficie and 'チュンアン' in leitura_token:
            leitura_token = leitura_token.replace('チュンアン', 'チュウオウ')
        elif superficie == '中央':
            leitura_token = 'チュウオウ'
        elif superficie == '私' and kana_aux and 'ワタシ' in kana_aux and 'ワタクシ' not in kana_aux:
            leitura_token = 'ワタシ'
        elif superficie == '一日' and kana_aux and 'イチニチ' in kana_aux and 'ツイタチ' not in kana_aux:
            leitura_token = 'イチニチ'
        elif superficie == '何' and leitura_token == 'ナン':
            proximo_sup = tokens[indice_token + 1].surface() if indice_token + 1 < len(tokens) else ''
            if proximo_sup in {'か', 'を', 'が', 'も', 'に'} or (
                kana_aux and 'ナニ' in kana_aux and 'ナン' not in kana_aux
            ):
                leitura_token = 'ナニ'

        # Reagrupa dígitos colados em contadores irregulares (ex.: '3' + '日' -> '3日')
        if (
            re.fullmatch(r'\d+', superficie)
            and indice_token + 1 < len(tokens)
            and tokens[indice_token + 1].surface() in {'人', '日', 'つ'}
        ):
            prox = tokens[indice_token + 1]
            combinado = superficie + prox.surface()
            if combinado in _JA_IRREGULAR_NUMBERS:
                superficie = combinado
                leitura_token = prox.reading_form()
                # Mantém classe nominal de número composto para não colar na partícula anterior via '接尾辞'
                classes_gramaticais = ('名詞', '数詞', '*', '*', '*', '*')
                indice_token += 1

        if (
            classes_gramaticais[0] == '\u52d5\u8a5e'
            and indice_token + 2 < len(tokens)
        ):
            particula = tokens[indice_token + 1]
            auxiliar = tokens[indice_token + 2]
            if (
                particula.surface() in {'\u3066', '\u3067'}
                and particula.part_of_speech()[0] == '\u52a9\u8a5e'
                and particula.part_of_speech()[1] == '\u63a5\u7d9a\u52a9\u8a5e'
                and auxiliar.surface() in {'\u3044', '\u3044\u308b', '\u5c45\u308b'}
                and auxiliar.part_of_speech()[0] == '\u52d5\u8a5e'
                and auxiliar.part_of_speech()[1] == '\u975e\u81ea\u7acb\u53ef\u80fd'
            ):
                leitura_token += particula.reading_form()
                superficie += particula.surface()
                indice_token += 1
        if (
            leitura_token.endswith(('っ', 'ッ'))
            and indice_token + 1 < len(tokens)
            and not all(
                unicodedata.category(char).startswith('P')
                for char in tokens[indice_token + 1].surface()
            )
        ):
            proximo_token = tokens[indice_token + 1]
            leitura_token += proximo_token.reading_form()
            superficie += proximo_token.surface()
            classes_gramaticais = proximo_token.part_of_speech()
            indice_token += 1
        if all(unicodedata.category(char).startswith('P') or char in {'・', '〜', '～'} for char in superficie):
            if superficie in {'・', '･'}:
                indice_token += 1
                continue
            if superficie in {'〜', '～'}:
                if resultado:
                    resultado[-1] += '-'
                    colar_proximo = True
                indice_token += 1
                continue
            mapa_pont = {'。': '.', '、': ',', '「': '"', '」': '"', '『': '"', '』': '"'}
            pontuacao = ''.join(
                mapa_pont.get(char, unicodedata.normalize('NFKC', char))
                for char in superficie
            )
            if resultado:
                resultado[-1] += pontuacao
            else:
                resultado.append(pontuacao)
            capitalizar_proximo = any(
                char in '。！？.!?' for char in superficie
            )
            indice_token += 1
            continue

        if any(char.isdigit() for char in superficie):
            palavra = _romanizar_token_com_digito(superficie, leitura_token)
        elif superficie in {'こんにちは', 'こんばんは'}:
            palavra = {
                'こんにちは': 'konnichiwa',
                'こんばんは': 'konbanwa',
            }[superficie]
        else:
            leitura = leitura_token
            if leitura == '*':
                if not re.fullmatch(r'[\u3040-\u30ff]+', superficie):
                    raise ValueError(
                        f'Não foi possível obter a leitura japonesa de '
                        f'{superficie!r}.'
                    )
                leitura = superficie
            palavra = _romanizar_kana_japones(leitura)

        if classes_gramaticais[0] == '助詞':
            if superficie == 'は':
                palavra = 'wa'
            elif superficie == 'へ':
                palavra = 'e'
            elif superficie == 'を':
                palavra = 'o'

        anexar_anterior = (
            colar_proximo
            or classes_gramaticais[0] == '接尾辞'
            or (
                classes_gramaticais[0] == '助動詞'
                and categoria_ultima_palavra in {'動詞', '助動詞'}
            )
            or (
                classes_gramaticais[0] == '助詞'
                and classes_gramaticais[1] == '接続助詞'
                and superficie in {'て', 'で', 'ば'}
                and categoria_ultima_palavra in {'動詞', '助動詞', '形容詞'}
            )
        )
        colar_proximo = False
        if capitalizar_proximo:
            palavra = palavra[:1].upper() + palavra[1:]
            capitalizar_proximo = False
        if anexar_anterior and resultado:
            resultado[-1] += palavra
        else:
            resultado.append(palavra)
            categoria_ultima_palavra = classes_gramaticais[0]
        indice_token += 1

    if not resultado and texto_kana:
        raise ValueError('A leitura japonesa não produziu uma romanização.')
    return ' '.join(resultado).strip()


def _romanizar_russo(texto: str) -> str:
    return transliterate_text(texto, 'ru', reversed=True)


def gerar_transliteracao_tecnica(
    texto: str,
    lang: str,
    texto_leitura: str = '',
) -> str:
    """Gera a transliteração técnica oficial (DIN 31635 para Árabe, ISO 9 para Russo)."""
    if not texto:
        return ''
    if lang == 'ar':
        forma_vocalizada = texto_leitura or texto
        _validar_vocalizacao_arabe(texto, forma_vocalizada)
        # Retorna a transliteração exata no padrão DIN 31635
        return _transliterar_arabe_din31635(forma_vocalizada)
    if lang == 'ru':
        resultado = []
        for caractere in texto:
            substituto = _RU_ISO9.get(caractere.casefold(), caractere)
            resultado.append(substituto.upper() if caractere.isupper() else substituto)
        return ''.join(resultado)
    return ''


def _normalizar_pontuacao_latina(texto: str) -> str:
    if not texto:
        return ''
    mapa = str.maketrans({
        '，': ',', '、': ',', '،': ',',
        '。': '.',
        '！': '!',
        '？': '?', '؟': '?',
        '：': ':',
        '；': ';', '؛': ';',
        '（': '(', '）': ')',
        '“': '"', '”': '"', '‘': "'", '’': "'",
    })
    out = texto.translate(mapa)
    out = re.sub(r'\s+([,.!?;:])', r'\1', out)
    out = re.sub(r'([,.!?;:])(?=[A-Za-zÀ-ÖØ-öø-ÿāēīōūǎěǐǒǔǖǘǚǜàèìòùáéíóú])', r'\1 ', out)
    return re.sub(r'\s+', ' ', out).strip()


def gerar_romanizacao(
    texto: str,
    lang: str,
    texto_leitura: str = '',
) -> str:
    """Generate a learner-oriented reading, not a scholarly transliteration."""
    resultado = _gerar_romanizacao_base(texto, lang, texto_leitura)
    if lang == 'zh':
        return _normalizar_pontuacao_latina(resultado)
    if lang != 'ar':
        return resultado
    simplificacoes = str.maketrans({
        'ḥ': 'h', 'Ḥ': 'H',
        'ṯ': 'th', 'Ṯ': 'Th',
        'ǧ': 'j', 'Ǧ': 'J',
        'ḫ': 'kh', 'Ḫ': 'Kh',
        'ḏ': 'dh', 'Ḏ': 'Dh',
        'ġ': 'gh', 'Ġ': 'Gh',
        'ṣ': 's', 'Ṣ': 'S',
        'ḍ': 'd', 'Ḍ': 'D',
        'ṭ': 't', 'Ṭ': 'T',
        'ẓ': 'z', 'Ẓ': 'Z',
        'ʿ': "'", 'ʾ': "'", 'ʹ': "'",
        'ā': 'a', 'Ā': 'A',
        'ī': 'i', 'Ī': 'I',
        'ū': 'u', 'Ū': 'U',
    })
    return _normalizar_pontuacao_latina(resultado.translate(simplificacoes))


def gerar_campos_foneticos(
    texto: str,
    lang: str,
    texto_leitura: str = '',
) -> tuple[str, str]:
    """Return (configured technical transliteration, learner romanization)."""
    return (
        gerar_transliteracao_tecnica(texto, lang, texto_leitura),
        gerar_romanizacao(texto, lang, texto_leitura),
    )


def atualizar_cache_fonetico(
    cache: dict,
    chave_frase: str,
    chave_palavra: str,
    lang: str,
    frase: str,
    palavra: str,
    leitura_frase: str = '',
    leitura_palavra: str = '',
) -> bool:
    """Replace phonetic cache values without changing translations or schema."""
    alterou = False
    for chave, texto, leitura in (
        (chave_frase, frase, leitura_frase),
        (chave_palavra, palavra, leitura_palavra),
    ):
        transliteracao, romanizacao = gerar_campos_foneticos(
            texto,
            lang,
            leitura,
        )
        valores = {
            f'translit_{chave}': transliteracao,
            f'romanizacao_{chave}': romanizacao,
        }
        for campo, valor in valores.items():
            if cache.get(campo) != valor:
                cache[campo] = valor
                alterou = True
    return alterou


def reparar_romanizacao_cache(
    registros: list[dict],
    cache: dict,
) -> int:
    """Recompute phonetic fields for every cached sentence and vocabulary item."""
    alteracoes = 0
    for registro in registros:
        numero = registro['ID']
        frase_en = registro['Frase_EN']
        palavra_en = registro['Palavra_EN']
        for lang in IDIOMAS_COM_FONETICA:
            config = IDIOMAS_CONFIG[lang]
            cache_lang = config.get('cache_key', lang)
            chave_frase = f'{numero}_{frase_en}_{cache_lang}'
            chave_palavra = chave_cache_palavra(
                numero,
                palavra_en,
                cache_lang,
            )
            frase = cache.get(chave_frase)
            palavra = cache.get(chave_palavra)
            if not (
                valor_cache_traducao_valido(frase)
                and valor_cache_traducao_valido(palavra)
            ):
                continue

            leitura_frase = ''
            leitura_palavra = ''
            if lang == 'ar':
                leitura_frase = cache.get(f'vocalizada_{chave_frase}', '')
                leitura_palavra = cache.get(f'vocalizada_{chave_palavra}', '')
                try:
                    _validar_vocalizacao_arabe(frase, leitura_frase)
                    _validar_vocalizacao_arabe(palavra, leitura_palavra)
                except (TypeError, ValueError):
                    continue
            elif lang == 'ja':
                leitura_frase = cache.get(f'leitura_kana_{chave_frase}', '')
                leitura_palavra = cache.get(f'leitura_kana_{chave_palavra}', '')
                if not (
                    valor_cache_traducao_valido(leitura_frase)
                    and valor_cache_traducao_valido(leitura_palavra)
                ):
                    continue
                try:
                    _validar_leitura_kana_japonesa(
                        leitura_frase,
                        'frase_leitura_kana',
                    )
                    _validar_leitura_kana_japonesa(
                        leitura_palavra,
                        'palavra_leitura_kana',
                    )
                except ValueError:
                    continue

            for chave, texto, leitura in (
                (chave_frase, frase, leitura_frase),
                (chave_palavra, palavra, leitura_palavra),
            ):
                transliteracao, romanizacao = gerar_campos_foneticos(
                    texto,
                    lang,
                    leitura,
                )
                for prefixo, valor in (
                    ('translit_', transliteracao),
                    ('romanizacao_', romanizacao),
                ):
                    campo = f'{prefixo}{chave}'
                    if cache.get(campo) != valor:
                        cache[campo] = valor
                        alteracoes += 1
    return alteracoes


def revisar_cache_traducoes_com_ia(
    registros: list[dict],
    cache: dict,
    *,
    ignorar_ausentes: bool = False,
) -> tuple[int, int]:
    """Review each changed cached translation once before generating decks."""
    revisados = 0
    corrigidos = 0
    for inicio in range(0, len(registros), BATCH_SIZE):
        lote_registros = registros[inicio:inicio + BATCH_SIZE]
        entradas = []
        entradas_por_chave = {}
        for registro in lote_registros:
            numero = registro['ID']
            frase_en = registro['Frase_EN']
            palavra_en = registro['Palavra_EN']
            for lang, config in IDIOMAS_CONFIG.items():
                cache_lang = config.get('cache_key', lang)
                chave_frase = f'{numero}_{frase_en}_{cache_lang}'
                chave_palavra = chave_cache_palavra(
                    numero,
                    palavra_en,
                    cache_lang,
                )
                frase = cache.get(chave_frase)
                palavra = cache.get(chave_palavra)
                if not (
                    valor_cache_traducao_valido(frase)
                    and valor_cache_traducao_valido(palavra)
                ):
                    if ignorar_ausentes:
                        continue
                    raise ValueError(
                        f'Tradução ausente antes da revisão: {numero}/{lang}.'
                    )

                frase_vocalizada = cache.get(
                    f'vocalizada_{chave_frase}',
                    '',
                )
                palavra_vocalizada = cache.get(
                    f'vocalizada_{chave_palavra}',
                    '',
                )
                frase_leitura_kana = cache.get(
                    f'leitura_kana_{chave_frase}',
                    '',
                )
                palavra_leitura_kana = cache.get(
                    f'leitura_kana_{chave_palavra}',
                    '',
                )
                assinatura = assinatura_revisao_traducao(
                    registro,
                    lang,
                    frase,
                    palavra,
                    frase_vocalizada,
                    palavra_vocalizada,
                    frase_leitura_kana,
                    palavra_leitura_kana,
                )
                chave_revisao = (
                    f'revisao_traducao_{VERSAO_REVISAO_TRADUCOES}_'
                    f'{numero}_{lang}'
                )
                if cache.get(chave_revisao) == assinatura:
                    continue

                chave = (numero, lang)
                entrada = {
                    'id': numero,
                    'lang': lang,
                    'idioma_destino': config['target'],
                    'frase_ingles': frase_en,
                    'palavra_ingles': palavra_en,
                    'frase_atual': frase,
                    'palavra_atual': palavra,
                }
                entradas.append(entrada)
                entradas_por_chave[chave] = {
                    'registro': registro,
                    'lang': lang,
                    'chave_frase': chave_frase,
                    'chave_palavra': chave_palavra,
                    'chave_revisao': chave_revisao,
                    'assinatura_anterior': assinatura,
                    'campos_anteriores': (
                        frase,
                        palavra,
                        frase_vocalizada,
                        palavra_vocalizada,
                        frase_leitura_kana,
                        palavra_leitura_kana,
                    ),
                }

        if not entradas:
            continue

        print(
            f'[i] Revisando {len(entradas)} traduções '
            f'(lote {inicio // BATCH_SIZE + 1}).'
        )
        respostas = revisar_lote_com_retentativas(entradas)
        respostas_por_chave = {}
        for resposta in respostas:
            try:
                chave = (
                    int(resposta['id']),
                    normalizar_codigo_idioma(resposta['lang']),
                )
            except (KeyError, TypeError, ValueError) as erro:
                raise ValueError(
                    f'Resposta de revisão sem ID/idioma válido: {resposta!r}'
                ) from erro
            if chave not in entradas_por_chave:
                raise ValueError(
                    f'A revisão retornou uma entrada não solicitada: {chave!r}.'
                )
            if chave in respostas_por_chave:
                raise ValueError(
                    f'A revisão duplicou a entrada {chave!r}.'
                )
            respostas_por_chave[chave] = resposta

        faltantes = set(entradas_por_chave) - set(respostas_por_chave)
        if faltantes:
            raise ValueError(
                'A revisão não retornou todos os itens solicitados: '
                f'{sorted(faltantes)!r}.'
            )

        resultados_validados = {}
        for chave, resposta in respostas_por_chave.items():
            lang = chave[1]
            resultados_validados[chave] = validar_resultado_traducao(
                {
                    campo: resposta.get(campo)
                    for campo in (
                        'frase_traduzida',
                        'palavra_traduzida',
                        'frase_vocalizada',
                        'palavra_vocalizada',
                        'frase_leitura_kana',
                        'palavra_leitura_kana',
                    )
                },
                IDIOMAS_CONFIG[lang]['target'],
                frase_ingles=entradas_por_chave[chave]['registro']['Frase_EN'],
                palavra_ingles=entradas_por_chave[chave]['registro']['Palavra_EN'],
            )

        for chave, resultado in resultados_validados.items():
            entrada = entradas_por_chave[chave]
            lang = entrada['lang']
            registro = entrada['registro']
            frase = resultado['frase_traduzida']
            palavra = resultado['palavra_traduzida']
            frase_vocalizada = resultado['frase_vocalizada']
            palavra_vocalizada = resultado['palavra_vocalizada']
            frase_leitura_kana = resultado['frase_leitura_kana']
            palavra_leitura_kana = resultado['palavra_leitura_kana']

            campos_atuais = (
                frase,
                palavra,
                frase_vocalizada,
                palavra_vocalizada,
                frase_leitura_kana,
                palavra_leitura_kana,
            )
            if campos_atuais != entrada['campos_anteriores']:
                corrigidos += 1
                print(
                    f'    [i] Tradução ajustada pelo revisor: '
                    f'{chave[0]}/{lang}.'
                )

            cache[entrada['chave_frase']] = frase
            cache[entrada['chave_palavra']] = palavra
            if lang == 'ar':
                cache[f"vocalizada_{entrada['chave_frase']}"] = (
                    frase_vocalizada
                )
                cache[f"vocalizada_{entrada['chave_palavra']}"] = (
                    palavra_vocalizada
                )
            elif lang == 'ja':
                cache[f"leitura_kana_{entrada['chave_frase']}"] = (
                    frase_leitura_kana
                )
                cache[f"leitura_kana_{entrada['chave_palavra']}"] = (
                    palavra_leitura_kana
                )

            cache[entrada['chave_revisao']] = assinatura_revisao_traducao(
                registro,
                lang,
                frase,
                palavra,
                frase_vocalizada,
                palavra_vocalizada,
                frase_leitura_kana,
                palavra_leitura_kana,
            )
            revisados += 1

        salvar_cache(cache)

    return revisados, corrigidos


_AR_SUN_LETTERS = {
    'ت', 'ث', 'د', 'ذ', 'ر', 'ز', 'س', 'ش', 'ص', 'ض', 'ط', 'ظ', 'ل', 'ن',
}
_AR_PROCLITIC_LETTERS = {'ب', 'و', 'ف', 'ك'}


def _ler_bloco_diacriticos_ar(texto: str, pos_letra: int) -> tuple[str, int]:
    fim = pos_letra + 1
    while fim < len(texto) and (
        '\u064b' <= texto[fim] <= '\u065f'
        or texto[fim] == '\u0670'
    ):
        fim += 1
    return texto[pos_letra + 1:fim], fim


def _eh_inicio_palavra_ar(texto: str, indice: int) -> bool:
    if indice == 0:
        return True
    anterior = texto[indice - 1]
    return anterior.isspace() or unicodedata.category(anterior).startswith('P')


def _converter_arabe_vocalizado(texto: str, tabela_letras: dict) -> str:
    """
    Função base responsável por converter o texto árabe vocalizado (com harakāt)
    em caracteres latinos utilizando a tabela especificada (DIN 31635 ou ALA-LC).
    """
    if not re.search(r'[\u064b-\u0652\u0670]', texto):
        raise ValueError(
            'A transliteração/romanização árabe exige a forma vocalizada com harakāt.'
        )

    resultado = []
    letras_mater = {'ا', 'و', 'ي', 'ى'}
    vogais_curtas = {'\u064e': 'a', '\u064f': 'u', '\u0650': 'i'}
    vogais_longas = {
        ('\u064e', 'ا'): 'ā',
        ('\u064e', 'ى'): 'ā',
        ('\u064f', 'و'): 'ū',
        ('\u0650', 'ي'): 'ī',
    }
    indice = 0

    while indice < len(texto):
        caractere = texto[indice]
        if caractere.isspace() or unicodedata.category(caractere).startswith('P'):
            resultado.append(caractere)
            indice += 1
            continue
        if texto.startswith('الِا', indice):
            resultado.append(
                f"{tabela_letras.get('ا', 'a')}"
                f"{tabela_letras.get('ل', 'l')}-i"
            )
            indice += len('الِا')
            continue
        if caractere in _AR_DIACRITICOS or caractere == '\u0651':
            indice += 1
            continue

        sinais, fim_sinais = _ler_bloco_diacriticos_ar(texto, indice)
        inicio_palavra = _eh_inicio_palavra_ar(texto, indice)

        # Assimilação do artigo definido 'ال' com letras solares (الحروف الشمسية)
        # tanto no início da palavra quanto após proclíticas (بِ، وَ، فَ، كَ).
        apos_proclitica = False
        if not inicio_palavra and caractere == 'ا' and not sinais:
            pos_prev = indice - 1
            while pos_prev >= 0 and (
                '\u064b' <= texto[pos_prev] <= '\u065f' or texto[pos_prev] == '\u0670'
            ):
                pos_prev -= 1
            if (
                pos_prev >= 0
                and texto[pos_prev] in _AR_PROCLITIC_LETTERS
                and _eh_inicio_palavra_ar(texto, pos_prev)
                and (
                    texto[pos_prev + 1:indice] in {'\u064e', '\u0650'}
                    or (texto[pos_prev] == 'ك' and texto[pos_prev + 1:indice] == '\u064e')
                )
            ):
                apos_proclitica = True

        if (inicio_palavra or apos_proclitica) and caractere == 'ا' and not sinais:
            if indice + 1 < len(texto) and texto[indice + 1] == 'ل':
                sinais_lam, fim_lam = _ler_bloco_diacriticos_ar(texto, indice + 1)
                if not any(
                    s in vogais_curtas or s in {'\u064b', '\u064c', '\u064d', '\u0651'}
                    for s in sinais_lam
                ) and fim_lam < len(texto):
                    letra_sun = texto[fim_lam]
                    sinais_sun, fim_sun = _ler_bloco_diacriticos_ar(texto, fim_lam)
                    if letra_sun in _AR_SUN_LETTERS and '\u0651' in sinais_sun:
                        prefixo_art = '-' if apos_proclitica else 'a'
                        som_sun = tabela_letras.get(letra_sun, letra_sun)
                        vogal_sun = next(
                            (vogais_curtas[s] for s in sinais_sun if s in vogais_curtas),
                            '',
                        )
                        tanwin_sun = next(
                            (s for s in ('\u064b', '\u064c', '\u064d') if s in sinais_sun),
                            '',
                        )
                        if tanwin_sun:
                            vogal_sun = _AR_DIACRITICOS[tanwin_sun]
                        prox_idx = fim_sun
                        prox_letra = texto[prox_idx:prox_idx + 1]
                        sinais_prox, fim_prox = (
                            _ler_bloco_diacriticos_ar(texto, prox_idx)
                            if prox_letra
                            else ('', prox_idx)
                        )
                        prox_tem_vogal = any(
                            s in vogais_curtas or s in {'\u064b', '\u064c', '\u064d'}
                            for s in sinais_prox
                        )
                        vogal_longa_sun = next(
                            (
                                vogais_longas[(s, prox_letra)]
                                for s in sinais_sun
                                if (s, prox_letra) in vogais_longas
                                and not prox_tem_vogal
                            ),
                            '',
                        )
                        if tanwin_sun == '\u064b' and prox_letra in {'ا', 'ى'}:
                            prox_idx = fim_prox
                        elif vogal_longa_sun:
                            vogal_sun = vogal_longa_sun
                            prox_idx = fim_prox
                        resultado.append(f'{prefixo_art}{som_sun}-{som_sun}{vogal_sun}')
                        indice = prox_idx
                        continue
                    elif apos_proclitica and '\u0652' in sinais_lam:
                        resultado.append(f"-{tabela_letras.get('ل', 'l')}-")
                        indice = fim_lam
                        continue

        # Preposição لِ + ال -> لِلْ / لِلشَّ (ex.: لِلشَّرِكَةِ -> li-sh-sharikati)
        if inicio_palavra and caractere == 'ل' and sinais == '\u0650' and fim_sinais < len(texto) and texto[fim_sinais] == 'ل':
            sinais_lam2, fim_lam2 = _ler_bloco_diacriticos_ar(texto, fim_sinais)
            if not any(s in vogais_curtas or s in {'\u064b', '\u064c', '\u064d', '\u0651'} for s in sinais_lam2) and fim_lam2 < len(texto):
                letra_sun = texto[fim_lam2]
                sinais_sun, fim_sun = _ler_bloco_diacriticos_ar(texto, fim_lam2)
                if letra_sun in _AR_SUN_LETTERS and '\u0651' in sinais_sun:
                    som_sun = tabela_letras.get(letra_sun, letra_sun)
                    vogal_sun = next((vogais_curtas[s] for s in sinais_sun if s in vogais_curtas), '')
                    prox_idx = fim_sun
                    prox_letra = texto[prox_idx:prox_idx + 1]
                    sinais_prox, fim_prox = _ler_bloco_diacriticos_ar(texto, prox_idx) if prox_letra else ('', prox_idx)
                    prox_tem_vogal = any(s in vogais_curtas or s in {'\u064b', '\u064c', '\u064d'} for s in sinais_prox)
                    vogal_longa_sun = next(
                        (vogais_longas[(s, prox_letra)] for s in sinais_sun if (s, prox_letra) in vogais_longas and not prox_tem_vogal),
                        '',
                    )
                    if vogal_longa_sun:
                        vogal_sun = vogal_longa_sun
                        prox_idx = fim_prox
                    resultado.append(f'li-{som_sun}-{som_sun}{vogal_sun}')
                    indice = prox_idx
                    continue

        base = tabela_letras.get(caractere, caractere)
        if '\u0651' in sinais and base:
            base += base

        vogal = next(
            (vogais_curtas[sinal] for sinal in sinais if sinal in vogais_curtas),
            '',
        )
        tanwin = next(
            (sinal for sinal in ('\u064b', '\u064c', '\u064d') if sinal in sinais),
            '',
        )
        if tanwin:
            vogal = _AR_DIACRITICOS[tanwin]

        proximo_indice = fim_sinais
        proxima_letra = texto[proximo_indice:proximo_indice + 1]
        sinais_proxima, fim_sinais_proxima = (
            _ler_bloco_diacriticos_ar(texto, proximo_indice)
            if proxima_letra
            else ('', proximo_indice)
        )
        proxima_tem_vogal = any(
            sinal in vogais_curtas or sinal in {'\u064b', '\u064c', '\u064d'}
            for sinal in sinais_proxima
        )
        vogal_longa = next(
            (
                vogais_longas[(sinal, proxima_letra)]
                for sinal in sinais
                if (sinal, proxima_letra) in vogais_longas
                and not proxima_tem_vogal
            ),
            '',
        )

        # Hamzat al-wasl inicial sem diacrítico (ex.: اسْتِرْدَادًا -> istirdādan, اعْذِرْنِي -> i'ḏirnī)
        if inicio_palavra and caractere == 'ا' and not sinais and proxima_letra != 'ل' and '\u0652' in sinais_proxima:
            vogal_terceira = ''
            if fim_sinais_proxima < len(texto):
                sinais_terceira, _ = _ler_bloco_diacriticos_ar(texto, fim_sinais_proxima)
                if '\u064f' in sinais_terceira:
                    vogal_terceira = 'u'
            base = 'u' if vogal_terceira == 'u' else 'i'

        if caractere == 'ة':
            if sinais:
                base = 't'
            elif resultado and resultado[-1] in {'a', 'ā', 'an', 'un', 'in', 'i', 'u'}:
                base = ''
            else:
                base = 'a'

        if caractere == 'ا' and '\u064b' in sinais:
            base = ''
            if resultado and resultado[-1] == 'a':
                resultado.pop()

        if tanwin == '\u064b' and proxima_letra in {'ا', 'ى'}:
            proximo_indice = fim_sinais_proxima
        elif vogal_longa:
            vogal = vogal_longa
            proximo_indice = fim_sinais_proxima
        elif caractere in letras_mater and indice > 0:
            anterior = texto[indice - 1]
            if anterior == '\u064b':
                base = ''

        resultado.append(base)
        resultado.append(vogal)
        indice = proximo_indice

    return ''.join(resultado).strip()

def _romanizar_arabe_vocalizado(texto: str) -> str:
    """Gera a Romanização ALA-LC / ONU para o Árabe."""
    return _converter_arabe_vocalizado(texto, _AR_ROMANIZACAO)

def _transliterar_arabe_din31635(texto: str) -> str:
    """Gera a Transliteração Técnica DIN 31635 para o Árabe."""
    return _converter_arabe_vocalizado(texto, _AR_DIN31635)

def _validar_vocalizacao_arabe(texto: str, texto_vocalizado: str) -> None:
    # Garante que o texto possui pelo menos alguns diacríticos
    if not re.search(r'[\u064b-\u0652\u0670]', texto_vocalizado):
        raise ValueError('A leitura árabe não contém harakāt.')

    equivalencias_alif = str.maketrans({'أ': 'ا', 'إ': 'ا', 'آ': 'ا', 'ٱ': 'ا'})

    def normalizar_base(valor: str, remover_tanwin_alif: bool = False) -> str:
        normalizado = unicodedata.normalize('NFC', valor)
        if remover_tanwin_alif:
            # Aceita divergência exclusiva de alif suporte do tanwin fatḥ (اً / ًا vs ausência do ا)
            normalizado = re.sub(r'ا\u064b|\u064bا', '', normalizado)
        normalizado = normalizado.translate(equivalencias_alif)
        return ''.join(
            caractere
            for caractere in normalizado
            if not caractere.isspace()
            and caractere != '\u0640'
            and unicodedata.category(caractere)[0] not in {'M', 'P'}
        )

    if normalizar_base(texto) != normalizar_base(texto_vocalizado) and (
        normalizar_base(texto, remover_tanwin_alif=True)
        != normalizar_base(texto_vocalizado, remover_tanwin_alif=True)
    ):
        raise ValueError(
            'A forma vocalizada árabe alterou o texto traduzido; '
            'a geração será interrompida para evitar divergência.'
        )


_ZH_DI_NOUN_COMPOUNDS = frozenset({
    '地方', '地点', '地区', '地址', '地图', '地铁', '地球', '地板', '地面', '地下',
    '地上', '地步', '地道', '地带', '地形', '地毯', '基地', '场地', '当地', '本地',
    '实地', '土地', '耕地', '草地', '沙地', '湿地', '山地', '工地', '墓地', '雪地',
    '冰地', '目的地', '所在地', '殖民地', '发源地', '根据地', '天地', '大地', '外地',
    '内地', '异地', '各地', '遍地', '满地', '就地', '原地', '特地', '特意', '暗地',
    '背地', '质地', '余地', '境地', '田地', '阵地', '领地', '绿地', '空地', '平地',
    '洼地', '盆地', '极地', '地震', '地产', '房地产', '地中海', '地主', '地位', '地势',
    '地狱', '地牢', '地雷', '地瓜', '地摊', '地段', '地盘', '地契', '地税', '地租',
    '地磁', '地壳', '地心', '地质', '地理', '地貌', '地标', '地名', '地界', '地坪',
    '地砖', '地暖', '地库', '地窖', '地沟', '地洞', '地缝', '地皮', '地基', '地脚',
    '地平', '地大', '见地', '谢地', '扫地', '高地', '低地', '林地', '菜地', '花地',
    '园地', '产地', '圣地', '宝地', '胜地', '福地',
})

_ZH_DEI_PRONOUN_PREFIXES = ('我', '你', '您', '他', '她', '它', '们', '还', '就', '总', '须', '也', '都', '只', '可')
_ZH_DEI_FOLLOW_EXCLUSIONS = ('到', '了', '分', '奖', '病', '意', '知', '益', '出', '罪', '力', '体', '当', '手', '空', '失')
_ZH_DE_VERB_COMPOUNDS = frozenset({
    '得到', '得出', '得奖', '得分', '得意', '得体', '得当', '得力', '得手', '得罪',
    '得知', '得益', '得病', '得空', '得过', '得失', '获得', '赢得', '取得', '应得',
    '求得', '测得', '购得', '寻得', '录得', '制得', '相得', '难得', '了得', '自得',
    '不得', '不得不',
})


def _eh_composto_em(texto: str, idx: int, compostos: frozenset[str]) -> bool:
    for tam in (4, 3, 2):
        for inicio in range(max(0, idx - tam + 1), idx + 1):
            fim = inicio + tam
            if fim <= len(texto) and texto[inicio:fim] in compostos:
                return True
    return False


def _romanizar_mandarim(texto: str) -> str:
    if not re.search(r'[\u3400-\u4dbf\u4e00-\u9fff]', texto):
        return ''
    silabas_char = lazy_pinyin(
        texto,
        style=Style.TONE,
        errors=lambda trecho: list(trecho),
        strict=False,
    )
    if len(silabas_char) == len(texto):
        for i, ch in enumerate(texto):
            if ch == '地' and silabas_char[i] != 'de':
                if not _eh_composto_em(texto, i, _ZH_DI_NOUN_COMPOUNDS) and i > 0 and '\u4e00' <= texto[i - 1] <= '\u9fff':
                    silabas_char[i] = 'de'
            elif ch == '得':
                prox = texto[i + 1:i + 2]
                prev = texto[i - 1:i]
                if _eh_composto_em(texto, i, _ZH_DE_VERB_COMPOUNDS):
                    continue
                if prev in _ZH_DEI_PRONOUN_PREFIXES and prox and prox not in _ZH_DEI_FOLLOW_EXCLUSIONS and not unicodedata.category(prox).startswith('P'):
                    if not (prev == '得' or (i >= 2 and texto[i - 2:i + 1] in {'值得', '记得', '觉得', '懂得', '变得', '使得', '舍得', '免得', '省得', '懒得'})):
                        silabas_char[i] = 'děi'
                elif silabas_char[i] != 'de' and prev and '\u4e00' <= prev <= '\u9fff':
                    silabas_char[i] = 'de'

    tokens = []
    ascii_buf = ''
    for ch, sil in zip(texto, silabas_char):
        if ch.isspace():
            if ascii_buf:
                tokens.append(ascii_buf)
                ascii_buf = ''
            continue
        if unicodedata.category(ch).startswith('P'):
            if ascii_buf:
                tokens.append(ascii_buf)
                ascii_buf = ''
            if tokens:
                tokens[-1] += sil
            else:
                tokens.append(sil)
            continue
        if '\u3400' <= ch <= '\u4dbf' or '\u4e00' <= ch <= '\u9fff':
            if ascii_buf:
                tokens.append(ascii_buf)
                ascii_buf = ''
            tokens.append(sil)
        else:
            ascii_buf += sil
    if ascii_buf:
        tokens.append(ascii_buf)
    return ' '.join(tokens).strip()


def _gerar_romanizacao_base(
    texto: str,
    lang: str,
    texto_leitura: str = '',
) -> str:
    """Create the unsimplified learner-oriented romanization."""
    if not texto:
        return ''
    if lang == 'zh':
        return _romanizar_mandarim(texto)
    if lang == 'ja':
        return _romanizar_japones(texto, texto_leitura)
    if lang == 'ru':
        return _romanizar_russo(texto)
    if lang == 'ar':
        _validar_vocalizacao_arabe(texto, texto_leitura)
        return _romanizar_arabe_vocalizado(texto_leitura)
    return ''


def gerar_transliteracao(
    texto: str,
    lang: str,
    texto_leitura: str = '',
) -> str:
    """Compatibility wrapper for callers using the previous function name."""
    return _gerar_romanizacao_base(texto, lang, texto_leitura)

# ==============================================================================
# 4. FUNÇÃO DE AUDITORIA LINGUÍSTICA
# ==============================================================================
def _validar_leitura_kana_japonesa(
    valor: str,
    campo: str,
    texto_referencia: str = '',
) -> None:
    if (
        not isinstance(valor, str)
        or not re.search(r'[\u3040-\u30ff]', valor)
        or re.search(r'[\u3400-\u9fff]', valor)
    ):
        raise ValueError(
            f'O campo {campo} precisa conter somente a leitura '
            'japonesa em kana para a romanização.'
        )
    if campo == 'frase_leitura_kana' and isinstance(texto_referencia, str):
        ref_limpo = re.sub(r'[\s\W_]+', '', texto_referencia)
        kana_limpo = re.sub(r'[\s\W_]+', '', valor)
        if '〜' in valor and '〜' not in texto_referencia:
            raise ValueError(
                'O campo frase_leitura_kana trouxe marcador de palavra em vez da frase completa.'
            )
        if len(ref_limpo) >= 12 and len(kana_limpo) < int(len(ref_limpo) * 0.55):
            raise ValueError(
                'O campo frase_leitura_kana veio truncado ou resumido em relação à frase traduzida.'
            )


_RE_EMOJI = re.compile(
    r'[\U0001F000-\U0001FAFF\u2600-\u27BF\u2300-\u23FF\u2B00-\u2BFF\uFE0F\u200D]'
)
_RE_TAG_ESTILO_TRADUCAO = re.compile(
    r'\((?:natural|informal|formal|literal|lit\.?|g[íi]ria|jarg[ãa]o|met[áa]fora|'
    r'sarcasmo|profissional|coloquial|casual|t[ée]cnico|slang|uk|us|br|spain|france|canada)'
    r'(?:\s+[^)]{0,30})?\)',
    re.IGNORECASE,
)


_SCRIPTS_ESCRITA_ALVO = {
    'ar': re.compile(r'[\u0600-\u06ff]'),
    'zh': re.compile(r'[\u3400-\u4dbf\u4e00-\u9fff]'),
    'ja': re.compile(r'[\u3040-\u30ff\u3400-\u9fff]'),
    'ru': re.compile(r'[\u0400-\u04ff]'),
}


def _codigo_idioma_do_destino(idioma_destino: str) -> str | None:
    if idioma_destino.startswith('Modern Standard Arabic'):
        return 'ar'
    if idioma_destino.startswith('Standard Mandarin'):
        return 'zh'
    if idioma_destino.startswith('Standard Japanese'):
        return 'ja'
    if idioma_destino.startswith('Standard Russian'):
        return 'ru'
    return None


def validar_resultado_traducao(
    resultado: dict,
    idioma_destino: str,
    frase_ingles: str = '',
    palavra_ingles: str = '',
) -> dict:
    if not isinstance(resultado, dict):
        raise ValueError('A resposta da tradução não é um objeto JSON.')

    codigo_destino = _codigo_idioma_do_destino(idioma_destino)
    arabic = codigo_destino == 'ar'
    japanese = codigo_destino == 'ja'
    padrao_escrita = _SCRIPTS_ESCRITA_ALVO.get(codigo_destino or '')
    for campo in (
        'frase_traduzida',
        'palavra_traduzida',
        'frase_vocalizada',
        'palavra_vocalizada',
        'frase_leitura_kana',
        'palavra_leitura_kana',
    ):
        valor = resultado.get(campo)
        if not isinstance(valor, str):
            raise ValueError(f'O campo {campo} está ausente ou não é texto.')
        leitura_japonesa_obrigatoria = japanese and campo in {
            'frase_leitura_kana',
            'palavra_leitura_kana',
        }
        if leitura_japonesa_obrigatoria:
            texto_ref = (
                resultado.get('frase_traduzida', '')
                if campo == 'frase_leitura_kana'
                else resultado.get('palavra_traduzida', '')
            )
            _validar_leitura_kana_japonesa(valor, campo, texto_ref)
        if campo in {'frase_traduzida', 'palavra_traduzida'}:
            if not valor.strip():
                raise ValueError(f'O campo {campo} veio vazio.')
            if _RE_EMOJI.search(valor):
                raise ValueError(f'O campo {campo} contém emoji proibido.')
            if _RE_TAG_ESTILO_TRADUCAO.search(valor):
                raise ValueError(
                    f'O campo {campo} contém tag metalinguística proibida '
                    '(ex.: natural/informal/jargão).'
                )
            if padrao_escrita and not padrao_escrita.search(valor):
                raise ValueError(
                    f'O campo {campo} não contém a escrita esperada ({codigo_destino}).'
                )
    if (
        frase_ingles
        and len(frase_ingles.split()) >= 3
        and resultado['frase_traduzida'].strip().casefold()
        == frase_ingles.strip().casefold()
    ):
        raise ValueError('A frase traduzida repetiu o texto em inglês sem traduzir.')
    if (
        palavra_ingles
        and padrao_escrita
        and resultado['palavra_traduzida'].strip().casefold()
        == palavra_ingles.strip().casefold()
    ):
        raise ValueError('A palavra traduzida repetiu o termo em inglês.')
    if any(
        'erro de tradução' in resultado[campo].casefold()
        for campo in ('frase_traduzida', 'palavra_traduzida')
    ):
        raise ValueError('O modelo retornou o marcador de falha de tradução.')

    if arabic:
        frase_invalida = False
        palavra_invalida = False
        try:
            _validar_vocalizacao_arabe(
                resultado['frase_traduzida'],
                resultado['frase_vocalizada'],
            )
        except ValueError:
            frase_invalida = True
        try:
            _validar_vocalizacao_arabe(
                resultado['palavra_traduzida'],
                resultado['palavra_vocalizada'],
            )
        except ValueError:
            palavra_invalida = True

        if frase_invalida or palavra_invalida:
            print(
                '    [Auto-correção] Corrigindo divergência de vocalização '
                'no árabe...'
            )
            f_voc, p_voc = reparar_vocalizacao_arabe(
                resultado['frase_traduzida'],
                resultado['palavra_traduzida'],
            )
            try:
                if frase_invalida:
                    resultado['frase_vocalizada'] = f_voc
                    _validar_vocalizacao_arabe(
                        resultado['frase_traduzida'],
                        resultado['frase_vocalizada'],
                    )
                if palavra_invalida:
                    resultado['palavra_vocalizada'] = p_voc
                    _validar_vocalizacao_arabe(
                        resultado['palavra_traduzida'],
                        resultado['palavra_vocalizada'],
                    )
            except ValueError:
                if PROVEDOR_IA != 'nanogpt':
                    raise
                f_voc, p_voc = reparar_vocalizacao_arabe(
                    resultado['frase_traduzida'],
                    resultado['palavra_traduzida'],
                    modelo='google/gemini-3-flash-preview',
                )
                if frase_invalida:
                    resultado['frase_vocalizada'] = f_voc
                    _validar_vocalizacao_arabe(
                        resultado['frase_traduzida'],
                        resultado['frase_vocalizada'],
                    )
                if palavra_invalida:
                    resultado['palavra_vocalizada'] = p_voc
                    _validar_vocalizacao_arabe(
                        resultado['palavra_traduzida'],
                        resultado['palavra_vocalizada'],
                    )

    return resultado

def chamar_lmstudio(prompt: str, instrucao_sistema: str) -> str:
    if cliente_lmstudio is None:
        raise ErroProvedorPermanente(
            'Fallback LM Studio não está habilitado.'
        )
    try:
        resposta = cliente_lmstudio.chat.completions.create(
            model=LM_STUDIO_MODEL,
            messages=[
                {"role": "system", "content": instrucao_sistema},
                {"role": "user", "content": prompt}
            ],
            response_format={"type": "json_object"},
            temperature=0.0
        )
        return resposta.choices[0].message.content
    except Exception as erro_lm:
        raise RuntimeError(
            f'Falha na API Gemini e no fallback LM Studio: {type(erro_lm).__name__}. '
            'Confira se o servidor local está ativo e acessível.'
        ) from erro_lm


def chamar_ia_com_fallback(prompt: str, modelo: str | None = None) -> str:
    global CHAMADAS_GEMINI_NA_EXECUCAO, GEMINI_COTA_ESGOTADA
    modelo_escolhido = modelo or modelo_ia
    instrucao_sistema = (
        "Você é um especialista linguístico. Responda APENAS com um objeto JSON válido. "
        "Não inclua markdown, explicações ou texto fora do JSON."
    )

    if GEMINI_COTA_ESGOTADA and cliente_lmstudio is not None:
        return chamar_lmstudio(prompt, instrucao_sistema)

    if client is None and cliente_lmstudio is None:
        raise ErroProvedorPermanente(
            'Chave da API ausente. Verifique NANOGPT_API_KEY ou GEMINI_API_KEY no arquivo .env.'
        )
    if client is None:
        return chamar_lmstudio(prompt, instrucao_sistema)

    retentou_cota_temporaria = False
    fallback_seguranca_usado = False
    tentativas_429 = 0
    tentativas_servidor = 0
    while True:
        try:
            CHAMADAS_GEMINI_NA_EXECUCAO += 1
            resposta = client.chat.completions.create(
                model=modelo_escolhido,
                messages=[
                    {"role": "system", "content": instrucao_sistema},
                    {"role": "user", "content": prompt}
                ],
                response_format={"type": "json_object"},
                temperature=0.0
            )
            GEMINI_COTA_ESGOTADA = False
            return resposta.choices[0].message.content
        except Exception as erro_api:
            status_http = getattr(erro_api, 'status_code', None)
            if status_http == 429:
                detalhes = str(erro_api)
                espera = re.search(
                    r'Please retry in\s+([0-9hms.]+)',
                    detalhes,
                    flags=re.IGNORECASE,
                )
                segundos_espera = _segundos_ate_retentativa(detalhes)
                cota_diaria_explicita = (
                    'free_tier' in detalhes.casefold()
                    or 'resource_exhausted' in detalhes.casefold()
                    or segundos_espera is not None
                )
                if (
                    PROVEDOR_IA != 'gemini'
                    and not cota_diaria_explicita
                    and cliente_lmstudio is None
                    and tentativas_429 < 4
                ):
                    tentativas_429 += 1
                    atraso_429 = min(30.0, 3.0 * (2 ** (tentativas_429 - 1)))
                    print(
                        f'    [!] Limite temporário ({PROVEDOR_IA}); aguardando '
                        f'{atraso_429:.1f}s antes de retentar '
                        f'({tentativas_429}/4)...'
                    )
                    time.sleep(atraso_429)
                    continue
                GEMINI_COTA_ESGOTADA = True
                if (
                    cliente_lmstudio is None
                    and not retentou_cota_temporaria
                    and segundos_espera is not None
                    and 0 < segundos_espera <= 60
                ):
                    retentou_cota_temporaria = True
                    print(
                        f'    [!] Limite temporário ({PROVEDOR_IA}); aguardando '
                        f'{segundos_espera:.1f}s antes de uma nova tentativa.'
                    )
                    time.sleep(segundos_espera)
                    continue
                orientacao_espera = (
                    f" O provedor informou para tentar novamente em "
                    f"{espera.group(1).rstrip('.')}."
                    if espera
                    else " Consulte o tempo de liberação ou saldo do provedor."
                )
                if cliente_lmstudio is None:
                    raise ErroCotaProvedor(
                        f"A cota/limite do provedor ({PROVEDOR_IA}) foi atingido após "
                        f"{CHAMADAS_GEMINI_NA_EXECUCAO} chamadas tentadas nesta "
                        "execução. Nenhuma nova chamada será feita agora."
                        f"{orientacao_espera}"
                    ) from erro_api
                print(
                    f'    [!] Cota do provedor ({PROVEDOR_IA}) atingida; usando o fallback local '
                    'LM Studio habilitado explicitamente.'
                    f'{orientacao_espera}'
                )
            if status_http == 400 and PROVEDOR_IA == 'nanogpt' and not fallback_seguranca_usado:
                detalhes_400 = str(erro_api).casefold()
                resp_400 = getattr(erro_api, 'response', None)
                texto_resp_400 = str(getattr(resp_400, 'text', '') or '').casefold()
                if (
                    'content_policy_violation' in detalhes_400
                    or 'content_policy_violation' in texto_resp_400
                    or 'safety filter' in detalhes_400
                    or 'safety filter' in texto_resp_400
                    or 'content_filter' in detalhes_400
                    or 'content_filter' in texto_resp_400
                ):
                    modelo_fallback = os.getenv(
                        'NANOGPT_MODEL_SAFETY_FALLBACK',
                        MODELOS_HIBRIDOS_NANOGPT.get('de', 'deepseek/deepseek-v4.1-flash'),
                    ).strip()
                    if modelo_fallback and modelo_escolhido != modelo_fallback:
                        fallback_seguranca_usado = True
                        print(
                            f'    [!] Filtro de segurança do modelo ({modelo_escolhido}) '
                            f'bloqueou este lote; alternando para {modelo_fallback}...'
                        )
                        modelo_escolhido = modelo_fallback
                        continue
            if status_http in {400, 401, 402, 403, 404, 422}:
                raise ErroProvedorPermanente(
                    f'API ({PROVEDOR_IA}/{modelo_escolhido}) recusou a solicitação (HTTP {status_http}). '
                    'Verifique sua chave, saldo ou ID do modelo no .env.'
                ) from erro_api

            if status_http in {500, 502, 503, 504} and tentativas_servidor < 2:
                tentativas_servidor += 1
                espera_servidor = 2 * tentativas_servidor
                print(
                    f'    [!] Erro temporário do servidor ({PROVEDOR_IA}, HTTP {status_http}); '
                    f'aguardando {espera_servidor}s antes de tentar novamente...'
                )
                time.sleep(espera_servidor)
                continue

            if cliente_lmstudio is None:
                raise

            if status_http != 429:
                print(
                    f'    [!] Provedor {PROVEDOR_IA} indisponível temporariamente; fallback LM Studio '
                    'habilitado explicitamente.'
                )

            break

    # O fallback local é opt-in para não esconder falhas de configuração.
    return chamar_lmstudio(prompt, instrucao_sistema)

def reparar_vocalizacao_arabe(
    frase_traduzida: str,
    palavra_traduzida: str,
    *,
    modelo: str | None = None,
) -> tuple[str, str]:
    """
    Ask the language model to add harakāt without changing the Arabic text.
    The caller validates the returned strings before accepting them.
    """
    prompt = f"""
    Sua tarefa é APENAS adicionar os sinais de vogais (harakāt) ao texto em Árabe fornecido.
    REGRA RÍGIDA: NÃO altere, adicione ou remova NENHUMA letra base ou palavra.

    Retorne EXATAMENTE o JSON:
    {{
        "frase_vocalizada": "...",
        "palavra_vocalizada": "..."
    }}

    TEXTOS ORIGINAIS EM ÁRABE:
    - Frase: "{frase_traduzida}"
    - Palavra: "{palavra_traduzida}"
    """
    modelo_ar = modelo or (modelo_para_idioma_hibrido('ar') if PROVEDOR_IA == 'nanogpt' else None)
    texto_json = chamar_ia_com_fallback(prompt, modelo=modelo_ar)
    resposta = json.loads(texto_json)
    if not isinstance(resposta, dict):
        raise ValueError('A resposta da vocalização árabe precisa ser um objeto JSON.')

    frase_vocalizada = resposta.get('frase_vocalizada')
    palavra_vocalizada = resposta.get('palavra_vocalizada')
    if not isinstance(frase_vocalizada, str) or not isinstance(
        palavra_vocalizada,
        str,
    ):
        raise ValueError(
            'A resposta da vocalização árabe precisa conter '
            'frase_vocalizada e palavra_vocalizada como texto.'
        )
    return frase_vocalizada, palavra_vocalizada


def _extrair_json_bruto(texto: str) -> str:
    """Strip optional markdown code fences returned by OpenAI-compatible gateways."""
    if not isinstance(texto, str) or not texto.strip():
        raise ValueError('A IA retornou uma resposta vazia.')
    limpo = texto.strip()
    if limpo.startswith('```'):
        limpo = re.sub(r'^```(?:json)?\s*', '', limpo, flags=re.IGNORECASE)
        limpo = re.sub(r'\s*```$', '', limpo)
    return limpo.strip()


def traduzir_tudo_com_ia(frase_en: str, palavra_en: str, idioma_destino: str) -> dict:
    prompt = f"""
    Traduza do inglês para '{idioma_destino}'. Retorne EXATAMENTE o seguinte formato JSON:
    {{
        "frase_traduzida": "...",
        "palavra_traduzida": "...",
        "frase_vocalizada": "...",
        "palavra_vocalizada": "...",
        "frase_leitura_kana": "...",
        "palavra_leitura_kana": "..."
    }}

    DADOS ORIGINAIS:
    - Frase: "{frase_en}"
    - Palavra Isolada: "{palavra_en}"

    REGRAS RÍGIDAS:
    1. Em árabe padrão moderno, preencha os campos '_vocalizada' acrescentando harakāt.
    2. Em japonês, preencha os campos '_leitura_kana' com a leitura em katakana.
    3. Para outros idiomas, deixe os campos de vocalização e kana como strings vazias "".
    4. Nunca inclua tags como (natural), (informal), (formal), (literal), markdown (**),
       emojis ou avisos de erro. Use Espanhol da Espanha (es-ES) e Francês da França (fr-FR).
    """

    modelo_ar = modelo_para_idioma_hibrido('ar') if PROVEDOR_IA == 'nanogpt' else None
    texto_json = chamar_ia_com_fallback(prompt, modelo=modelo_ar)
    try:
        resultado = json.loads(_extrair_json_bruto(texto_json))
        return validar_resultado_traducao(
            resultado,
            idioma_destino,
            frase_ingles=frase_en,
            palavra_ingles=palavra_en,
        )
    except json.JSONDecodeError:
        raise ValueError("A IA não retornou um JSON válido.")

def traduzir_lote_com_ia(itens: list[dict], modelo: str | None = None) -> list[dict]:
    if not itens:
        return []

    entradas_prompt = [
        {
            'id': item['id'],
            'lang': item['lang'],
            'idioma_destino': item['idioma_destino'],
            'frase_ingles': item['frase_ingles'],
            'palavra_ingles': item['palavra_ingles'],
            'frase_existente': item.get('frase_existente', ''),
            'palavra_existente': item.get('palavra_existente', ''),
        }
        for item in itens
    ]

    prompt = f"""
    Para cada entrada abaixo, traduza para o 'idioma_destino'.
    Retorne um objeto JSON contendo APENAS a chave "traducoes", que é uma lista de objetos contendo:
    id, lang, frase_traduzida, palavra_traduzida, frase_vocalizada, palavra_vocalizada, frase_leitura_kana, palavra_leitura_kana.

    REGRAS RÍGIDAS:
    1. Em árabe padrão moderno, preencha os campos '_vocalizada' acrescentando harakāt.
    2. Em japonês, preencha os campos '_leitura_kana' com a leitura em katakana.
    3. Para outros idiomas, deixe os campos de vocalização e kana como strings vazias "".
    4. Se frase_existente ou palavra_existente estiver preenchida, copie-a
       EXATAMENTE para o campo traduzido correspondente; não a reformule.
    5. Gere a vocalização/leitura auxiliar para corresponder exatamente aos
       textos traduzidos que serão gravados.
    6. Nunca inclua tags como (natural), (informal), (formal), (literal), markdown (**),
       emojis ou avisos de erro. Use Espanhol da Espanha (es-ES) e Francês da França (fr-FR).
    7. Em japonês (ja) e chinês (zh), escreva números por extenso no alfabeto do idioma
       (ex.: 二十九, 三十五, 五十点五) em vez de apenas algarismos arábicos no campo
       palavra_traduzida, e em termos técnicos de programação inclua escrita no alfabeto alvo
       (katakana em ja, hanzi em zh, cirílico em ru).

    Entradas:
    {json.dumps(entradas_prompt, ensure_ascii=False)}
    """

    modelo_ar = modelo_para_idioma_hibrido('ar') if PROVEDOR_IA == 'nanogpt' else None
    texto_json = chamar_ia_com_fallback(prompt, modelo=modelo_ar) if modelo is None else chamar_ia_com_fallback(prompt, modelo=modelo)
    try:
        payload = json.loads(_extrair_json_bruto(texto_json))
    except json.JSONDecodeError:
        raise ValueError("A IA falhou em retornar um lote JSON válido.")

    itens_traducao = payload.get('traducoes')
    if not isinstance(itens_traducao, list):
        raise ValueError('A resposta do lote precisa conter uma lista "traducoes".')

    traducoes = []
    for item in itens_traducao:
        if not isinstance(item, dict):
            raise ValueError('Cada tradução do lote precisa ser um objeto.')
        traducoes.append(item)
    return traducoes


def revisar_lote_com_ia(itens: list[dict]) -> list[dict]:
    entradas_prompt = [
        {
            'id': item['id'],
            'lang': item['lang'],
            'idioma_destino': item['idioma_destino'],
            'frase_original': item['frase_ingles'],
            'palavra_original': item['palavra_ingles'],
            'frase_atual': item['frase_atual'],
            'palavra_atual': item['palavra_atual'],
        }
        for item in itens
    ]
    prompt = f"""
    Revise cada tradução existente comparando-a com o inglês original.
    Corrija erros de sentido, omissões, gramática, concordância, naturalidade
    ou variante regional. Preserve nomes próprios, intenção, registro e
    informação do original; não acrescente detalhes. Para a palavra isolada,
    use a forma apropriada ao contexto da frase.

    Retorne APENAS um JSON com a chave "traducoes", contendo exatamente um
    objeto para cada entrada, com os campos id, lang, frase_traduzida,
    palavra_traduzida, frase_vocalizada, palavra_vocalizada,
    frase_leitura_kana e palavra_leitura_kana.

    Mantenha os IDs e idiomas recebidos. Em árabe padrão moderno, forneça
    vocalização com harakāt que preserve exatamente as letras da tradução.
    Em japonês, forneça leituras em kana correspondentes ao texto traduzido.
    Nos demais idiomas, vocalização e kana devem ser strings vazias.
    Não inclua tags como (natural), (informal), (formal), markdown (**),
    emojis, comentários, diagnósticos ou texto fora do JSON.
    Use Espanhol da Espanha (es-ES) e Francês da França (fr-FR).

    Entradas:
    {json.dumps(entradas_prompt, ensure_ascii=False)}
    """
    modelo_ar = modelo_para_idioma_hibrido('ar') if PROVEDOR_IA == 'nanogpt' else None
    texto_json = chamar_ia_com_fallback(prompt, modelo=modelo_ar)
    try:
        payload = json.loads(texto_json)
    except json.JSONDecodeError as erro:
        raise ValueError('A revisão da IA não retornou JSON válido.') from erro
    if not isinstance(payload, dict) or not isinstance(
        payload.get('traducoes'),
        list,
    ):
        raise ValueError(
            'A resposta da revisão precisa conter uma lista "traducoes".'
        )
    if any(not isinstance(item, dict) for item in payload['traducoes']):
        raise ValueError('Cada item revisado precisa ser um objeto JSON.')
    return payload['traducoes']


def revisar_lote_com_retentativas(itens: list[dict]) -> list[dict]:
    for tentativa in range(1, MAX_TENTATIVAS_CORRECAO_LOTE + 1):
        try:
            return revisar_lote_com_ia(itens)
        except ErroProvedorPermanente:
            raise
        except Exception as erro:
            if tentativa == MAX_TENTATIVAS_CORRECAO_LOTE:
                raise RuntimeError(
                    'Revisão de traduções interrompida após '
                    f'{tentativa} tentativas: {erro}'
                ) from erro
            espera = 5 * tentativa
            print(
                f'    [!] Falha na revisão do lote: {erro}. '
                f'Tentando novamente em {espera}s...'
            )
            time.sleep(espera)
    raise RuntimeError('A revisão de traduções terminou sem resultado.')


def traduzir_com_retentativas(frase_en: str, palavra_en: str, idioma_destino: str, numero_registro: int, lang: str) -> dict:
    tentativa = 0
    while tentativa < 3:
        try:
            return traduzir_tudo_com_ia(frase_en, palavra_en, idioma_destino)
        except ErroProvedorPermanente:
            raise
        except Exception as e:
            tentativa += 1
            espera = 5 * tentativa
            print(f"    [!] Erro na tradução (registro {numero_registro}, {lang}): {e}. Tentando novamente em {espera}s...")
            time.sleep(espera)
    raise RuntimeError(f"Registro {numero_registro} abortado após falhas consecutivas para proteger o cache de erros de tradução.")

def traduzir_lote_com_retentativas(
    itens: list[dict],
    modelo: str | None = None,
) -> list[dict]:
    tentativa = 0
    while tentativa < 3:
        try:
            return (
                traduzir_lote_com_ia(itens)
                if modelo is None
                else traduzir_lote_com_ia(itens, modelo=modelo)
            )
        except ErroProvedorPermanente:
            raise
        except Exception as e:
            tentativa += 1
            espera = 5 * tentativa
            print(f"    [!] Erro no processamento de lote: {e}. Tentando novamente em {espera}s...")
            time.sleep(espera)
    raise RuntimeError("Lote abortado para não propagar erros no cache.")



# ==========================================
# 4. MOTORES DE CACHE E TRADUÇÃO INSISTENTE (ANTI-FALHA)
# ==========================================
DIRETORIO_BASE = os.path.dirname(os.path.abspath(__file__))
CACHE_ARQUIVO = os.path.join(DIRETORIO_BASE, "cache_traducoes.json")
arquivo_progresso = os.path.join(DIRETORIO_BASE, "progresso.txt")
TOTAL_BLOCOS = 608
FRASES_POR_BLOCO = 10
TOTAL_REGISTROS = TOTAL_BLOCOS * FRASES_POR_BLOCO


def chave_cache_palavra(numero: int, palavra: str, cache_lang: str) -> str:
    return f"palavra_{numero}_{palavra.lower()}_{cache_lang}"


def assinatura_revisao_traducao(
    registro: dict,
    lang: str,
    frase: str,
    palavra: str,
    frase_vocalizada: str,
    palavra_vocalizada: str,
    frase_leitura_kana: str,
    palavra_leitura_kana: str,
) -> str:
    conteudo = {
        'versao': VERSAO_REVISAO_TRADUCOES,
        'modelo': modelo_ia,
        'idioma': lang,
        'idioma_destino': IDIOMAS_CONFIG[lang]['target'],
        'frase_original': registro['Frase_EN'],
        'palavra_original': registro['Palavra_EN'],
        'frase': frase,
        'palavra': palavra,
        'frase_vocalizada': frase_vocalizada,
        'palavra_vocalizada': palavra_vocalizada,
        'frase_leitura_kana': frase_leitura_kana,
        'palavra_leitura_kana': palavra_leitura_kana,
    }
    serializado = json.dumps(
        conteudo,
        ensure_ascii=False,
        sort_keys=True,
        separators=(',', ':'),
    )
    return hashlib.sha256(serializado.encode('utf-8')).hexdigest()


def preparar_pastas_audio(
    diretorio_base: str = DIRETORIO_BASE,
    *,
    idiomas: set[str] | None = None,
) -> tuple[str, dict[str, str]]:
    pasta_audios = os.path.join(diretorio_base, "audios_poliglota")
    os.makedirs(pasta_audios, exist_ok=True)
    pastas_idiomas = {}
    for lang in IDIOMAS_CONFIG:
        if idiomas is not None and lang not in idiomas:
            continue
        pasta_lang = os.path.join(pasta_audios, lang)
        os.makedirs(pasta_lang, exist_ok=True)
        pastas_idiomas[lang] = pasta_lang
    return pasta_audios, pastas_idiomas


def preparar_pastas_audios_palavras(
    diretorio_base: str = DIRETORIO_BASE,
    *,
    idiomas: set[str] | None = None,
) -> tuple[str, dict[str, str]]:
    """Create separated folders for isolated vocabulary word audios."""
    pasta_palavras = os.path.join(diretorio_base, "audios_poliglota", "palavras")
    os.makedirs(pasta_palavras, exist_ok=True)
    pastas_idiomas = {}
    for lang in IDIOMAS_CONFIG:
        if idiomas is not None and lang not in idiomas:
            continue
        pasta_lang = os.path.join(pasta_palavras, lang)
        os.makedirs(pasta_lang, exist_ok=True)
        pastas_idiomas[lang] = pasta_lang
    return pasta_palavras, pastas_idiomas


def carregar_cache():
    if not os.path.exists(CACHE_ARQUIVO):
        return {}

    with open(CACHE_ARQUIVO, 'r', encoding='utf-8') as f:
        cache = json.load(f)
    if not isinstance(cache, dict):
        raise ValueError(f'O cache precisa ser um objeto JSON: {CACHE_ARQUIVO}')
    return cache


def _ler_falhas_traducao_arquivo(caminho: str) -> tuple[set[tuple[int, str]], str]:
    with open(caminho, 'r', encoding='utf-8') as arquivo:
        conteudo = arquivo.read()

    falhas = set()
    for numero_linha, linha in enumerate(conteudo.splitlines(), 1):
        if 'Pendentes:' not in linha:
            continue
        pendentes = linha.split('Pendentes:', 1)[1]
        encontrados = re.findall(
            r'(?<!\d)(\d+)/([A-Za-z][A-Za-z_-]*)',
            pendentes,
        )
        if not encontrados:
            raise ValueError(
                f'Não foi possível interpretar {caminho}, '
                f'linha {numero_linha}: {linha.rstrip()}'
            )
        for numero, lang in encontrados:
            try:
                falhas.add(
                    (int(numero), normalizar_codigo_idioma(lang))
                )
            except ValueError as erro:
                raise ValueError(
                    f'Idioma inválido no log de falhas, '
                    f'linha {numero_linha}: {lang!r}.'
                ) from erro
    return falhas, conteudo


def carregar_falhas_traducao() -> set[tuple[int, str]]:
    caminho = os.path.join(DIRETORIO_BASE, 'falhas_traducao.txt')
    if not os.path.exists(caminho):
        return set()
    falhas, _ = _ler_falhas_traducao_arquivo(caminho)
    return falhas


def reconciliar_falhas_traducao(
    registros: list[dict],
    cache: dict,
    caminho: str | None = None,
) -> tuple[int, int]:
    """Remove from falhas_traducao.txt entries now complete in cache."""
    caminho_log = caminho or os.path.join(DIRETORIO_BASE, 'falhas_traducao.txt')
    if not os.path.exists(caminho_log):
        return 0, 0

    falhas, conteudo_anterior = _ler_falhas_traducao_arquivo(caminho_log)
    registros_por_id = {registro['ID']: registro for registro in registros}
    pendentes_restantes = set()
    resolvidas = 0
    for numero, lang in sorted(falhas):
        registro = registros_por_id.get(numero)
        if registro is not None and cache_idioma_completo(registro, lang, cache):
            resolvidas += 1
        else:
            pendentes_restantes.add((numero, lang))

    if pendentes_restantes:
        resumo = ', '.join(
            f'{numero}/{lang}'
            for numero, lang in sorted(pendentes_restantes)
        )
        novo_conteudo = f'Lote incompleto/falho. Pendentes: {resumo}\n'
    else:
        novo_conteudo = ''

    if novo_conteudo != conteudo_anterior:
        caminho_tmp = f'{caminho_log}.tmp'
        with open(caminho_tmp, 'w', encoding='utf-8') as arquivo:
            arquivo.write(novo_conteudo)
        os.replace(caminho_tmp, caminho_log)

    return resolvidas, len(pendentes_restantes)


def valor_cache_traducao_valido(valor) -> bool:
    return (
        isinstance(valor, str)
        and bool(valor.strip())
        and 'erro de tradução' not in valor.casefold()
    )

def valor_cache_traducao_valido_para_idioma(
    valor,
    lang: str,
    texto_ingles: str = '',
    *,
    is_frase: bool = False,
) -> bool:
    """Validate cached translation string including target script and English-echo checks."""
    if not valor_cache_traducao_valido(valor):
        return False
    padrao_escrita = _SCRIPTS_ESCRITA_ALVO.get(lang)
    if padrao_escrita and not padrao_escrita.search(valor):
        return False
    if (
        is_frase
        and texto_ingles
        and len(texto_ingles.split()) >= 3
        and valor.strip().casefold() == texto_ingles.strip().casefold()
    ):
        return False
    return True


def salvar_cache(cache):
    temp_path = f"{CACHE_ARQUIVO}.tmp"
    for tentativa in range(3):
        try:
            with open(temp_path, 'w', encoding='utf-8') as f:
                json.dump(cache, f, ensure_ascii=False, indent=4)
                f.flush()
                os.fsync(f.fileno())
            os.replace(temp_path, CACHE_ARQUIVO)
            return
        except PermissionError:
            if tentativa == 2:
                if os.path.exists(temp_path):
                    os.remove(temp_path)
                raise
            time.sleep(0.2)
        except Exception:
            if os.path.exists(temp_path):
                os.remove(temp_path)
            raise


def cache_idioma_completo(registro: dict, lang: str, cache: dict) -> bool:
    numero = registro['ID']
    frase_en = registro['Frase_EN']
    palavra_en = registro['Palavra_EN']
    config = IDIOMAS_CONFIG[lang]
    cache_lang = config.get('cache_key', lang)
    chave_frase = f'{numero}_{frase_en}_{cache_lang}'
    chave_palavra = chave_cache_palavra(numero, palavra_en, cache_lang)
    frase = cache.get(chave_frase)
    palavra = cache.get(chave_palavra)
    if not (
        valor_cache_traducao_valido(frase)
        and valor_cache_traducao_valido(palavra)
    ):
        return False
    padrao_escrita = _SCRIPTS_ESCRITA_ALVO.get(lang)
    if padrao_escrita and (
        not padrao_escrita.search(frase) or not padrao_escrita.search(palavra)
    ):
        return False
    if (
        len(frase_en.split()) >= 3
        and frase.strip().casefold() == frase_en.strip().casefold()
    ):
        return False

    vocalizada_frase = cache.get(f'vocalizada_{chave_frase}', '')
    vocalizada_palavra = cache.get(f'vocalizada_{chave_palavra}', '')
    leitura_frase = cache.get(f'leitura_kana_{chave_frase}', '')
    leitura_palavra = cache.get(f'leitura_kana_{chave_palavra}', '')
    try:
        if lang == 'ar':
            _validar_vocalizacao_arabe(frase, vocalizada_frase)
            _validar_vocalizacao_arabe(palavra, vocalizada_palavra)
            gerar_campos_foneticos(frase, lang, vocalizada_frase)
            gerar_campos_foneticos(palavra, lang, vocalizada_palavra)
        elif lang == 'ja':
            if not (
                valor_cache_traducao_valido(leitura_frase)
                and valor_cache_traducao_valido(leitura_palavra)
            ):
                return False
            _validar_leitura_kana_japonesa(
                leitura_frase,
                'frase_leitura_kana',
                frase,
            )
            _validar_leitura_kana_japonesa(
                leitura_palavra,
                'palavra_leitura_kana',
                palavra,
            )
            gerar_campos_foneticos(frase, lang, leitura_frase)
            gerar_campos_foneticos(palavra, lang, leitura_palavra)
        else:
            gerar_campos_foneticos(frase, lang)
            gerar_campos_foneticos(palavra, lang)
    except (TypeError, ValueError):
        return False
    return True


def aplicar_traducoes_lote(
    entradas: list[dict],
    traducoes: list[dict],
    cache: dict,
    chaves_ja_recebidas: set[tuple[int, str]] | None = None,
) -> tuple[set[tuple[int, str]], dict[tuple[int, str], str]]:
    chaves_ja_recebidas = chaves_ja_recebidas or set()
    entradas_por_chave = {
        (entrada['id'], entrada['lang']): entrada
        for entrada in entradas
    }
    recebidas = set()
    falhas_validacao = {}
    for traducao in traducoes:
        try:
            lang_resposta = normalizar_codigo_idioma(traducao['lang'])
            numero_resposta = int(traducao['id'])
        except (KeyError, TypeError, ValueError) as erro:
            raise ValueError(
                f'Resposta de tradução sem ID/idioma reconhecido: {traducao!r}'
            ) from erro
        chave = (numero_resposta, lang_resposta)
        entrada = entradas_por_chave.get(chave)
        if entrada is None:
            if chave in chaves_ja_recebidas:
                continue
            raise ValueError(
                f'A resposta da API não corresponde a uma entrada '
                f'solicitada: {chave!r}.'
            )
        traducao['lang'] = lang_resposta
        if '_erro_validacao' in traducao:
            falhas_validacao[chave] = traducao['_erro_validacao']
            continue

        config = IDIOMAS_CONFIG[lang_resposta]
        try:
            campos_traducao = {
                'frase_traduzida': traducao.get('frase_traduzida'),
                'palavra_traduzida': traducao.get('palavra_traduzida'),
                'frase_vocalizada': traducao.get('frase_vocalizada'),
                'palavra_vocalizada': traducao.get('palavra_vocalizada'),
                'frase_leitura_kana': traducao.get('frase_leitura_kana'),
                'palavra_leitura_kana': traducao.get('palavra_leitura_kana'),
            }
            forcar_retraducao = entrada.get('forcar_retraducao', False)
            lang = entrada['lang']
            frase_ok = valor_cache_traducao_valido_para_idioma(
                entrada.get('frase_existente'),
                lang,
                entrada.get('frase_ingles', ''),
                is_frase=True,
            )
            palavra_ok = valor_cache_traducao_valido_para_idioma(
                entrada.get('palavra_existente'),
                lang,
                entrada.get('palavra_ingles', ''),
                is_frase=False,
            )
            if not forcar_retraducao and frase_ok:
                campos_traducao['frase_traduzida'] = entrada['frase_existente']
            if not forcar_retraducao and palavra_ok:
                campos_traducao['palavra_traduzida'] = entrada['palavra_existente']
            resultado = validar_resultado_traducao(
                campos_traducao,
                config['target'],
                frase_ingles=entrada.get('frase_ingles', ''),
                palavra_ingles=entrada.get('palavra_ingles', ''),
            )
            numero = entrada['id']
            cache_lang = config.get('cache_key', entrada['lang'])
            chave_frase = f"{numero}_{entrada['frase_ingles']}_{cache_lang}"
            chave_palavra = chave_cache_palavra(
                numero,
                entrada['palavra_ingles'],
                cache_lang,
            )
            frase = resultado['frase_traduzida']
            palavra = resultado['palavra_traduzida']
            if not forcar_retraducao:
                if valor_cache_traducao_valido_para_idioma(
                    cache.get(chave_frase),
                    lang,
                    entrada.get('frase_ingles', ''),
                    is_frase=True,
                ):
                    frase = cache[chave_frase]
                if valor_cache_traducao_valido_para_idioma(
                    cache.get(chave_palavra),
                    lang,
                    entrada.get('palavra_ingles', ''),
                    is_frase=False,
                ):
                    palavra = cache[chave_palavra]
            vocalizada_frase = resultado['frase_vocalizada']
            vocalizada_palavra = resultado['palavra_vocalizada']
            leitura_frase = resultado['frase_leitura_kana']
            leitura_palavra = resultado['palavra_leitura_kana']
            atualizar_cache_fonetico(
                cache,
                chave_frase,
                chave_palavra,
                lang,
                frase,
                palavra,
                vocalizada_frase or leitura_frase,
                vocalizada_palavra or leitura_palavra,
            )
        except (TypeError, ValueError) as erro_validacao:
            falhas_validacao[chave] = str(erro_validacao)
            continue

        cache[chave_frase] = frase
        cache[chave_palavra] = palavra
        atualizar_cache_fonetico(
            cache,
            chave_frase,
            chave_palavra,
            lang,
            frase,
            palavra,
            vocalizada_frase or leitura_frase,
            vocalizada_palavra or leitura_palavra,
        )
        if lang == 'ar':
            cache[f'vocalizada_{chave_frase}'] = vocalizada_frase
            cache[f'vocalizada_{chave_palavra}'] = vocalizada_palavra
        elif lang == 'ja':
            cache[f'leitura_kana_{chave_frase}'] = leitura_frase
            cache[f'leitura_kana_{chave_palavra}'] = leitura_palavra
        recebidas.add(chave)

    return recebidas, falhas_validacao


def _executar_sublote_com_divisao_binaria(
    entradas: list[dict],
    cache: dict,
    *,
    modelo: str | None = None,
) -> tuple[set[tuple[int, str]], dict[tuple[int, str], str], bool]:
    """Translate a batch cleanly, bisecting large failing batches before single-item fallback."""
    entradas_por_chave = {
        (entrada['id'], entrada['lang']): entrada
        for entrada in entradas
    }
    recebidas: set[tuple[int, str]] = set()
    falhas_validacao: dict[tuple[int, str], str] = {}
    entradas_pendentes = list(entradas)
    houve_divisao_ou_falha = False

    for tentativa in range(MAX_TENTATIVAS_CORRECAO_LOTE):
        try:
            traducoes = (
                traduzir_lote_com_retentativas(entradas_pendentes)
                if modelo is None
                else traduzir_lote_com_retentativas(
                    entradas_pendentes,
                    modelo=modelo,
                )
            )
        except ErroProvedorPermanente:
            raise
        except Exception as erro_lote:
            houve_divisao_ou_falha = True
            if len(entradas_pendentes) <= 1:
                falhas_validacao[
                    (entradas_pendentes[0]['id'], entradas_pendentes[0]['lang'])
                ] = str(erro_lote)
                break
            if len(entradas_pendentes) > 4:
                meio = len(entradas_pendentes) // 2
                print(
                    f'    [!] Lote de {len(entradas_pendentes)} itens falhou '
                    f'({erro_lote}); dividindo em {meio} + '
                    f'{len(entradas_pendentes) - meio}...'
                )
                for sublote in (
                    entradas_pendentes[:meio],
                    entradas_pendentes[meio:],
                ):
                    rec_s, fal_s, _ = _executar_sublote_com_divisao_binaria(
                        sublote,
                        cache,
                        modelo=modelo,
                    )
                    recebidas.update(rec_s)
                    falhas_validacao.update(fal_s)
                break

            print(
                f'    [!] Sublote de {len(entradas_pendentes)} itens falhou '
                f'({erro_lote}); isolando itens individualmente...'
            )
            for entrada_unica in entradas_pendentes:
                chave_unica = (entrada_unica['id'], entrada_unica['lang'])
                try:
                    trad_unica = (
                        traduzir_lote_com_retentativas([entrada_unica])
                        if modelo is None
                        else traduzir_lote_com_retentativas(
                            [entrada_unica],
                            modelo=modelo,
                        )
                    )
                    rec_u, fal_u = aplicar_traducoes_lote(
                        [entrada_unica],
                        trad_unica,
                        cache,
                        recebidas,
                    )
                    recebidas.update(rec_u)
                    falhas_validacao.update(fal_u)
                    if rec_u:
                        salvar_cache(cache)
                except ErroProvedorPermanente:
                    raise
                except Exception as erro_item:
                    falhas_validacao[chave_unica] = str(erro_item)
            break

        recebidas_na_tentativa, falhas_na_tentativa = aplicar_traducoes_lote(
            entradas_pendentes,
            traducoes,
            cache,
            recebidas,
        )
        recebidas.update(recebidas_na_tentativa)
        falhas_validacao.update(falhas_na_tentativa)
        if recebidas_na_tentativa:
            salvar_cache(cache)

        faltantes = set(entradas_por_chave) - recebidas
        if not faltantes or tentativa + 1 == MAX_TENTATIVAS_CORRECAO_LOTE:
            break

        print(
            f'    [!] {len(faltantes)} tradução(ões) incompleta(s); '
            f'retentando somente os itens pendentes '
            f'({tentativa + 2}/{MAX_TENTATIVAS_CORRECAO_LOTE}).'
        )
        time.sleep(min(5.0, max(0.5, PAUSA_ENTRE_LOTES_SEGUNDOS)))
        entradas_pendentes = [
            entradas_por_chave[chave]
            for chave in sorted(faltantes)
        ]

    return recebidas, falhas_validacao, houve_divisao_ou_falha


def preencher_cache_com_lotes(
    registros: list[dict],
    cache: dict,
    falhas_prioritarias: set[tuple[int, str]] | None = None,
    *,
    batch_size: int | None = None,
    idiomas: set[str] | None = None,
    modelo: str | None = None,
    hibrido: bool = False,
) -> None:
    tamanho_lote = BATCH_SIZE if batch_size is None else batch_size
    if tamanho_lote < 1:
        raise ValueError('O tamanho do lote precisa ser maior que zero.')
    falhas_prioritarias = falhas_prioritarias or set()
    idiomas_ativos = {
        lang: config
        for lang, config in IDIOMAS_CONFIG.items()
        if idiomas is None or lang in idiomas
    }
    registros_ordenados = sorted(
        registros,
        key=lambda registro: not any(
            (registro['ID'], lang) in falhas_prioritarias
            for lang in idiomas_ativos
        ),
    )
    for inicio in range(0, len(registros_ordenados), tamanho_lote):
        registros_lote = registros_ordenados[inicio:inicio + tamanho_lote]
        entradas = []
        cache_alterado = False
        for registro in registros_lote:
            numero = registro['ID']
            frase_en = registro['Frase_EN']
            palavra_en = registro['Palavra_EN']
            for lang, config in idiomas_ativos.items():
                cache_lang = config.get('cache_key', lang)
                chave_frase = f'{numero}_{frase_en}_{cache_lang}'
                chave_palavra = chave_cache_palavra(numero, palavra_en, cache_lang)
                if cache_idioma_completo(registro, lang, cache):
                    cache_alterado |= atualizar_cache_fonetico(
                        cache,
                        chave_frase,
                        chave_palavra,
                        lang,
                        cache[chave_frase],
                        cache[chave_palavra],
                        cache.get(f'vocalizada_{chave_frase}', '')
                        or cache.get(f'leitura_kana_{chave_frase}', ''),
                        cache.get(f'vocalizada_{chave_palavra}', '')
                        or cache.get(f'leitura_kana_{chave_palavra}', ''),
                    )
                    continue
                frase_valida = valor_cache_traducao_valido_para_idioma(
                    cache.get(chave_frase),
                    lang,
                    frase_en,
                    is_frase=True,
                )
                palavra_valida = valor_cache_traducao_valido_para_idioma(
                    cache.get(chave_palavra),
                    lang,
                    palavra_en,
                    is_frase=False,
                )
                forcar_retraducao = (
                    (numero, lang) in falhas_prioritarias
                    or not frase_valida
                    or not palavra_valida
                )
                entradas.append({
                    'id': numero,
                    'lang': lang,
                    'idioma_destino': config['target'],
                    'frase_ingles': frase_en,
                    'palavra_ingles': palavra_en,
                    'frase_existente': cache.get(chave_frase, '') if (not forcar_retraducao and frase_valida) else '',
                    'palavra_existente': cache.get(chave_palavra, '') if (not forcar_retraducao and palavra_valida) else '',
                    'forcar_retraducao': forcar_retraducao,
                })

        if cache_alterado:
            salvar_cache(cache)
        if not entradas:
            continue

        entradas_por_chave = {
            (entrada['id'], entrada['lang']): entrada
            for entrada in entradas
        }
        recebidas: set[tuple[int, str]] = set()
        falhas_validacao: dict[tuple[int, str], str] = {}
        erro_lote_irrecuperavel = False

        if hibrido and modelo is None:
            grupos_modelo: dict[str, list[dict]] = {}
            for entrada in entradas:
                alvo = modelo_para_idioma_hibrido(entrada['lang'])
                grupos_modelo.setdefault(alvo, []).append(entrada)
            for modelo_grupo, sub_entradas in grupos_modelo.items():
                rec_g, fal_g, teve_falha = _executar_sublote_com_divisao_binaria(
                    sub_entradas,
                    cache,
                    modelo=modelo_grupo,
                )
                recebidas.update(rec_g)
                falhas_validacao.update(fal_g)
                erro_lote_irrecuperavel |= teve_falha
        else:
            rec_g, fal_g, erro_lote_irrecuperavel = _executar_sublote_com_divisao_binaria(
                entradas,
                cache,
                modelo=modelo,
            )
            recebidas.update(rec_g)
            falhas_validacao.update(fal_g)

        if recebidas and not erro_lote_irrecuperavel and PAUSA_ENTRE_LOTES_SEGUNDOS > 0:
            print(
                f"Pausa de {PAUSA_ENTRE_LOTES_SEGUNDOS:g}s para respeitar o "
                f"limite do provedor ({PROVEDOR_IA})..."
            )
            time.sleep(PAUSA_ENTRE_LOTES_SEGUNDOS)

        faltantes = set(entradas_por_chave) - recebidas
        if faltantes:
            resumo = ', '.join(
                f'{numero}/{lang}'
                + (
                    f' ({falhas_validacao[(numero, lang)]})'
                    if (numero, lang) in falhas_validacao
                    else ''
                )
                for numero, lang in sorted(faltantes)
            )
            print(f"⚠️ Atenção: A API retornou um lote incompleto. Pendentes: {resumo}. Registrando e pulando...")
            caminho_log_falhas = os.path.join(
                DIRETORIO_BASE,
                'falhas_traducao.txt',
            )
            with open(caminho_log_falhas, 'a', encoding='utf-8') as f:
                f.write(f"Lote incompleto/falho. Pendentes: {resumo}\n")
            continue


def validar_base_anki(linhas):
    if len(linhas) != TOTAL_REGISTROS:
        raise ValueError(
            f'A base Anki precisa ter {TOTAL_REGISTROS} linhas; encontrei {len(linhas)}.'
        )

    registros = []
    temas_por_bloco = {}
    for indice, linha in enumerate(linhas, 1):
        partes = extrair_partes_linha(linha)
        if len(partes) != 9 or not partes[0].isdigit():
            raise ValueError(
                f'Linha {indice} inválida: esperava 9 colunas e um ID numérico.'
            )

        numero_registro = int(partes[0])
        if numero_registro != indice:
            raise ValueError(
                f'ID fora de sequência na linha {indice}: encontrei {numero_registro}.'
            )

        tema = partes[1]
        if not tema or 'indefinido' in tema.casefold():
            raise ValueError(f'O registro {numero_registro} não tem tema válido.')
        numero_bloco = (numero_registro - 1) // FRASES_POR_BLOCO + 1
        tema_anterior = temas_por_bloco.setdefault(numero_bloco, tema)
        if tema_anterior != tema:
            raise ValueError(
                f'O bloco {numero_bloco} possui temas diferentes entre suas dez frases.'
            )

        frase_en = partes[4]
        if not frase_en or 'Tema:' in frase_en:
            raise ValueError(f'A frase em inglês do registro {numero_registro} é inválida.')

        registros.append({
            'ID': numero_registro,
            'Tema': tema,
            'Palavra_EN': partes[2],
            'Palavra_PT': partes[3],
            'Frase_EN': frase_en,
            'Frase_PT': partes[6],
        })
    return registros


def validar_cache_completo(
    registros,
    cache,
    idiomas: set[str] | None = None,
):
    idiomas_ativos = {
        lang: config
        for lang, config in IDIOMAS_CONFIG.items()
        if idiomas is None or lang in idiomas
    }
    faltantes_por_idioma = {lang: [] for lang in idiomas_ativos}
    campos_foneticos_invalidos = []
    for registro in registros:
        numero_registro = registro['ID']
        chave_base = f"{numero_registro}_{registro['Frase_EN']}"
        for lang, config in idiomas_ativos.items():
            cache_lang = config.get('cache_key', lang)
            chave_palavra = chave_cache_palavra(
                numero_registro,
                registro['Palavra_EN'],
                cache_lang,
            )
            chaves = (
                f'{chave_base}_{cache_lang}',
                chave_palavra,
            )
            if lang in IDIOMAS_COM_FONETICA:
                chaves += (
                    f'romanizacao_{chave_base}_{cache_lang}',
                    f'romanizacao_{chave_palavra}',
                )
            if lang == 'ar':
                chaves += (
                    f'vocalizada_{chave_base}_{cache_lang}',
                    f'vocalizada_{chave_palavra}',
                )
            elif lang == 'ja':
                chaves += (
                    f'leitura_kana_{chave_base}_{cache_lang}',
                    f'leitura_kana_{chave_palavra}',
                )
            if any(
                not valor_cache_traducao_valido(cache.get(chave))
                for chave in chaves
            ):
                faltantes_por_idioma[lang].append(numero_registro)
                continue

            if lang == 'ja':
                try:
                    _validar_leitura_kana_japonesa(
                        cache.get(
                            f'leitura_kana_{chave_base}_{cache_lang}',
                            '',
                        ),
                        'frase_leitura_kana',
                    )
                    _validar_leitura_kana_japonesa(
                        cache.get(f'leitura_kana_{chave_palavra}', ''),
                        'palavra_leitura_kana',
                    )
                except ValueError as erro:
                    campos_foneticos_invalidos.append(
                        f'{numero_registro}/ja: {erro}'
                    )
                    continue

            if lang not in IDIOMAS_COM_FONETICA:
                continue

            chave_frase = f'{chave_base}_{cache_lang}'
            leitura_frase = cache.get(
                f'vocalizada_{chave_frase}',
                '',
            ) or cache.get(f'leitura_kana_{chave_frase}', '')
            leitura_palavra = cache.get(
                f'vocalizada_{chave_palavra}',
                '',
            ) or cache.get(f'leitura_kana_{chave_palavra}', '')
            try:
                for chave, texto, leitura in (
                    (chave_frase, cache[chave_frase], leitura_frase),
                    (
                        chave_palavra,
                        cache[chave_palavra],
                        leitura_palavra,
                    ),
                ):
                    transliteracao, romanizacao = gerar_campos_foneticos(
                        texto,
                        lang,
                        leitura,
                    )
                    esperado = {
                        f'translit_{chave}': transliteracao,
                        f'romanizacao_{chave}': romanizacao,
                    }
                    for campo, valor_esperado in esperado.items():
                        if cache.get(campo) != valor_esperado:
                            campos_foneticos_invalidos.append(
                                f'{numero_registro}/{lang}: {campo}'
                            )
            except (TypeError, ValueError) as erro:
                campos_foneticos_invalidos.append(
                    f'{numero_registro}/{lang}: {erro}'
                )

    idiomas_incompletos = {
        lang: ids
        for lang, ids in faltantes_por_idioma.items()
        if ids
    }
    if idiomas_incompletos or campos_foneticos_invalidos:
        resumo = '; '.join(
            f'{lang}: {len(ids)} registros ausentes (ex.: {", ".join(map(str, ids[:5]))})'
            for lang, ids in idiomas_incompletos.items()
        )
        detalhes_foneticos = (
            'Campos fonéticos inconsistentes: '
            + '; '.join(campos_foneticos_invalidos[:10])
            if campos_foneticos_invalidos
            else ''
        )
        detalhes = '; '.join(
            detalhe
            for detalhe in (resumo, detalhes_foneticos)
            if detalhe
        )
        raise ValueError(
            'Cache incompleto ou inconsistente; nenhum pacote será montado. '
            f'{detalhes}'
        )

# ==========================================
# MOTORES DE CACHE E TRADUÇÃO INSISTENTE (COM RESPIRO DINÂMICO) E CAMUFLAGEM
# ==========================================
USER_AGENTS_CAMUFLAGEM = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/16.0 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64; rv:109.0) Gecko/20100101 Firefox/119.0",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:108.0) Gecko/20100101 Firefox/108.0"
]

#async def traduzir_com_insistencia(texto: str, config_code: str):

 #   tentativa = 1
#    tempo_base_respiro = 3.0
"""
    while True:
        try:
            await asyncio.sleep(random.uniform(1.0, 2.5))
            resultado = await asyncio.wait_for(
                asyncio.to_thread(
                    GoogleTranslator(source='en', target=config_code).translate,
                    texto,
                ),
                timeout=25,
            )

            if isinstance(resultado, str):
                texto_limpo = limpar_texto(resultado)
                erros_bloqueados = (
                    'error',
                    'exception',
                    'timeout',
                    'limit exceeded',
                    'too many requests',
                )
                if texto_limpo and not any(
                    erro in texto_limpo.casefold() for erro in erros_bloqueados
                ):
                    return texto_limpo

            raise ValueError('Resposta vazia ou inválida.')
        except Exception as erro:
            espera_dinamica = min(
                tempo_base_respiro * (1.3 ** min(tentativa, 8)),
                45.0,
            )
            print(
                f"    [!] Falha no motor de tradução ({config_code}). "
                f"Tentativa {tentativa}: {erro}. "
                f"Pausa de {espera_dinamica:.1f}s..."
            )
            await asyncio.sleep(espera_dinamica)
            tentativa += 1

"""
async def gerar_audio_com_insistencia(
    texto: str,
    caminho: str,
    voz: str,
    rate: str = '+0%',
):
    """Generate a non-empty MP3, allowing longer utterances more time."""
    if not isinstance(texto, str) or not texto.strip():
        raise ValueError('O texto do áudio não pode estar vazio.')
    if os.path.isfile(caminho) and os.path.getsize(caminho) > 0:
        return True

    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    caminho_temporario = f'{caminho}.tmp'
    timeout_segundos = min(180, max(45, 30 + len(texto) * 0.2))
    tentativa = 1
    espera = 2
    limite_tentativas = 5
    while tentativa <= limite_tentativas:
        try:
            comunicador = (
                edge_tts.Communicate(texto, voz)
                if rate == '+0%'
                else edge_tts.Communicate(texto, voz, rate=rate)
            )
            await asyncio.wait_for(
                comunicador.save(caminho_temporario),
                timeout=timeout_segundos,
            )
            if not os.path.isfile(caminho_temporario) or os.path.getsize(
                caminho_temporario
            ) == 0:
                raise IOError('Edge TTS não criou um arquivo de áudio válido.')
            os.replace(caminho_temporario, caminho)
            return True
        except Exception as e:
            if os.path.exists(caminho_temporario):
                os.remove(caminho_temporario)
            if tentativa == limite_tentativas:
                raise RuntimeError(
                    f'Falha ao gerar áudio em {caminho} após '
                    f'{limite_tentativas} tentativas.'
                ) from e
            print(
                f"    [!] Alerta EdgeTTS ({voz}). Tentativa {tentativa}: "
                f"{e}. Aguardando..."
            )
            await asyncio.sleep(espera)

        tentativa += 1
        espera = min(espera + 2, 20)

    raise RuntimeError(f'Falha ao gerar áudio em {caminho}.')


def _filtrar_registros_cli(
    registros: list[dict],
    limite: int | None = None,
    ate_id: int | None = None,
) -> list[dict]:
    resultado = registros
    if ate_id is not None:
        if ate_id < 1:
            raise ValueError('--ate-id precisa ser maior que zero.')
        resultado = [r for r in resultado if r['ID'] <= ate_id]
    if limite is not None:
        if limite < 1:
            raise ValueError('O limite de registros precisa ser maior que zero.')
        resultado = resultado[:limite]
    return resultado


async def _gerar_audios_cache_tipo(
    caminho_arquivo: str,
    *,
    tipo: str,
    cache: dict | None = None,
    diretorio_base: str = DIRETORIO_BASE,
    limite: int | None = None,
    idiomas: set[str] | None = None,
    ate_id: int | None = None,
    concorrencia: int = 5,
    rate: str = '+0%',
) -> dict[str, int]:
    """Generate phrase or isolated-word MP3s present in cache with bounded concurrency."""
    with open(caminho_arquivo, 'r', encoding='utf-8') as arquivo:
        registros = validar_base_anki(arquivo.readlines())
    registros = _filtrar_registros_cli(registros, limite=limite, ate_id=ate_id)

    dados_cache = carregar_cache() if cache is None else cache
    if not isinstance(dados_cache, dict):
        raise ValueError('O cache precisa ser um objeto JSON.')

    if tipo == 'palavra':
        _, pastas_idiomas = preparar_pastas_audios_palavras(
            diretorio_base,
            idiomas=idiomas,
        )
    else:
        _, pastas_idiomas = preparar_pastas_audio(
            diretorio_base,
            idiomas=idiomas,
        )

    resumo = {
        'registros': 0,
        'audios_gerados': 0,
        'audios_existentes': 0,
        'idiomas_ignorados': 0,
        'falhas': 0,
    }
    falhas = []
    semaforo = asyncio.Semaphore(max(1, concorrencia))

    async def processar_item(registro: dict, lang: str, config: dict) -> tuple[int, str]:
        numero = registro['ID']
        cache_lang = config.get('cache_key', lang)
        if tipo == 'palavra':
            chave = chave_cache_palavra(numero, registro['Palavra_EN'], cache_lang)
            nome_arquivo = f'{lang}_palavra_{numero}.mp3'
        else:
            chave = f"{numero}_{registro['Frase_EN']}_{cache_lang}"
            nome_arquivo = f'{lang}_{numero}.mp3'

        texto = dados_cache.get(chave)
        if not valor_cache_traducao_valido(texto):
            return numero, 'ignorado'

        texto_tts = texto
        if tipo == 'frase' and lang == 'ar':
            vocalizada = dados_cache.get(f'vocalizada_{chave}')
            if valor_cache_traducao_valido(vocalizada):
                texto_tts = vocalizada

        voz_bloco = selecionar_voz_bloco(numero, config)
        caminho_audio = os.path.join(pastas_idiomas[lang], nome_arquivo)
        existente = (
            os.path.isfile(caminho_audio)
            and os.path.getsize(caminho_audio) > 0
        )
        try:
            async with semaforo:
                await gerar_audio_com_insistencia(
                    texto_tts,
                    caminho_audio,
                    voz_bloco,
                    rate=rate,
                )
        except Exception as erro:
            falhas.append(
                f'{numero}/{lang}/{nome_arquivo}: '
                f'{type(erro).__name__}: {erro}'
            )
            return numero, 'falha'
        return numero, 'existente' if existente else 'gerado'

    idiomas_ativos = [
        (lang, config)
        for lang, config in IDIOMAS_CONFIG.items()
        if idiomas is None or lang in idiomas
    ]
    resultados = await asyncio.gather(*(
        processar_item(registro, lang, config)
        for registro in registros
        for lang, config in idiomas_ativos
    ))

    registros_com_audio = set()
    for numero, status in resultados:
        if status == 'ignorado':
            resumo['idiomas_ignorados'] += 1
        elif status == 'falha':
            resumo['falhas'] += 1
        elif status == 'existente':
            resumo['audios_existentes'] += 1
            registros_com_audio.add(numero)
        else:
            resumo['audios_gerados'] += 1
            registros_com_audio.add(numero)
    resumo['registros'] = len(registros_com_audio)

    rotulo = 'palavras' if tipo == 'palavra' else 'frases'
    print(
        f'Áudio das {rotulo} do cache: '
        f"{resumo['audios_gerados']} gerados, "
        f"{resumo['audios_existentes']} já existentes, "
        f"{resumo['idiomas_ignorados']} idiomas ignorados, "
        f"{resumo['falhas']} falhas."
    )
    if falhas:
        detalhes = '\n'.join(falhas[:10])
        raise RuntimeError(
            f"Falharam {len(falhas)} áudios de {rotulo}. "
            f"Primeiras falhas:\n{detalhes}"
        )
    return resumo


async def gerar_audios_frases_do_cache(
    caminho_arquivo: str,
    cache: dict | None = None,
    diretorio_base: str = DIRETORIO_BASE,
    limite: int | None = None,
    *,
    idiomas: set[str] | None = None,
    ate_id: int | None = None,
    concorrencia: int = 5,
) -> dict[str, int]:
    """Generate only phrase audio for translations already present in cache."""
    return await _gerar_audios_cache_tipo(
        caminho_arquivo,
        tipo='frase',
        cache=cache,
        diretorio_base=diretorio_base,
        limite=limite,
        idiomas=idiomas,
        ate_id=ate_id,
        concorrencia=concorrencia,
    )


async def gerar_audios_palavras_do_cache(
    caminho_arquivo: str,
    cache: dict | None = None,
    diretorio_base: str = DIRETORIO_BASE,
    limite: int | None = None,
    *,
    idiomas: set[str] | None = None,
    ate_id: int | None = None,
    concorrencia: int = 5,
    rate: str = '-10%',
) -> dict[str, int]:
    """Generate isolated word MP3s into audios_poliglota/palavras/<lang>/."""
    return await _gerar_audios_cache_tipo(
        caminho_arquivo,
        tipo='palavra',
        cache=cache,
        diretorio_base=diretorio_base,
        limite=limite,
        idiomas=idiomas,
        ate_id=ate_id,
        concorrencia=concorrencia,
        rate=rate,
    )

# ==========================================
# 5. LOOP CENTRAL ASSÍNCRONO
# ==========================================
def _obter_deck_id_estavel(lang: str) -> int:
    digest = hashlib.sha256(f"Fluentli_Exp_{lang}".encode('utf-8')).hexdigest()
    return int(digest[:10], 16) % (10**10)


def _normalizar_idiomas_cli(idiomas_csv: str | None) -> set[str] | None:
    if not idiomas_csv:
        return None
    selecionados = set()
    for bruto in idiomas_csv.split(','):
        token = bruto.strip()
        if token:
            selecionados.add(normalizar_codigo_idioma(token))
    if not selecionados:
        raise ValueError('Informe ao menos um idioma válido em --idiomas.')
    return selecionados


def reparar_cache_local(
    caminho_arquivo: str,
    *,
    ate_id: int | None = None,
) -> tuple[int, int, int]:
    """Recompute local phonetic fields and reconcile falhas_traducao.txt without API calls."""
    with open(caminho_arquivo, 'r', encoding='utf-8') as f:
        registros = _filtrar_registros_cli(
            validar_base_anki(f.readlines()),
            ate_id=ate_id,
        )
    cache = carregar_cache()
    alter_regionais = normalizar_cache_variantes_regionais(cache, registros)
    alteracoes = reparar_romanizacao_cache(registros, cache)
    if alter_regionais or alteracoes:
        salvar_cache(cache)
    resolvidas, restantes = reconciliar_falhas_traducao(registros, cache)
    print(
        f'[i] Reparo local concluído: {alter_regionais} variantes regionais '
        f'normalizadas; {alteracoes} campos fonéticos atualizados; '
        f'falhas reconciliadas={resolvidas}, pendentes={restantes}.'
    )
    return alteracoes, resolvidas, restantes


async def processar_banco_dados(
    caminho_arquivo: str,
    *,
    ate_id: int | None = None,
    idiomas: set[str] | None = None,
    batch_size: int | None = None,
    apenas_gerar_anki: bool | None = None,
    gerar_anki_parcial: bool = False,
    incluir_audios_palavras: bool = False,
    pular_audios: bool = False,
    apenas_traduzir: bool = False,
    modelo: str | None = None,
    hibrido: bool = False,
):
    modo_apenas_anki = (
        APENAS_GERAR_ANKI
        if apenas_gerar_anki is None
        else apenas_gerar_anki
    ) or gerar_anki_parcial

    with open(caminho_arquivo, 'r', encoding='utf-8') as f:
        linhas = f.readlines()
    registros_completos = validar_base_anki(linhas)
    registros = _filtrar_registros_cli(registros_completos, ate_id=ate_id)
    idiomas_ativos = {
        lang: config
        for lang, config in IDIOMAS_CONFIG.items()
        if idiomas is None or lang in idiomas
    }
    cache = carregar_cache()
    resolvidas_inicio, _ = reconciliar_falhas_traducao(registros, cache)
    if resolvidas_inicio:
        print(
            f'[i] {resolvidas_inicio} item(ns) já concluídos no cache foram '
            'removidos de falhas_traducao.txt.'
        )
    falhas_registradas = carregar_falhas_traducao()
    ids_registros = {registro['ID'] for registro in registros}
    falhas_prioritarias = {
        (numero, lang)
        for numero, lang in falhas_registradas
        if numero in ids_registros and lang in idiomas_ativos
    }
    falhas_fora_da_base = {
        (numero, lang)
        for numero, lang in falhas_registradas
        if numero not in {r['ID'] for r in registros_completos}
    }
    if falhas_fora_da_base:
        print(
            f'[!] {len(falhas_fora_da_base)} item(ns) do log de falhas '
            'não existem mais na base TSV e serão ignorados.'
        )
    if falhas_prioritarias:
        print(
            f'[i] {len(falhas_prioritarias)} item(ns) do log de falhas '
            'serão priorizados para regeneração no cache.'
        )
    locales_alvo = ', '.join(
        f'{IDIOMAS_CONFIG[lang]["nome"]}: {IDIOMAS_CONFIG[lang]["locale"]}'
        for lang in ('zh', 'fr', 'es')
    )
    print(
        f'[i] Provedor de IA ativo: {PROVEDOR_IA} '
        f'(modelo base: {modelo or ("híbrido por idioma" if hibrido else modelo_ia)}).'
    )
    print(
        f'[i] Variantes regionais solicitadas ao modelo: {locales_alvo}. '
        'A instrução de locale reduz mistura regional, mas não substitui '
        'revisão linguística.'
    )
    if modo_apenas_anki:
        if falhas_prioritarias and not gerar_anki_parcial:
            print(
                '[!] Modo somente Anki não consulta a API para regenerar '
                'falhas; os itens precisam estar completos no cache.'
            )
        if reparar_romanizacao_cache(registros, cache):
            salvar_cache(cache)
            reconciliar_falhas_traducao(registros, cache)
        if not gerar_anki_parcial:
            validar_cache_completo(registros, cache, idiomas=idiomas)
        if REVISAR_TRADUCOES_IA:
            revisados, corrigidos = revisar_cache_traducoes_com_ia(
                registros,
                cache,
                ignorar_ausentes=gerar_anki_parcial,
            )
            print(
                f'[i] Revisão linguística por IA: {revisados} traduções '
                f'avaliadas; {corrigidos} ajustadas.'
            )
            if reparar_romanizacao_cache(registros, cache):
                salvar_cache(cache)
            if not gerar_anki_parcial:
                validar_cache_completo(registros, cache, idiomas=idiomas)
        else:
            print(
                '[!] Revisão de traduções por IA desativada; '
                'somente as validações estruturais serão executadas.'
            )

    tempo_inicio = time.time()
    tempo_limite = float(os.getenv('TEMPO_LIMITE_HORAS', '5.5')) * 3600

    # O progresso agora é controlado 100% pelo cache_traducoes.json.
    # Garantimos que a leitura sempre comece da linha 1 para incluir todos os cards no Anki.
    linha_inicial = 0

    pasta_audios, pastas_idiomas = preparar_pastas_audio(idiomas=idiomas)
    pastas_palavras = {}
    if incluir_audios_palavras:
        _, pastas_palavras = preparar_pastas_audios_palavras(idiomas=idiomas)

    if not modo_apenas_anki:
        preencher_cache_com_lotes(
            registros,
            cache,
            falhas_prioritarias,
            batch_size=batch_size,
            idiomas=idiomas,
            modelo=modelo,
            hibrido=hibrido,
        )
        alteracoes_regionais = normalizar_cache_variantes_regionais(
            cache,
            registros,
        )
        if alteracoes_regionais:
            salvar_cache(cache)
            print(
                f"Variantes regionais normalizadas para França/Espanha: "
                f"{alteracoes_regionais} campos."
            )
        if REVISAR_TRADUCOES_IA:
            revisados, corrigidos = revisar_cache_traducoes_com_ia(
                registros,
                cache,
            )
            print(
                f'[i] Revisão linguística por IA: {revisados} traduções '
                f'avaliadas; {corrigidos} ajustadas.'
            )
        else:
            print(
                '[!] Revisão de traduções por IA desativada; '
                'somente as validações estruturais serão executadas.'
            )
        if reparar_romanizacao_cache(registros, cache):
            salvar_cache(cache)
        reconciliar_falhas_traducao(registros, cache)
        validar_cache_completo(registros, cache, idiomas=idiomas)
        if apenas_traduzir:
            print(
                f'[SUCESSO] Traduções e campos fonéticos concluídos e validados '
                f'até o ID {registros[-1]["ID"] if registros else 0} '
                f'({len(registros)} registros; empacotamento .apkg/.zip pulado via --apenas-traduzir).'
            )
            return

    baralhos = {}
    midias = {lang: [] for lang in idiomas_ativos}

    for lang in idiomas_ativos:
        deck_id = _obter_deck_id_estavel(lang)
        baralhos[lang] = genanki.Deck(deck_id, f"Fluentli - {IDIOMAS_CONFIG[lang]['nome']}")

    if modo_apenas_anki:
        rotulo_modo = (
            "MODO ANKI PARCIAL (SOMENTE COMPLETOS DO CACHE)"
            if gerar_anki_parcial
            else "MODO GERAR ANKI APENAS ATIVADO"
        )
        print(f"[*] {rotulo_modo}. Extraindo do cache...\n")
    else:
        print(
            '[!] Os decks desta execução são material interno não revisado; '
            'não distribuir como conteúdo comercial aprovado.'
        )
        print(
            f"[*] Base validada: {len(registros)} registros. "
            f"Reconstruindo os baralhos completos desde o registro 1; "
            f"checkpoint anterior: {linha_inicial}.\n"
        )

    processamento_incompleto = False
    # Percorre todos os registros do banco de dados a partir da linha 1 (índice 0)
    for index, registro in enumerate(registros):
        if not modo_apenas_anki and time.time() - tempo_inicio > tempo_limite:
            print(f"\n[ALERTA] Limite de tempo atingido! Pausando no registro {index}.")
            with open(arquivo_progresso, "w") as f:
                f.write(str(index))
            processamento_incompleto = True
            break

        numero_registro = registro['ID']
        tema = registro['Tema']
        palavra_en = registro['Palavra_EN']
        palavra_pt = registro['Palavra_PT']
        frase_en = registro['Frase_EN']
        frase_pt = registro['Frase_PT']

        chave_cache_base = f"{numero_registro}_{frase_en}"
        if not modo_apenas_anki:
            print(f"[{numero_registro}/{len(linhas)}] Processando: {frase_en[:50]}...")

        for lang, config in idiomas_ativos.items():
            cache_lang = config.get('cache_key', lang)
            chave_lang = f"{chave_cache_base}_{cache_lang}"
            chave_palavra_lang = chave_cache_palavra(
                numero_registro,
                palavra_en,
                cache_lang,
            )

            frase_alvo = None
            palavra_alvo = None
            translit_str = ""
            translit_palavra = ""
            romanizacao_str = ""
            romanizacao_palavra = ""
            vocalizada_frase = ""
            vocalizada_palavra = ""
            leitura_kana_frase = ""
            leitura_kana_palavra = ""
            chave_vocalizada_frase = f'vocalizada_{chave_lang}'
            chave_vocalizada_palavra = f'vocalizada_{chave_palavra_lang}'
            chave_leitura_kana_frase = f'leitura_kana_{chave_lang}'
            chave_leitura_kana_palavra = f'leitura_kana_{chave_palavra_lang}'

            if gerar_anki_parcial and not cache_idioma_completo(registro, lang, cache):
                continue

            if modo_apenas_anki:
                frase_alvo = cache.get(chave_lang, "")
                palavra_alvo = cache.get(chave_palavra_lang, "")
                vocalizada_frase = cache.get(chave_vocalizada_frase, "")
                vocalizada_palavra = cache.get(chave_vocalizada_palavra, "")
                leitura_kana_frase = cache.get(chave_leitura_kana_frase, "")
                leitura_kana_palavra = cache.get(chave_leitura_kana_palavra, "")
                translit_str, romanizacao_str = gerar_campos_foneticos(
                    frase_alvo,
                    lang,
                    vocalizada_frase or leitura_kana_frase,
                )
                translit_palavra, romanizacao_palavra = gerar_campos_foneticos(
                    palavra_alvo,
                    lang,
                    vocalizada_palavra or leitura_kana_palavra,
                )
                if atualizar_cache_fonetico(
                    cache,
                    chave_lang,
                    chave_palavra_lang,
                    lang,
                    frase_alvo,
                    palavra_alvo,
                    vocalizada_frase or leitura_kana_frase,
                    vocalizada_palavra or leitura_kana_palavra,
                ):
                    salvar_cache(cache)
            else:
                frase_cache = cache.get(chave_lang)
                palavra_cache = cache.get(chave_palavra_lang)
                translit_cache = cache.get(f"translit_{chave_lang}")
                translit_palavra_cache = cache.get(f"translit_{chave_palavra_lang}")
                vocalizada_frase_cache = cache.get(chave_vocalizada_frase, "")
                vocalizada_palavra_cache = cache.get(chave_vocalizada_palavra, "")
                leitura_kana_frase_cache = cache.get(chave_leitura_kana_frase, "")
                leitura_kana_palavra_cache = cache.get(chave_leitura_kana_palavra, "")

                cache_traducao_valido = cache_idioma_completo(
                    registro,
                    lang,
                    cache,
                )

                if cache_traducao_valido:
                    frase_alvo = frase_cache
                    palavra_alvo = palavra_cache
                    vocalizada_frase = vocalizada_frase_cache
                    vocalizada_palavra = vocalizada_palavra_cache
                    leitura_kana_frase = leitura_kana_frase_cache
                    leitura_kana_palavra = leitura_kana_palavra_cache
                    translit_str, romanizacao_str = gerar_campos_foneticos(
                        frase_alvo,
                        lang,
                        vocalizada_frase or leitura_kana_frase,
                    )
                    translit_palavra, romanizacao_palavra = gerar_campos_foneticos(
                        palavra_alvo,
                        lang,
                        vocalizada_palavra or leitura_kana_palavra,
                    )
                    romanizacao_cache = cache.get(f'romanizacao_{chave_lang}')
                    romanizacao_palavra_cache = cache.get(
                        f'romanizacao_{chave_palavra_lang}'
                    )
                    if (
                        translit_cache != translit_str
                        or translit_palavra_cache != translit_palavra
                        or romanizacao_cache != romanizacao_str
                        or romanizacao_palavra_cache != romanizacao_palavra
                    ):
                        atualizar_cache_fonetico(
                            cache,
                            chave_lang,
                            chave_palavra_lang,
                            lang,
                            frase_alvo,
                            palavra_alvo,
                            vocalizada_frase or leitura_kana_frase,
                            vocalizada_palavra or leitura_kana_palavra,
                        )
                        salvar_cache(cache)
                else:
                    resultado_ia = traduzir_com_retentativas(
                        frase_en,
                        palavra_en,
                        config['target'],
                        numero_registro,
                        lang,
                    )

                    frase_alvo = resultado_ia["frase_traduzida"]
                    palavra_alvo = resultado_ia["palavra_traduzida"]
                    vocalizada_frase = resultado_ia["frase_vocalizada"]
                    vocalizada_palavra = resultado_ia["palavra_vocalizada"]
                    leitura_kana_frase = resultado_ia["frase_leitura_kana"]
                    leitura_kana_palavra = resultado_ia["palavra_leitura_kana"]
                    translit_str, romanizacao_str = gerar_campos_foneticos(
                        frase_alvo,
                        lang,
                        vocalizada_frase or leitura_kana_frase,
                    )
                    translit_palavra, romanizacao_palavra = gerar_campos_foneticos(
                        palavra_alvo,
                        lang,
                        vocalizada_palavra or leitura_kana_palavra,
                    )

                    # Atualiza o cache e salva
                    cache[chave_lang] = frase_alvo
                    cache[chave_palavra_lang] = palavra_alvo
                    atualizar_cache_fonetico(
                        cache,
                        chave_lang,
                        chave_palavra_lang,
                        lang,
                        frase_alvo,
                        palavra_alvo,
                        vocalizada_frase or leitura_kana_frase,
                        vocalizada_palavra or leitura_kana_palavra,
                    )
                    if lang == 'ar':
                        cache[chave_vocalizada_frase] = vocalizada_frase
                        cache[chave_vocalizada_palavra] = vocalizada_palavra
                    elif lang == 'ja':
                        cache[chave_leitura_kana_frase] = leitura_kana_frase
                        cache[chave_leitura_kana_palavra] = leitura_kana_palavra
                    salvar_cache(cache)

            # === 4. ÁUDIO DA FRASE E PALAVRA ===
            nome_audio_frase = f'{lang}_{numero_registro}.mp3'
            caminho_audio_frase = os.path.join(
                pastas_idiomas[lang],
                nome_audio_frase,
            )

            if not pular_audios:
                await gerar_audio_com_insistencia(
                    frase_alvo,
                    caminho_audio_frase,
                    config['voz'],
                )

            campo_audio_frase = f'[sound:{nome_audio_frase}]'
            if os.path.isfile(caminho_audio_frase) and os.path.getsize(caminho_audio_frase) > 0:
                midias[lang].append(caminho_audio_frase)

            campo_audio_palavra = ''
            if incluir_audios_palavras:
                nome_audio_palavra = f'{lang}_palavra_{numero_registro}.mp3'
                caminho_audio_palavra = os.path.join(
                    pastas_palavras[lang],
                    nome_audio_palavra,
                )
                if not pular_audios:
                    await gerar_audio_com_insistencia(
                        palavra_alvo,
                        caminho_audio_palavra,
                        config['voz'],
                        rate='-10%',
                    )
                campo_audio_palavra = f'[sound:{nome_audio_palavra}]'
                if os.path.isfile(caminho_audio_palavra) and os.path.getsize(caminho_audio_palavra) > 0:
                    midias[lang].append(caminho_audio_palavra)

            campos_nota = [
                str(numero_registro),
                tema,
                palavra_en,
                frase_en,
                config['nome'],
                frase_alvo,
                palavra_alvo,
                '',
                '',
                romanizacao_palavra,
                romanizacao_str,
                campo_audio_frase,
            ]
            if incluir_audios_palavras:
                campos_nota.append(campo_audio_palavra)
            campos_nota.extend([palavra_pt, frase_pt])

            nota = genanki.Note(
                model=(
                    MODELO_POLIGLOTA_COM_PALAVRAS
                    if incluir_audios_palavras
                    else MODELO_POLIGLOTA
                ),
                fields=campos_nota,
            )
            baralhos[lang].add_note(nota)

    if processamento_incompleto:
        print('[!] Processamento incompleto; pacotes não foram sobrescritos.')
        return

    if not modo_apenas_anki:
        validar_cache_completo(registros, cache, idiomas=idiomas)
        decks_incompletos = {
            lang: len(baralho.notes)
            for lang, baralho in baralhos.items()
            if len(baralho.notes) != len(registros)
        }
        if decks_incompletos:
            raise RuntimeError(
                'Geração interrompida: pelo menos um deck não contém um card '
                f'por registro; contagens: {decks_incompletos}. Nenhum pacote '
                'será publicado.'
            )

    if not modo_apenas_anki:
        print("\n[SUCESSO] Todo o banco de dados foi processado e finalizado!")
        with open(arquivo_progresso, "w") as f:
            f.write("0")

    # ==========================================
    # 6. EMPACOTAMENTO FINAL
    # ==========================================
    print("\n=================================")
    print("Processamento Finalizado. Empacotando Decks .apkg...")
    pacotes_gerados = []
    for lang, baralho in baralhos.items():
        if len(baralho.notes) > 0:
            if gerar_anki_parcial:
                prefixo = f'PARCIAL_{STATUS_PACOTE}_'
            elif modo_apenas_anki:
                prefixo = f'TESTE_{STATUS_PACOTE}_'
            else:
                prefixo = f'{STATUS_PACOTE}_'
            nome_pacote = os.path.join(
                DIRETORIO_BASE,
                f"{prefixo}{IDIOMAS_CONFIG[lang]['nome']}.apkg",
            )
            pacote = genanki.Package(baralho)
            pacote.media_files = midias[lang]
            try:
                pacote.write_to_file(nome_pacote)
                pacotes_gerados.append(nome_pacote)
                print(f"  [+] SUCESSO: {nome_pacote} gerado! ({len(baralho.notes)} cartas)")
            except Exception as e:
                print(f"  [-] Erro ao salvar {nome_pacote}: {e}")

    if modo_apenas_anki:
        print("\n[!] Modo Anki a partir do cache concluído. Verifique os arquivos .apkg gerados na sua pasta.")
        return

    print("\n=================================")
    print("Criando arquivo ZIP final contendo os decks, pastas de áudio e o cache...")
    nome_zip = os.path.join(
        DIRETORIO_BASE,
        f'{STATUS_PACOTE}_Pacotes_Completos_Fluentli.zip',
    )

    with zipfile.ZipFile(nome_zip, 'w', zipfile.ZIP_DEFLATED) as zipf:
        # Adicionar os apkg
        for pct in pacotes_gerados:
            if os.path.exists(pct):
                zipf.write(pct, os.path.basename(pct))

        # Adicionar as pastas de aúdio
        for root, dirs, files in os.walk(pasta_audios):
            if not incluir_audios_palavras:
                dirs[:] = [diretorio for diretorio in dirs if diretorio != 'palavras']
            for file in files:
                caminho_arquivo = os.path.join(root, file)
                # Preservar a estrutura de pastas dentro do zip (ex: audios_poliglota/ar/ar_1.mp3)
                arcname = os.path.relpath(caminho_arquivo, start=DIRETORIO_BASE)
                zipf.write(caminho_arquivo, arcname)

        # Adicionar o cache
        if os.path.exists(CACHE_ARQUIVO):
            zipf.write(CACHE_ARQUIVO, os.path.basename(CACHE_ARQUIVO))

    print(f"  [+] SUCESSO: Arquivo {nome_zip} gerado com sucesso!")

# ==========================================
# PONTO DE ENTRADA DO SCRIPT
# ==========================================
if __name__ == "__main__":
    # Define o nome exato do arquivo TSV contendo os 6.080 registros
    ARQUIVO_ALVO = os.path.join(DIRETORIO_BASE, "anki_principal_v2.tsv")

    parser = argparse.ArgumentParser()
    parser.add_argument(
        '--gerar-audios-frases-cache',
        '--gerar-audios-cache',
        dest='gerar_audios_frases_cache',
        action='store_true',
        help=(
            'Gera apenas os áudios das frases disponíveis no cache, sem '
            'traduzir nem montar decks.'
        ),
    )
    parser.add_argument(
        '--gerar-audios-palavras-cache',
        action='store_true',
        help=(
            'Gera apenas os áudios das palavras soltas disponíveis no cache '
            'em audios_poliglota/palavras/<idioma>.'
        ),
    )
    parser.add_argument(
        '--reparar-cache',
        action='store_true',
        help=(
            'Recalcula romanizações/transliterações no cache local e limpa '
            'falhas já resolvidas sem chamar API externa.'
        ),
    )
    parser.add_argument(
        '--apenas-anki',
        action='store_true',
        help='Gera os arquivos .apkg diretamente do cache (exige faixa completa).',
    )
    parser.add_argument(
        '--gerar-anki-parcial',
        action='store_true',
        help=(
            'Exporta decks .apkg somente com os registros já completos no cache '
            '(sem chamar IA para itens faltantes).'
        ),
    )
    parser.add_argument(
        '--incluir-audios-palavras',
        action='store_true',
        help='Inclui o campo AudioPalavra e arquivos de palavras soltas nos .apkg.',
    )
    parser.add_argument(
        '--pular-audios',
        action='store_true',
        help='Não chama EdgeTTS ao montar .apkg (anexa apenas MP3 já existentes).',
    )
    parser.add_argument(
        '--apenas-traduzir',
        action='store_true',
        help='Salva e valida traduções/fonética no cache sem montar arquivos .apkg nem .zip gigante.',
    )
    parser.add_argument(
        '--idiomas',
        type=str,
        help='Lista separada por vírgula dos códigos de idioma (ex: ar,zh,ja,ru).',
    )
    parser.add_argument(
        '--ate-id',
        type=int,
        help='Processa somente registros do TSV com ID menor ou igual a N.',
    )
    parser.add_argument(
        '--lote',
        type=int,
        help='Quantidade de registros por lote enviado à API (padrão: 10).',
    )
    parser.add_argument(
        '--modelo',
        type=str,
        help='Força um ID de modelo específico para todos os lotes desta execução.',
    )
    parser.add_argument(
        '--hibrido',
        action='store_true',
        help='Usa roteamento híbrido por idioma (MODELOS_HIBRIDOS_NANOGPT) na NanoGPT.',
    )
    parser.add_argument(
        '--concorrencia',
        type=int,
        default=5,
        help='Número de requisições paralelas ao EdgeTTS no modo de áudio.',
    )
    parser.add_argument(
        '--limite',
        type=int,
        help='Limita a quantidade de registros do TSV processados no modo de áudio.',
    )
    argumentos = parser.parse_args()
    if argumentos.limite is not None and not (
        argumentos.gerar_audios_frases_cache or argumentos.gerar_audios_palavras_cache
    ):
        parser.error(
            '--limite só pode ser usado com --gerar-audios-cache, '
            '--gerar-audios-frases-cache ou --gerar-audios-palavras-cache.'
        )
    if argumentos.limite is not None and argumentos.limite < 1:
        parser.error('--limite precisa ser maior que zero.')
    if argumentos.ate_id is not None and argumentos.ate_id < 1:
        parser.error('--ate-id precisa ser maior que zero.')
    if argumentos.lote is not None and argumentos.lote < 1:
        parser.error('--lote precisa ser maior que zero.')
    if argumentos.concorrencia < 1:
        parser.error('--concorrencia precisa ser maior que zero.')

    idiomas_selecionados = _normalizar_idiomas_cli(argumentos.idiomas)

    # Ajuste específico para sistemas Windows tratarem loops assíncronos corretamente
    if os.name == 'nt':
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    try:
        if argumentos.reparar_cache:
            reparar_cache_local(ARQUIVO_ALVO, ate_id=argumentos.ate_id)
        elif argumentos.gerar_audios_palavras_cache:
            asyncio.run(
                gerar_audios_palavras_do_cache(
                    ARQUIVO_ALVO,
                    limite=argumentos.limite,
                    idiomas=idiomas_selecionados,
                    ate_id=argumentos.ate_id,
                    concorrencia=argumentos.concorrencia,
                )
            )
        elif argumentos.gerar_audios_frases_cache:
            asyncio.run(
                gerar_audios_frases_do_cache(
                    ARQUIVO_ALVO,
                    limite=argumentos.limite,
                    idiomas=idiomas_selecionados,
                    ate_id=argumentos.ate_id,
                    concorrencia=argumentos.concorrencia,
                )
            )
        else:
            asyncio.run(
                processar_banco_dados(
                    ARQUIVO_ALVO,
                    ate_id=argumentos.ate_id,
                    idiomas=idiomas_selecionados,
                    batch_size=argumentos.lote,
                    apenas_gerar_anki=argumentos.apenas_anki or None,
                    gerar_anki_parcial=argumentos.gerar_anki_parcial,
                    incluir_audios_palavras=argumentos.incluir_audios_palavras,
                    pular_audios=argumentos.pular_audios,
                    apenas_traduzir=argumentos.apenas_traduzir,
                    modelo=argumentos.modelo,
                    hibrido=argumentos.hibrido,
                )
            )
    except ErroCotaProvedor as erro:
        print(f'\n[PAUSADO] {erro}')
        print(
            f'O cache salvo permanece em {CACHE_ARQUIVO}. '
            'Depois que a cota for liberada, execute novamente o mesmo comando; '
            'as traduções já completas serão puladas.'
        )
        raise SystemExit(2)