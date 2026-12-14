import os
import json
import shutil
import time
from datetime import datetime
from google import genai
from google.genai import types
from pydantic import BaseModel

# ==============================================================================
# 1. CONFIGURAÇÕES PRINCIPAIS
# ==============================================================================
GEMINI_API_KEY = os.getenv('GEMINI_API_KEY') or os.getenv('GOOGLE_API_KEY')
GEMINI_MODEL = 'gemini-2.5-flash'

# Nomes dos arquivos de cache do seu projeto
ARQUIVO_CACHE_ENTRADA = "cache_traducoes.json"
ARQUIVO_CACHE_SAIDA = "cache_traducoes_revisado.json"

modelo_revisor = None
if GEMINI_API_KEY:
    modelo_revisor = genai.Client(api_key=GEMINI_API_KEY)

# ==============================================================================
# 2. DEFINIÇÃO DO SCHEMA RÍGIDO (Impede alucinações e conversas)
# ==============================================================================
class ResultadoRevisao(BaseModel):
    precisa_corrigir: bool
    nova_frase_traduzida: str
    motivo_correcao: str

# ==============================================================================
# 3. FUNÇÃO DE BACKUP AUTOMÁTICO
# ==============================================================================
def criar_backup_seguranca(caminho_arquivo: str) -> str:
    """Cria uma cópia física de segurança do cache antes de tocar nos dados."""
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    caminho_backup = f"backup_{timestamp}_{caminho_arquivo}"
    shutil.copyfile(caminho_arquivo, caminho_backup)
    print(f"✅ [SEGURANÇA] Backup criado com sucesso: {caminho_backup}")
    return caminho_backup

# ==============================================================================
# 4. FUNÇÃO DE AUDITORIA LINGUÍSTICA
# ==============================================================================
def auditar_frase(ingles: str, traducao_atual: str, idioma_destino: str) -> dict:
    """
    Envia a frase ao Gemini para verificar fluência, erros de gênero, 
    traduções estranhas e variantes regionais (ex: Francês FR vs CA, Árabe Padrão, etc).
    """
    if modelo_revisor is None:
        raise RuntimeError(
            'Chave Gemini ausente. Defina GEMINI_API_KEY com uma chave de API '
            'válida do Google AI Studio.'
        )

    prompt = f"""
    Você é um Revisor Linguístico Sênior especializado em localização de idiomas.
    Sua única tarefa é avaliar se a tradução de uma frase está natural e perfeita no idioma de destino.

    DADOS DA FRASE:
    - Frase Original (Inglês): "{ingles}"
    - Tradução Atual para Avaliar: "{traducao_atual}"
    - Idioma Alvo: "{idioma_destino}"

    REGRAS RÍGIDAS DE REVISÃO:
    1. Se a tradução atual já estiver perfeita, fluida e natural para um nativo de '{idioma_destino}', defina 'precisa_corrigir' como false e mantenha 'nova_frase_traduzida' idêntica à 'Tradução Atual'.
    2. Se a tradução atual contiver erros gramaticais, palavras em inglês misturadas, duplicidade de gênero na mesma frase (ex: "enérgica/enérgico"), ou se for uma variante regional errada (ex: Francês canadense em vez de Francês europeu), defina 'precisa_corrigir' como true e escreva a versão corrigida em 'nova_frase_traduzida'.
    3. Mantenha exatamente o mesmo significado e pontuação da frase original.
    """

    try:
        resposta = modelo_revisor.models.generate_content(
            model=GEMINI_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.0,
                response_mime_type='application/json',
                response_json_schema=ResultadoRevisao.model_json_schema(),
            ),
        )
        dados = json.loads(resposta.text)
        return dados
    except Exception as e:
        print(f"⚠️ Falha na chamada da API para a frase '{ingles}': {e}")
        # Em caso de erro na rede/API, mantém a tradução original intacta por segurança
        return {
            "precisa_corrigir": False, 
            "nova_frase_traduzida": traducao_atual, 
            "motivo_correcao": "Erro de conexão/API"
        }

# ==============================================================================
# 5. EXECUÇÃO DO FLUXO PRINCIPAL
# ==============================================================================
def executar_revisao_geral():
    # Passo A: Criar o backup obrigatório
    criar_backup_seguranca(ARQUIVO_CACHE_ENTRADA)

    # Passo B: Carregar os dados do arquivo de cache
    with open(ARQUIVO_CACHE_ENTRADA, "r", encoding="utf-8") as f:
        dados_cache = json.load(f)

    total_itens = len(dados_cache)
    corrigidos = 0
    mantidos = 0

    print(f"\n🚀 Iniciando auditoria de {total_itens} registros no cache...\n")

    # Passo C: Iterar estritamente sobre cada registro (Sem risco de duplicar)
    for chave_id, item in dados_cache.items():
        ingles = item.get("frase_ingles", "")
        traducao_atual = item.get("frase_traduzida", "")
        idioma = item.get("idioma", "Espanhol") # Ou o idioma específico da entrada

        # Pula itens vazios
        if not traducao_atual:
            continue

        print(f"🔎 Auditando ID [{chave_id}] - ({idioma})...")
        
        # Executa a análise pelo Gemini
        resultado = auditar_frase(ingles, traducao_atual, idioma)

        if resultado.get("precisa_corrigir"):
            nova_frase = resultado.get("nova_frase_traduzida")
            motivo = resultado.get("motivo_correcao")
            print(f"   ⚠️ CORRIGIDO!")
            print(f"      Antes: {traducao_atual}")
            print(f"      Depois: {nova_frase}")
            print(f"      Motivo: {motivo}\n")
            
            # Atualiza APENAS o campo da frase no item correspondente
            item["frase_traduzida"] = nova_frase
            corrigidos += 1
        else:
            print(f"   ✅ Tradução aprovada sem alterações.\n")
            mantidos += 1

        # Salva o progresso no novo arquivo incrementalmente a cada item
        # Isso garante que se o script for interrompido, você não perde nada
        with open(ARQUIVO_CACHE_SAIDA, "w", encoding="utf-8") as f_out:
            json.dump(dados_cache, f_out, ensure_ascii=False, indent=2)

        time.sleep(0.5) # Pausa leve para evitar exceder limite de taxa (Rate Limit)

    print("=" * 60)
    print(f"🎉 Processo concluído com sucesso!")
    print(f"📊 Resumo: {corrigidos} frases corrigidas | {mantidos} frases mantidas intactas.")
    print(f"📁 Arquivo final salvo em: {ARQUIVO_CACHE_SAIDA}")
    print("=" * 60)

if __name__ == "__main__":
    executar_revisao_geral()