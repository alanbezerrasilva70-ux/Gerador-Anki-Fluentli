import os
import pandas as pd
import re

# Configuração do caminho do arquivo
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ARQUIVO_ANKI = os.path.join(BASE_DIR, 'anki_principal_v2.tsv')

def auditar_arquivo():
    print(f"Iniciando auditoria rigorosa no arquivo: {ARQUIVO_ANKI}...\n")
    
    if not os.path.exists(ARQUIVO_ANKI):
        print("❌ ERRO: Arquivo TSV não encontrado!")
        return

    try:
        # Lendo o arquivo TSV gerado
        df = pd.read_csv(ARQUIVO_ANKI, sep='\t', header=None, names=['ID', 'Tema', 'Palavra_EN', 'Traducao_Palavra', 'Frase_EN', 'Audio_EN', 'Frase_PT', 'Audio_PT', 'IPA'])
    except Exception as e:
        print(f"❌ Erro ao ler o arquivo: {e}")
        return

    # Dicionário para guardar a contagem: {numero_do_bloco: quantidade_de_frases}
    contagem_blocos = {}
    
    for index, row in df.iterrows():
        tema = str(row['Tema'])
        
        # Extrai o número do bloco da coluna Tema
        match = re.search(r'Bloco\s*:?\s*(\d+)', tema, re.IGNORECASE)
        
        if match:
            num_bloco = int(match.group(1))
            # Adiciona +1 na contagem daquele bloco
            if num_bloco in contagem_blocos:
                contagem_blocos[num_bloco] += 1
            else:
                contagem_blocos[num_bloco] = 1
        else:
            print(f"⚠️ Atenção: Não foi possível identificar o bloco na linha com ID {row['ID']} (Tema: {tema})")

    # Análise dos resultados esperados
    blocos_com_erro = []
    blocos_faltantes = []
    
    # Verifica do bloco 1 ao 608 (range vai até 609 no Python para incluir o 608)
    for i in range(1, 609):
        if i not in contagem_blocos:
            blocos_faltantes.append(i)
        elif contagem_blocos[i] != 10:
            blocos_com_erro.append((i, contagem_blocos[i]))

    # ================= RELATÓRIO FINAL =================
    print("================ RELATÓRIO DE AUDITORIA ================")
    print(f"Total de linhas no arquivo: {len(df)}")
    print(f"Total de blocos identificados: {len(contagem_blocos)}")
    print("--------------------------------------------------------")
    
    if not blocos_com_erro and not blocos_faltantes:
        print("✅ PARABÉNS! O arquivo está 100% PERFEITO e pronto para o App!")
        print("Todos os 608 blocos estão presentes na sequência correta e TODOS contêm EXATAS 10 frases.")
    else:
        if blocos_faltantes:
            print(f"❌ ERRO: Faltam {len(blocos_faltantes)} blocos (0 frases encontradas):")
            print(blocos_faltantes)
        if blocos_com_erro:
            print(f"❌ ERRO: {len(blocos_com_erro)} blocos NÃO têm 10 frases. Veja a lista:")
            for bloco, qtd in blocos_com_erro:
                if qtd > 10:
                    print(f"   -> Bloco {bloco}: tem {qtd} frases (⚠️ VAZAMENTO DETECTADO).")
                else:
                    print(f"   -> Bloco {bloco}: tem {qtd} frases (⚠️ FRASES FALTANDO).")
                
    print("========================================================")

if __name__ == "__main__":
    auditar_arquivo()