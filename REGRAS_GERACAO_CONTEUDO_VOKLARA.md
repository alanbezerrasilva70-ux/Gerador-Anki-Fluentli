# Manual Permanente de Regras Comerciais — Geração de Conteúdo, Áudio e CDN (Voklara / Fluentli)

> **Última atualização:** `2026-12-14 11:15 (-03:00)`  
> **Público-alvo:** Toda IA, script ou engenheiro que vá criar novos blocos, temas, frases, traduções, romanizações, decks `.apkg` ou áudios para o aplicativo comercial **Voklara** (`FluentliV2`).  
> **Regra de ouro:** O Voklara é um produto **comercial**. Nenhum lote pode ser publicado sem cumprir integralmente as regras de limpeza comercial, variante regional estrita, romanização auditada e estrutura de mídia/CDN descritas neste documento.

---

## 1. Mapa de Arquivos, Pastas, Áudios e Infraestrutura

| Componente | Caminho no Repositório | Responsabilidade e Observações Críticas |
| :--- | :--- | :--- |
| **Base-mãe TSV (Automação)** | [`Fluentli_Automacao/anki_principal_v2.tsv`](../Fluentli_Automacao/anki_principal_v2.tsv) | Fonte canônica com **6.080 frases** em **608 blocos** sequenciais de exatamente **10 frases** (`ID 1..6080`). |
| **Espelho na Raiz** | [`anki_principal_v2.tsv`](../anki_principal_v2.tsv) | Deve permanecer **100% idêntico** ao TSV dentro de `Fluentli_Automacao/`. |
| **Gerador Principal** | [`Fluentli_Automacao/gerador_muti.py`](../Fluentli_Automacao/gerador_muti.py) | Tradução em lote (Gemini), vocalização árabe, leitura kana japonesa, romanização/transliteração, áudio EdgeTTS e exportação `.apkg`/`.zip`. |
| **Cache de Traduções e Fonética** | [`Fluentli_Automacao/cache_traducoes.json`](../Fluentli_Automacao/cache_traducoes.json) | Chaves por frase (`{ID}_{Frase_EN}_{cache_key}`), palavra (`palavra_{ID}_{palavra_en_lower}_{cache_key}`), `vocalizada_*`, `leitura_kana_*`, `romanizacao_*` e `translit_*`. |
| **Log de Pendências** | [`Fluentli_Automacao/falhas_traducao.txt`](../Fluentli_Automacao/falhas_traducao.txt) | Registra itens pendentes `{ID}/{lang}`; reconciliado automaticamente por `reconciliar_falhas_traducao()`. |
| **Auditor NLP e Corretor** | [`Fluentli_Automacao/auditor_nlp.py`](../Fluentli_Automacao/auditor_nlp.py), [`auditor_nlp_executor.py`](../Fluentli_Automacao/auditor_nlp_executor.py) | Confere cada campo `romanizacao_*` do cache contra `gerador_muti.gerar_romanizacao()` e exige `total_divergencias == 0`. |
| **Banco Embutido do App** | [`assets/collection.anki2`](../assets/collection.anki2) | SQLite copiado no primeiro boot por [`services/DatabaseService.ts`](../services/DatabaseService.ts). Contém notas `1790301072803` (`Básico`, 9 campos `en`) e `1987392402` (`Modelo Fluentli Multi-Idiomas Preview Completo`, 14 campos). |
| **Áudios de Inglês (e PT)** | `Fluentli_Automacao/audios/` | Estrutura **plana**: `en_<id>.mp3` (`6.078/6.080`) e `pt_<id>.mp3` (`6.079/6.080`). *Atenção:* `pt` é referência nativa e **não** faz parte dos 9 idiomas de estudo de [`constants/content.ts`](../constants/content.ts). |
| **Áudios Poliglotas (Frases)** | `Fluentli_Automacao/audios_poliglota/<lang>/` | Estrutura **por subpasta de idioma** (`ar, de, es, fr, it, ja, ru, zh`), arquivos `<lang>_<id>.mp3`. É a pasta correta para os 8 idiomas multilíngues. |
| **Áudios de Palavras Soltas** | `Fluentli_Automacao/audios_poliglota/palavras/<lang>/` | Subpasta dedicada para iniciantes / vocabulário isolado: `<lang>_palavra_<id>.mp3`. Evita sobrescrita dentro de `collection.media` do Anki e mantém separação limpa na CDN. |
| **Automação CDN Cloudflare R2** | [`Fluentli_Automacao/upload_r2.py`](../Fluentli_Automacao/upload_r2.py) | Sincroniza `audios/` + `audios_poliglota/` + `palavras/` para o bucket R2 **`fluentli-media-vault`** via API S3 (`boto3`), com manifesto local `.r2_upload_manifest.json`, paralelismo e `--dry-run`. |
| **Cliente de Áudio do App** | [`services/AudioService.ts`](../services/AudioService.ts) | Lê exclusivamente de `https://pub-363a01266e454f1198d7cfe44c4fe4dd.r2.dev/audios/${language}/${filename}` (após remover eventual hash SHA-1 de 40 caracteres do Anki). |
| **Guia S3 R2 / Cyberduck** | [`ARQUIVO PARA FLAHSCARDS/dadoscloudflare.md`](../ARQUIVO%20PARA%20FLAHSCARDS/dadoscloudflare.md) | Contém endpoint S3 e credenciais originais. **Nunca** copiar credenciais para código, logs ou outros `.md`. |

---

## 2. Regras Rígidas de Montagem de Temas, Palavras e Frases (Comercial)

Toda nova entrada adicionada ao `anki_principal_v2.tsv` (9 colunas separadas por `TAB`: `ID`, `Tema`, `Palavra_EN`, `Palavra_PT`, `Frase_EN`, `Audio_EN`, `Frase_PT`, `Audio_PT`, `IPA`) deve obedecer **obrigatoriamente**:

1. **Bloqueio de Tamanho e Sequência (`608 × 10 = 6.080` ou múltiplos exatos de 10):**
   - Cada bloco temático possui **exatamente 10 frases** consecutivas compartilhando exatamente a mesma string na coluna `Tema`.
   - IDs numéricos estritamente sequenciais sem saltos nem duplicatas (`validar_base_anki()`).
2. **Proibição Absoluta de Emojis (`_RE_EMOJI`):**
   - **Zero emojis** em `Tema`, `Palavra_EN`, `Frase_EN`, `Palavra_PT`, `Frase_PT`, traduções de destino e templates HTML dos decks (`MODELO_POLIGLOTA` / `MODELO_POLIGLOTA_COM_PALAVRAS`).
3. **Proibição Absoluta de Tags Metalinguísticas e Sobras de IA:**
   - **Zero tags entre parênteses ou colchetes** indicando registro/estilo/tom, como: `(natural)`, `(informal)`, `(formal)`, `(gíria)`, `(jargão)`, `(metáfora)`, `(sarcasmo)`, `(profissional)`, `(literal)`, `(lit.)`, `(coloquial)`, `(casual)`, `(técnico)`, `(UK)`, `(US)`, `(BR)`.
   - **Zero marcações Markdown** (`**negrito**`, `_itálico_`) e **zero aspas triplas de CSV (`"""`)** ou escape HTML sujo (`&quot;&quot;&quot;`).
   - Parênteses só são tolerados em português quando indicam flexão legítima de gênero (`médico(a)`) ou sigla oficial já existente no contexto (`(GDP)`, `(ROI)`, `(EIN)`), nunca em notas explicativas de geração.
4. **Inglês de Referência Estritamente Americano (`en-US`):**
   - `Frase_EN` e `Palavra_EN` devem usar **exclusivamente Inglês Americano dos Estados Unidos** (ex.: *harbor*, *humor*, *math*, *color*, *center*, *apartment*, *cell phone*, *parking lot*, *trash*, *line/queue conforme contexto US*).
   - Proibido grafias britânicas/australianas (*harbour, humour, maths, colour, favourite, centre, programme, catalogue, travelling, cancelled, lorry, petrol*).
   - *Atenção crítica ao alterar `Frase_EN`/`Palavra_EN` existentes:* a chave em `cache_traducoes.json` depende literalmente de `ID`, `Frase_EN` e `Palavra_EN`. Nunca altere `Frase_EN`/`Palavra_EN` de IDs já traduzidos sem migrar suas respectivas chaves no cache e regenerar o áudio `en_<id>.mp3`.
5. **Regra para "Palavrinhas Soltas" (`Palavra_EN` / `PalavraAlvo`):**
   - `Palavra_EN` / `palavra_traduzida` deve refletir **o sentido e a forma contextual** usados na frase correspondente, sem barras múltiplas artificiais quando houver uma única forma clara, e pronta para exercício isolado de iniciante (texto + áudio `<lang>_palavra_<id>.mp3` + romanização da palavra).

---

## 3. Padrões Idiomáticos Rigorosos (Os 9 Idiomas + PT-BR)

Sempre especificar **locale, variante nacional e lista de exclusão** nos prompts (`IDIOMAS_CONFIG`) e rodar revisão automática após cada lote:

| Código | Idioma no App | Padrão Obrigatório | Variantes / Desvios PROIBIDOS | Voz EdgeTTS |
| :--- | :--- | :--- | :--- | :--- |
| **`en`** | Inglês | **Inglês Americano (`en-US`)** | Inglês britânico (`en-GB`), australiano, canadense (*colour, harbour, humour, maths, lorry*) | *(base TSV / `en-US`)* |
| **`es`** | Espanhol | **Espanhol da Espanha (`es-ES`)** — *ordenador, móvil, coche, aparcamiento, zumo, piscina, chaqueta, charlar, vosotros* | Espanhol latino-americano (`es-419` / `es-MX`: *computadora, celular, carro, estacionamiento, jugo, alberca, chamarra, platicar, ustedes* em tratamento informal plural). Verificar concordância ao substituir (*la computadora → **el ordenador**; de la computadora → **del ordenador***) | `es-ES-ElviraNeural` |
| **`fr`** | Francês | **Francês da França (`fr-FR`)** — *week-end, portable, supérette, faire du shopping, bonnet, voiture, petit-déjeuner / déjeuner / dîner* | Francês do Canadá / Quebec (`fr-CA`: *fin de semaine, cellulaire, dépanneur, magasiner, tuque, char*, troca de *déjeuner/dîner/souper*) | `fr-FR-DeniseNeural` |
| **`de`** | Alemão | **Alemão da Alemanha (`de-DE` / Bundesdeutsch)** — ortografia com **`ß`** onde aplicável (*Straße, heißen, weiß*), vocabulário padrão da Alemanha (*Januar, Tomate, Kartoffel, Brötchen, Tüte, Fahrrad, Handy*) | Alemão da Suíça (`de-CH` que substitui `ß` por `ss`: *Strasse, heissen*, ou usa *Velo, Natel, Parkieren, Billett, Trottoir*) e termos exclusivamente austríacos (`de-AT`: *Jänner, Paradeiser, Erdäpfel, Sackerl*) | `de-DE-KillianNeural` |
| **`it`** | Italiano | **Italiano Padrão da Itália (`it-IT`)** | Suíço-italiano (`it-CH`, ex. *natel*) e gírias dialetais regionais | `it-IT-IsabellaNeural` |
| **`zh`** | Mandarim | **Mandarim da China Continental (`zh-CN`)**, **caracteres simplificados** | Caracteres tradicionais ou vocabulário de Taiwan/HK (`zh-TW`/`zh-HK`: *計程車, 捷運, 軟體, 網路, 方便麵, 電腦, 手機*) | `zh-CN-XiaoxiaoNeural` |
| **`ja`** | Japonês | **Japonês Padrão de Tóquio (`ja-JP` / *Hyōjungo*)**, sempre com `frase_leitura_kana` e `palavra_leitura_kana` 100% em kana (zero kanji) | Dialeto de Kansai (*Kansai-ben*, ex.: *おおきに, あかん, ほんま*) em frases neutras | `ja-JP-NanamiNeural` |
| **`ru`** | Russo | **Russo Padrão da Rússia (`ru-RU`)**, alfabeto cirílico russo moderno | Caracteres ucranianos/bielorrussos (`і, ї, є, ґ, ў`) ou gírias regionais estranhas à norma padrão | `ru-RU-SvetlanaNeural` |
| **`ar`** | Árabe | **Árabe Padrão Moderno (*Fusḥā* / اللغة العربية الفصحى)** com `frase_vocalizada` e `palavra_vocalizada` integralmente com *harakāt* e mesmas letras base | Dialetos coloquiais regionais egípcio, levantino, golfo ou magrebino (*عايز, إزيك, دلوقتي, عشان, مش, هيك, وين, كويس, كتير, بتاع, شلونك*) | `ar-SA-HamedNeural` |
| **`pt`** | Português *(ref.)* | **Português do Brasil (`pt-BR`)** limpo, sem notas de estilo | Português europeu (`pt-PT`: *autocarro, telemóvel, pequeno-almoço, comboio*) e tags IA (`(natural)`, `(informal)`, `(jargão)`) | *(não usado para estudo)* |

---

## 4. Regras de Romanização ("Humanização") vs Transliteração Técnica

- **Decisão Pedagógica Oficial (alinhada ao padrão Duolingo no aplicativo):**
  - No **Voklara**, o aluno iniciante vê **Romanização ("Como ler")** nas línguas não latinas (`ar`, `ja`, `zh`, `ru`), jamais transliteração acadêmica cheia de sinais raros (`ḥ, ḫ, ṯ, ǧ, ṣ, ʾ, ʿ, š, č`).
  - Os campos `translit_*` (DIN 31635 para Árabe, ISO 9 para Russo) ficam armazenados **apenas no cache/auditoria técnica** — são gravados como strings vazias no card Anki e ocultos na UI.
- **Regras obrigatórias implementadas em `gerador_muti.py`:**
  1. **Mandarim (`zh`):** Pinyin com tons sobre as vogais via `pypinyin` (`Style.TONE`) + desambiguação contextual de **`地` (`de` adverbial vs compostos nominais `dì`)** e **`得` (`děi` modal vs `de` complemento vs `dé` compostos verbais)** + conversão de pontuação CJK (`，。！？` → `, . ! ?`) em `romanizacao_*`.
  2. **Japonês (`ja`):** Hepburn modificado via `SudachiPy` (`SplitMode.C`) + katakana auxiliar em `leitura_kana_*` + tabela de contadores irregulares (`2人` → `futari`, `3日` → `mikka`), numerais+sufixo (`50万` → `50-man`) preservando classe nominal para não colar na partícula anterior, katakana estendido (`シェ/ジェ/チェ/ヴィ`), desambiguação contextual (`中央` → `chūō` em `中央駅`, `私` → `watashi`, `一日` → `ichinichi`, `何` → `nani` antes de `か/を/が/も/に`), ligação de `-te`/`-de`/`-ba` (`接続助詞`) ao verbo/adjetivo anterior e pontuação ocidental.
  3. **Árabe (`ar`):** Leitura derivada obrigatoriamente de `vocalizada_*` validada pelo `_validar_vocalizacao_arabe` (tolerando apenas alternância ortográfica do alif de suporte `ا\u064b`/`\u064bا` e hamzas sobre/sob alif `أ/إ/آ/ٱ` ↔ `ا`). Deve aplicar:
     - Simplificação amigável ao aluno (`ḥ→h, ḫ→kh, ṯ→th, ḏ→dh, ǧ→j, ṣ→s, ḍ→d, ṭ→t, ẓ→z, ā/ī/ū→a/i/u`, `ʿ/ʾ→'`);
     - **Assimilação das letras solares** após `ال` (inclusive com proclíticas `بِـ/وَ/فَـ/كَـ/لِـ`, ex. `الشَّمْسُ` → `ash-shamsu`, nunca `alshshamsu`);
     - **`ة` não vocalizada** → `a` sem vogal dupla (`مِنْطَقَة` → `mintaqa`, nunca `mintaqaa`);
     - **`ى` (*alif maqṣūra*)** → `a` (`عَلَى` → `'ala`, `مَقْهًى` → `maqhan`, nunca `'alaa` / `maqhaa`);
     - **Hamzat al-wasl inicial sem diacrítico** → `i`/`u` (`اسْتِرْدَادًا` → `istirdadan`);
     - Pontuação latina em `romanizacao_*` (`،` → `,`, `؟` → `?`, `؛` → `;`).
  4. **Russo (`ru`):** Transliteração amigável via `transliterate` (`ja, ju, zh, ch, sh, shch`) em `romanizacao_*`; ISO 9 (`â, û, ž, š, ŝ`) reservado a `translit_*`.

---

## 5. Estrutura Cloudflare R2 CDN e Automação de Envio

- **Bucket Oficial Verificado:** **`fluentli-media-vault`** (validado por `ETag`, `Content-Length` e `Last-Modified` contra `pub-363a01266e454f1198d7cfe44c4fe4dd.r2.dev`). Qualquer outro bucket eventual no painel da Cloudflare **não** é lido por `services/AudioService.ts`.
- **URL Pública consumida pelo App (`services/AudioService.ts`):**
  ```text
  https://pub-363a01266e454f1198d7cfe44c4fe4dd.r2.dev/audios/<lang>/<arquivo>.mp3
  ```
- **Mapeamento Local → Bucket R2 (`fluentli-media-vault`):**
  - `Fluentli_Automacao/audios/en_<id>.mp3` → `audios/en/en_<id>.mp3`
  - `Fluentli_Automacao/audios_poliglota/<lang>/<lang>_<id>.mp3` → `audios/<lang>/<lang>_<id>.mp3` (`ar, de, es, fr, it, ja, ru, zh`)
  - `Fluentli_Automacao/audios_poliglota/palavras/<lang>/<lang>_palavra_<id>.mp3` → `audios/palavras/<lang>/<lang>_palavra_<id>.mp3`
  - *Atenção:* Nunca envie arquivos `ja_*.mp3` dentro de `audios/it/` nem mantenha MP3s de `2026-09-25` desatualizados na CDN; sempre use `upload_r2.py` (`--forcar` após regeneração de textos ou `--verificar-remoto` para preencher faltas).
- **Versão Obrigatória do EdgeTTS:** usar sempre **`edge-tts>=7.4.2`** (`7.2.8` recebe erro HTTP `403` por alteração do token `Sec-MS-GEC` pela Microsoft).
- **Credenciais e Segurança:**
  - Defina **apenas em `Fluentli_Automacao/.env`** (nunca comitado):
    - `R2_ENDPOINT` (ou `R2_ACCOUNT_ID`), `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `R2_BUCKET_NAME`.
  - **Importante:** Como o arquivo `ARQUIVO PARA FLAHSCARDS/dadoscloudflare.md` contém chaves S3 em texto puro no workspace, **rotacione o token no painel Cloudflare R2 → Manage R2 API Tokens** assim que possível e remova chaves em texto plano do repositório.
- **Comandos de Upload (`upload_r2.py`):**
  ```powershell
  cd h:\FluentliV2\Fluentli_Automacao
  # Instalar boto3 na venv (se ainda não instalado)
  .\.venv\Scripts\pip.exe install boto3
  # 1. Conferir quantos arquivos serão enviados sem enviar nada
  .\.venv\Scripts\python.exe upload_r2.py --dry-run
  # 2. Enviar com 16 workers + Cache-Control immutable + manifesto retomável
  .\.venv\Scripts\python.exe upload_r2.py --verificar-remoto --workers 16
  ```

---

## 6. Checklist Obrigatório Antes de Subir Qualquer Atualização

Execute esta sequência completa dentro de `Fluentli_Automacao/` usando `.venv\Scripts\python.exe`:

1. **Validar estrutura da base TSV (6.080 linhas / 608 blocos, 0 emojis em `Tema`, 0 tags, inglês `en-US`):**
   ```powershell
   .\.venv\Scripts\python.exe -c "import gerador_muti as g; regs = g.validar_base_anki(open('anki_principal_v2.tsv', encoding='utf-8').readlines()); print(len(regs), 'registros OK')"
   ```
2. **Gerar/completar traduções (com proteção anti-tags e locale estrito):**
   ```powershell
   .\.venv\Scripts\python.exe gerador_muti.py --lote 5
   ```
3. **Reparar romanizações locais, normalizar variantes regionais e reconciliar `falhas_traducao.txt`:**
   ```powershell
   .\.venv\Scripts\python.exe gerador_muti.py --reparar-cache
   ```
4. **Rodar auditoria NLP (exigir `total_divergencias == 0`):**
   ```powershell
   .\.venv\Scripts\python.exe auditor_nlp_executor.py
   ```
5. **Rodar toda a suíte de testes unitários (exigir `OK` com zero falhas):**
   ```powershell
   .\.venv\Scripts\python.exe -m unittest test_gerador_muti test_auditor_nlp test_extrator_principal test_upload_r2 -v
   ```
6. **Gerar áudios de frases e palavras soltas + subir para R2:**
   ```powershell
   .\.venv\Scripts\python.exe gerador_muti.py --gerar-audios-frases-cache --concorrencia 5
   .\.venv\Scripts\python.exe gerador_muti.py --gerar-audios-palavras-cache --concorrencia 5
   .\.venv\Scripts\python.exe upload_r2.py --verificar-remoto --workers 16
   ```
7. **Exportar decks `.apkg` (parcial ou completo):**
   ```powershell
   .\.venv\Scripts\python.exe gerador_muti.py --gerar-anki-parcial --ate-id 1850 --pular-audios
   ```

---

## 7. Viabilidade de TTS Gratuito, Ilimitado e Mais Realista que EdgeTTS (9 Idiomas, Uso Comercial)

Resumo técnico da viabilidade para substituir/evoluir o `EdgeTTS` para **60.000 a 120.000+ áudios** mantendo **custo zero por caractere** e **licença comercial limpa**:

| Motor Open-Weights | Licença (Código + Pesos) | Cobre Todos os 9 Idiomas? | Qualidade vs ElevenLabs / EdgeTTS | Viabilidade para 60k–120k Áudios |
| :--- | :--- | :--- | :--- | :--- |
| **Chatterbox Multilingual (Resemble AI)** | **MIT** (comercial liberado!) | **Sim (todos os 9 + PT-BR)** (`en, fr, es, it, de, ja, zh, ru, ar`) | **Mais próxima do ElevenLabs:** respiração natural, controle de expressividade, pausas contextuais e *zero-shot voice cloning* | **Viável em GPU local (RTX ≥ 8–12 GB VRAM) ou GPUs gratuitas (Colab/Kaggle em lotes).** Porém é bem mais lento que EdgeTTS em CPU; exige pipeline em lote e revisão auditiva do árabe sem diacríticos |
| **Kokoro-82M** | **Apache 2.0** (comercial liberado!) | **Parcial (6/9):** `en, fr, es, it, ja, zh` (+ `pt`). **Falta `ar`, `de`, `ru` nativos** | Excelente naturalidade e prosódia humana, modelo minúsculo (~82M params) | **Excelente para `en/fr/es/it/ja/zh`:** roda em CPU ou GPU simples com velocidade altíssima |
| **CosyVoice 2 / Fun-CosyVoice3** | **Apache 2.0** (comercial liberado!) | **Parcial/Variável:** fortíssimo em `zh, ja, en, ru, de, fr, es, it`; árabe limitado conforme checkpoint | Prosódia expressiva e natural superior a TTS concatenativo/Edge | Bom candidato para CJK/Russo/Europeu em GPU NVIDIA |
| **Fish Speech 1.5 / S1 / F5-TTS (oficiais) / XTTS-v2** | **CC-BY-NC / CPML (NÃO-COMERCIAL!)** | Multilíngue completo (Fish Speech / XTTS) | Altíssima naturalidade | **BLOQUEADO para uso comercial gratuito** sem contrato/licença paga com o fabricante |
| **EdgeTTS (Atual)** | Uso não oficial do serviço público Microsoft Edge Read Aloud | **Sim (todos os 9 + PT-BR)** | Voz neural clara e estável, porém menos respiração/emoção humana que ElevenLabs/Chatterbox e sujeita a *rate-limit* | **Mais rápido para gerar 100% em nuvem sem GPU local** (usando semáforo `--concorrencia 5`), recomendável manter como fallback/baseline até concluir bateria local em GPU com Chatterbox/Kokoro |

**Recomendação de engenharia (considerando notebook AMD Ryzen 5 7520U / 8 GB RAM sem VRAM dedicada):**
1. **Curto prazo (imediato, zero GPU requerida):** manter **`EdgeTTS` (`>=7.4.2`, `--concorrencia 5`)** na CDN R2 (`fluentli-media-vault`), que já cobre todos os 9 idiomas rapidamente e sem exigir hardware local pesado.
2. **Notebook 8 GB RAM sem NVIDIA CUDA:** **não** tente rodar `Chatterbox Multilingual` em lote local na CPU (ele exige **6–12 GB de VRAM dedicada** + **8–16 GB RAM**; em CPU de 8 GB travaria ou levaria semanas). No notebook atual, apenas **Kokoro-82M (ONNX/CPU, ~0,5–0,95 GB RAM)** roda acima de tempo real para `en, fr, es, it, ja, zh` (e `de` via packs comunitários).
3. **Evolução "estilo ElevenLabs" 100% grátis para todos os 9 idiomas:** executar **Chatterbox Multilingual (`MIT`)** em **GPU gratuita na nuvem (Google Colab T4 15 GB VRAM ou Kaggle GPU)** em lotes salvando direto no R2/Drive — sempre passando `frase_vocalizada` com *harakāt* no árabe e validando 50 frases por idioma antes de substituir na CDN.

---

## 8. Arquitetura de Banco de Dados em Escala (SQLite Local-First vs Supabase)

- **Para milhões de visitas/mês com custo zero de consultas de estudo:**
  - O conteúdo dos flashcards (`assets/collection.anki2` hoje → **`assets/voklara_content.sqlite`** no médio prazo) e o progresso SRS diário rodam **100% localmente no celular do aluno (`expo-sqlite`)**.
  - Mesmo com **milhões de revisões/mês**, cada aparelho consulta seu próprio arquivo SQLite local (`0` requisições na nuvem por cartão virado = **`$0,00/mês`** para o banco de conteúdo).
- **Onde entra o Supabase (sem explodir a fatura):**
  - Nunca coloque o catálogo completo nem grave cada clique de flashcard diretamente no Postgres do Supabase (o plano Free tem `500 MB` DB, `5 GB` egress, `50k MAU` e pausa após **7 dias de inatividade**; milhões de leituras/escritas diárias na nuvem forçariam o plano Pro `$25/mês` + excedentes altos de compute/egress).
  - Use **Supabase** apenas para **Auth + status de assinatura + 1 sincronização em lote (*Delta Sync*) por sessão** (XP, ofensiva, resumo de metas).
  - Mídias (`.mp3`) ficam no **Cloudflare R2** (`$0/GB` de egress) com cache local no app (`Cache-Control: immutable`).

---

## 9. Implementação & Scripts Prontos (`14/12/2026`)

- **Compilador SQLite Normalizado (`compilar_sqlite_voklara.py`):** Compila `anki_principal_v2.tsv` + `cache_traducoes.json` + MP3s locais validados em `../assets/voklara_content.sqlite` (`608` blocos, `8.160` cards, `~4,77 MB`), já consumido por `../services/DatabaseService.ts` (`DECK_CONTENT_VERSION = 2`) com preservação de `user_schedule` e histórico SRS via `ATTACH DATABASE`.
- **Base Offline-First Supabase (`../services/SupabaseService.ts` + `../documentation/SUPABASE_SCHEMA_VOKLARA.sql`):** Pacote `@supabase/supabase-js` (`^2.120.0`) instalado para Auth, assinatura e 1 *Delta Sync* por sessão com RLS, mantendo custo `$0` em modo offline/local enquanto chaves públicas não estiverem configuradas.
- **Notebook Colab Teste 9 Idiomas (`colab_teste_chatterbox_9_idiomas.ipynb` + `teste_5_frases_9_idiomas.json`):** Pronto para rodar em GPU T4 gratuita no Google Colab e gerar 5 frases × 9 idiomas (`45` MP3s, incluindo árabe vocalizado com *harakāt*) com **Chatterbox Multilingual (`MIT`)** para comparação auditiva.
- **Guia Ilustrado para Estudos & Escala:** [`../relatório/VOKLARA_GUIA_ARQUITETURA_ESCALA_E_CODIGO.pdf`](../relatório/VOKLARA_GUIA_ARQUITETURA_ESCALA_E_CODIGO.pdf).
