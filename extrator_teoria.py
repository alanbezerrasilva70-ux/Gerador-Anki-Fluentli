import os
import pandas as pd
import re

PASTA_BLOCOS = './blocos'
ARQUIVO_TEORIA_ANKI = 'anki_teoria_v18.tsv'

def converter_para_html(texto):
    """Constrói Tabelas HTML estilizadas quando encontra o padrão Markdown."""
    if not texto: return ""
    linhas = texto.strip().split('\n')
    resultado_html = ""
    em_tabela = False
    
    for linha in linhas:
        linha_limpa = linha.strip()
        
        if linha_limpa.startswith('|') and linha_limpa.endswith('|'):
            if re.match(r'^\|[\-\s\|:]+\|$', linha_limpa):
                continue 
            
            if not em_tabela:
                resultado_html += "<table style='width: 100%; border-collapse: collapse; margin-top: 15px; margin-bottom: 15px; font-size: 18px; line-height: 1.4; background-color: #2c3e50; color: #ecf0f1; border-radius: 8px; overflow: hidden;'>"
                em_tabela = True
            
            resultado_html += "<tr>"
            colunas = [c.strip() for c in linha_limpa.strip('|').split('|')]
            
            for col in colunas:
                col = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', col)
                col = re.sub(r'\_(.*?)\_', r'<i>\1</i>', col)
                resultado_html += f"<td style='border: 1px solid #34495e; padding: 12px; text-align: left; vertical-align: top;'>{col}</td>"
            resultado_html += "</tr>"
            
        else:
            if em_tabela:
                resultado_html += "</table>"
                em_tabela = False
            
            if linha_limpa:
                linha_fmt = re.sub(r'\*\*(.*?)\*\*', r'<b>\1</b>', linha_limpa)
                linha_fmt = re.sub(r'\_(.*?)\_', r'<i>\1</i>', linha_fmt)
                resultado_html += f"{linha_fmt}<br>"
            else:
                resultado_html += "<br>"
                
    if em_tabela:
        resultado_html += "</table>"
        
    return resultado_html

def processar_teoria():
    cartoes_dict = {}
    arquivos = [f for f in os.listdir(PASTA_BLOCOS) if f.endswith('.md') or f.endswith('.txt')]

    print(f"Iniciando varredura teórica V18 (Auditoria de QA) em {len(arquivos)} arquivos...")

    for arquivo in arquivos:
        caminho_completo = os.path.join(PASTA_BLOCOS, arquivo)
        with open(caminho_completo, 'r', encoding='utf-8') as f:
            linhas = f.readlines()

        numero_bloco_atual = None
        secao_atual = None

        for idx, linha in enumerate(linhas):
            linha_limpa = linha.strip()

            # 1. ÂNCORA UNIVERSAL: Acha o bloco pelo #, pelo 🧾 ou pela palavra Tema
            match_num = re.search(r'Bloco\s*(\d+)', linha_limpa, re.IGNORECASE)

            if match_num:
                num_detect = match_num.group(1).zfill(3)
                # garante que exista a entrada mesmo que o cabeçalho venha sem emoji/#/Tema
                if num_detect not in cartoes_dict:
                    cartoes_dict[num_detect] = {
                        'Tema': f"Bloco {num_detect}", 
                        'Gramatica': '', 'Significados': '', 'Contexto': '', 'Exercicios_bruto': '', 'Fisico': ''
                    }

                # marca como bloco atual apenas quando a linha aparenta ser um cabeçalho
                if (linha_limpa.startswith('#') or '🧾' in linha_limpa or 'Tema' in linha_limpa):
                    numero_bloco_atual = num_detect
                    secao_atual = None

                # 2a. Captura INLINE do Tema quando o próprio cabeçalho já contém 'Tema'
                m_inline = re.search(r'Bloco\s*\d+\s*[-–—]\s*Tema\s*[:\-–—]*\s*(.+)', linha_limpa, re.IGNORECASE)
                if m_inline:
                    nome_tema = m_inline.group(1)
                    nome_tema = re.sub(r'[\*_#🧾]', '', nome_tema).strip()
                    nome_tema = re.sub(r'^[\-–—:\s]+', '', nome_tema).strip()
                    if nome_tema:
                        cartoes_dict[num_detect]['Tema'] = f"Bloco {num_detect} - Tema: {nome_tema}"
                        continue

                # 2a.2 Captura quando a linha contém 'Cenário: ...' (caso comum no BLOCOS.md)
                m_cenario = re.search(r'Cen[aá]rio\s*[:\-–—]*\s*(.+)', linha_limpa, re.IGNORECASE)
                if m_cenario:
                    nome_tema = m_cenario.group(1)
                    nome_tema = re.sub(r'[\*_#🧾]', '', nome_tema).strip()
                    nome_tema = re.sub(r'^[\-–—:\s]+', '', nome_tema).strip()
                    if nome_tema:
                        cartoes_dict[num_detect]['Tema'] = f"Bloco {num_detect} - Tema: {nome_tema}"
                        continue

                # 2b. Captura do Tema Real (O Filtro Inteligente) quando o nome do tema aparece na própria linha
                if not linha_limpa.startswith('#') and len(linha_limpa) < 150:
                    num_linha = num_detect
                    if num_linha in cartoes_dict and "Tema:" not in cartoes_dict[num_linha]['Tema']:
                        nome_tema = linha_limpa
                        nome_tema = re.sub(r'Bloco\s*\d+', '', nome_tema, flags=re.IGNORECASE)
                        nome_tema = re.sub(r'Tema\s*[:\-–—]*', '', nome_tema, flags=re.IGNORECASE)
                        nome_tema = re.sub(r'[\*_#🧾]', '', nome_tema).strip()
                        nome_tema = re.sub(r'^[\-\–\:]+\s*', '', nome_tema).strip()

                        match_limpo = re.search(r'^(.*[a-zA-Z0-9\)\]])', nome_tema)
                        if match_limpo:
                            nome_tema = match_limpo.group(1).strip()

                        if nome_tema:
                            cartoes_dict[num_linha]['Tema'] = f"Bloco {num_linha} - Tema: {nome_tema}"
                            continue

                    # 2c. Fallback: procura nas próximas 3 linhas por um possível tema curto
                    if num_linha in cartoes_dict and "Tema:" not in cartoes_dict[num_linha]['Tema']:
                        for j in range(idx+1, min(idx+4, len(linhas))):
                            prox = linhas[j].strip()
                            if not prox:
                                continue
                            # se a linha tiver 'Cenário:' ou 'Tema:' usamos ela diretamente
                            m_prox_cen = re.search(r'Cen[aá]rio\s*[:\-–—]*\s*(.+)', prox, re.IGNORECASE)
                            m_prox_tema = re.search(r'Tema\s*[:\-–—]*\s*(.+)', prox, re.IGNORECASE)
                            if m_prox_cen:
                                candidato = re.sub(r'[\*_#🧾]', '', m_prox_cen.group(1)).strip()
                                candidato = re.sub(r'^[\-–—:\s]+', '', candidato).strip()
                                if candidato:
                                    cartoes_dict[num_linha]['Tema'] = f"Bloco {num_linha} - Tema: {candidato}"
                                    break
                            if m_prox_tema:
                                candidato = re.sub(r'[\*_#🧾]', '', m_prox_tema.group(1)).strip()
                                candidato = re.sub(r'^[\-–—:\s]+', '', candidato).strip()
                                if candidato:
                                    cartoes_dict[num_linha]['Tema'] = f"Bloco {num_linha} - Tema: {candidato}"
                                    break

                            # fallback: linha curta e não é um cabeçalho de seção
                            if len(prox) < 150 and not prox.startswith('#') and not re.search(r'💡|📘|🎯|🧠|🔑', prox):
                                candidato = re.sub(r'[\*_#🧾]', '', prox).strip()
                                candidato = re.sub(r'^[\-–—:\s]+', '', candidato).strip()
                                if candidato:
                                    cartoes_dict[num_linha]['Tema'] = f"Bloco {num_linha} - Tema: {candidato}"
                                    break
                
            # fim match_num
            
            # 3. Mapeamento de Seções da Teoria
            if numero_bloco_atual:
                if '💡' in linha_limpa and 'Gram' in linha_limpa: secao_atual = 'Gramatica'; continue
                elif '📘' in linha_limpa: secao_atual = 'Significados'; continue
                elif '🎯' in linha_limpa: secao_atual = 'Contexto'; continue
                elif '🧠' in linha_limpa: secao_atual = 'Exercicios_bruto'; continue
                elif '🔑' in linha_limpa and re.search(r'(IPA|F[íi]sico|Pron[úu]ncia)', linha_limpa, re.IGNORECASE): 
                    secao_atual = 'Fisico'; continue
                
                if re.search(r'^(_?📈\s*N[íi]vel|✅)', linha_limpa, re.IGNORECASE):
                    secao_atual = None
                    continue

                if secao_atual:
                    cartoes_dict[numero_bloco_atual][secao_atual] += linha

    # 4. Finalização e Deploy HTML
    cartoes_finais = []
    
    for num_bloco in sorted(cartoes_dict.keys()):
        dados = cartoes_dict[num_bloco]
        
        ex_bruto = dados['Exercicios_bruto']
        ex_perguntas = ex_bruto
        ex_respostas = ""
        
        match_resp = re.search(r'(\*\*🔑\s*Respostas.*|🔑\s*Respostas.*|🔑\s*Gabarito.*)', ex_bruto, re.IGNORECASE)
        if match_resp:
            corte = match_resp.start()
            ex_perguntas = ex_bruto[:corte]
            ex_respostas = ex_bruto[corte:]
            
        cartoes_finais.append({
            'Tema': dados['Tema'],
            'Gramatica': converter_para_html(dados['Gramatica']),
            'Significados': converter_para_html(dados['Significados']),
            'Contexto': converter_para_html(dados['Contexto']),
            'Exercicios_Perguntas': converter_para_html(ex_perguntas),
            'Exercicios_Respostas': converter_para_html(ex_respostas),
            'Fisico': converter_para_html(dados['Fisico'])
        })

    df = pd.DataFrame(cartoes_finais)
    if not df.empty:
        df.to_csv(ARQUIVO_TEORIA_ANKI, sep='\t', index=False, header=False)
        print(f"\n✅ SCRIPT V18 EXECUTADO: {len(cartoes_finais)} blocos ÚNICOS extraídos. Salvo em '{ARQUIVO_TEORIA_ANKI}'.")
        
        # ==========================================
        # 🕵️ RADAR DE AUDITORIA DE QA (NOVIDADE)
        # ==========================================
        numeros_extraidos = [int(k) for k in cartoes_dict.keys()]
        if numeros_extraidos:
            max_num = max(numeros_extraidos)
            esperados = set(range(1, max_num + 1))
            obtidos = set(numeros_extraidos)
            faltantes = sorted(list(esperados - obtidos))
            
            if faltantes:
                print(f"\n⚠️ AUDITORIA DE QA: O robô detectou que {len(faltantes)} números sumiram da sua sequência!")
                print(f"👉 Os blocos que faltam são os números: {faltantes}")
                print("Abra o seu arquivo de texto original e procure por esses números. Você provavelmente pulou eles na hora de digitar!")
            else:
                print("\n✅ AUDITORIA DE QA: A sua numeração está perfeita, sem nenhum pulo!")
    else:
        print("\n❌ ERRO: Nenhum dado foi encontrado.")

if __name__ == "__main__":
    processar_teoria()