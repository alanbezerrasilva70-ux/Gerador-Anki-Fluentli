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

## 3. Traduzir Novos Blocos com Gemini (`1851..6080`)

O `gerador_muti.py` salva o progresso no `cache_traducoes.json` a cada lote e pula automaticamente o que já está traduzido:

```powershell
cd h:\FluentliV2\Fluentli_Automacao

# Avançar em etapas seguras (recomendado quando usa cota gratuita do Gemini):
.\.venv\Scripts\python.exe gerador_muti.py --lote 10 --ate-id 2500 --pular-audios

# Exemplo continuando até o fim da base (6.080):
.\.venv\Scripts\python.exe gerador_muti.py --lote 10 --ate-id 6080 --pular-audios

# Rodar apenas idiomas específicos (opcional):
.\.venv\Scripts\python.exe gerador_muti.py --lote 10 --ate-id 6080 --idiomas ar,ja --pular-audios
```

---

## 4. Reparo do Cache, Auditoria NLP e Qualidade das Traduções

Rode **100% offline** sempre após concluir lotes de tradução:

```powershell
cd h:\FluentliV2\Fluentli_Automacao

# 1. Recalcula romanizações/transliterações, normaliza variantes regionais e reconcilia falhas_traducao.txt:
.\.venv\Scripts\python.exe gerador_muti.py --reparar-cache

# 2. Auditoria NLP nas romanizações, escrita por idioma e marcadores regionais (meta: 0 divergentes / 0 ausentes):
.\.venv\Scripts\python.exe auditor_nlp_executor.py
```

Para conferir quantos cartões já estão traduzidos por idioma no `cache_traducoes.json` até `6080`:

```powershell
cd h:\FluentliV2\Fluentli_Automacao
.\.venv\Scripts\python.exe -c "import json, os; langs=[('ar','ar'),('zh','zh_CN'),('ja','ja'),('ru','ru'),('de','de'),('fr','fr_FR'),('es','es_ES'),('it','it')]; lines=open('anki_principal_v2.tsv',encoding='utf-8').readlines(); c=json.load(open('cache_traducoes.json',encoding='utf-8')); print({l: sum(1 for i,ln in enumerate(lines,1) if (c.get(f'{i}_{ln.split(chr(9))[4].strip()}_{ck}') or '').strip()) for l,ck in langs})"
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
