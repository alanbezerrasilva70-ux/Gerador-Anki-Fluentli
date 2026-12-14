# Relatório das correções do gerador e do cache

**Data da verificação:** 3 de outubro de 2026  
**Arquivos envolvidos:** `gerador_muti.py`, `anki_principal_v2.tsv`,
`cache_traducoes.json`, `corrigir_cache_traducoes.py` e
`test_gerador_muti.py`.

### Atualização de 5 de outubro de 2026

- A conversão árabe não importa mais CAMeL Tools: a transliteração técnica usa
  a tabela local DIN 31635 e a romanização didática simplifica o resultado
  calculado a partir da forma vocalizada.
- `camel-tools` foi removido de `requirements.txt`, pois não é usado pelo
  conversor atual.
- Foi acrescentado um teste de regressão para garantir a distinção entre a
  saída técnica (`ṯaǧaḫa`) e a saída didática (`thajakha`) para a forma
  vocalizada `ثَجَخَ`.
- Os seis testes direcionados de romanização, áudio, cache e auditoria
  passaram; a compilação Python passou e `git diff --check` não apontou
  problemas nos arquivos ajustados.

### Atualização de 5 de outubro de 2026 — auditoria detalhada e áudio do cache

- Corrigido o tanwin fatḥ quando o sinal aparece depois do alif de suporte:
  `marhabaan` agora é `marhaban`. O auditor identificou e o corretor substituiu
  15 campos de romanização no arquivo cópia; a auditoria seguinte verificou
  1.840 campos sem divergências nem ausências.
- O laudo passou a separar avisos de revisão humana para caracteres mandarins
  com múltiplas leituras possíveis e possíveis nomes próprios japoneses em
  katakana. Esses pontos não são correções automáticas: `māku` é Romaji da
  leitura `マーク`; preservar `Mark` exige um glossário/decisão editorial.
- Na cópia auditada, o laudo final registrou 331 avisos de revisão contextual
  (329 casos com caracteres mandarins polifônicos e 2 possíveis nomes
  japoneses: `Mark` e `Paul`). São itens para revisão, não 331 erros
  confirmados.
- O corretor continua alterando somente campos fonéticos já existentes e agora
  grava com indentação de quatro espaços, compatível com o formato do cache.
- Histórico da estratégia anterior, posteriormente removida: o Edge TTS foi
  testado para frase e palavra nos oito idiomas. Essa verificação não descreve
  mais o comportamento atual do gerador, que não produz áudio isolado de
  palavra.
- HTTP 429 do Gemini agora encerra a execução imediatamente, mostra o tempo de
  espera enviado pela API e informa que o cache salvo pode ser retomado; não
  consome retentativas que não podem liberar a cota. O número informado é de
  tentativas Gemini nesta execução, não o total diário do projeto.

### Atualização de 5 de outubro de 2026 — somente áudio de frase no Anki

- Removido do modelo de nota Anki o campo de áudio isolado da palavra e sua
  referência no template. O modelo passou de 15 para 14 campos e recebeu novo
  identificador para distinguir o schema dos decks anteriores.
- O gerador e o modo de áudio a partir do cache agora sintetizam/incluem apenas
  o áudio da frase; deixaram de criar pastas novas de áudio de palavra.
- MP3s antigos na pasta local são preservados, mas não são anexados aos novos
  pacotes `.apkg` nem incluídos no ZIP final.

## Resumo executivo

- O TSV foi validado: contém 6.080 registros, nove colunas por linha e IDs
  sequenciais de 1 a 6.080.
- O cache é um objeto JSON válido e não deve ser apagado. Ele contém traduções
  completas para os registros 1 a 20 nos oito idiomas configurados, não para
  os 6.080 registros.
- O cache foi reparado e salvo com uma cópia de segurança em
  `cache_traducoes.json.bak`.
- A romanização árabe incorreta foi recalculada no cache.
- Após a escolha do padrão Hepburn com macrons e espaços por segmentação local,
  o gerador e as romanizações japonesas já existentes no cache também foram
  corrigidos.
- Não execute novamente todo o gerador para testar essa auditoria: ele pode
  chamar serviços externos de tradução e síntese de voz.

## Correções já aplicadas

### 1. Erro de sintaxe no gerador

Foi removida a atribuição duplicada que tornava inválida a definição de
`chave_palavra`. A compilação Python do gerador passou depois da correção.

### 2. Romanização árabe

- A análise de vogais longas passou a considerar os harakāt da letra atual e a
  vogalização da letra seguinte, em vez de confundir automaticamente و ou ي
  consonantais com vogais longas.
- A letra ة passou a ser tratada como `t` quando vocalizada e como `a` quando
  não vocalizada.
- A leitura da letra seguinte passou a consumir também os sinais diacríticos
  ligados a ela.
- O cache teve transliterações recalculadas com o motor corrigido. Por exemplo,
  a frase do registro 2 agora contém `ʿādatan` e `alqahwata`, em vez das formas
  defeituosas `ʿādaaan` e `alqahūaa`.

### 3. Chaves do cache

- As chaves de palavra passaram a usar a palavra inglesa em minúsculas.
- As chaves de transliteração da palavra foram padronizadas como
  `translit_palavra_{id}_{palavra}_{idioma}`, sem o prefixo duplicado
  `translit_palavra_palavra_`.
- O script de migração preserva chaves existentes quando possível e remove as
  chaves antigas redundantes.

### 4. Resposta incompleta da API

Um lote que omite traduções ou devolve um resultado inválido já não interrompe
imediatamente a passagem pelos lotes restantes. Os itens pendentes são
registrados em `falhas_traducao.txt`. A publicação continua protegida por uma
validação final: não se deve publicar um pacote como completo se o cache ainda
estiver incompleto.

### 5. Pastas e geração de áudio

- Foi adicionada a preparação explícita de `audios_poliglota` e de uma
  subpasta por idioma, usando o diretório do próprio script como referência.
- A gravação usa um arquivo temporário e só o publica depois de verificar que
  não está vazio.
- A geração de áudio tem limite de cinco tentativas e informa erro se todas
  falharem, em vez de repetir indefinidamente.
- A criação das pastas foi coberta por teste. Não foi feita uma geração
  completa de MP3 contra o serviço Edge TTS nesta verificação.

### 6. Romanização japonesa

Após confirmação do padrão Hepburn com macrons e espaços, o gerador passou a
usar SudachiPy e seu dicionário local para segmentar o texto japonês em
unidades morfológicas antes de romanizar.

- Os limites de palavras e partículas agora são apresentados com espaços.
- は, へ e を, quando classificados como partículas, são romanizados como
  `wa`, `e` e `o`.
- Vogais longas como `ようこそ` e `さいこう` são apresentadas com macron:
  `Yōkoso` e `saikō`.
- Pontuação japonesa `。` e `、` é convertida para `.` e `,`; as frases são
  iniciadas com maiúscula, sem capitalizar automaticamente após vírgulas.
- Auxiliares de conjugação são unidos ao verbo precedente; terminações
  auxiliares depois de nomes, como `です`, permanecem separadas.
- A leitura do dicionário é usada a partir do texto japonês. Nomes próprios
  estrangeiros romanizados foneticamente (por exemplo, `マーク` → `Māku`) ainda
  podem exigir um glossário editorial para recuperar a grafia original
  (`Mark`).

O padrão Hepburn é adequado para material didático geral, mas não é uma
certificação de tradução ou revisão humana. Um dicionário morfológico pode
errar leituras de nomes próprios, termos raros e contextos ambíguos; esses casos
devem ser revistos editorialmente antes de uma publicação comercial.

## Estado e uso do script de reparo

O arquivo `corrigir_cache_traducoes.py` já foi executado nesta pasta. Na primeira
execução, ele corrigiu 346 valores/chaves e recalculou 26 transliterações; na
execução de verificação seguinte, não encontrou alterações adicionais. Depois
da implementação japonesa, foi executado de novo: recalculou 40 romanizações
japonesas (frase e palavra focal dos 20 registros existentes). Um ajuste final
de capitalização atualizou outras 14 romanizações; a execução seguinte
confirmou zero alterações pendentes.

O script:

1. valida o TSV antes de migrar dados;
2. lê e preserva as traduções que já existem;
3. normaliza chaves legadas de palavra e transliteração;
4. recalcula romanizações locais, inclusive Hepburn japonês segmentado;
5. cria `cache_traducoes.json.bak` antes da primeira gravação;
6. grava o JSON por substituição atômica.

Ele **não** chama o Google/Gemini para traduzir os 6.060 registros ausentes, não
gera áudio e não faz análise linguística humana. Pode ser executado novamente:
é idempotente para os dados já corrigidos. Não preenche as traduções ausentes
nem gera áudio.

Comando opcional para executá-lo novamente no PowerShell, a partir da pasta do
projeto:

```powershell
.\.venv\Scripts\python.exe .\corrigir_cache_traducoes.py
```

## Exemplo da correção japonesa

Antes, o conversor percorria os kana e concatenava as sílabas, sem informação
suficiente para recuperar os limites lexicais. No registro 11, o cache continha:

- Japonês: `ようこそ！これは市内で最高の家です。`
- Romaji anterior: `youkoso！korehashinaidesaikounoiedesu。`
- Romaji depois da correção: `Yōkoso! Kore wa shinai de saikō no ie desu.`

As formas em cache devem ser tratadas como resultados mecânicos, não como uma
certificação de qualidade editorial. Este trabalho verificou estruturalmente
o TSV/cache e corrigiu defeitos reproduzíveis; não realizou revisão humana de
todas as traduções dos 20 registros.

## Verificações executadas

- `py_compile` passou para o gerador, o script de reparo e os testes.
- Os sete testes focados em romanização árabe, chaves, lotes incompletos e
  criação de pastas passaram; o teste japonês também verifica segmentação,
  partículas, macrons, pontuação e conjugação.
- O cache reparado foi carregado novamente: 20 registros estão completos em
  cada um dos oito idiomas; não restam chaves com prefixo
  `translit_palavra_palavra_`.
- A romanização japonesa dos 20 registros existentes foi executada novamente
  sem erros. O cache continua cobrindo apenas os IDs 1–20.
- Na suíte completa, 3 testes preexistentes falharam porque esperam o símbolo
  `cliente_xai`, que não existe no gerador atual configurado para Gemini. Esses
  testes não são evidência de falha nas correções acima.
