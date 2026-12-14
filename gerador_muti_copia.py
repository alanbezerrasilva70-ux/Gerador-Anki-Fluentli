# CÓPIA PARA ESTUDO:
# Este arquivo mantém o programa executável e acrescenta explicações em português.
# Comentários começam com # e são ignorados pelo Python.

# time permite medir o tempo e fazer pausas entre tentativas.
import time
# random seria usado para escolher tempos aleatórios; no fluxo atual é legado.
import random
# os oferece caminhos, pastas, variáveis de ambiente e operações de arquivos.
import os
# re permite localizar e substituir texto usando expressões regulares.
import re
# json lê e escreve o cache e as respostas estruturadas da API.
import json
# argparse interpreta opções digitadas ao executar o programa no terminal.
import argparse
# asyncio coordena tarefas assíncronas, especialmente a geração de áudio.
import asyncio
# shutil fornece utilitários de cópia de arquivos, inclusive backups.
import shutil
# zipfile cria o arquivo ZIP com os pacotes, áudios e cache.
import zipfile
# genanki cria modelos, notas, decks e arquivos de baralho Anki.
import genanki
# edge_tts gera áudio falado usando vozes de texto para fala.
import edge_tts
# GoogleTranslator está importado, mas o código que o usava está desativado.
from deep_translator import GoogleTranslator
# unicodedata examina e normaliza caracteres de diferentes alfabetos.
import unicodedata
# openai fornece o cliente usado aqui com o endpoint compatível do Gemini.
import openai
# BaseModel permite declarar estruturas de dados com tipos.
from pydantic import BaseModel
# Estes imports repetidos não mudam o comportamento, mas são redundantes.
import time
import random
# OpenAI é o construtor do cliente HTTP de chat.
from openai import OpenAI
# load_dotenv carrega variáveis locais do arquivo .env.
from dotenv import load_dotenv
# translit converte texto entre alfabetos; aqui será usado para o russo.
from transliterate import translit as transliterate_text


# Lê o .env para disponibilizar a chave da API sem gravá-la no código.
load_dotenv()
# A linha abaixo é comentário antigo: não é executada.
#GROQ_API_KEY = os.getenv('GROQ_API_KEY')
# Cria cliente do SDK OpenAI apontado para a interface compatível do Gemini.
# Apesar do nome OpenAI, o provedor é determinado pelo endereço base abaixo.
client = OpenAI(
    # Lê a chave secreta do ambiente; nunca a escreva diretamente no arquivo.
    api_key=os.getenv("GEMINI_API_KEY"),
    # Endereço Google que aceita o formato de chamadas de chat da OpenAI.
    base_url="https://generativelanguage.googleapis.com/v1beta/openai/"
)

# Nome do modelo que receberá pedidos de tradução e leitura auxiliar.
modelo_ia = "gemini-2.5-flash"

# Define se o programa pode usar opcionalmente um servidor LM Studio local.
# strip remove espaços e casefold permite aceitar TRUE, True, true etc.
LM_STUDIO_FALLBACK = os.getenv(
    'LM_STUDIO_FALLBACK',
    '',
).strip().casefold() in {'1', 'true', 'yes'}
# Só cria o cliente local se a opção de fallback estiver ativada.
cliente_lmstudio = (
    openai.OpenAI(base_url='http://localhost:1234/v1', api_key='lm-studio')
    if LM_STUDIO_FALLBACK
    else None
)
# Nome do modelo local; pode ser configurado por variável de ambiente.
LM_STUDIO_MODEL = os.getenv('LM_STUDIO_MODEL', 'local-model')


# Classe própria para distinguir erros que não devem ser repetidos.
class ErroProvedorPermanente(RuntimeError):
    pass


# Erro específico de cota; herda o comportamento de erro permanente.
class ErroCotaProvedor(ErroProvedorPermanente):
    pass


# Contador das chamadas feitas ao Gemini nesta execução do processo.
CHAMADAS_GEMINI_NA_EXECUCAO = 0


# Modelos Pydantic descrevem o formato esperado dos dados da tradução.
class TraducaoCompleta(BaseModel):
    frase_traduzida: str
    palavra_traduzida: str
    frase_vocalizada: str
    palavra_vocalizada: str
    frase_leitura_kana: str
    palavra_leitura_kana: str


class ItemTraducaoLote(BaseModel):
    # Cada tradução em lote deve identificar o registro e o idioma.
    id: int
    lang: str
    frase_traduzida: str
    palavra_traduzida: str
    frase_vocalizada: str
    palavra_vocalizada: str
    frase_leitura_kana: str
    palavra_leitura_kana: str


class RespostaTraducaoLote(BaseModel):
    # Um lote inteiro contém uma lista de itens traduzidos.
    traducoes: list[ItemTraducaoLote]


# Quantos registros da base são reunidos por pedido à API.
BATCH_SIZE = 10
# Rodadas para pedir novamente apenas os resultados incompletos/invalidos.
MAX_TENTATIVAS_CORRECAO_LOTE = 3

# ==========================================
# CHAVE DE CONTROLE DE GERAÇÃO
# ==========================================
# False executa tradução; True usa apenas o cache existente para montar Anki.
APENAS_GERAR_ANKI = False  # Mude para False para voltar a traduzir e gerar áudios
# Marca os decks como conteúdo interno ainda não revisado.
STATUS_PACOTE = 'INTERNO_NAO_REVISADO'

# pypinyin converte caracteres chineses em pinyin com tons.
from pypinyin import Style, lazy_pinyin
# Sudachi tokeniza japonês e fornece leituras para as palavras.
from sudachipy import dictionary
from sudachipy.tokenizer import Tokenizer

# ==========================================
# 1. DICIONÁRIO DE IDIOMAS E VOZES NEURAIS (ALTA QUALIDADE / NATIVAS)
# ==========================================
# Cada idioma concentra nome, código, instrução regional, chave de cache e voz.
IDIOMAS_CONFIG = {
    "ar": {"nome": "Árabe padrão moderno", "code": "ar", "target": "Modern Standard Arabic (الفصحى), not a regional dialect", "voz": "ar-SA-HamedNeural"},
    "zh": {"nome": "Mandarim da China continental", "code": "zh-CN", "locale": "zh-CN", "cache_key": "zh_CN", "target": "Standard Mandarin as used in mainland China, Simplified Chinese characters (zh-CN)", "voz": "zh-CN-XiaoxiaoNeural"},
    "ja": {"nome": "Japonês do Japão", "code": "ja", "target": "Standard Japanese as used in Japan", "voz": "ja-JP-NanamiNeural"},
    "ru": {"nome": "Russo", "code": "ru", "target": "Standard Russian as used in Russia", "voz": "ru-RU-SvetlanaNeural"},
    "de": {"nome": "Alemão", "code": "de", "target": "Standard German as used in Germany", "voz": "de-DE-KillianNeural"},
    "fr": {"nome": "Francês da França", "code": "fr", "locale": "fr-FR", "cache_key": "fr_FR", "target": "French as used in France (fr-FR), not Canadian French", "voz": "fr-FR-DeniseNeural"},
    "es": {"nome": "Espanhol da Espanha", "code": "es", "locale": "es-ES", "cache_key": "es_ES", "target": "Spanish as used in Spain (es-ES), not Latin American Spanish", "voz": "es-ES-ElviraNeural"},
    "it": {"nome": "Italiano", "code": "it", "target": "Standard Italian as used in Italy", "voz": "it-IT-IsabellaNeural"},
}


def normalizar_codigo_idioma(lang: str) -> str:
    """Converte códigos recebidos da API para as chaves internas do programa."""
    # A API precisa devolver um idioma em texto para podermos compará-lo.
    if not isinstance(lang, str):
        raise ValueError(f'Código de idioma inválido na resposta: {lang!r}')
    # O caminho mais comum: o código já é uma chave interna como "ar".
    if lang in IDIOMAS_CONFIG:
        return lang
    # Uniformiza hífen e maiúsculas para comparar, por exemplo, zh-CN/zh_CN.
    codigo_normalizado = lang.replace('-', '_').casefold()
    # Procura entre os códigos curtos e regionais registrados na configuração.
    for codigo, config in IDIOMAS_CONFIG.items():
        candidatos = {
            codigo.casefold(),
            config.get('code', '').replace('-', '_').casefold(),
            config.get('cache_key', '').casefold(),
        }
        if codigo_normalizado in candidatos:
            return codigo
    # Falhar explicitamente evita gravar uma tradução na coluna errada.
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
                <div style="font-size: 14px; color: #7f8c8d; margin-bottom: 15px; font-weight: bold;">🧾 {{Tema}} - {{IdiomaAlvo}}</div>
                <div style="font-size: 24px; margin-bottom: 15px; color: #2c3e50;">🎯 {{FraseAlvo}}</div>
                <div style="font-size: 18px; font-weight: bold; color: #e67e22; margin-bottom: 15px;">🔍 {{PalavraAlvo}}</div>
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
            <div style="font-size: 22px; color: #2ecc71; text-align: center;">🇧🇷 {{FrasePortugues}}</div>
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

# ==========================================
# 3. LIMPEZA E ROMANIZAÇÃO
# ==========================================

def limpar_texto(texto: str) -> str:
    # Se não recebeu conteúdo, retorna texto vazio em vez de processar None.
    if not texto: return ""
    # Remove aspas selecionadas que podem vir na resposta do modelo.
    texto = texto.replace('"', '').replace('“', '').replace('”', '')
    # \s+ significa "um ou mais espaços"; transforma tudo em um espaço.
    return re.sub(r'\s+', ' ', texto).strip()


def _substituir_forma(texto: str, origem: str, destino: str) -> str:
    # Escapa a palavra e exige limites para não trocar partes de outras palavras.
    padrao = re.compile(rf'(?<!\w){re.escape(origem)}(?!\w)', re.IGNORECASE)

    def substituir(match):
        # match.group(0) é a forma exata encontrada no texto original.
        encontrado = match.group(0)
        # Mantém letras maiúsculas se o original estava todo em maiúsculas.
        if encontrado.isupper():
            return destino.upper()
        # Mantém a primeira letra maiúscula em nomes/início de frase.
        if encontrado[:1].isupper():
            return destino[:1].upper() + destino[1:]
        # Caso comum: devolve a substituição sem alterar capitalização.
        return destino

    # Aplica a função de substituição a cada ocorrência compatível.
    return padrao.sub(substituir, texto)


def aplicar_variante_regional(texto: str, lang: str, texto_origem: str = '') -> str:
    """Aplica uma lista pequena de escolhas regionais para francês e espanhol."""
    # casefold compara inglês sem distinguir maiúsculas/minúsculas.
    origem_normalizada = texto_origem.casefold()

    def capitalizar_como_match(match, replacement: str) -> str:
        # Reaproveita a capitalização inicial da expressão encontrada.
        if match.group(0)[:1].isupper():
            return replacement[:1].upper() + replacement[1:]
        return replacement

    if lang == 'fr':
        # Se o original falar de weekend, prefere a forma usada na França.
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
        # Substituições pontuais para preferir vocabulário da Espanha.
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
        # Os demais idiomas não passam por estas regras regionais.
        return texto

    # A partir daqui, resultado acumula as substituições.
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
    # Não há nada a limpar quando o argumento está vazio.
    if not texto:
        return ""

    # No código atual, a única limpeza é retirar espaços nas extremidades.
    return texto.strip()


def normalizar_cache_variantes_genero(
    cache: dict,
    registros: list[dict] | None = None,
) -> int:
    # Conta alterações feitas para que o chamador saiba se precisa salvar.
    alteracoes = 0
    # O cache é um dicionário de chave → valor; examinamos cada par.
    for chave, valor in cache.items():
        # Só tratamos chaves de palavras e valores textuais.
        if not chave.startswith('palavra_') or not isinstance(valor, str):
            continue
        # O idioma fica no final da chave, após o último sublinhado.
        lang = chave.rsplit('_', 1)[-1]
        # A função especializada decide se o par de formas é seguro alterar.
        atualizado = normalizar_variantes_genero(valor, lang)
        if atualizado != valor:
            cache[chave] = atualizado
            alteracoes += 1
    return alteracoes


def normalizar_variantes_genero(texto: str, lang: str) -> str:
    """Separa apenas pares muito claros de formas de gênero."""
    # Sem texto, não há nada para comparar.
    if not texto:
        return ""
    # A regra só considera duas palavras e três idiomas específicos.
    partes = texto.strip().split()
    if len(partes) != 2 or lang not in {'es', 'fr', 'it'}:
        return texto

    # Guarda as duas formas e versões sem distinção de maiúsculas.
    primera, segunda = partes
    primera_cf = primera.casefold()
    segunda_cf = segunda.casefold()
    coincide_genero = False

    if lang in {'es', 'it'}:
        # Exemplo de padrão: masculino/feminino com raiz igual e final o/a.
        coincide_genero = (
            len(primera_cf) > 2
            and primera_cf[:-1] == segunda_cf[:-1]
            and {primera_cf[-1:], segunda_cf[-1:]} == {'a', 'o'}
        )
    elif lang == 'fr':
        # Regra simples para pares franceses em que uma forma termina em e.
        coincide_genero = (
            (primera_cf.endswith('e') and primera_cf[:-1] == segunda_cf)
            or (segunda_cf.endswith('e') and segunda_cf[:-1] == primera_cf)
        )

    if coincide_genero:
        # Usa barra para mostrar as duas alternativas ao estudante.
        return f'{primera} / {segunda}'
    return texto


def normalizar_cache_variantes_regionais(cache: dict, registros: list[dict]) -> int:
    # Faz um mapa de ID para frase inglesa, usado como contexto das regras.
    frases_por_id = {str(registro['ID']): registro['Frase_EN'] for registro in registros}
    alteracoes = 0
    # Percorre as traduções e ignora valores que não sejam texto.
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
    # Linha vazia não contém colunas.
    if not linha:
        return []
    # Remove CR/LF do final da linha antes de dividir em colunas.
    linha = linha.rstrip('\r\n')
    # TSV normal: tab é o separador entre os campos.
    if '\t' in linha:
        return [parte.strip() for parte in linha.split('\t')]
    # Compatibilidade com arquivos separados por ponto e vírgula.
    if ';' in linha:
        return [parte.strip() for parte in linha.split(';')]
    # Se não existe separador reconhecido, retorna uma coluna única.
    return [linha.strip()]


# Mapa local de letras cirílicas para letras latinas conforme a convenção adotada.
_RU_ISO9 = {
    'а': 'a', 'б': 'b', 'в': 'v', 'г': 'g', 'д': 'd', 'е': 'e',
    'ё': 'ë', 'ж': 'ž', 'з': 'z', 'и': 'i', 'й': 'j', 'к': 'k',
    'л': 'l', 'м': 'm', 'н': 'n', 'о': 'o', 'п': 'p', 'р': 'r',
    'с': 's', 'т': 't', 'у': 'u', 'ф': 'f', 'х': 'h', 'ц': 'c',
    'ч': 'č', 'ш': 'š', 'щ': 'ŝ', 'ъ': 'ʺ', 'ы': 'y', 'ь': 'ʹ',
    'э': 'è', 'ю': 'û', 'я': 'â',
}

# Cada caractere kana aponta para uma sílaba em romaji.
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

# Pares como きゃ são tratados juntos; uma tradução letra-a-letra não serviria.
_KANA_CONTRACTED = {
    f'{base}{small}': f'{onset}{vowel}'
    for base, onset in (
        ('き', 'ky'), ('ぎ', 'gy'), ('し', 'sh'), ('じ', 'j'),
        ('ち', 'ch'), ('ぢ', 'j'), ('に', 'ny'), ('ひ', 'hy'),
        ('び', 'by'), ('ぴ', 'py'), ('み', 'my'), ('り', 'ry'),
    )
    for small, vowel in (('ゃ', 'a'), ('ゅ', 'u'), ('ょ', 'o'))
}
# Acrescenta combinações comuns de sons estrangeiros em katakana.
_KANA_CONTRACTED.update({
    'てぃ': 'ti', 'でぃ': 'di', 'とぅ': 'tu', 'どぅ': 'du',
    'ふぁ': 'fa', 'ふぃ': 'fi', 'ふぇ': 'fe', 'ふぉ': 'fo',
    'うぃ': 'wi', 'うぇ': 'we', 'うぉ': 'wo',
})

# ==========================================
# TABELAS E MOTORES DE TRANSLITERAÇÃO / ROMANIZAÇÃO DO ÁRABE
# ==========================================

# Tabela oficial de transliteração técnica DIN 31635 (Árabe -> Latim estrito)
# Tabela interna para a transliteração técnica árabe escolhida pelo projeto.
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
# Tabela interna para uma forma mais prática de leitura árabe.
_AR_ROMANIZACAO = {
    'ء': 'ʾ', 'آ': 'ā', 'أ': 'ʾ', 'ؤ': 'ʾ', 'إ': 'ʾ', 'ئ': 'ʾ',
    'ا': 'a', 'ب': 'b', 'ة': 'a', 'ت': 't', 'ث': 'th', 'ج': 'j',
    'ح': 'ḥ', 'خ': 'kh', 'د': 'd', 'ذ': 'dh', 'ر': 'r', 'ز': 'z',
    'س': 's', 'ش': 'sh', 'ص': 'ṣ', 'ض': 'ḍ', 'ط': 'ṭ', 'ظ': 'ẓ',
    'ع': 'ʿ', 'غ': 'gh', 'ف': 'f', 'ق': 'q', 'ك': 'k', 'ل': 'l',
    'م': 'm', 'ن': 'n', 'ه': 'h', 'و': 'w', 'ى': 'ā', 'ي': 'y',
    'ٱ': 'a',
}

# Converte marcas vocálicas árabes para sons latinos aproximados.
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
    # NFKC uniformiza algumas formas unicode equivalentes.
    kana = unicodedata.normalize('NFKC', texto_kana)
    # Converte katakana para hiragana para usar uma única tabela.
    kana = ''.join(
        chr(ord(char) - 0x60) if '\u30a1' <= char <= '\u30f6' else char
        for char in kana
    )
    resultado = []
    # indice é a posição do caractere que estamos lendo.
    indice = 0
    while indice < len(kana):
        atual = kana[indice]
        par = kana[indice:indice + 2]
        if par in _KANA_CONTRACTED:
            # Combinações de dois caracteres são analisadas antes dos simples.
            silaba = _KANA_CONTRACTED[par]
            indice += 2
        elif atual == 'っ':
            # っ pequeno duplica a consoante inicial da sílaba seguinte.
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
            # Marca de vogal longa em katakana: transforma, por exemplo, o em ō.
            if resultado and resultado[-1][-1:] in 'aiueo':
                macrons = {'a': 'ā', 'i': 'ī', 'u': 'ū', 'e': 'ē', 'o': 'ō'}
                ultima = resultado[-1]
                resultado[-1] = ultima[:-1] + macrons[ultima[-1]]
            indice += 1
            continue
        else:
            # Procura o kana individual no mapa.
            silaba = _KANA_ROMANIZACAO.get(atual)
            if silaba is None:
                # Mantém números/pontuação e ASCII sem tentar transliterá-los.
                if atual.isascii() or unicodedata.category(atual).startswith(('P', 'N')):
                    resultado.append(atual)
                    indice += 1
                    continue
                # Kana desconhecido deve causar erro explícito, não desaparecer.
                raise ValueError(f'Kana japonês não reconhecido: {atual!r}')
            indice += 1
        if atual == 'ん' and indice < len(kana):
            # Apóstrofo evita confundir n com a sílaba seguinte em casos ambíguos.
            seguinte = kana[indice:indice + 1]
            proxima_silaba = _KANA_ROMANIZACAO.get(seguinte, '')
            if proxima_silaba.startswith(('a', 'i', 'u', 'e', 'o', 'y')):
                silaba = "n'"
        resultado.append(silaba)

    romaji = ''.join(resultado)
    # Une vogais repetidas que representam vogais longas em japonês.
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
    # Reutiliza o analisador: carregar o dicionário toda vez seria mais lento.
    global _SUDACHI_TOKENIZER
    if _SUDACHI_TOKENIZER is None:
        _SUDACHI_TOKENIZER = dictionary.Dictionary().create()
    return _SUDACHI_TOKENIZER


def _romanizar_japones(texto: str, texto_kana: str = '') -> str:
    # Kanji na leitura auxiliar indica que ela não é uma leitura kana completa.
    if not texto or re.search(r'[\u3400-\u9fff]', texto_kana):
        raise ValueError(
            'A leitura japonesa precisa estar integralmente em kana antes '
            'da conversão para romaji.'
        )

    # Sudachi separa a frase em tokens e fornece leitura e classe gramatical.
    tokenizer = _get_sudachi_tokenizer()
    resultado = []
    capitalizar_proximo = True
    categoria_ultima_palavra = ''
    tokens = tokenizer.tokenize(texto, Tokenizer.SplitMode.C)
    indice_token = 0
    while indice_token < len(tokens):
        # Extrai a palavra superficial, sua leitura e sua classificação.
        token = tokens[indice_token]
        superficie = token.surface()
        leitura_token = token.reading_form()
        classes_gramaticais = token.part_of_speech()
        if (
            classes_gramaticais[0] == '\u52d5\u8a5e'
            and indice_token + 2 < len(tokens)
        ):
            # Junta alguns verbos com て/で + auxiliar para evitar espaços errados.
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
            # Trata っ no fim de um token junto da consoante do token seguinte.
            proximo_token = tokens[indice_token + 1]
            leitura_token += proximo_token.reading_form()
            superficie += proximo_token.surface()
            classes_gramaticais = proximo_token.part_of_speech()
            indice_token += 1
        if all(unicodedata.category(char).startswith('P') for char in superficie):
            # Converte pontuação japonesa e prende-a ao token romanizado anterior.
            pontuacao = ''.join(
                { '。': '.', '、': ',' }.get(
                    char,
                    unicodedata.normalize('NFKC', char),
                )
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
            # Mantém números como algarismos.
            palavra = superficie
        elif superficie in {'こんにちは', 'こんばんは'}:
            # Exceções de leitura convencional que não seguem a leitura literal.
            palavra = {
                'こんにちは': 'konnichiwa',
                'こんばんは': 'konbanwa',
            }[superficie]
        else:
            leitura = leitura_token
            if leitura == '*':
                # Sem leitura no dicionário, só é seguro usar a superfície se for kana.
                if not re.fullmatch(r'[\u3040-\u30ff]+', superficie):
                    raise ValueError(
                        f'Não foi possível obter a leitura japonesa de '
                        f'{superficie!r}.'
                    )
                leitura = superficie
            palavra = _romanizar_kana_japones(leitura)

        if classes_gramaticais[0] == '助詞':
            # A pronúncia destas partículas depende da função gramatical.
            if superficie == 'は':
                palavra = 'wa'
            elif superficie == 'へ':
                palavra = 'e'
            elif superficie == 'を':
                palavra = 'o'

        anexar_anterior = (
            classes_gramaticais[0] == '接尾辞'
            or (
                classes_gramaticais[0] == '助動詞'
                and categoria_ultima_palavra in {'動詞', '助動詞'}
            )
        )
        # Capitaliza o início da frase; sufixos/auxiliares ficam unidos ao verbo.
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
    # reversed=True pede a direção do cirílico para o alfabeto latino.
    return transliterate_text(texto, 'ru', reversed=True)


def gerar_transliteracao_tecnica(
    texto: str,
    lang: str,
    texto_leitura: str = '',
) -> str:
    """Gera a transliteração técnica oficial (DIN 31635 para Árabe, ISO 9 para Russo)."""
    # Texto vazio não tem caracteres a converter.
    if not texto:
        return ''
    if lang == 'ar':
        # Usa a forma vocalizada se disponível; sem ela, tenta o texto recebido.
        forma_vocalizada = texto_leitura or texto
        _validar_vocalizacao_arabe(texto, forma_vocalizada)
        # Retorna a transliteração exata no padrão DIN 31635
        return _transliterar_arabe_din31635(forma_vocalizada)
    if lang == 'ru':
        # Converte caractere por caractere usando a tabela interna.
        resultado = []
        for caractere in texto:
            substituto = _RU_ISO9.get(caractere.casefold(), caractere)
            resultado.append(substituto.upper() if caractere.isupper() else substituto)
        return ''.join(resultado)
    return ''


def gerar_romanizacao(
    texto: str,
    lang: str,
    texto_leitura: str = '',
) -> str:
    """Generate a learner-oriented reading, not a scholarly transliteration."""
    # Primeiro calcula a forma-base apropriada para o idioma.
    resultado = _gerar_romanizacao_base(texto, lang, texto_leitura)
    if lang != 'ar':
        return resultado
    # Simplifica símbolos acadêmicos árabes para facilitar leitura por iniciantes.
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
    return resultado.translate(simplificacoes)


def gerar_campos_foneticos(
    texto: str,
    lang: str,
    texto_leitura: str = '',
) -> tuple[str, str]:
    """Retorna (transliteracao tecnica, romanizacao para o estudante)."""
    # A ordem da tupla importa: primeiro transliteração técnica, depois leitura.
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
    # Indica se alguma chave do cache foi realmente modificada.
    alterou = False
    for chave, texto, leitura in (
        (chave_frase, frase, leitura_frase),
        (chave_palavra, palavra, leitura_palavra),
    ):
        # Calcula os dois tipos de leitura para frase e palavra.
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
            # Só grava quando o valor novo difere do que já estava guardado.
            if cache.get(campo) != valor:
                cache[campo] = valor
                alterou = True
    return alterou


def reparar_romanizacao_cache(
    registros: list[dict],
    cache: dict,
) -> int:
    """Recalcula leituras para traduções já completas no cache."""
    # Quantidade de chaves que precisaram de atualização.
    alteracoes = 0
    # Cada registro do TSV pode ter campos fonéticos em quatro idiomas.
    for registro in registros:
        numero = registro['ID']
        frase_en = registro['Frase_EN']
        palavra_en = registro['Palavra_EN']
        for lang in ('ar', 'zh', 'ja', 'ru'):
            # Usa a configuração para respeitar chaves regionais do cache.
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
                # Sem frase e palavra válidas, não há base para romanizar.
                continue

            leitura_frase = ''
            leitura_palavra = ''
            if lang == 'ar':
                # A forma vocalizada é necessária para inferir vogais árabes.
                leitura_frase = cache.get(f'vocalizada_{chave_frase}', '')
                leitura_palavra = cache.get(f'vocalizada_{chave_palavra}', '')
                try:
                    _validar_vocalizacao_arabe(frase, leitura_frase)
                    _validar_vocalizacao_arabe(palavra, leitura_palavra)
                except (TypeError, ValueError):
                    continue
            elif lang == 'ja':
                # A leitura kana resolve a pronúncia de palavras com kanji.
                leitura_frase = cache.get(f'leitura_kana_{chave_frase}', '')
                leitura_palavra = cache.get(f'leitura_kana_{chave_palavra}', '')
                if not (
                    valor_cache_traducao_valido(leitura_frase)
                    and valor_cache_traducao_valido(leitura_palavra)
                ):
                    continue

            for chave, texto, leitura in (
                (chave_frase, frase, leitura_frase),
                (chave_palavra, palavra, leitura_palavra),
            ):
                # Gera transliteração e romanização para cada frase/palavra.
                transliteracao, romanizacao = gerar_campos_foneticos(
                    texto,
                    lang,
                    leitura,
                )
                for prefixo, valor in (
                    ('translit_', transliteracao),
                    ('romanizacao_', romanizacao),
                ):
                    # Atualiza apenas o campo cujo conteúdo mudou.
                    campo = f'{prefixo}{chave}'
                    if cache.get(campo) != valor:
                        cache[campo] = valor
                        alteracoes += 1
    return alteracoes


def _converter_arabe_vocalizado(texto: str, tabela_letras: dict) -> str:
    """
    Função base responsável por converter o texto árabe vocalizado (com harakāt)
    em caracteres latinos utilizando a tabela especificada (DIN 31635 ou ALA-LC).
    """
    # Sem sinais vocálicos, o conversor não tem informação suficiente de leitura.
    if not re.search(r'[\u064b-\u0652\u0670]', texto):
        raise ValueError(
            'A transliteração/romanização árabe exige a forma vocalizada com harakāt.'
        )


    # resultado acumula letras latinas; as letras-mater representam vogais longas.
    resultado = []
    letras_mater = {'ا', 'و', 'ي', 'ى'}
    vogais_curtas = {'\u064e': 'a', '\u064f': 'u', '\u0650': 'i'}
    indice = 0

    while indice < len(texto):
        # Lê uma letra árabe e depois os sinais que pertencem a ela.
        caractere = texto[indice]
        if caractere.isspace() or unicodedata.category(caractere).startswith('P'):
            # Espaços e pontuação são preservados na saída.
            resultado.append(caractere)
            indice += 1
            continue
        if caractere in _AR_DIACRITICOS or caractere == '\u0651':
            # Um diacrítico isolado é tratado ao processar a letra anterior.
            indice += 1
            continue

        fim_sinais = indice + 1
        while fim_sinais < len(texto) and (
            '\u064b' <= texto[fim_sinais] <= '\u065f'
            or texto[fim_sinais] == '\u0670'
        ):
            fim_sinais += 1
        sinais = texto[indice + 1:fim_sinais]
        # Obtém a consoante correspondente na tabela escolhida.
        base = tabela_letras.get(caractere, caractere)
        if '\u0651' in sinais and base:
            base += base

        # Seleciona uma vogal curta se houver haraka na letra.
        vogal = next(
            (vogais_curtas[sinal] for sinal in sinais if sinal in vogais_curtas),
            '',
        )
        # Tanwin marca terminação an/un/in e substitui a vogal curta simples.
        tanwin = next(
            (sinal for sinal in ('\u064b', '\u064c', '\u064d') if sinal in sinais),
            '',
        )
        if tanwin:
            vogal = _AR_DIACRITICOS[tanwin]

        # Examina a próxima letra para identificar combinações de vogal longa.
        proximo_indice = fim_sinais
        proxima_letra = texto[proximo_indice:proximo_indice + 1]
        vogais_longas = {
            ('\u064e', 'ا'): 'ā',
            ('\u064f', 'و'): 'ū',
            ('\u0650', 'ي'): 'ī',
        }

        fim_sinais_proxima = proximo_indice + 1
        while fim_sinais_proxima < len(texto) and (
            '\u064b' <= texto[fim_sinais_proxima] <= '\u065f'
            or texto[fim_sinais_proxima] == '\u0670'
        ):
            fim_sinais_proxima += 1
        sinais_proxima = texto[proximo_indice + 1:fim_sinais_proxima]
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

        if caractere == 'ة':
            # Ta marbuta varia na representação conforme a presença de sinais.
            base = 't' if sinais else 'a'

        if caractere == 'ا' and '\u064b' in sinais:
            # Tratamento específico da sequência de tanwin com alif.
            base = ''
            if resultado and resultado[-1] == 'a':
                resultado.pop()

        if tanwin == '\u064b' and proxima_letra == 'ا':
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
        # Avança sobre os sinais que já foram processados.
        indice = proximo_indice

    return ''.join(resultado).strip()

def _romanizar_arabe_vocalizado(texto: str) -> str:
    """Gera a Romanização ALA-LC / ONU para o Árabe."""
    # Seleciona o mapa de leitura menos técnico.
    return _converter_arabe_vocalizado(texto, _AR_ROMANIZACAO)

def _transliterar_arabe_din31635(texto: str) -> str:
    """Gera a Transliteração Técnica DIN 31635 para o Árabe."""
    # Seleciona o mapa técnico com letras especiais.
    return _converter_arabe_vocalizado(texto, _AR_DIN31635)


def _validar_vocalizacao_arabe(texto: str, texto_vocalizado: str) -> None:
    # Garante que há ao menos uma marca de vogal árabe.
    if not re.search(r'[\u064b-\u0652\u0670]', texto_vocalizado):
        raise ValueError('A leitura árabe não contém harakāt.')

    # Remove marcas e espaços para comparar somente as letras base.
    texto_base = re.sub(r'[\u064b-\u0652\u0670\s]', '', texto)
    vocalizado_base = re.sub(r'[\u064b-\u0652\u0670\s]', '', texto_vocalizado)
    if unicodedata.normalize('NFC', texto_base) != unicodedata.normalize(
        'NFC',
        vocalizado_base,
    ):
        # Não aceita leituras que introduzam/tirem letras da tradução.
        raise ValueError(
            'A forma vocalizada árabe alterou o texto traduzido; '
            'a geração será interrompida para evitar divergência.'
        )


def _gerar_romanizacao_base(
    texto: str,
    lang: str,
    texto_leitura: str = '',
) -> str:
    """Escolhe o motor que cria a leitura-base conforme o idioma."""
    # Valor vazio não requer processamento.
    if not texto:
        return ''
    if lang == 'zh':
        # Só tenta pinyin quando o texto contém caracteres chineses.
        if not re.search(r'[\u3400-\u4dbf\u4e00-\u9fff]', texto):
            return ''
        silabas = lazy_pinyin(
            texto,
            style=Style.TONE,
            errors=lambda trecho: [trecho],
            strict=False,
        )
        resultado = ''
        for silaba in silabas:
            if all(unicodedata.category(char).startswith('P') for char in silaba):
                resultado = resultado.rstrip() + silaba
            else:
                if resultado:
                    resultado += ' '
                resultado += silaba
        return resultado.strip()
    if lang == 'ja':
        # Japonês usa análise morfológica e kana auxiliar.
        return _romanizar_japones(texto, texto_leitura)
    if lang == 'ru':
        # Russo é convertido pela biblioteca transliterate.
        return _romanizar_russo(texto)
    if lang == 'ar':
        # Árabe precisa validar e converter a leitura vocalizada auxiliar.
        _validar_vocalizacao_arabe(texto, texto_leitura)
        return _romanizar_arabe_vocalizado(texto_leitura)
    return ''


def gerar_transliteracao(
    texto: str,
    lang: str,
    texto_leitura: str = '',
) -> str:
    """Nome antigo mantido para compatibilidade com outros chamadores."""
    # Redireciona para a função-base sem duplicar a lógica.
    return _gerar_romanizacao_base(texto, lang, texto_leitura)

# ==============================================================================
# 4. FUNÇÃO DE AUDITORIA LINGUÍSTICA
# ==============================================================================
def validar_resultado_traducao(resultado: dict, idioma_destino: str) -> dict:
    # Antes de consultar os campos, garante que o objeto é um dicionário.
    if not isinstance(resultado, dict):
        raise ValueError('A resposta da tradução não é um objeto JSON.')

    # Detecta os idiomas que têm validações especiais.
    arabic = idioma_destino.startswith('Modern Standard Arabic')
    japanese = idioma_destino.startswith('Standard Japanese')
    # Todos os seis campos devem existir como texto, mesmo quando algum é vazio.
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
        # A leitura japonesa é obrigatória para converter kanji com segurança.
        leitura_japonesa_obrigatoria = japanese and campo in {
            'frase_leitura_kana',
            'palavra_leitura_kana',
        }
        if leitura_japonesa_obrigatoria and (
            not re.search(r'[\u3040-\u30ff]', valor)
            or re.search(r'[\u3400-\u9fff]', valor)
        ):
            raise ValueError(
                f'O campo {campo} precisa conter somente a leitura '
                'japonesa em kana para a romanização.'
            )
        # Traduções principais não podem ser vazias.
        if campo in {'frase_traduzida', 'palavra_traduzida'} and not valor.strip():
            raise ValueError(f'O campo {campo} veio vazio.')
    # Rejeita mensagens de erro que o modelo tenha devolvido como tradução.
    if any(
        'erro de tradução' in resultado[campo].casefold()
        for campo in ('frase_traduzida', 'palavra_traduzida')
    ):
        raise ValueError('O modelo retornou o marcador de falha de tradução.')

    if arabic:
        # A leitura vocalizada precisa manter as mesmas letras da tradução.
        try:
            _validar_vocalizacao_arabe(
                resultado['frase_traduzida'],
                resultado['frase_vocalizada'],
            )
            _validar_vocalizacao_arabe(
                resultado['palavra_traduzida'],
                resultado['palavra_vocalizada'],
            )
        except ValueError:
            # Solicita ao modelo somente as marcas vocálicas, sem trocar letras.
            print(
                '    [Auto-correção] Corrigindo divergência de vocalização '
                'no árabe...'
            )
            f_voc, p_voc = reparar_vocalizacao_arabe(
                resultado['frase_traduzida'],
                resultado['palavra_traduzida'],
            )
            resultado['frase_vocalizada'] = f_voc
            resultado['palavra_vocalizada'] = p_voc
            _validar_vocalizacao_arabe(
                resultado['frase_traduzida'],
                resultado['frase_vocalizada'],
            )
            _validar_vocalizacao_arabe(
                resultado['palavra_traduzida'],
                resultado['palavra_vocalizada'],
            )

    return resultado

def chamar_ia_com_fallback(prompt: str) -> str:
    # global permite incrementar o contador definido no escopo do módulo.
    global CHAMADAS_GEMINI_NA_EXECUCAO
    # Instrui o modelo a responder em JSON sem explicações ao redor.
    instrucao_sistema = (
        "Você é um especialista linguístico. Responda APENAS com um objeto JSON válido. "
        "Não inclua markdown, explicações ou texto fora do JSON."
    )

    if client is None:
        # Sem chave/cliente, falha claramente antes da chamada de rede.
        raise ErroProvedorPermanente(
            'Chave da API ausente. Verifique a configuração do provedor '
            'nas variáveis de ambiente.'
        )

    try:
        # Aumenta o contador antes de tentar enviar a solicitação.
        CHAMADAS_GEMINI_NA_EXECUCAO += 1
        # Envia mensagem de sistema e prompt do usuário ao Gemini.
        resposta = client.chat.completions.create(
        model=modelo_ia,
        messages=[
                {"role": "system", "content": instrucao_sistema},
                {"role": "user", "content": prompt}
            ],
            response_format={"type": "json_object"},
            temperature=0.0
        )
        return resposta.choices[0].message.content
    except Exception as erro_api:
        # O SDK expõe status HTTP; códigos distintos recebem tratamento distinto.
        status_http = getattr(erro_api, 'status_code', None)
        if status_http == 429:
            # Tenta extrair do texto do Google o tempo recomendado para esperar.
            detalhes = str(erro_api)
            espera = re.search(
                r'Please retry in\s+([0-9hms.]+)',
                detalhes,
                flags=re.IGNORECASE,
            )
            orientacao_espera = (
                f" O Google informou para tentar novamente em "
                f"{espera.group(1).rstrip('.')}."
                if espera
                else " Consulte o tempo de liberação indicado pelo Google."
            )
            raise ErroCotaProvedor(
                "A cota/limite gratuito do Gemini foi atingido após "
                f"{CHAMADAS_GEMINI_NA_EXECUCAO} chamadas tentadas nesta "
                "execução. Nenhuma nova chamada será feita agora."
                f"{orientacao_espera}"
            ) from erro_api
        if status_http in {400, 401, 403, 404, 422}:
            # Erros de pedido/autorização não são resolvidos por repetir.
            raise ErroProvedorPermanente(
                f'API do Gemini recusou a solicitação (HTTP {status_http}). '
                'Verifique sua GEMINI_API_KEY e se o limite de cotas não foi excedido.'
            ) from erro_api

        if cliente_lmstudio is None:
            # Sem fallback local configurado, devolve o erro original.
            raise

        print(
            '    [!] Groq indisponível temporariamente; fallback LM Studio '
            'habilitado explicitamente.'
        )

    # Se habilitado, tenta o servidor local como alternativa.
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
            f'Falha na API Groq e no fallback LM Studio: {type(erro_lm).__name__}. '
            'Confira se o servidor local está ativo e acessível.'
        ) from erro_lm
        if cliente_lmstudio is None:
            raise

        print(
            '    [!] xAI indisponível temporariamente; fallback LM Studio '
            'habilitado explicitamente.'
        )

    # Fallback local é opt-in para não esconder falhas de configuração da xAI.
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
            f'Falha na API xAI e no fallback LM Studio: {type(erro_lm).__name__}. '
            'Confira se o servidor local está ativo e acessível.'
        ) from erro_lm

def reparar_vocalizacao_arabe(
    frase_traduzida: str,
    palavra_traduzida: str,
) -> tuple[str, str]:
    """
    Ask the language model to add harakāt without changing the Arabic text.
    The caller validates the returned strings before accepting them.
    """
    # Monta uma instrução pedindo harakat para dois textos já traduzidos.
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
    # Faz a chamada ao provedor e recebe JSON em texto.
    texto_json = chamar_ia_com_fallback(prompt)
    # json.loads transforma a representação textual em objeto Python.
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

def traduzir_tudo_com_ia(frase_en: str, palavra_en: str, idioma_destino: str) -> dict:
    # Prepara um pedido individual contendo tradução e campos auxiliares.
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
    4. Nunca escreva avisos de erro na string.
    """

    # Envia o pedido; depois interpreta e verifica o objeto recebido.
    texto_json = chamar_ia_com_fallback(prompt)
    try:
        resultado = json.loads(texto_json)
        return validar_resultado_traducao(resultado, idioma_destino)
    except json.JSONDecodeError:
        raise ValueError("A IA não retornou um JSON válido.")

def traduzir_lote_com_ia(itens: list[dict]) -> list[dict]:
    # Não faz chamada inútil para uma lista vazia.
    if not itens:
        return []

    # Limita os dados do prompt aos campos necessários para traduzir cada item.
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

    # Instrui o modelo a devolver identificadores para relacionar respostas.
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
    6. Nunca escreva avisos de erro na string.

    Entradas:
    {json.dumps(entradas_prompt, ensure_ascii=False)}
    """

    # Faz a chamada e transforma o JSON recebido em estruturas Python.
    texto_json = chamar_ia_com_fallback(prompt)
    try:
        payload = json.loads(texto_json)
    except json.JSONDecodeError:
        raise ValueError("A IA falhou em retornar um lote JSON válido.")

    itens_traducao = payload.get('traducoes')
    # Uma resposta sem lista não pode ser associada de forma segura aos pedidos.
    if not isinstance(itens_traducao, list):
        raise ValueError('A resposta do lote precisa conter uma lista "traducoes".')

    traducoes = []
    for item in itens_traducao:
        # Cada elemento precisa ser objeto com ID, idioma e campos de tradução.
        if not isinstance(item, dict):
            raise ValueError('Cada tradução do lote precisa ser um objeto.')
        traducoes.append(item)
    return traducoes

def traduzir_com_retentativas(frase_en: str, palavra_en: str, idioma_destino: str, numero_registro: int, lang: str) -> dict:
    # Contador local das tentativas desta tradução individual.
    tentativa = 0
    while tentativa < 3:
        try:
            return traduzir_tudo_com_ia(frase_en, palavra_en, idioma_destino)
        except ErroProvedorPermanente:
            # Cota e erros permanentes devem subir até o tratamento principal.
            raise
        except Exception as e:
            tentativa += 1
            espera = 5 * tentativa
            # Mostra o erro e espera 5, depois 10 segundos antes de tentar de novo.
            print(f"    [!] Erro na tradução (registro {numero_registro}, {lang}): {e}. Tentando novamente em {espera}s...")
            time.sleep(espera)
    raise RuntimeError(f"Registro {numero_registro} abortado após falhas consecutivas para proteger o cache de erros de tradução.")

def traduzir_lote_com_retentativas(itens: list[dict]) -> list[dict]:
    # Retry da comunicação/resposta do lote, diferente do retry de item inválido.
    tentativa = 0
    while tentativa < 3:
        try:
            return traduzir_lote_com_ia(itens)
        except ErroProvedorPermanente:
            # Não insiste se o provedor informou uma cota ou recusa permanente.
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
    # Gera uma chave consistente usando ID, palavra inglesa minúscula e idioma.
    return f"palavra_{numero}_{palavra.lower()}_{cache_lang}"


def preparar_pastas_audio(
    diretorio_base: str = DIRETORIO_BASE,
) -> tuple[str, dict[str, str]]:
    # Cria a pasta geral e uma subpasta para cada idioma.
    pasta_audios = os.path.join(diretorio_base, "audios_poliglota")
    os.makedirs(pasta_audios, exist_ok=True)
    pastas_idiomas = {}
    for lang in IDIOMAS_CONFIG:
        pasta_lang = os.path.join(pasta_audios, lang)
        os.makedirs(pasta_lang, exist_ok=True)
        pastas_idiomas[lang] = pasta_lang
    return pasta_audios, pastas_idiomas


def carregar_cache():
    # Se ainda não há arquivo, começar com cache vazio é permitido.
    if not os.path.exists(CACHE_ARQUIVO):
        return {}

    with open(CACHE_ARQUIVO, 'r', encoding='utf-8') as f:
        # json.load lê o conteúdo do arquivo como objeto Python.
        cache = json.load(f)
    if not isinstance(cache, dict):
        raise ValueError(f'O cache precisa ser um objeto JSON: {CACHE_ARQUIVO}')
    return cache


def valor_cache_traducao_valido(valor) -> bool:
    # Aceita texto não vazio e rejeita o marcador conhecido de falha.
    return (
        isinstance(valor, str)
        and bool(valor.strip())
        and 'erro de tradução' not in valor.casefold()
    )

def salvar_cache(cache):
    # Escreve primeiro em arquivo temporário para proteger o cache principal.
    temp_path = f"{CACHE_ARQUIVO}.tmp"
    for tentativa in range(3):
        try:
            with open(temp_path, 'w', encoding='utf-8') as f:
                json.dump(cache, f, ensure_ascii=False, indent=4)
                # flush/fsync pedem ao sistema que descarregue os dados gravados.
                f.flush()
                os.fsync(f.fileno())
            # Substituição atômica: o cache final não fica escrito pela metade.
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
    # Constrói as chaves de frase/palavra que correspondem a este registro.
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
        # Tradução principal faltante significa que será preciso gerar/reparar.
        return False

    vocalizada_frase = cache.get(f'vocalizada_{chave_frase}', '')
    vocalizada_palavra = cache.get(f'vocalizada_{chave_palavra}', '')
    leitura_frase = cache.get(f'leitura_kana_{chave_frase}', '')
    leitura_palavra = cache.get(f'leitura_kana_{chave_palavra}', '')
    try:
        # Além da tradução, testa se os motores locais conseguem gerar leitura.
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
            gerar_campos_foneticos(frase, lang, leitura_frase)
            gerar_campos_foneticos(palavra, lang, leitura_palavra)
        else:
            gerar_campos_foneticos(frase, lang)
            gerar_campos_foneticos(palavra, lang)
    except (TypeError, ValueError):
        # Dados auxiliares inválidos também tornam o idioma incompleto.
        return False
    return True


def aplicar_traducoes_lote(
    entradas: list[dict],
    traducoes: list[dict],
    cache: dict,
) -> tuple[set[tuple[int, str]], dict[tuple[int, str], str]]:
    # Mapa (ID, idioma) → entrada: permite encontrar rapidamente o pedido original.
    entradas_por_chave = {
        (entrada['id'], entrada['lang']): entrada
        for entrada in entradas
    }
    # O conjunto registra respostas aceitas; o dicionário registra rejeições.
    recebidas = set()
    falhas_validacao = {}
    for traducao in traducoes:
        try:
            # Normaliza o idioma e converte o ID textual em número inteiro.
            lang_resposta = normalizar_codigo_idioma(traducao['lang'])
            numero_resposta = int(traducao['id'])
        except (KeyError, TypeError, ValueError) as erro:
            raise ValueError(
                f'Resposta de tradução sem ID/idioma reconhecido: {traducao!r}'
            ) from erro
        chave = (numero_resposta, lang_resposta)
        # A API não deve responder com um ID/idioma que não foi solicitado.
        entrada = entradas_por_chave.get(chave)
        if entrada is None:
            raise ValueError(
                f'A resposta da API não corresponde a uma entrada '
                f'solicitada: {chave!r}.'
            )
        traducao['lang'] = lang_resposta
        if '_erro_validacao' in traducao:
            # Guarda um erro de validação anterior para reportar/repetir o item.
            falhas_validacao[chave] = traducao['_erro_validacao']
            continue

        # Revalida o resultado e preserva traduções existentes quando válidas.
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
            if valor_cache_traducao_valido(entrada.get('frase_existente')):
                # Mantém a frase antiga e valida os auxiliares contra ela.
                campos_traducao['frase_traduzida'] = entrada['frase_existente']
            if valor_cache_traducao_valido(entrada.get('palavra_existente')):
                # Mesma regra para a palavra já salva.
                campos_traducao['palavra_traduzida'] = entrada['palavra_existente']
            resultado = validar_resultado_traducao(
                campos_traducao,
                config['target'],
            )
            numero = entrada['id']
            cache_lang = config.get('cache_key', entrada['lang'])
            chave_frase = f"{numero}_{entrada['frase_ingles']}_{cache_lang}"
            chave_palavra = chave_cache_palavra(
                numero,
                entrada['palavra_ingles'],
                cache_lang,
            )
            frase = (
                cache[chave_frase]
                if valor_cache_traducao_valido(cache.get(chave_frase))
                else resultado['frase_traduzida']
            )
            palavra = (
                cache[chave_palavra]
                if valor_cache_traducao_valido(cache.get(chave_palavra))
                else resultado['palavra_traduzida']
            )
            lang = entrada['lang']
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
            # A resposta não entra no cache se falhar em qualquer verificação.
            falhas_validacao[chave] = str(erro_validacao)
            continue

        # A validação passou: agora grava tradução e campos calculados.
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
            # Guarda os dados usados futuramente para romanizar árabe.
            cache[f'vocalizada_{chave_frase}'] = vocalizada_frase
            cache[f'vocalizada_{chave_palavra}'] = vocalizada_palavra
        elif lang == 'ja':
            # Guarda a leitura usada futuramente para romanizar japonês.
            cache[f'leitura_kana_{chave_frase}'] = leitura_frase
            cache[f'leitura_kana_{chave_palavra}'] = leitura_palavra
        recebidas.add(chave)

    return recebidas, falhas_validacao


def preencher_cache_com_lotes(registros: list[dict], cache: dict) -> None:
    # Divide a lista em fatias de BATCH_SIZE, sem carregar tudo em um prompt.
    for inicio in range(0, len(registros), BATCH_SIZE):
        registros_lote = registros[inicio:inicio + BATCH_SIZE]
        entradas = []
        cache_alterado = False
        for registro in registros_lote:
            # Para cada registro, examina todos os idiomas de destino.
            numero = registro['ID']
            frase_en = registro['Frase_EN']
            palavra_en = registro['Palavra_EN']
            for lang, config in IDIOMAS_CONFIG.items():
                cache_lang = config.get('cache_key', lang)
                chave_frase = f'{numero}_{frase_en}_{cache_lang}'
                chave_palavra = chave_cache_palavra(numero, palavra_en, cache_lang)
                if cache_idioma_completo(registro, lang, cache):
                    # Se completo, só corrige valores fonéticos locais se necessário.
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
                # Se falta dado, prepara a entrada para o pedido ao modelo.
                entradas.append({
                    'id': numero,
                    'lang': lang,
                    'idioma_destino': config['target'],
                    'frase_ingles': frase_en,
                    'palavra_ingles': palavra_en,
                    'frase_existente': (
                        cache.get(chave_frase, '')
                        if valor_cache_traducao_valido(cache.get(chave_frase))
                        else ''
                    ),
                    'palavra_existente': (
                        cache.get(chave_palavra, '')
                        if valor_cache_traducao_valido(cache.get(chave_palavra))
                        else ''
                    ),
                })

        if cache_alterado:
            # Persiste alterações locais antes de iniciar chamada externa.
            salvar_cache(cache)
        if not entradas:
            # Este lote já estava completo.
            continue

        # Indexa entradas para comparar respostas e descobrir ausências.
        entradas_por_chave = {
            (entrada['id'], entrada['lang']): entrada
            for entrada in entradas
        }
        recebidas = set()
        falhas_validacao = {}
        entradas_pendentes = entradas
        for tentativa in range(MAX_TENTATIVAS_CORRECAO_LOTE):
            # Solicita traduções apenas para itens ainda pendentes.
            traducoes = traduzir_lote_com_retentativas(entradas_pendentes)
            recebidas_na_tentativa, falhas_na_tentativa = aplicar_traducoes_lote(
                entradas_pendentes,
                traducoes,
                cache,
            )
            recebidas.update(recebidas_na_tentativa)
            falhas_validacao.update(falhas_na_tentativa)
            if recebidas_na_tentativa:
                # Salva após cada rodada aceita, protegendo progresso parcial.
                salvar_cache(cache)

            faltantes = set(entradas_por_chave) - recebidas
            if not faltantes:
                break
            if tentativa + 1 == MAX_TENTATIVAS_CORRECAO_LOTE:
                break

            print(
                f'    [!] {len(faltantes)} tradução(ões) incompleta(s); '
                f'retentando somente os itens pendentes '
                f'({tentativa + 2}/{MAX_TENTATIVAS_CORRECAO_LOTE}).'
            )
            time.sleep(5)
            entradas_pendentes = [
                entradas_por_chave[chave]
                for chave in sorted(faltantes)
            ]

        if recebidas:
            # Pausa para evitar ritmo excessivo de chamadas ao provedor.
            print("Pausa de 5 segundos para respeitar o limite gratuito do Gemini...")
            time.sleep(5)

        faltantes = set(entradas_por_chave) - recebidas
        if faltantes:
            # Após as tentativas, acrescenta ao log os itens que ainda falharam.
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
    # Essa função converte cada linha TSV em um registro estruturado.
    # A quantidade precisa corresponder às constantes da base.
    if len(linhas) != TOTAL_REGISTROS:
        raise ValueError(
            f'A base Anki precisa ter {TOTAL_REGISTROS} linhas; encontrei {len(linhas)}.'
        )

    registros = []
    temas_por_bloco = {}
    for indice, linha in enumerate(linhas, 1):
        # enumerate(..., 1) conta linhas começando em 1 para mensagens legíveis.
        partes = extrair_partes_linha(linha)
        if len(partes) != 9 or not partes[0].isdigit():
            raise ValueError(
                f'Linha {indice} inválida: esperava 9 colunas e um ID numérico.'
            )

        numero_registro = int(partes[0])
        # ID deve acompanhar a posição: linha 1 tem ID 1, e assim por diante.
        if numero_registro != indice:
            raise ValueError(
                f'ID fora de sequência na linha {indice}: encontrei {numero_registro}.'
            )

        tema = partes[1]
        if not tema or 'indefinido' in tema.casefold():
            raise ValueError(f'O registro {numero_registro} não tem tema válido.')
        numero_bloco = (numero_registro - 1) // FRASES_POR_BLOCO + 1
        # setdefault guarda o primeiro tema do bloco e devolve o tema guardado.
        tema_anterior = temas_por_bloco.setdefault(numero_bloco, tema)
        if tema_anterior != tema:
            raise ValueError(
                f'O bloco {numero_bloco} possui temas diferentes entre suas dez frases.'
            )

        frase_en = partes[4]
        if not frase_en or 'Tema:' in frase_en:
            raise ValueError(f'A frase em inglês do registro {numero_registro} é inválida.')

        # Guarda somente campos que as etapas seguintes realmente usam.
        registros.append({
            'ID': numero_registro,
            'Tema': tema,
            'Palavra_EN': partes[2],
            'Palavra_PT': partes[3],
            'Frase_EN': frase_en,
            'Frase_PT': partes[6],
        })
    return registros


def validar_cache_completo(registros, cache):
    # Coleta IDs incompletos separadamente para cada idioma.
    faltantes_por_idioma = {lang: [] for lang in IDIOMAS_CONFIG}
    for registro in registros:
        numero_registro = registro['ID']
        chave_base = f"{numero_registro}_{registro['Frase_EN']}"
        for lang, config in IDIOMAS_CONFIG.items():
            # Traduz o código interno no sufixo efetivamente usado pelo cache.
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
            if lang in {'ar', 'zh', 'ja', 'ru'}:
                # Esses quatro idiomas precisam de romanização para o card.
                chaves += (
                    f'romanizacao_{chave_base}_{cache_lang}',
                    f'romanizacao_{chave_palavra}',
                )
            if lang == 'ar':
                # Árabe também exige versões vocalizadas da frase e palavra.
                chaves += (
                    f'vocalizada_{chave_base}_{cache_lang}',
                    f'vocalizada_{chave_palavra}',
                )
            elif lang == 'ja':
                # Japonês também exige leituras kana para converter kanji.
                chaves += (
                    f'leitura_kana_{chave_base}_{cache_lang}',
                    f'leitura_kana_{chave_palavra}',
                )
            if any(
                not valor_cache_traducao_valido(cache.get(chave))
                for chave in chaves
            ):
                faltantes_por_idioma[lang].append(numero_registro)

    idiomas_incompletos = {
        lang: ids
        for lang, ids in faltantes_por_idioma.items()
        if ids
    }
    if idiomas_incompletos:
        # Impede gerar pacote incompleto e mostra exemplos de IDs pendentes.
        resumo = '; '.join(
            f'{lang}: {len(ids)} registros ausentes (ex.: {", ".join(map(str, ids[:5]))})'
            for lang, ids in idiomas_incompletos.items()
        )
        raise ValueError(
            'Cache incompleto; nenhum pacote foi montado no modo somente Anki. '
            f'{resumo}'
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
async def gerar_audio_com_insistencia(texto: str, caminho: str, voz: str):
    """Generate a non-empty MP3, allowing longer utterances more time."""
    # Não envia texto vazio ao serviço de voz.
    if not isinstance(texto, str) or not texto.strip():
        raise ValueError('O texto do áudio não pode estar vazio.')
    # Reutiliza arquivo de áudio válido, evitando geração repetida.
    if os.path.isfile(caminho) and os.path.getsize(caminho) > 0:
        return True

    # Cria a pasta destino e escreve primeiro em nome temporário.
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    caminho_temporario = f'{caminho}.tmp'
    # Frases longas recebem timeout maior, com mínimo e máximo definidos.
    timeout_segundos = min(180, max(45, 30 + len(texto) * 0.2))
    tentativa = 1
    espera = 2
    limite_tentativas = 5
    while tentativa <= limite_tentativas:
        try:
            # Comunicate configura voz/texto; save grava o áudio de forma assíncrona.
            comunicador = edge_tts.Communicate(texto, voz)
            await asyncio.wait_for(
                comunicador.save(caminho_temporario),
                timeout=timeout_segundos,
            )
            # Não considera sucesso um arquivo ausente ou de tamanho zero.
            if not os.path.isfile(caminho_temporario) or os.path.getsize(
                caminho_temporario
            ) == 0:
                raise IOError('Edge TTS não criou um arquivo de áudio válido.')
            # Só publica o arquivo depois de validar a gravação temporária.
            os.replace(caminho_temporario, caminho)
            return True
        except Exception as e:
            # Remove resultado parcial antes de repetir ou devolver erro.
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

        # Incrementa tentativa e aumenta a pausa, no máximo até 20 segundos.
        tentativa += 1
        espera = min(espera + 2, 20)

    raise RuntimeError(f'Falha ao gerar áudio em {caminho}.')


async def gerar_audios_frases_do_cache(
    caminho_arquivo: str,
    cache: dict | None = None,
    diretorio_base: str = DIRETORIO_BASE,
    limite: int | None = None,
) -> dict[str, int]:
    """Generate only phrase audio for translations already present in cache."""
    # Lê a mesma base que o modo principal e reaproveita sua validação.
    with open(caminho_arquivo, 'r', encoding='utf-8') as arquivo:
        registros = validar_base_anki(arquivo.readlines())
    if limite is not None:
        # O limite é opcional para gerar apenas um subconjunto de teste.
        if limite < 1:
            raise ValueError('O limite de registros precisa ser maior que zero.')
        registros = registros[:limite]

    # Usa cache informado por quem chamou ou lê o arquivo padrão.
    dados_cache = carregar_cache() if cache is None else cache
    if not isinstance(dados_cache, dict):
        raise ValueError('O cache precisa ser um objeto JSON.')

    _, pastas_idiomas = preparar_pastas_audio(diretorio_base)
    # Prepara contadores separados para resumir o trabalho.
    resumo = {
        'registros': 0,
        'audios_gerados': 0,
        'audios_existentes': 0,
        'idiomas_ignorados': 0,
        'falhas': 0,
    }
    falhas = []
    for registro in registros:
        numero = registro['ID']
        frase_en = registro['Frase_EN']
        chave_frase_base = f'{numero}_{frase_en}'
        audios_registro = 0
        for lang, config in IDIOMAS_CONFIG.items():
            # Procura apenas a frase traduzida; este modo não precisa da palavra.
            cache_lang = config.get('cache_key', lang)
            chave_frase = f'{chave_frase_base}_{cache_lang}'
            frase = dados_cache.get(chave_frase)
            if not valor_cache_traducao_valido(frase):
                # Sem frase traduzida não existe texto de áudio para gerar.
                resumo['idiomas_ignorados'] += 1
                continue

            caminho_frase = os.path.join(
                pastas_idiomas[lang],
                f'{lang}_{numero}.mp3',
            )
            existente = (
                os.path.isfile(caminho_frase)
                and os.path.getsize(caminho_frase) > 0
            )
            try:
                # Tenta gerar o MP3 para a voz associada ao idioma.
                await gerar_audio_com_insistencia(
                    frase,
                    caminho_frase,
                    config['voz'],
                )
            except Exception as erro:
                # Guarda os detalhes e continua com outros idiomas/registros.
                resumo['falhas'] += 1
                falhas.append(
                    f'{numero}/{lang}/{os.path.basename(caminho_frase)}: '
                    f'{type(erro).__name__}: {erro}'
                )
                continue
            if existente:
                resumo['audios_existentes'] += 1
            else:
                resumo['audios_gerados'] += 1
            audios_registro += 1
        if audios_registro:
            resumo['registros'] += 1

    print(
        'Áudio das frases do cache: '
        f"{resumo['audios_gerados']} gerados, "
        f"{resumo['audios_existentes']} já existentes, "
        f"{resumo['idiomas_ignorados']} idiomas ignorados, "
        f"{resumo['falhas']} falhas."
    )
    if falhas:
        # Mostra algumas falhas e sinaliza que a tarefa não terminou limpa.
        detalhes = '\n'.join(falhas[:10])
        raise RuntimeError(
            f"Falharam {len(falhas)} áudios de frase. "
            f"Primeiras falhas:\n{detalhes}"
        )
    return resumo

# ==========================================
# 5. LOOP CENTRAL ASSÍNCRONO
# ==========================================
async def processar_banco_dados(caminho_arquivo: str):
    # Abertura UTF-8 preserva acentos, árabe, kana e caracteres chineses.
    with open(caminho_arquivo, 'r', encoding='utf-8') as f:
        linhas = f.readlines()
    # Converte TSV em registros e recusa base com estrutura inesperada.
    registros = validar_base_anki(linhas)
    # Carrega traduções persistidas de execuções anteriores.
    cache = carregar_cache()
    locales_alvo = ', '.join(
        f'{IDIOMAS_CONFIG[lang]["nome"]}: {IDIOMAS_CONFIG[lang]["locale"]}'
        for lang in ('zh', 'fr', 'es')
    )
    print(
        f'[i] Variantes regionais solicitadas ao Gemini: {locales_alvo}. '
        'A instrução de locale reduz mistura regional, mas não substitui '
        'revisão linguística.'
    )
    if APENAS_GERAR_ANKI:
        # No modo sem tradução, tenta reparar romanizações locais e exige cache pronto.
        if reparar_romanizacao_cache(registros, cache):
            salvar_cache(cache)
        validar_cache_completo(registros, cache)

    tempo_inicio = time.time()
    # Limite total da execução para encerrar com segurança se demorar demais.
    tempo_limite = 500.0 * 3600 # Proteção anti-corte do GitHub Actions (5.5h)

    # O progresso agora é controlado 100% pelo cache_traducoes.json.
    # Garantimos que a leitura sempre comece da linha 1 para incluir todos os cards no Anki.
    linha_inicial = 0

    pasta_audios, pastas_idiomas = preparar_pastas_audio()

    if not APENAS_GERAR_ANKI:
        # Modo normal: completa traduções antes de construir os decks.
        preencher_cache_com_lotes(registros, cache)
        alteracoes_regionais = normalizar_cache_variantes_regionais(
            cache,
            registros,
        )
        if alteracoes_regionais:
            salvar_cache(cache)
            print(
                f"Variantes regionais normalizadas para Fran?a/Espanha: "
                f"{alteracoes_regionais} campos."
            )
        if reparar_romanizacao_cache(registros, cache):
            # Salva romanizações locais calculadas a partir de dados já existentes.
            salvar_cache(cache)
        # Barreira: não segue para os decks se houver campo obrigatório faltante.
        validar_cache_completo(registros, cache)

    # Cada idioma recebe um deck e uma lista própria de arquivos de mídia.
    baralhos = {}
    midias = {lang: [] for lang in IDIOMAS_CONFIG}
    
    for lang in IDIOMAS_CONFIG:
        # Cria identificador e título do deck daquele idioma.
        deck_id = abs(hash(f"Fluentli_Exp_{lang}")) % (10**10)
        baralhos[lang] = genanki.Deck(deck_id, f"Fluentli - {IDIOMAS_CONFIG[lang]['nome']}")

    if APENAS_GERAR_ANKI:
        print(f"[*] MODO GERAR ANKI APENAS ATIVADO. Extraindo do cache...\n")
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
        # Removido o 'continue' por linha_inicial para garantir que o cache seja verificado
        # desde o início e que todos os cards sejam adicionados ao baralho do Anki.
        if not APENAS_GERAR_ANKI and time.time() - tempo_inicio > tempo_limite:
            # Marca interrupção planejada; decks incompletos não serão publicados.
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
        if not APENAS_GERAR_ANKI:
            print(f"[{numero_registro}/{len(linhas)}] Processando: {frase_en[:50]}...")

        for lang, config in IDIOMAS_CONFIG.items():
            # Para este registro/idioma, monta todas as chaves do cache.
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

            if APENAS_GERAR_ANKI:
                # Lê os campos já existentes sem solicitar tradução ao provedor.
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
                # Modo normal verifica se tradução, auxiliares e fonética já existem.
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
                    # Reutiliza o cache e recalcula campos fonéticos localmente.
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
                    # Solicita ao modelo somente quando o cache está incompleto.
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
                    # Copia traduções validadas para as chaves definitivas.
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
                        # Mantém vocalização para romanizações futuras.
                        cache[chave_vocalizada_frase] = vocalizada_frase
                        cache[chave_vocalizada_palavra] = vocalizada_palavra
                    elif lang == 'ja':
                        # Mantém kana para romanizações futuras.
                        cache[chave_leitura_kana_frase] = leitura_kana_frase
                        cache[chave_leitura_kana_palavra] = leitura_kana_palavra
                    salvar_cache(cache)



            # === 4. ÁUDIO DA FRASE ===
            # O nome inclui idioma e ID; isso evita colisões entre registros.
            nome_audio_frase = f'{lang}_{numero_registro}.mp3'
            caminho_audio_frase = os.path.join(
                pastas_idiomas[lang],
                nome_audio_frase,
            )

            await gerar_audio_com_insistencia(
                frase_alvo,
                caminho_audio_frase,
                config['voz'],
            )

            campo_audio_frase = f'[sound:{nome_audio_frase}]'
            # Anki usa esta sintaxe para associar mídia à nota.
            midias[lang].append(caminho_audio_frase)

            # Cria uma nota preenchendo os campos na ordem do MODELO_POLIGLOTA.
            nota = genanki.Note(
                model=MODELO_POLIGLOTA,
                fields=[
                    str(numero_registro),
                    tema,
                    palavra_en,
                    frase_en,
                    config['nome'],      # Campo IdiomaAlvo (ex: Árabe padrão moderno)
                    frase_alvo,          # Campo FraseAlvo
                    palavra_alvo,        # Campo PalavraAlvo
                    '',
                    '',
                    romanizacao_palavra,
                    romanizacao_str,
                    campo_audio_frase,
                    palavra_pt,
                    frase_pt,
                ]
            )
            # Adiciona a nota ao deck correspondente.
            baralhos[lang].add_note(nota)

    if processamento_incompleto:
        # Sai antes de sobrescrever pacotes com decks parciais.
        print('[!] Processamento incompleto; pacotes não foram sobrescritos.')
        return

    if not APENAS_GERAR_ANKI:
        # Confere novamente completude de cache e quantidade de cards por deck.
        validar_cache_completo(registros, cache)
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

    if not APENAS_GERAR_ANKI:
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
            # Nomeia o pacote e grava o deck Anki para aquele idioma.
            prefixo = (
                f'TESTE_{STATUS_PACOTE}_'
                if APENAS_GERAR_ANKI
                else f'{STATUS_PACOTE}_'
            )
            nome_pacote = os.path.join(
                DIRETORIO_BASE,
                f"{prefixo}{IDIOMAS_CONFIG[lang]['nome']}.apkg",
            )
            pacote = genanki.Package(baralho)
            pacote.media_files = midias[lang]
            try:
                # Package coleta notas e mídia e escreve o arquivo .apkg.
                pacote.write_to_file(nome_pacote)
                pacotes_gerados.append(nome_pacote)
                print(f"  [+] SUCESSO: {nome_pacote} gerado! ({len(baralho.notes)} cartas)")
            except Exception as e:
                print(f"  [-] Erro ao salvar {nome_pacote}: {e}")

    if APENAS_GERAR_ANKI:
        print("\n[!] Modo de teste concluído. Verifique os arquivos .apkg gerados na sua pasta.")
        return

    print("\n=================================")
    print("Criando arquivo ZIP final contendo os decks, pastas de áudio e o cache...")
    nome_zip = os.path.join(
        DIRETORIO_BASE,
        f'{STATUS_PACOTE}_Pacotes_Completos_Fluentli.zip',
    )

    with zipfile.ZipFile(nome_zip, 'w', zipfile.ZIP_DEFLATED) as zipf:
        # Adiciona os pacotes Anki que foram gerados com sucesso.
        # Adicionar os apkg
        for pct in pacotes_gerados:
            if os.path.exists(pct):
                zipf.write(pct, os.path.basename(pct))

        # Adicionar as pastas de aúdio
        # Percorre áudios e conserva a estrutura de subpastas no ZIP.
        for root, dirs, files in os.walk(pasta_audios):
            dirs[:] = [diretorio for diretorio in dirs if diretorio != 'palavras']
            for file in files:
                caminho_arquivo = os.path.join(root, file)
                # Preservar a estrutura de pastas dentro do zip (ex: audios_poliglota/ar/ar_1.mp3)
                arcname = os.path.relpath(caminho_arquivo, start=DIRETORIO_BASE)
                zipf.write(caminho_arquivo, arcname)

        # Adicionar o cache
        if os.path.exists(CACHE_ARQUIVO):
            # Inclui o cache usado para gerar os decks.
            zipf.write(CACHE_ARQUIVO, os.path.basename(CACHE_ARQUIVO))

    print(f"  [+] SUCESSO: Arquivo {nome_zip} gerado com sucesso!")

# ==========================================
# PONTO DE ENTRADA DO SCRIPT
# ==========================================
if __name__ == "__main__":
    # Este bloco roda somente quando o arquivo é executado diretamente.
    # Importar o módulo em outro programa não inicia a geração automaticamente.
    # Define o nome exato do arquivo TSV contendo os 6.080 registros
    ARQUIVO_ALVO = os.path.join(DIRETORIO_BASE, "anki_principal_v2.tsv")

    # argparse cria a interface de opções da linha de comando.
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
        '--limite',
        type=int,
        help='Limita a quantidade de registros do TSV processados no modo de áudio.',
    )
    argumentos = parser.parse_args()
    # O limite só faz sentido no modo de geração de áudio do cache.
    if argumentos.limite is not None and not argumentos.gerar_audios_frases_cache:
        parser.error(
            '--limite só pode ser usado com --gerar-audios-cache ou '
            '--gerar-audios-frases-cache.'
        )
    # Também impede um limite zero ou negativo.
    if argumentos.limite is not None and argumentos.limite < 1:
        parser.error('--limite precisa ser maior que zero.')

    # Ajuste específico para sistemas Windows tratarem loops assíncronos corretamente
    if os.name == 'nt':
        # Seleciona o loop compatível com Windows para asyncio.
        asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

    try:
        if argumentos.gerar_audios_frases_cache:
            # Roda somente a rotina de áudio para traduções já armazenadas.
            asyncio.run(
                gerar_audios_frases_do_cache(
                    ARQUIVO_ALVO,
                    limite=argumentos.limite,
                )
            )
        else:
            # Caminho padrão: traduz/cache, gera áudio e monta os decks.
            asyncio.run(processar_banco_dados(ARQUIVO_ALVO))
    except ErroCotaProvedor as erro:
        # Informa pausa por cota sem apagar o cache salvo.
        print(f'\n[PAUSADO] {erro}')
        print(
            f'O cache salvo permanece em {CACHE_ARQUIVO}. '
            'Depois que a cota for liberada, execute novamente o mesmo comando; '
            'as traduções já completas serão puladas.'
        )
        # Código de saída 2 indica execução interrompida por cota.
        raise SystemExit(2)