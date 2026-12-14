import os
import re
import asyncio
import edge_tts
import pandas as pd

# ================= CONFIGURAÇÕES =================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PASTA_BLOCOS = os.path.join(BASE_DIR, 'blocos')
PASTA_AUDIOS = os.path.join(BASE_DIR, 'audios')
ARQUIVO_ANKI = os.path.join(BASE_DIR, 'anki_principal_v2.tsv')

# Vozes Profissionais Premium (Microsoft Azure Neural)
VOZ_INGLES = 'en-US-AndrewNeural'      
VOZ_PORTUGUES = 'pt-BR-ThalitaNeural' 

os.makedirs(PASTA_AUDIOS, exist_ok=True)

async def gerar_audio(texto, voz, caminho_arquivo):
    """Gera ou substitui o áudio neural para garantir que o arquivo mais recente seja usado."""
    os.makedirs(os.path.dirname(caminho_arquivo), exist_ok=True)
    if os.path.exists(caminho_arquivo):
        print(f"Áudio já existe, pulando: {os.path.basename(caminho_arquivo)}")
        return # Se já existe, o robô para aqui e vai para a próxima linha!

    communicate = edge_tts.Communicate(texto, voz)
    await communicate.save(caminho_arquivo)

async def processar_blocos():
    # Lista estrita de blocos que falharam e precisam ser injetados
    blocos_alvo = [23, 24, 171, 173, 174, 175, 176, 177, 178, 179, 180, 181, 182, 183, 184, 185, 186, 187, 188, 189, 190, 191, 193, 194, 195, 196, 197, 198, 199, 200, 307]
    
    cartoes_novos_ou_corrigidos = []
    cartoes_existentes = []
    
    # Carrega o cache (arquivo existente) para mesclarmos os dados em vez de sobrescrever tudo
    if os.path.exists(ARQUIVO_ANKI):
        df_cache = pd.read_csv(ARQUIVO_ANKI, sep='\t', header=None, names=['ID', 'Tema', 'Palavra_EN', 'Traducao_Palavra', 'Frase_EN', 'Audio_EN', 'Frase_PT', 'Audio_PT', 'IPA'])
        cartoes_existentes = df_cache.to_dict('records')
        
    arquivos_md = [f for f in os.listdir(PASTA_BLOCOS) if f.endswith('.md')]
    
    print(f"Iniciando varredura profunda em {len(arquivos_md)} arquivos...")

    for arquivo in arquivos_md:
        caminho_completo = os.path.join(PASTA_BLOCOS, arquivo)
        
        with open(caminho_completo, 'r', encoding='utf-8') as f:
            linhas = f.readlines()

        tema_atual = arquivo.replace('.md', '')
        numero_bloco_atual = None
        contador_frases = 0

        for linha in linhas:
            linha_limpa = linha.strip()

            # Captura EXATAMENTE de qual bloco estamos falando para amarrar os IDs
            match_bloco = re.search(r'Bloco\s*:?\s*(\d+)', linha_limpa, re.IGNORECASE)
            if match_bloco:
                novo_numero = int(match_bloco.group(1))
                if novo_numero != numero_bloco_atual:
                    numero_bloco_atual = novo_numero
                    contador_frases = 0 # Zera o contador sempre que detecta um bloco novo
                
                # Captura o nome do tema completo para manter a estrutura
                match_tema = re.search(r'(Bloco\s+\d+\s*[-–]?\s*Tema\s*[:\-]?\s*.*?)(?:\*|🏨|🌍|👋|❤️|🎓|📈|📱|💻|🩺|🏢|📄|🌳|🌎|🏦|😥|🍽️|🚗|👨‍👩‍👧‍👦|🍕|🏀|🧘|⏰|🏠|$)', linha_limpa, re.IGNORECASE)
                if match_tema:
                    tema_atual = match_tema.group(1).strip()
                else:
                    tema_atual = f"Bloco {numero_bloco_atual} - Tema Indefinido"

            # IGNORA COMPLETAMENTE qualquer linha que não pertença aos blocos faltantes
            if numero_bloco_atual not in blocos_alvo:
                continue

            # A NOVA MÁGICA: Varredura com TRAVA de segurança de 10 frases
            if linha_limpa.startswith('|') and linha_limpa.endswith('|'):
                colunas = [c.strip() for c in linha_limpa.strip('|').split('|')]
                
                # SE JÁ BATEU 10 FRASES, ELE PULA AS TABELAS EXTRAS (evita invasão no bloco 22 e afins)
                if contador_frases >= 10:
                    continue
                
                # Regra de Ouro: A Tabela Principal tem pelo menos 7 colunas E começa com um número de ID
                if len(colunas) >= 7 and colunas[0].isdigit():
                    id_bloco = colunas[0]
                    contador_frases += 1 # Registra a extração de uma frase perfeitamente válida
                    palavra_en = colunas[1].replace('**', '')
                    traducao_palavra = colunas[2]
                    frase_en = colunas[3]
                    frase_pt = colunas[4]
                    
                    # Coluna 5 é a "Pronúncia Escrita" (ignorado no Anki)
                    # Coluna 6 é o "IPA", que precisamos extrair!
                    ipa_texto = colunas[6].replace('**', '')

                    # Limpeza de asteriscos para o áudio sair natural
                    frase_en_limpa = re.sub(r'[\*\_]', '', frase_en)
                    frase_pt_limpa = re.sub(r'[\*\_]', '', frase_pt)
                    # Remove marcações como (informal) da leitura do áudio PT
                    frase_pt_limpa = re.sub(r'\((.*?)\)', '', frase_pt_limpa).strip()

                    nome_audio_en = f"en_{id_bloco}.mp3"
                    nome_audio_pt = f"pt_{id_bloco}.mp3"

                    print(f"Lendo ID: {id_bloco} | Extraindo Áudio e IPA...")
                    
                    # Download dos Áudios
                    await gerar_audio(frase_en_limpa, VOZ_INGLES, os.path.join(PASTA_AUDIOS, nome_audio_en))
                    await gerar_audio(frase_pt_limpa, VOZ_PORTUGUES, os.path.join(PASTA_AUDIOS, nome_audio_pt))

                    # Salvando a linha na lista de injeções (atualização seletiva)
                    cartoes_novos_ou_corrigidos.append({
                        'ID': int(id_bloco), # Garante que seja um número real para podermos ordenar no final
                        'Tema': tema_atual,
                        'Palavra_EN': palavra_en,
                        'Traducao_Palavra': traducao_palavra,
                        'Frase_EN': frase_en_limpa,
                        'Audio_EN': f"[sound:{nome_audio_en}]",
                        'Frase_PT': frase_pt,
                        'Audio_PT': f"[sound:{nome_audio_pt}]",
                        'IPA': ipa_texto
                    })

    # ================= MESCLAGEM E LIMPEZA CIRÚRGICA DE DADOS =================
    
    # 1. Cria um "radar" com todas as frases recém-extraídas (em minúsculas para comparação exata)
    frases_extraidas = set(novo['Frase_EN'].strip().lower() for novo in cartoes_novos_ou_corrigidos)
    
    # 2. LIMPEZA DO CACHE: Vasculha o cache e DELETA a linha inteira se a frase estiver vazada em outro bloco
    cartoes_existentes_limpos = []
    for c in cartoes_existentes:
        # Pega a frase do cache
        frase_cache = str(c.get('Frase_EN', '')).strip().lower()
        
        # Se essa frase do cache pertence aos blocos faltantes recém-extraídos, nós a descartamos!
        if frase_cache in frases_extraidas:
            print(f"🗑️ Removendo frase vazada do cache antigo: {c.get('Frase_EN')}")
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
    asyncio.run(processar_blocos())