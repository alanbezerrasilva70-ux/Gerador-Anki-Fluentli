import pandas as pd
import re

# Carregar o arquivo TSV
arquivo = 'anki_principal_v2.tsv' # Altere para 'anki_principal_v2_2.tsv' se necessário
df = pd.read_csv(arquivo, sep='\t', header=None, 
                 names=['ID', 'Tema', 'Palavra_EN', 'Traducao', 'Frase_EN', 'Audio_EN', 'Frase_PT', 'Audio_PT', 'IPA'])

# Calcula a qual bloco o cartão deveria pertencer baseado no ID (Ex: ID 1-10 = Bloco 1)
df['Bloco_Calculado'] = ((pd.to_numeric(df['ID'], errors='coerce') - 1) // 10) + 1

# Extrai o número do bloco que ficou gravado no texto da coluna "Tema"
def extrair_bloco_do_tema(tema_str):
    if not isinstance(tema_str, str): return -1
    match = re.search(r'Bloco\s+(\d+)', tema_str, re.IGNORECASE)
    return int(match.group(1)) if match else -1

df['Bloco_Registrado'] = df['Tema'].apply(extrair_bloco_do_tema)

# Análise de discrepâncias
total_linhas = len(df)
blocos_gerados = set(df['Bloco_Calculado'].dropna().unique())
blocos_faltantes = set(range(1, 609)) - blocos_gerados

erros_de_tema = df[df['Bloco_Calculado'] != df['Bloco_Registrado']]
blocos_com_tema_errado = erros_de_tema['Bloco_Calculado'].unique()

print(f"--- RELATÓRIO DO ANKI ---")
print(f"Total de cartões extraídos: {total_linhas}")
print(f"Blocos faltantes (sem dados extraídos): {len(blocos_faltantes)}")

print(f"\n--- BLOCOS COM TEMA TROCADO ---")
print(f"Total de blocos afetados pela falha da Regex: {len(blocos_com_tema_errado)}")
print(f"IDs dos blocos afetados: {sorted(blocos_com_tema_errado)}")