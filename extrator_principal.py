import argparse
import asyncio
import os
import re
import tempfile
import unicodedata

import edge_tts
import pandas as pd

# ================= CONFIGURAÇÕES =================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PASTA_BLOCOS = os.path.join(BASE_DIR, 'blocos')
PASTA_AUDIOS = os.path.join(BASE_DIR, 'audios')
ARQUIVO_ANKI = os.path.join(BASE_DIR, 'anki_principal_v2.tsv')

# Vozes Profissionais Premium (Microsoft Azure Neural)
VOZ_INGLES = 'en-US-AndrewNeural'      
VOZES_INGLES = (
    'en-US-BrianMultilingualNeural',
    'en-US-AvaMultilingualNeural',
    'en-US-ChristopherNeural',
    'en-US-EmmaMultilingualNeural',
    'en-US-AndrewMultilingualNeural',
    'en-US-JennyNeural',
)
VOZ_PORTUGUES = 'pt-BR-ThalitaNeural' 

TOTAL_BLOCOS = 608
FRASES_POR_BLOCO = 10


def selecionar_voz_ingles(id_cartao, frases_por_bloco=FRASES_POR_BLOCO):
    """Alterna vozes masculinas e femininas de inglês americano por bloco de 10 cartas."""
    try:
        indice_cartao = max(1, int(id_cartao)) - 1
    except (TypeError, ValueError):
        indice_cartao = 0
    bloco_idx = indice_cartao // max(1, int(frases_por_bloco))
    return VOZES_INGLES[bloco_idx % len(VOZES_INGLES)]
TOTAL_CARTOES = TOTAL_BLOCOS * FRASES_POR_BLOCO
REGEX_BLOCO = re.compile(r'\bBloco\s*:?\s*(\d+)\b', re.IGNORECASE)
REGEX_TEMA = re.compile(
    r'\b(?:Tema|Cenário)(?:\s+\d+)?\s*[:\-]\s*(.+)',
    re.IGNORECASE,
)

os.makedirs(PASTA_AUDIOS, exist_ok=True)


def _limpar_tema(texto):
    texto = texto.split('|', 1)[0]
    texto = re.split(r'\s+_', texto, maxsplit=1)[0]
    texto = texto.replace('**', '').replace('__', '').replace('*', '')
    return ' '.join(texto.strip(' \t*_#`').split())


def _extrair_tema_bloco(numero_bloco, caminho, linhas, primeira_linha, linha_anterior):
    inicio_contexto = 0
    if linha_anterior is not None and linha_anterior[0] == caminho:
        inicio_contexto = linha_anterior[1] + 1

    marcadores = []
    for indice in range(inicio_contexto, primeira_linha):
        for match in REGEX_BLOCO.finditer(linhas[indice]):
            if int(match.group(1)) == numero_bloco:
                marcadores.append(indice)

    if not marcadores:
        raise ValueError(
            f'Bloco {numero_bloco}: não encontrei o cabeçalho antes da primeira frase '
            f'em {os.path.basename(caminho)}.'
        )

    inicio_bloco = marcadores[-1]
    for linha in linhas[inicio_bloco:primeira_linha]:
        match_tema = REGEX_TEMA.search(linha)
        if match_tema:
            tema = _limpar_tema(match_tema.group(1))
            if tema:
                return f'Bloco {numero_bloco} - Tema: {tema}'

    for linha in linhas[inicio_bloco:primeira_linha]:
        match_titulo = re.search(
            rf'\bBloco\s*:?\s*{numero_bloco}\s*[-–—]\s*(.+)',
            linha,
            re.IGNORECASE,
        )
        if match_titulo:
            titulo = _limpar_tema(match_titulo.group(1))
            if titulo and 'Numeração' not in titulo:
                return f'Bloco {numero_bloco} - Tema: {titulo}'

    raise ValueError(
        f'Bloco {numero_bloco}: não foi possível determinar o tema em '
        f'{os.path.basename(caminho)}.'
    )


def extrair_cartoes_da_fonte():
    """Lê e valida os 608 blocos antes que qualquer áudio ou TSV seja alterado."""
    arquivos_md = sorted(
        os.path.join(PASTA_BLOCOS, nome)
        for nome in os.listdir(PASTA_BLOCOS)
        if nome.lower().endswith('.md')
    )
    if not arquivos_md:
        raise FileNotFoundError(f'Nenhum arquivo Markdown encontrado em {PASTA_BLOCOS}.')

    linhas_por_arquivo = {}
    cartoes_por_id = {}
    linhas_por_id = {}

    for caminho in arquivos_md:
        with open(caminho, 'r', encoding='utf-8-sig') as arquivo:
            linhas = arquivo.readlines()
        linhas_por_arquivo[caminho] = linhas

        for indice, linha in enumerate(linhas):
            linha_limpa = linha.strip()
            if not (linha_limpa.startswith('|') and linha_limpa.endswith('|')):
                continue

            colunas = [coluna.strip() for coluna in linha_limpa.strip('|').split('|')]
            if not colunas or not colunas[0].isdigit():
                continue
            if len(colunas) < 7:
                continue

            id_cartao = int(colunas[0])
            if id_cartao in cartoes_por_id:
                outro_caminho, outra_linha = linhas_por_id[id_cartao]
                raise ValueError(
                    f'ID {id_cartao} duplicado em {os.path.basename(outro_caminho)}:{outra_linha} '
                    f'e {os.path.basename(caminho)}:{indice + 1}.'
                )

            cartoes_por_id[id_cartao] = colunas
            linhas_por_id[id_cartao] = (caminho, indice)

    ids_esperados = set(range(1, TOTAL_CARTOES + 1))
    ids_encontrados = set(cartoes_por_id)
    faltantes = sorted(ids_esperados - ids_encontrados)
    inesperados = sorted(ids_encontrados - ids_esperados)
    if faltantes or inesperados:
        raise ValueError(
            f'Fonte inválida: esperava IDs de 1 a {TOTAL_CARTOES}; '
            f'faltantes={faltantes[:20]}, fora_do_intervalo={inesperados[:20]}.'
        )

    temas_por_bloco = {}
    for numero_bloco in range(1, TOTAL_BLOCOS + 1):
        primeiro_id = (numero_bloco - 1) * FRASES_POR_BLOCO + 1
        ultimo_id = numero_bloco * FRASES_POR_BLOCO
        caminho = linhas_por_id[primeiro_id][0]

        for id_cartao in range(primeiro_id, ultimo_id + 1):
            if linhas_por_id[id_cartao][0] != caminho:
                raise ValueError(
                    f'Bloco {numero_bloco}: as dez frases estão divididas entre arquivos Markdown.'
                )

        primeira_linha = linhas_por_id[primeiro_id][1]
        id_anterior = primeiro_id - 1
        linha_anterior = linhas_por_id.get(id_anterior) if id_anterior else None
        tema = _extrair_tema_bloco(
            numero_bloco,
            caminho,
            linhas_por_arquivo[caminho],
            primeira_linha,
            linha_anterior,
        )
        temas_por_bloco[numero_bloco] = tema

    cartoes = []
    for id_cartao in range(1, TOTAL_CARTOES + 1):
        numero_bloco = (id_cartao - 1) // FRASES_POR_BLOCO + 1
        colunas = cartoes_por_id[id_cartao]
        cartoes.append({
            'ID': id_cartao,
            'Tema': temas_por_bloco[numero_bloco],
            'Palavra_EN': colunas[1].replace('**', ''),
            'Traducao_Palavra': colunas[2],
            'Frase_EN': re.sub(r'[\*_]', '', colunas[3]),
            'Frase_PT': colunas[4],
            'IPA': colunas[6].replace('**', ''),
        })

    return cartoes, temas_por_bloco


def validar_fonte():
    cartoes, temas_por_bloco = extrair_cartoes_da_fonte()
    print(
        f'Fonte validada: {len(temas_por_bloco)} temas e {len(cartoes)} frases '
        f'({FRASES_POR_BLOCO} por bloco). Nenhum áudio foi alterado.'
    )


def _normalizar_texto(texto):
    sem_acentos = unicodedata.normalize('NFKD', str(texto))
    ascii_texto = sem_acentos.encode('ascii', 'ignore').decode('ascii').lower()
    return ''.join(caractere for caractere in ascii_texto if caractere.isalnum())


def corrigir_temas_anki():
    """Corrige só a coluna Tema, preservando frases, campos de áudio e arquivos de áudio."""
    cartoes, _ = extrair_cartoes_da_fonte()
    temas_por_id = {
        cartao['ID']: cartao['Tema']
        for cartao in cartoes
    }

    if not os.path.exists(ARQUIVO_ANKI):
        raise FileNotFoundError(f'Arquivo Anki não encontrado: {ARQUIVO_ANKI}')

    with open(ARQUIVO_ANKI, 'rb') as arquivo:
        tem_bom = arquivo.read(3) == b'\xef\xbb\xbf'

    with open(ARQUIVO_ANKI, 'r', encoding='utf-8-sig', newline='') as arquivo:
        linhas_anki = arquivo.readlines()

    linhas_corrigidas = []
    ids_anki = []
    blocos_corrigidos = set()
    alteracoes = 0
    for numero_linha, linha in enumerate(linhas_anki, 1):
        terminador = '\r\n' if linha.endswith('\r\n') else '\n' if linha.endswith('\n') else ''
        conteudo = linha[:-len(terminador)] if terminador else linha
        campos = conteudo.split('\t')
        if len(campos) != 9 or not campos[0].isdigit():
            raise ValueError(
                f'Formato Anki inválido na linha {numero_linha}: esperava 9 colunas e ID numérico.'
            )

        id_cartao = int(campos[0])
        if id_cartao not in temas_por_id:
            raise ValueError(f'ID {id_cartao} da linha {numero_linha} não existe na fonte.')
        ids_anki.append(id_cartao)

        tema_atual = campos[1]
        tema_correto = temas_por_id[id_cartao]
        tema_fonte = tema_correto.split('Tema: ', 1)[1]
        if _normalizar_texto(tema_fonte) not in _normalizar_texto(tema_atual):
            campos[1] = tema_correto
            alteracoes += 1
            blocos_corrigidos.add((id_cartao - 1) // FRASES_POR_BLOCO + 1)

        linhas_corrigidas.append('\t'.join(campos) + terminador)

    if len(ids_anki) != TOTAL_CARTOES or set(ids_anki) != set(range(1, TOTAL_CARTOES + 1)):
        raise ValueError(
            f'Anki inválido: esperava {TOTAL_CARTOES} IDs únicos e sequenciais; '
            f'encontrei {len(ids_anki)} linhas e {len(set(ids_anki))} IDs únicos.'
        )

    diretorio = os.path.dirname(ARQUIVO_ANKI)
    descritor, caminho_temporario = tempfile.mkstemp(
        prefix='anki_temas_',
        suffix='.tmp',
        dir=diretorio,
        text=True,
    )
    try:
        encoding = 'utf-8-sig' if tem_bom else 'utf-8'
        with os.fdopen(descritor, 'w', encoding=encoding, newline='') as arquivo:
            arquivo.writelines(linhas_corrigidas)
        os.replace(caminho_temporario, ARQUIVO_ANKI)
    except Exception:
        if os.path.exists(caminho_temporario):
            os.remove(caminho_temporario)
        raise

    print(
        f'Anki corrigido: {alteracoes} linhas atualizadas em '
        f'{len(blocos_corrigidos)} blocos. Áudios e cache_traducoes.json preservados.'
    )
    if blocos_corrigidos:
        print('Blocos atualizados:', ', '.join(map(str, sorted(blocos_corrigidos))))


async def gerar_audio(texto, voz, caminho_arquivo):
    """Gera o áudio apenas quando o arquivo correspondente ainda não existe."""
    os.makedirs(os.path.dirname(caminho_arquivo), exist_ok=True)
    if os.path.exists(caminho_arquivo):
        print(f"Áudio já existe, pulando: {os.path.basename(caminho_arquivo)}")
        return # Se já existe, o robô para aqui e vai para a próxima linha!

    communicate = edge_tts.Communicate(texto, voz)
    await communicate.save(caminho_arquivo)

async def processar_blocos():
    cartoes_novos_ou_corrigidos, _ = extrair_cartoes_da_fonte()
    cartoes_existentes = []
    
    # Carrega o TSV existente para mesclar os cartões por ID.
    if os.path.exists(ARQUIVO_ANKI):
        df_cache = pd.read_csv(ARQUIVO_ANKI, sep='\t', header=None, names=['ID', 'Tema', 'Palavra_EN', 'Traducao_Palavra', 'Frase_EN', 'Audio_EN', 'Frase_PT', 'Audio_PT', 'IPA'])
        cartoes_existentes = df_cache.to_dict('records')
        
    print(f'Fonte validada antes do processamento: {TOTAL_BLOCOS} blocos.')
    for cartao in cartoes_novos_ou_corrigidos:
        id_cartao = cartao['ID']
        frase_pt_limpa = re.sub(r'\((.*?)\)', '', cartao['Frase_PT']).strip()
        nome_audio_en = f'en_{id_cartao}.mp3'
        nome_audio_pt = f'pt_{id_cartao}.mp3'

        await gerar_audio(
            cartao['Frase_EN'],
            selecionar_voz_ingles(id_cartao),
            os.path.join(PASTA_AUDIOS, nome_audio_en),
        )
        await gerar_audio(
            frase_pt_limpa,
            VOZ_PORTUGUES,
            os.path.join(PASTA_AUDIOS, nome_audio_pt),
        )
        cartao['Audio_EN'] = f'[sound:{nome_audio_en}]'
        cartao['Audio_PT'] = f'[sound:{nome_audio_pt}]'


    # ================= MESCLAGEM E LIMPEZA CIRÚRGICA DE DADOS =================
    
    # 1. Cria um "radar" com todas as frases recém-extraídas (em minúsculas para comparação exata)
    frases_extraidas = set(novo['Frase_EN'].strip().lower() for novo in cartoes_novos_ou_corrigidos)
    
    # 2. LIMPA do TSV anterior as frases que serão substituídas pelas linhas da fonte.
    cartoes_existentes_limpos = []
    for c in cartoes_existentes:
        # Pega a frase existente no TSV.
        frase_cache = str(c.get('Frase_EN', '')).strip().lower()
        
        # A nova extração substitui essa linha pelo mesmo ID.
        if frase_cache in frases_extraidas:
            print(f"Removendo do TSV anterior: {c.get('Frase_EN')}")
            continue # O 'continue' pula a linha, efetivamente deletando-a do cache limpo
            
        cartoes_existentes_limpos.append(c)

    # 3. Usa um dicionário com o ID numérico como chave para evitar duplicatas e ordenar
    mapa_cartoes = {int(c['ID']): c for c in cartoes_existentes_limpos}
    
    # 4. Injeta APENAS os blocos novos corrigidos com seus IDs perfeitos
    for novo in cartoes_novos_ou_corrigidos:
        mapa_cartoes[novo['ID']] = novo

    # 5. Reconstrói a lista e força uma ordenação absoluta (do 1 ao 6080) sem pular nada
    lista_final = list(mapa_cartoes.values())
    lista_final.sort(key=lambda x: x['ID'])

    # Exportando a versão definitiva e higienizada para o TSV
    df = pd.DataFrame(lista_final)
    df.to_csv(ARQUIVO_ANKI, sep='\t', index=False, header=False)
    
    print(f"\n✅ CORREÇÃO E LIMPEZA APLICADAS! {len(cartoes_novos_ou_corrigidos)} frases dos blocos alvo foram reprocessadas.")
    print(f"✅ ARQUIVO VALIDADO: Contém agora um total de {len(lista_final)} frases sequenciais ordenadas em '{ARQUIVO_ANKI}'.")
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description='Extrai e valida os 608 blocos para o Anki.')
    parser.add_argument(
        '--validar',
        action='store_true',
        help='Valida os 608 blocos e 6.080 frases sem gerar áudios nem alterar arquivos.',
    )
    parser.add_argument(
        '--corrigir-temas',
        action='store_true',
        help='Corrige apenas a coluna Tema do Anki, sem gerar áudio.',
    )
    argumentos = parser.parse_args()

    if argumentos.validar and argumentos.corrigir_temas:
        parser.error('Use --validar ou --corrigir-temas, não ambos.')
    if argumentos.validar:
        validar_fonte()
    elif argumentos.corrigir_temas:
        corrigir_temas_anki()
    else:
        asyncio.run(processar_blocos())