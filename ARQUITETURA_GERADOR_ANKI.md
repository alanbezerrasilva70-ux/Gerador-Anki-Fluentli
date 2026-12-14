# Arquitetura e avaliação profissional do gerador Fluentli

**Data da análise:** 3 de outubro de 2026  
**Escopo:** leitura estática de `gerador_muti.py`, `anki_principal_v2.tsv`,
`cache_traducoes.json`, `requirements.txt` e testes relacionados.

## Parecer direto

O gerador tem uma arquitetura funcional razoável para criar decks em lote:
valida a entrada, reutiliza cache, gera notas com `genanki`, inclui mídia e
interrompe a publicação quando o cache está incompleto. Há validação automática
de formato e algumas regras linguísticas específicas.

Isso **não equivale a garantia de qualidade comercial**. O código não avalia
semanticamente todas as traduções, não verifica se o kana corresponde
exatamente ao japonês, não tem revisão humana sistemática e usa romanizadores
locais com níveis diferentes de cobertura linguística. Os testes exercitam
casos selecionados; não são uma certificação de 6.080 frases por idioma.

**Recomendação:** não usar o Google Translate como motor de romanização. Usar
uma conversão local determinística, adequada a cada sistema de escrita, e usar
Gemini como gerador de tradução e leitura auxiliar (kana/harakāt), com esquema
validado. Para reduzir a carga de revisão humana, combinar validação automática,
glossário, detecção de casos ambíguos e amostragem editorial estratificada. O
Gemini pode produzir uma segunda opinião para os casos sinalizados, mas não deve
ser tratado como árbitro linguístico infalível.

## Contagem de idiomas

`IDIOMAS_CONFIG` contém **oito idiomas de destino**: árabe, mandarim, japonês,
russo, alemão, francês, espanhol e italiano. Inglês é a origem; português
brasileiro vem da coluna existente no TSV. Portanto, “nove idiomas” não é a
contagem atual de decks configurados no script.

Quatro destinos usam romanização de apoio ao estudante:

| Destino | Sistema no card | Implementação observada |
|---|---|---|
| Árabe | Romanização simples a partir da forma vocalizada | Regras locais; revisão da leitura com harakāt ainda necessária |
| Mandarim | Pinyin com tons em `romanizacao_*` | `pypinyin` em `Style.TONE` |
| Japonês | Romaji Hepburn em `romanizacao_*` | SudachiPy e regras locais |
| Russo | Leitura latina didática em `romanizacao_*` | Pacote `transliterate`; sem alegação de conformidade BGN/PCGN |

Francês, alemão, espanhol e italiano são escritos em alfabeto latino. Não
precisam de campo de romanização.

## Arquivos e responsabilidades

### Base de origem: `anki_principal_v2.tsv`

O leitor espera nove colunas separadas por tabulação. `validar_base_anki`
transforma cada linha em um registro com:

1. ID;
2. tema;
3. palavra foco em inglês;
4. tradução portuguesa da palavra foco;
5. frase em inglês;
6. tradução portuguesa da frase.

As colunas de áudio/IPA preexistentes do TSV são lidas estruturalmente, mas não
são usadas para os campos de áudio estrangeiro criados por este gerador. A
validação exige 6.080 linhas, IDs na ordem de 1 a 6.080, nove campos, tema
consistente em cada bloco de dez e frase inglesa não vazia.

### Cache: `cache_traducoes.json`

É um dicionário JSON persistente. As chaves incluem:

- `{id}_{frase inglesa}_{locale}`: tradução da frase;
- `palavra_{id}_{palavra inglesa em minúsculas}_{locale}`: tradução da palavra;
- `translit_{chave da tradução}`: transliteração formal quando aplicável;
- `romanizacao_{chave da tradução}`: romanização da frase ou da palavra;
- `vocalizada_...`: forma árabe com diacríticos;
- `leitura_kana_...`: leitura japonesa em kana.

Os códigos de cache podem ser locale-específicos, por exemplo `fr_FR`,
`es_ES` e `zh_CN`. Ao gravar, `salvar_cache` usa arquivo temporário,
`fsync` e substituição atômica; isso reduz a possibilidade de JSON truncado
se o processo for interrompido durante a gravação.

O cache visto nesta análise contém apenas os registros 1–20, embora a base
tenha 6.080. Estar sintaticamente válido não significa estar completo.

## Fluxo principal

### 1. Inicialização

No bloco `__main__`, o programa escolhe o TSV ao lado do script, define a
política de event loop do Windows e inicia `processar_banco_dados` com
`asyncio.run`.

O cliente de tradução usa a API Gemini por endpoint compatível com OpenAI,
modelo `gemini-2.5-flash`, e a chave `GEMINI_API_KEY`. O fallback para LM
Studio depende de configuração explícita. O import de `GoogleTranslator` e um
bloco de tradução alternativo estão dentro de código comentado/string
multilinha: **não são o caminho ativo de tradução do gerador**.

### 2. Validação da base

`validar_base_anki` recusa base com quantidade, ordem de IDs, número de
colunas ou tema incorretos. A leitura usa UTF-8. Os valores são convertidos em
registros nomeados, que são usados nos estágios seguintes.

### 3. Consulta e preenchimento do cache

`preencher_cache_com_lotes` agrupa dez registros de origem por lote. Para cada
registro, prepara somente os idiomas cujo cache não passa
`cache_idioma_completo`. Um lote de dez registros pode conter até 80 pares
registro/idioma (dez vezes oito destinos).

`traduzir_lote_com_ia` envia esses pares ao Gemini em um único prompt JSON.
Pede tradução de frase e palavra focal; para árabe também pede harakāt; para
japonês pede leitura em katakana; para os outros idiomas pede esses campos
auxiliares vazios. O modelo **não é solicitado a escrever o romaji, pinyin ou
transliteração latina final**: esses campos são calculados localmente.

As chamadas usam JSON mode e `temperature=0.0`. Isso ajuda a controlar o
formato e a variação, mas não prova que o texto esteja correto. As classes
Pydantic declaradas para respostas não são usadas como validação estruturada
na chamada HTTP atual; a validação posterior é feita com `json.loads` e
funções próprias.

`validar_resultado_traducao` confere presença e tipo dos seis campos, tradução
não vazia, marcador de falha, presença de harakāt em árabe, presença de kana
sem kanji na leitura japonesa e igualdade das letras base da forma árabe
vocalizada. São verificações úteis, mas predominantemente estruturais. Elas
não provam naturalidade, adequação pragmática, correção da palavra foco ou
fidelidade semântica.

`traduzir_lote_com_retentativas` tenta novamente até três vezes com pausas de
5 e 10 segundos em falhas recuperáveis. Respostas parciais ou inválidas são
registradas em `falhas_traducao.txt`; o processamento de lotes seguintes
continua. Ao final, a validação de completude impede a publicação dos decks
quando há chaves necessárias ausentes.

### 4. Produção de romanização

`gerar_transliteracao_tecnica` e `gerar_romanizacao` produzem campos distintos:

- **Mandarim:** `pypinyin` gera a romanização Hanyu Pinyin com marca de tom.
  `translit_*` fica vazio porque este modelo não define transliteração formal.
  Leituras de caracteres polifônicos e nomes próprios ainda merecem controle
  por glossário e casos de teste.
- **Japonês:** SudachiPy segmenta o texto japonês e fornece leituras de
  dicionário; regras convertem kana a Hepburn com macrons, tratam partículas
  comuns (`は` → `wa`, `へ` → `e`, `を` → `o`) e pontuação. A leitura
  `leitura_kana` solicitada ao Gemini não é usada para determinar a
  romanização dos tokens: a função usa a leitura do próprio SudachiPy. O campo
  kana continua disponível como leitura auxiliar. `translit_*` fica vazio.
- **Árabe:** `translit_*` usa a tabela local DIN 31635 implementada no projeto.
  `romanizacao_*` deriva da forma vocalizada e simplifica diacríticos e
  convenções acadêmicas para facilitar a leitura de estudantes. A conversão é
  baseada em regras locais, não em CAMeL Tools, e continua dependente da
  qualidade da vocalização/harakāt de origem.
- **Russo:** `translit_*` usa a tabela ISO 9:1995; `romanizacao_*` usa o pacote
  `transliterate`. Este último não é anunciado como implementação certificada
  de BGN/PCGN e não resolve sozinho o acento lexical.

No japonês, a segmentação cria espaços entre tokens morfológicos — não
necessariamente entre cada palavra percebida por todos os falantes. Compostos,
nomes, auxiliares e tokenização dependem do dicionário e da análise contextual.
Um resultado correto em alguns testes não prova que todos os nomes e frases
estejam corretos.

### 5. Áudios

`preparar_pastas_audio` cria `audios_poliglota/{idioma}` para as frases. O
gerador produz somente o áudio da frase, inclusive ao montar Anki a partir do
cache quando o MP3 estiver ausente ou vazio. Não há áudio isolado da palavra.
O tempo limite cresce com o tamanho do texto e tem limite máximo para frases
longas.
`gerar_audio_com_insistencia` chama Edge TTS, salva primeiro em arquivo
temporário e só substitui o MP3 final se o temporário existir e não estiver
vazio. Faz até cinco tentativas; o tempo limite aumenta com o comprimento do
texto e é limitado a 180 segundos.

O processamento de cards aguarda cada áudio no loop principal; apesar de a
função ser assíncrona, os áudios são gerados sequencialmente e não em um pool
concorrente. Com áudio de frase para 6.080 linhas por oito idiomas, isso pode
representar até 48.640 arquivos se nenhum arquivo válido já existir. A
viabilidade, cota e tempo total precisam ser medidos antes de uma execução de
produção.

### 6. Montagem dos decks e relação com o Anki

`genanki.Model` define 14 campos. O card exibe a romanização e o áudio da frase;
os campos antigos de transliteração técnica continuam no modelo por
compatibilidade, mas não são apresentados ao estudante. O identificador do
modelo foi incrementado para que os pacotes novos usem o schema sem o campo de
áudio isolado da palavra, sem conflitar com a versão anterior.
`genanki.Note` recebe
um registro para cada idioma, e `genanki.Deck` agrupa as notas. O MP3 é
referenciado por `[sound:nome.mp3]` e incluído como mídia do pacote.
`genanki.Package.write_to_file` gera um arquivo `.apkg` por idioma. O ZIP final
reúne pacotes, arquivos de áudio e cache.

**Não há comunicação direta com um aplicativo Anki aberto nem acesso à
coleção local via AnkiConnect.** O produto da integração é um pacote `.apkg`
que o usuário importa manualmente no Anki.

O ID do deck atualmente usa `hash(f"Fluentli_Exp_{lang}")`. O hash padrão do
Python é aleatorizado entre processos em muitas instalações, então o ID pode
mudar entre execuções. Para atualizar decks existentes de forma previsível,
deve-se usar um ID estável e persistente por idioma, não o `hash()` embutido.
O modelo tem um ID numérico fixo.

### 7. Proteções de publicação

Antes de concluir a execução, o caminho ativo verifica o cache completo e
compara a quantidade de notas por deck com os 6.080 registros. Se estiver
incompleto, interrompe antes de empacotar o ZIP final. Há também o modo
`APENAS_GERAR_ANKI`, que exige cache completo e não gera áudio novo.

Há uma divergência no controle de tempo: `tempo_limite` está definido como
`500.0 * 3600` segundos (500 horas), enquanto o comentário fala em 5,5 horas.
Esse limite não corresponde ao comentário e deve ser corrigido antes de
depender dele em CI.

## Google Translate, Gemini ou motor local?

### Tradução

Google Translate e Gemini são motores de **tradução**, não validadores
independentes. Ambos podem produzir uma boa tradução e ambos podem errar
contexto, registro, palavra foco ou variantes regionais. A comparação entre
dois motores pode ajudar a priorizar divergências para revisão, mas não
transforma automaticamente a resposta coincidente em verdade.

Para esta arquitetura, manter Gemini como gerador estruturado é uma opção
razoável, se:

1. o custo, limite e termos de uso estiverem aprovados para o produto;
2. as respostas forem versionadas/cacheadas e reproduzíveis;
3. houver validações por idioma e testes com exemplos difíceis;
4. houver uma amostra editorial representativa por idioma e tema;
5. as divergências e casos de baixa confiança forem encaminhados para revisão.

Google Translate pode ser usado como segunda tradução de comparação/baseline
ou numa avaliação offline controlada. Não recomendo mudar para ele esperando
que resolva romanização, kana/harakāt ou qualidade editorial.

### Romanização e transliteração

**Não enviar a tradução inglesa/japonesa ao Google Translate para obter a
romanização final.** O trabalho correto é converter a escrita japonesa já
traduzida, com seu kana/leitura, usando um padrão declarado. Para japonês,
Hepburn com macrons e segmentação morfológica é uma escolha defensável para
aprendizagem geral. O tokenizador local é mais consistente que pedir ao LLM
para inventar espaços e grafia latina a cada chamada.

Para os outros scripts, manter motores determinísticos específicos (Pinyin
com tons, regras árabes e transliteração cirílica) como base. Gemini pode
fornecer leituras auxiliares ou apontar candidatos a erro, mas seus resultados
não devem substituir silenciosamente os conversores sem validação e testes de
consistência.

### Controle de qualidade viável para dezenas de milhares de campos

Não é necessário fazer leitura editorial linha a linha de todos os campos
antes de conseguir um nível de controle útil. Recomenda-se:

1. **Testes automáticos de integridade:** campos, IDs, scripts, cobertura de
   kana/harakāt, pontuação, espaços, campos vazios e alinhamento frase/palavra.
2. **Glossários por idioma:** nomes próprios, nomes de lugares, termos
   recorrentes, variantes preferidas e romanizações convencionadas.
3. **Casos de risco:** sinalizar nomes próprios, palavras ambíguas, kana e
   leitura do tokenizador divergentes, leituras sem suporte, caracteres
   polifônicos, árabe sem sinais suficientes e russo sem informação de acento.
4. **Amostragem estratificada:** revisar amostras por idioma, tema, lote e tipo
   de frase, além de revisar todos os casos sinalizados. A amostra estima
   qualidade; não garante cada item individual.
5. **Comparação de motores como triagem:** usar divergências entre Gemini e um
   tradutor de referência para ordenar itens a revisar, não para fazer
   votação cega.
6. **Registro de versão:** salvar modelo, prompt, versão do código, versão do
   tokenizador/dicionário e data junto a cada lote ou numa tabela de proveniência.
7. **Lançamento controlado:** começar com um subconjunto, medir erros por
   categoria, corrigir o pipeline e só então ampliar.

## Riscos técnicos observados que merecem prioridade

| Prioridade | Observação no código | Efeito possível |
|---|---|---|
| Alta | Romanização árabe é um conjunto de regras locais, não um analisador completo | Formas ambíguas ou regras de pronúncia podem ser romanizadas incorretamente |
| Alta | Deck ID deriva de `hash()` do Python | IDs instáveis podem prejudicar atualizações/reimportações consistentes |
| Alta | Lote parcial é logado, mas não há retry automático individual dos faltantes | A execução percorre os lotes, mas o cache final incompleto bloqueia a publicação |
| Média | A leitura kana do Gemini não é comparada com a leitura do SudachiPy usada na romanização | Kana e romaji podem estar corretos isoladamente, mas discordar entre si |
| Média | O comentário de tempo diz 5,5 horas, mas o valor equivale a 500 horas | Proteção de duração não funciona conforme documentado |
| Média | Texto do card rotula romanizações como “NÃO REVISADA” | A interface reconhece que o conteúdo ainda não tem aprovação editorial |
| Média | Erros/avisos de fallback ainda mencionam provedores antigos em alguns trechos | Diagnóstico operacional confuso; não muda o provedor efetivo |
| Média | Síntese de até 48.640 áudios é sequencial | Execução pode demorar muito e encontrar limites de serviço |

## Estado da validação

O estado verificado nesta sessão inclui:

- arquivo Python compilável e sem diagnósticos reportados pelo editor;
- testes direcionados para Hepburn, Pinyin, árabe, chaves, pastas e lote
  parcial;
- teste do registro japonês 11 produzindo
  `Yōkoso! Kore wa shinai de saikō no ie desu.`;
- cache anteriormente corrigido cobrindo 20 registros, não toda a base.

Essas verificações provam o comportamento dos exemplos e regras testados.
**Não provam que as 6.080 traduções por destino nem todas as romanizações
futuras estejam corretas.** Uma revisão profissional de qualidade é um
processo mensurável de risco, validação e amostragem; não uma promessa de
perfeição baseada apenas no nome do modelo ou do tradutor.

---

## Atualização de Pipeline (`14/12/2026` — R2 + SQLite Normalizado + Colab Chatterbox)

- [`upload_r2.py`](upload_r2.py): Sincroniza áudios validados para o bucket Cloudflare R2 `fluentli-media-vault` com concorrência configurável (`--workers`) e verificação por tamanho/`ETag`.
- [`compilar_sqlite_voklara.py`](compilar_sqlite_voklara.py): Compila `anki_principal_v2.tsv` + `cache_traducoes.json` + MP3s locais diretamente em `../assets/voklara_content.sqlite` (`~4,77 MB`, `608` blocos, `8.160` cards normalizados sem HTML legado do Anki).
- [`colab_teste_chatterbox_9_idiomas.ipynb`](colab_teste_chatterbox_9_idiomas.ipynb): Notebook pronto para Google Colab Free (`GPU T4`) testar a geração de 5 frases × 9 idiomas (`45` MP3s) com **Chatterbox Multilingual (`MIT`)** usando árabe vocalizado com *harakāt*.
