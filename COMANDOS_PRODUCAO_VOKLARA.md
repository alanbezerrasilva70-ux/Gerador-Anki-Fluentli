# Guia Prático de Comandos — Produção, R2, SQLite, Qualidade e GitHub (Voklara)

> **Regra nº 1 do terminal (PowerShell):** Sempre use o ambiente virtual **`h:\FluentliV2\Fluentli_Automacao\.venv`**. Se aparecer `(.venv-1)` ou `(.venv-2)` no início do prompt, desative antes para não cair em `ModuleNotFoundError`.

---

## 1. Ativar o Ambiente Python Correto

```powershell
cd h:\FluentliV2\Fluentli_Automacao
deactivate 2>$null
.\.venv\Scripts\Activate.ps1
```

*(Dica: no VS Code, clique no seletor de Python no canto inferior direito ou aperte `Ctrl+Shift+P` → `Python: Select Interpreter` e escolha `h:\FluentliV2\Fluentli_Automacao\.venv\Scripts\python.exe`.)*

---

## 2. Validar e Espelhar a Base TSV (`anki_principal_v2.tsv`)

Sempre que editar alguma linha do [anki_principal_v2.tsv](file:///h:/FluentliV2/Fluentli_Automacao/anki_principal_v2.tsv) (Inglês/Português base + IPA):

```powershell
cd h:\FluentliV2\Fluentli_Automacao
.\.venv\Scripts\python.exe -c "import gerador_muti as g; regs = g.validar_base_anki(open('anki_principal_v2.tsv', encoding='utf-8').readlines()); print(len(regs), 'registros OK')"

# Mantém a cópia espelho na raiz do app sincronizada:
Copy-Item "h:\FluentliV2\Fluentli_Automacao\anki_principal_v2.tsv" "h:\FluentliV2\anki_principal_v2.tsv" -Force
```

*(Se editar alguma frase de Inglês/Português que já tinha áudio pronto, apague apenas o `en_<id>.mp3` / `pt_<id>.mp3` antigo e rode `.\.venv\Scripts\python.exe extrator_principal.py` para regerar somente os faltantes com alternância M/F por bloco.)*

---

## 3. Traduzir Novos Blocos (`2051..6080`) na NanoGPT (`--hibrido` + `--apenas-traduzir`)

O `gerador_muti.py` usa automaticamente a `NANOGPT_API_KEY` (quando `GEMINI_API_KEY` está comentada no `.env`), salva no `cache_traducoes.json` a cada lote e pula o que já está completo:

> **Dica de velocidade + economia:** sempre passe `--apenas-traduzir` enquanto estiver traduzindo para não perder minutos zipando 827 MB de `.apkg`/`.zip` a cada execução; e use `--lote 20` para amortizar o prompt sem quebrar JSON (em caso de erro, a divisão binária divide ao meio em vez de cair para `1` por vez).

```powershell
cd h:\FluentliV2\Fluentli_Automacao

# 1. Modo Híbrido recomendado (ar/ja=Gemini 3 Flash, fr/es=GPT-5 Mini, zh/ru/de/it=DeepSeek V4.1 Flash):
.\.venv\Scripts\python.exe gerador_muti.py --lote 20 --ate-id 2500 --hibrido --apenas-traduzir

# 2. Continuar em etapas maiores ou até o fim da base (6.080):
.\.venv\Scripts\python.exe gerador_muti.py --lote 20 --ate-id 6080 --hibrido --apenas-traduzir

# 3. Forçar um modelo específico em idiomas específicos (opcional):
.\.venv\Scripts\python.exe gerador_muti.py --lote 20 --ate-id 6080 --idiomas ar,ja --modelo google/gemini-3-flash-preview --apenas-traduzir

# 4. Consultar seu saldo atual na NanoGPT direto pelo terminal:
.\.venv\Scripts\python.exe -c "import urllib.request; from dotenv import dotenv_values; k=dotenv_values('.env')['NANOGPT_API_KEY']; print(urllib.request.urlopen(urllib.request.Request('https://nano-gpt.com/api/check-balance', data=b'', headers={'x-api-key':k,'User-Agent':'Voklara/1.0'}, method='POST')).read().decode('utf-8'))"
```

---

## 4. Conferência Completa, Checagem de Faltantes e Reparo do Cache

### 4.1. Total de Linhas Traduzidas + Romanização + Transliteração + Kana / Harakāt

Mostra por idioma `(frases, palavras)`, `romanizacao_*` (`ar, zh, ja, ru`), `translit_*` (`ar` DIN 31635 e `ru` ISO 9:1995), `vocalizada_*` (`ar`) e `leitura_kana_*` (`ja`):

```powershell
cd h:\FluentliV2\Fluentli_Automacao
.\.venv\Scripts\python.exe -c "import json; lines=open('anki_principal_v2.tsv',encoding='utf-8').readlines(); c=json.load(open('cache_traducoes.json',encoding='utf-8')); langs=[('ar','ar'),('zh','zh_CN'),('ja','ja'),('ru','ru'),('de','de'),('fr','fr_FR'),('es','es_ES'),('it','it')]; recs=[(i,ln.split(chr(9))[2].strip().lower(),ln.split(chr(9))[4].strip()) for i,ln in enumerate(lines,1)]; ok=lambda k:bool((c.get(k) or '').strip()); g=lambda ck,px='':(sum(ok(f'{px}{i}_{f}_{ck}') for i,p,f in recs), sum(ok(f'{px}palavra_{i}_{p}_{ck}') for i,p,f in recs)); [print(f'{l:2s}', 'fr/pal=', g(ck), 'rom=', g(ck,'romanizacao_'), 'tr=', g(ck,'translit_'), 'voc=' if l=='ar' else ('kana=' if l=='ja' else ''), g(ck,'vocalizada_') if l=='ar' else (g(ck,'leitura_kana_') if l=='ja' else '')) for l,ck in langs]"
```

*(Contagem simples rápida apenas de frases preenchidas por idioma:)*

```powershell
.\.venv\Scripts\python.exe -c "import json, os; langs=[('ar','ar'),('zh','zh_CN'),('ja','ja'),('ru','ru'),('de','de'),('fr','fr_FR'),('es','es_ES'),('it','it')]; lines=open('anki_principal_v2.tsv',encoding='utf-8').readlines(); c=json.load(open('cache_traducoes.json',encoding='utf-8')); print({l: sum(1 for i,ln in enumerate(lines,1) if (c.get(f'{i}_{ln.split(chr(9))[4].strip()}_{ck}') or '').strip()) for l,ck in langs})"
```

### 4.2. Checar Linhas Faltando (Buracos, Ecos em Inglês e `falhas_traducao.txt`)

Identifica automaticamente o último ID já alcançado no cache, lista **buracos exatos** `(id, idioma)` abaixo dele, detecta **traduções sem o alfabeto esperado** (ex.: frase em inglês copiada sem traduzir no chinês/árabe/japonês/russo) e imprime o conteúdo de `falhas_traducao.txt`:

```powershell
cd h:\FluentliV2\Fluentli_Automacao
.\.venv\Scripts\python.exe -c "import json, os, re; lines=open('anki_principal_v2.tsv',encoding='utf-8').readlines(); c=json.load(open('cache_traducoes.json',encoding='utf-8')); langs=[('ar','ar'),('zh','zh_CN'),('ja','ja'),('ru','ru'),('de','de'),('fr','fr_FR'),('es','es_ES'),('it','it')]; sc={'ar':r'[\u0600-\u06ff]','zh':r'[\u3400-\u4dbf\u4e00-\u9fff]','ja':r'[\u3040-\u30ff\u3400-\u9fff]','ru':r'[\u0400-\u04ff]'}; recs=[(i,ln.split(chr(9))[2].strip().lower(),ln.split(chr(9))[4].strip()) for i,ln in enumerate(lines,1)]; max_id=max((i for i,p,f in recs for l,ck in langs if (c.get(f'{i}_{f}_{ck}') or '').strip()), default=0); print('ULTIMO_ID_NO_CACHE:', max_id, '| FALTAM_ATE_6080:', 6080-max_id); miss=[(i,l) for i,p,f in recs if i<=max_id for l,ck in langs if not (c.get(f'{i}_{f}_{ck}') or '').strip() or not (c.get(f'palavra_{i}_{p}_{ck}') or '').strip()]; bad=[(i,l) for i,p,f in recs if i<=max_id for l,ck in langs if l in sc and (c.get(f'{i}_{f}_{ck}') or '').strip() and (not re.search(sc[l],c.get(f'{i}_{f}_{ck}','')) or not re.search(sc[l],c.get(f'palavra_{i}_{p}_{ck}','')))]; print('BURACOS_ATE_MAX_ID:', miss); print('SEM_ESCRITA_ALVO_OU_ECO:', bad); print('FALHAS_TXT:', open('falhas_traducao.txt',encoding='utf-8').read().splitlines()[-10:] if os.path.exists('falhas_traducao.txt') else [])"
```

### 4.3. Reparar Linhas Faltantes, Falhas e Campos Fonéticos

```powershell
cd h:\FluentliV2\Fluentli_Automacao

# 1. Offline: recalcula romanizações/transliterações, normaliza variantes regionais e reconcilia falhas_traducao.txt:
.\.venv\Scripts\python.exe gerador_muti.py --reparar-cache

# 2. Offline: auditoria NLP nas romanizações, escrita por idioma e marcadores regionais (meta: 0 divergentes / 0 ausentes):
.\.venv\Scripts\python.exe auditor_nlp_executor.py

# 3. Se o item 4.2 acusar traduções sem alfabeto-alvo (ex.: eco em inglês em zh/ja/ar/ru), inspecione as chaves inválidas:
.\.venv\Scripts\python.exe -c "import json, re; lines=open('anki_principal_v2.tsv',encoding='utf-8').readlines(); c=json.load(open('cache_traducoes.json',encoding='utf-8')); sc=[('ar','ar',r'[\u0600-\u06ff]'),('zh','zh_CN',r'[\u3400-\u4dbf\u4e00-\u9fff]'),('ja','ja',r'[\u3040-\u30ff\u3400-\u9fff]'),('ru','ru',r'[\u0400-\u04ff]')]; ks=[px+b for i,ln in enumerate(lines,1) for l,ck,rx in sc for b in (f'{i}_{ln.split(chr(9))[4].strip()}_{ck}', f'palavra_{i}_{ln.split(chr(9))[2].strip().lower()}_{ck}') if (c.get(b) or '').strip() and not re.search(rx, c.get(b,'')) for px in ('','romanizacao_','translit_','vocalizada_','leitura_kana_') if px+b in c]; print('CHAVES_INVALIDAS:', ks)"

# 4. Para remover essas chaves inválidas do cache (para serem retraduzidas na próxima execução) e reprocessar somente os pendentes até o ID desejado (ex.: 2045 em ja e zh):
.\.venv\Scripts\python.exe -c "import json, os, re; lines=open('anki_principal_v2.tsv',encoding='utf-8').readlines(); c=json.load(open('cache_traducoes.json',encoding='utf-8')); sc=[('ar','ar',r'[\u0600-\u06ff]'),('zh','zh_CN',r'[\u3400-\u4dbf\u4e00-\u9fff]'),('ja','ja',r'[\u3040-\u30ff\u3400-\u9fff]'),('ru','ru',r'[\u0400-\u04ff]')]; ks=[px+b for i,ln in enumerate(lines,1) for l,ck,rx in sc for b in (f'{i}_{ln.split(chr(9))[4].strip()}_{ck}', f'palavra_{i}_{ln.split(chr(9))[2].strip().lower()}_{ck}') if (c.get(b) or '').strip() and not re.search(rx, c.get(b,'')) for px in ('','romanizacao_','translit_','vocalizada_','leitura_kana_') if px+b in c]; [c.pop(k,None) for k in ks]; f=open('cache_traducoes.json.tmp','w',encoding='utf-8'); json.dump(c,f,ensure_ascii=False,indent=4); f.close(); os.replace('cache_traducoes.json.tmp','cache_traducoes.json'); print('REMOVIDAS:', len(ks))"
.\.venv\Scripts\python.exe gerador_muti.py --lote 5 --ate-id 2045 --idiomas zh,ja --pular-audios
```

---

## 5. Gerar Áudios de Frases Completas (EdgeTTS `>= 7.4.2`)

Usa automaticamente a alternância determinística masculino ↔ feminino a cada bloco de 10 cartas (e texto árabe vocalizado com *harakāt*):

```powershell
cd h:\FluentliV2\Fluentli_Automacao

# Gera apenas os MP3s de frases que já estão no cache e ainda não existem no disco:
.\.venv\Scripts\python.exe gerador_muti.py --gerar-audios-frases-cache --concorrencia 5

# Ou limitando até um ID:
.\.venv\Scripts\python.exe gerador_muti.py --gerar-audios-frases-cache --ate-id 2500 --concorrencia 5

# Se o russo (ru) oscilar com close code 1006, finalize apenas ele com concorrência menor:
.\.venv\Scripts\python.exe gerador_muti.py --gerar-audios-frases-cache --idiomas ru --concorrencia 2
```

*(Nota: se quiser gerar `.apkg` de backup pessoal offline sem reprocessar áudio: `.\.venv\Scripts\python.exe gerador_muti.py --gerar-anki-parcial --ate-id 6080 --pular-audios`.)*

---

## 6. Enviar Áudios para o Cloudflare R2 (`fluentli-media-vault`)

```powershell
cd h:\FluentliV2\Fluentli_Automacao

# 1. Simular antes de enviar (sem alterar nada na nuvem):
.\.venv\Scripts\python.exe upload_r2.py --apenas-frases --dry-run

# 2. Enviar todos os MP3s de frases novos ou modificados (usa .r2_upload_manifest.json):
.\.venv\Scripts\python.exe upload_r2.py --apenas-frases --workers 16

# 3. Se você tiver apagado arquivos manualmente no painel Cloudflare, reconcilie com o bucket remoto:
.\.venv\Scripts\python.exe upload_r2.py --apenas-frases --verificar-remoto --workers 16

# 4. Só use --forcar se precisar sobrescrever no R2 arquivos sem alteração de tamanho/data local:
# .\.venv\Scripts\python.exe upload_r2.py --apenas-frases --forcar --workers 16
```

Testar link público direto no CDN (esperado: `HTTP/1.1 200 OK` e `Content-Type: audio/mpeg`):

```powershell
curl.exe -I -A "VoklaraApp/1.0" "https://pub-363a01266e454f1198d7cfe44c4fe4dd.r2.dev/audios/en/en_3010.mp3"
```

---

## 7. Enviar os Textos para o Banco SQLite do App (`assets/voklara_content.sqlite`)

> **Atenção obrigatória antes de compilar uma nova entrega:** aumente em **+1** a versão de conteúdo nos dois arquivos abaixo (ex.: de `3` para `4`) para que aparelhos já instalados atualizem automaticamente o conteúdo sem perder o histórico SRS do usuário (`user_schedule`, `user_review_history`):
> 1. `CONTENT_VERSION` em `Fluentli_Automacao/compilar_sqlite_voklara.py`
> 2. `DECK_CONTENT_VERSION` em `services/DatabaseService.ts`

Depois execute a compilação e a conferência de integridade:

```powershell
cd h:\FluentliV2\Fluentli_Automacao
.\.venv\Scripts\python.exe compilar_sqlite_voklara.py

# Conferir integridade, versão gravada e quantidade de cards por idioma:
.\.venv\Scripts\python.exe -c "import sqlite3; c=sqlite3.connect(r'h:\FluentliV2\assets\voklara_content.sqlite'); print('INTEGRITY:', c.execute('PRAGMA integrity_check').fetchone()[0]); print('META:', c.execute('SELECT key,value FROM app_meta ORDER BY key').fetchall()); print('CARDS:', c.execute('SELECT language_code, COUNT(*) FROM voklara_cards GROUP BY language_code ORDER BY language_code').fetchall())"
```

---

## 8. Testes Completos de Qualidade (Python + TypeScript + Jest + Bundle)

```powershell
# A. Suíte Python (gerador, NLP, upload R2, extrator, compilador SQLite):
cd h:\FluentliV2\Fluentli_Automacao
.\.venv\Scripts\python.exe -m unittest discover -s . -p "test_*.py" -v

# B. Aplicativo Expo / TypeScript / Jest:
cd h:\FluentliV2
npx tsc --noEmit
npx jest --no-cache

# C. Opcional — validar bundle Android completo sem erros de empacotamento:
$env:EXPO_NO_TELEMETRY="1"; npx expo export --platform android --clear
```

---

## 9. Atualizar Relatório, Commits e Push nos Dois Repositórios (GitHub)

Antes de subir, lembre de registrar a nova rodada no `relatório/RELATORIO_CORRECOES_VOKLARA.md` (e cópia em `documentation/RELATORIO_CORRECOES_VOKLARA.md`).

### A. Repositório 1 — Fábrica Python (`Gerador-Anki-Fluentli.git`)

```powershell
cd h:\FluentliV2\Fluentli_Automacao
git status --short
# Confira que .env, .r2_upload_manifest.json e pastas audios/ NÃO aparecem na lista

git add anki_principal_v2.tsv cache_traducoes.json compilar_sqlite_voklara.py extrator_principal.py gerador_muti.py test_*.py COMANDOS_PRODUCAO_VOKLARA.md
git commit -m "feat: expande traducoes, audios e banco sqlite"
git push origin main
```

### B. Repositório 2 — App Mobile (`FluentliV2.git`)

> **Nunca** execute `git add .` nem `git add Fluentli_Automacao` na raiz `h:\FluentliV2`, pois `Fluentli_Automacao/` é um repositório Git separado. Adicione apenas os caminhos do aplicativo e documentação:

```powershell
cd h:\FluentliV2
git status --short

git add assets/voklara_content.sqlite anki_principal_v2.tsv services/DatabaseService.ts documentation/ "relatório/"
git commit -m "feat(voklara): atualiza voklara_content.sqlite e relatorios"
git push origin main
```
