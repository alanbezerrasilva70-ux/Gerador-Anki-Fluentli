import os
import time
from pathlib import Path
import pandas as pd

try:
    from google import genai
except ImportError:
    genai = None

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

# ================= CONFIGURAÇÕES =================
PASTA_BLOCOS = './blocos'
ARQUIVO_AUDITORIA = 'auditoria_fluentli.csv'
ARQUIVO_PROGRESSO = 'progresso_auditoria.txt'

# Carrega variáveis de ambiente a partir de um .env, se existir
if load_dotenv is not None:
    load_dotenv(Path(__file__).with_name('.env'))

# Leia a chave de API do ambiente para não depender de um valor fixo no código
GOOGLE_API_KEY = os.getenv('GOOGLE_API_KEY') or os.getenv('GEMINI_API_KEY') or ''

if GOOGLE_API_KEY and GOOGLE_API_KEY != 'COLE_SUA_CHAVE_AQUI':
    try:
        cliente = genai.Client(api_key=GOOGLE_API_KEY)
        modelo_ia = 'gemini-2.5-flash'
    except Exception as e:
        print(f'Não foi possível inicializar o cliente Gemini: {e}')
        cliente = None
        modelo_ia = None
else:
    cliente = None
    modelo_ia = None
    print('⚠️ Chave da API do Google não configurada. Defina GOOGLE_API_KEY no ambiente.')

def auditar_traducao_com_ia(palavra_en, frase_en, frase_pt):
    if cliente is None or modelo_ia is None:
        return 'FALHA NA AUDITORIA', 'Cliente Gemini não inicializado. Verifique a variável GOOGLE_API_KEY.'

    prompt = f"""
    Atue como um Auditor de Linguística e Tradução Sênior.
    Estou criando flashcards de inglês para brasileiros. Não quero traduções genéricas.
    Se a palavra original for muito específica, a tradução deve manter essa especificidade.

    Palavra-alvo (Inglês): "{palavra_en}"
    Frase de contexto (Inglês): "{frase_en}"
    Tradução Atual (Português): "{frase_pt}"

    TAREFA: A tradução atual em português traduziu a Palavra-alvo de forma GENÉRICA (perdendo a nuance)?

    Responda ESTRITAMENTE neste formato exato (separado por barra vertical):
    STATUS|SUGESTÃO DE FRASE CORRIGIDA

    - Se a tradução atual preservar a nuance específica, responda apenas: OK|
    - Se a tradução estiver genérica ou ambígua para a palavra-alvo, responda: REVISAR|Escreva aqui a frase inteira corrigida.
    """

    for tentativa in range(1, 4):
        try:
            resposta = cliente.models.generate_content(
                model=modelo_ia,
                contents=prompt,
            )
            texto_resposta = getattr(resposta, 'text', '').strip()

            if '|' in texto_resposta:
                partes = texto_resposta.split('|')
                status = partes[0].strip()
                sugestao = partes[1].strip() if len(partes) > 1 else ''
                return status, sugestao

            return 'ERRO DE FORMATAÇÃO', 'A IA não respondeu no padrão.'

        except Exception as e:
            if tentativa < 3:
                print(f'Erro na API do Google ({e}). Tentando novamente {tentativa}/3...')
                time.sleep(5 * tentativa)
            else:
                return 'FALHA NA AUDITORIA', f'Erro ao conectar com a IA após 3 tentativas: {e}'

    return 'FALHA NA AUDITORIA', 'Erro ao conectar com a IA após 3 tentativas.'

def iniciar_auditoria():
    # 1. Carrega a memória de onde o script parou
    ids_processados = set()
    if os.path.exists(ARQUIVO_PROGRESSO):
        with open(ARQUIVO_PROGRESSO, 'r', encoding='utf-8') as f:
            ids_processados = set(linha.strip() for linha in f)
            print(f"🔄 RETOMANDO: {len(ids_processados)} frases já analisadas serão ignoradas.")

    # 2. Cria o arquivo CSV com o cabeçalho caso ele ainda não exista
    if not os.path.exists(ARQUIVO_AUDITORIA):
        df_vazio = pd.DataFrame(columns=['ID', 'Palavra_Alvo', 'Frase_Original', 'Traducao_Atual', 'Status', 'Sugestao_Correcao', 'Arquivo'])
        df_vazio.to_csv(ARQUIVO_AUDITORIA, sep=';', index=False, encoding='utf-8')

    arquivos_md = [f for f in os.listdir(PASTA_BLOCOS) if f.endswith('.md')]
    print(f"Iniciando auditoria blindada em {len(arquivos_md)} arquivos...\n")

    for arquivo in arquivos_md:
        caminho_completo = os.path.join(PASTA_BLOCOS, arquivo)
        
        with open(caminho_completo, 'r', encoding='utf-8') as f:
            linhas = f.readlines()

        for linha in linhas:
            linha_limpa = linha.strip()

            if linha_limpa.startswith('|') and linha_limpa.endswith('|'):
                colunas = [c.strip() for c in linha_limpa.strip('|').split('|')]
                
                if len(colunas) >= 7 and colunas[0].isdigit():
                    id_bloco = colunas[0]
                    
                    # 3. A BARREIRA: Se o ID já estiver na memória, ele pula para o próximo na velocidade da luz
                    if id_bloco in ids_processados:
                        continue

                    palavra_en = colunas[1].replace('**', '') 
                    frase_en = colunas[3].replace('**', '')
                    frase_pt = colunas[4]
                    
                    print(f"[{id_bloco}] Analisando palavra '{palavra_en}'...")
                    
                    status, sugestao = auditar_traducao_com_ia(palavra_en, frase_en, frase_pt)
                    
                    # 4. SALVAMENTO EM TEMPO REAL: Injeta o erro no CSV instantaneamente
                    if status == "REVISAR" or status == "FALHA NA AUDITORIA":
                        print(f" 🚨 ALERTA: Problema salvo diretamente no CSV!")
                        novo_dado = pd.DataFrame([{
                            'ID': id_bloco,
                            'Palavra_Alvo': palavra_en,
                            'Frase_Original': frase_en,
                            'Traducao_Atual': frase_pt,
                            'Status': status,
                            'Sugestao_Correcao': sugestao,
                            'Arquivo': arquivo
                        }])
                        # Mode 'a' significa Append (adicionar na linha de baixo sem apagar o arquivo)
                        novo_dado.to_csv(ARQUIVO_AUDITORIA, mode='a', header=False, sep=';', index=False, encoding='utf-8')
                    
                    # 5. REGISTRA O PROGRESSO: Grava o ID no arquivo de texto para nunca mais ler essa linha
                    with open(ARQUIVO_PROGRESSO, 'a', encoding='utf-8') as f:
                        f.write(f"{id_bloco}\n")
                    
                    time.sleep(2)

    print("\n✅ AUDITORIA 100% CONCLUÍDA E BLINDADA!")

if __name__ == "__main__":
    iniciar_auditoria()