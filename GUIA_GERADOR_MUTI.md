# Guia didatico: `gerador_muti.py`

Este documento explica o fluxo do gerador, as regras principais, a relacao
com a base TSV, o cache, as bibliotecas usadas e a mensagem de indisponibilidade
do Gemini. O objetivo e ajudar no estudo sem alterar o script que produz os
pacotes.

Para estudar especificamente como implementar romanizacao e transliteracao
sem depender de IA generativa, consulte tambem
[LOGICA_ROMANIZACAO_SEM_IA.md](./LOGICA_ROMANIZACAO_SEM_IA.md).

## 1. O erro 503 seguido de pausa por cota

O erro `503 UNAVAILABLE` e uma resposta do servidor Gemini: o modelo estava
temporariamente sob alta demanda. Nao e, por si so, uma indicacao de que o
cache ou o TSV estejam corrompidos.

O gerador envia a chamada pelo SDK `openai`, usando o endpoint compativel com
OpenAI do Google Gemini e o modelo `gemini-2.5-flash`. Em caso de erro que nao
seja reconhecido como permanente ou como limite (`429`), a chamada propaga a
excecao. A rotina de retry de lote tenta novamente, esperando 5 segundos e
depois 10 segundos. Essas pausas curtas podem nao bastar durante uma onda de
indisponibilidade `503`.

Na execucao relatada, uma chamada posterior devolveu `429` e informou que a
cota/limite so seria liberada em aproximadamente 5h31. O codigo trata `429`
como `ErroCotaProvedor`, uma falha que nao deve ser repetida imediatamente.
Essa excecao atravessa as rotinas de retry e e tratada no ponto de entrada:
o programa informa `[PAUSADO]`, preserva o cache salvo e termina com codigo
de saida 2. Portanto:

- `503`: indisponibilidade temporaria do servico; o gerador tenta novamente
  com pausas curtas.
- `429`: limite/cota reportado pelo Google; o gerador para e recomenda tentar
  novamente apos o tempo indicado pelo provedor.
- A mensagem `apos 2 chamadas tentadas` e o contador de chamadas Gemini na
  execucao, nao a quantidade de registros que faltam.
- Ao executar novamente depois da liberacao, o script recarrega o cache e
  pula os idiomas/registros que ja estao completos. As respostas de lotes
  anteriores sao salvas; a chamada que falhou antes de retornar um resultado
  nao pode completar o lote em andamento.

O codigo atualmente nao usa o tempo de espera de 5h31 para dormir e retomar
sozinho. Ele encerra de forma segura para evitar chamadas repetidas durante a
janela indicada pelo Google. Para retomar, execute o mesmo comando novamente
depois do periodo informado.

## 2. Papel do arquivo TSV

O script abre `anki_principal_v2.tsv` em UTF-8 e passa suas linhas para
`validar_base_anki`. A base e a fonte dos dados de cada cartao: identificador,
tema, palavra em ingles, palavra em portugues, frase em ingles e frase em
portugues, alem de outras colunas que sao validadas pela estrutura do TSV.

O parser aceita tabuladores (TSV) ou ponto e virgula, exige nove colunas,
confere que os IDs sao numericos e sequenciais, rejeita tema/frase invalidos
e verifica que cada grupo de dez registros usa o mesmo tema. A constante
`TOTAL_REGISTROS` esta definida como 6.080; por isso a validacao espera 6.080
linhas de dados, sem cabecalho. O arquivo anexado aparece com 6.081 linhas no
editor; confirme se ha uma linha adicional (por exemplo, cabecalho ou linha
vazia), pois qualquer linha extra pode fazer a validacao falhar.

O TSV nao contem as traducoes dos oito idiomas de destino. Ele fornece os
textos ingleses/portugueses e os IDs que o programa usa para montar as chaves
de cache e, quando necessario, pedir as traducoes ao Gemini. O gerador usa o
cache para montar os decks de arabe, mandarim, japones, russo, alemao,
frances, espanhol e italiano.

## 3. Fluxo geral do programa

1. Carrega variaveis de ambiente do `.env`, configura o cliente Gemini e le
   configuracoes de execucao.
2. Le e valida o TSV.
3. Carrega `cache_traducoes.json`, ou comeca com um objeto vazio se ele nao
   existir, e le `falhas_traducao.txt` para priorizar pares registro/idioma
   que ainda precisam ser regenerados.
4. No modo normal, tenta primeiro os pares pendentes do log, depois percorre
   os demais registros em lotes. Para cada par registro/
   idioma, verifica se traducao, campos auxiliares necessarios e leitura
   fonetica podem ser produzidos.
5. Solicita ao Gemini apenas as entradas incompletas. As respostas sao
   validadas antes de serem aceitas e o cache e salvo em arquivo temporario,
   substituindo o original atomicamente.
6. Revisa com IA as traducoes cujo conteudo mudou desde a ultima revisao
   registrada no cache. Na primeira execucao com essa etapa habilitada, isso
   pode gerar muitas chamadas ao Gemini. `REVISAR_TRADUCOES_IA=false` desativa
   a revisao; por padrao, ela esta habilitada. A revisao automatica pode
   encontrar e corrigir problemas, mas nao garante traducoes perfeitas.
7. Recalcula transliteracao/romanizacao de frases e palavras em arabe, chines,
   japones e russo; depois compara os campos salvos com os valores esperados.
   Gera audios e cria notas/decks Anki.
8. Antes de publicar os pacotes, verifica se o cache e os decks estao
   completos e se os campos foneticos estao atualizados. Se houver pendencias,
   interrompe a publicacao.
9. No fim, cria pacotes `.apkg` e um ZIP com decks, audios e cache.

`APENAS_GERAR_ANKI` controla o fluxo de traducao versus montagem a partir do
cache. No modo somente Anki, o programa exige que o cache ja esteja completo;
ele nao consulta a API para preencher o que falta. Como a revisao linguistica
por IA vem habilitada por padrao, esse modo ainda pode consultar o Gemini para
revisar traducoes; defina `REVISAR_TRADUCOES_IA=false` para desativar essa
etapa e usar somente o cache.

## 4. Regras de dados e chaves do cache

Cada traducao de frase e palavra e indexada por ID, texto ingles e codigo do
idioma. Codigos regionais usam chaves como `zh_CN`, `fr_FR` e `es_ES`. O campo
de palavra e normalizado para minusculas ao construir sua chave.

Campos auxiliares importantes:

- `vocalizada_...`: forma arabe com sinais vocálicos (harakat).
- `leitura_kana_...`: leitura japonesa em kana, usada para chegar ao romaji.
- `translit_...`: transliteracao tecnica nos idiomas que possuem motor
  implementado.
- `romanizacao_...`: forma de leitura simplificada para o estudante.

Os campos foneticos vazios para alemao, frances, espanhol e italiano sao
esperados: o programa nao oferece romanizacao para esses alfabetos latinos.
Para chines, o campo tecnico `translit_` pode ficar vazio enquanto
`romanizacao_` contem pinyin; isso e o comportamento previsto pelo codigo.
Arabe e japones precisam de seus campos auxiliares para gerar corretamente a
forma romanizada. Russo tem transliteracao/romanizacao geradas por biblioteca.

`falhas_traducao.txt` e um log append-only: o gerador acrescenta linhas quando
um lote ainda tem itens ausentes ou invalidos depois das tentativas. Na
execucao normal, IDs/idiomas do log sao priorizados e, se ainda incompletos,
forcam a regeneracao da frase e da palavra em vez de preservar o texto antigo.
O estado atual do cache e comparado com o TSV; itens ja completos nao sao
traduzidos de novo apenas por continuarem no log. O log nao e limpo
automaticamente. No modo somente Anki, o gerador nao consulta a API e falha
explicitamente se o cache continuar incompleto.

## 5. Bibliotecas e imports

### Biblioteca padrao do Python

- `time`: pausas entre tentativas, medicao de duracao e controle do tempo.
- `random`: usado no codigo legado de audio/traducao; pode nao participar do
  fluxo ativo atual.
- `os`: caminhos, variaveis de ambiente, diretorios, arquivos e substituicao
  atomica.
- `re`: validacao e transformacao de texto, idiomas, erros e pontuacao.
- `json`: leitura e escrita do cache e das respostas da API.
- `argparse`: argumentos de linha de comando, como o modo de gerar audios do
  cache e o limite de registros.
- `asyncio`: execucao de geracao de audio assincrona e politica de eventos no
  Windows.
- `shutil`: operacoes de arquivo, incluindo copias de backup.
- `zipfile`: criacao do pacote ZIP final.
- `unicodedata`: normalizacao Unicode e identificacao de pontuacao/caracteres.

### Dependencias externas usadas no codigo

- `genanki` (`genanki`): cria modelos, notas, decks Anki e arquivos `.apkg`.
- `edge_tts` (`edge-tts`): gera audio de fala com as vozes neurais indicadas
  por idioma.
- `openai` (`openai`): cliente HTTP/SDK de chat usado com o endpoint
  compativel do Gemini; o nome do SDK nao significa que o modelo seja da
  OpenAI. Tambem e usado para o fallback opt-in do LM Studio.
- `pydantic` (`pydantic`): define modelos de dados tipados para respostas
  estruturadas. As classes declaradas servem como esquemas, embora o fluxo de
  lote tambem faca validacao manual de JSON.
- `dotenv` (`python-dotenv`): carrega variaveis locais do arquivo `.env`,
  incluindo a chave da API, sem coloca-la no codigo-fonte.
- `transliterate` (`transliterate`): translitera texto russo para caracteres
  latinos.
- `pypinyin` (`pypinyin`): gera pinyin com tons a partir dos caracteres
  chineses.
- `sudachipy` (`SudachiPy`) e o dicionario `SudachiDict-core`: tokenizam
  japones e fornecem leituras para produzir romaji.
- `deep_translator` (`deep-translator`): a classe `GoogleTranslator` aparece
  importada, mas o trecho que a utilizaria esta desativado/comentado. O fluxo
  ativo mostrado usa Gemini, nao esse tradutor.

O `requirements.txt` inspecionado declara `google-genai`, mas nao lista
`openai` nem `python-dotenv`, apesar de o arquivo importar `openai` e
`dotenv`. O codigo ativo configura o Gemini via API compativel com OpenAI.
Instalar `google-genai` nao garante, por si so, que os modulos `openai` e
`dotenv` estejam disponiveis; `dotenv` e o nome do modulo e
`python-dotenv` e o nome da distribuicao. Se eles nao vierem de outra
dependencia/ambiente, executar o script pode falhar no import.

## 6. Principais funcoes e conceitos de Python

- `normalizar_codigo_idioma`: converte codigos recebidos da API para as
  chaves canonicas usadas pelo gerador.
- `limpar_texto` e funcoes de variantes regionais: normalizam espacos e
  aplicam substituicoes pontuais para frances da Franca e espanhol da Espanha.
- `validar_base_anki`: transforma as linhas TSV em registros Python e rejeita
  estruturas inconsistentes antes de qualquer geracao.
- `carregar_cache`, `salvar_cache` e `valor_cache_traducao_valido`: isolam a
  leitura, validacao basica e gravacao segura do JSON.
- `cache_idioma_completo`: determina se um registro/idioma pode ser pulado
  sem nova traducao.
- `traduzir_lote_com_ia`: prepara o prompt, envia um lote, interpreta o JSON
  recebido e valida sua estrutura.
- `traduzir_lote_com_retentativas`: repete falhas temporarias com pausas
  curtas; erros permanentes/cota nao devem ser repetidos cegamente.
- `aplicar_traducoes_lote`: vincula cada resposta ao ID/idioma solicitado,
  valida textos/leitura, preserva traducoes existentes e atualiza o cache
  apenas quando os dados sao aceitaveis.
- `preencher_cache_com_lotes`: encontra entradas incompletas, envia lotes,
  tenta novamente respostas pendentes e registra as falhas remanescentes.
- `_validar_vocalizacao_arabe`, `_romanizar_arabe_vocalizado` e motores
  relacionados: garantem que a leitura arabe mantenha as letras da traducao
  e produzem transliteracao/romanizacao.
- `_romanizar_japones` e `_romanizar_kana_japones`: usam Sudachi e a leitura
  em kana para produzir romaji.
- `gerar_transliteracao_tecnica`, `gerar_romanizacao` e
  `gerar_campos_foneticos`: selecionam os motores por idioma e devolvem os
  campos foneticos correspondentes.
- `reparar_romanizacao_cache`: recalcula romanizacao para traducoes existentes
  que tenham os dados auxiliares necessarios.
- `validar_cache_completo`: impede a montagem/publicacao quando faltam
  campos obrigatorios.
- `gerar_audio_com_insistencia`: tenta criar um MP3 valido, verifica arquivo
  nao vazio e aplica timeout.
- `gerar_audios_frases_do_cache`: modo auxiliar para criar audios das frases
  ja traduzidas, sem traduzir nem montar decks.
- `processar_banco_dados`: orquestra TSV, cache, traducoes, audios, notas,
  decks e ZIP.
- `if __name__ == "__main__"`: executa o fluxo de linha de comando apenas
  quando o arquivo e iniciado diretamente, e trata o erro de cota de forma
  visivel.

### Conceitos para estudar nos trechos

- **Dicionario (`dict`)**: guarda configuracoes por idioma e valores do cache.
- **Lista (`list`)**: representa registros, campos TSV, respostas e notas.
- **Tupla (`tuple`)**: agrupa valores imutaveis, por exemplo o par de campos
  foneticos.
- **Conjunto (`set`)**: compara respostas recebidas com entradas solicitadas,
  detectando o que falta.
- **Excecoes (`try` / `except` / `raise`)**: distinguem falhas corrigiveis,
  erros de validacao e limites de provedor.
- **Funcoes assincronas (`async def` / `await`)**: permitem executar operacoes
  de audio sem bloquear o event loop.
- **F-string**: monta chaves, prompts, mensagens e nomes de arquivos.
- **Substituicao atomica**: grava primeiro um arquivo temporario e depois o
  move para o nome final, reduzindo o risco de corromper o cache durante uma
  interrupcao.

## 7. Observacoes para leitura e manutencao

- O gerador nao deve ser executado apenas para testar com a chave real sem
  entender que o modo normal pode consumir cota da API.
- A chave deve ficar no `.env` e nunca ser registrada no relatorio, no cache
  ou em commits.
- O `503` pode justificar pausas maiores com backoff exponencial, mas o `429`
  que informa uma janela de horas deve continuar interrompendo chamadas ate
  a cota liberar.
- Comentarios antigos citam Groq ou xAI em pontos cujo cliente ativo e Gemini;
  considere isso texto legado possivelmente desatualizado, nao configuracao
  efetiva do provedor.
- A geracao de romanizacao depende dos motores locais; a API nao escreve
  diretamente esses campos foneticos, exceto os dados auxiliares de vocalizacao
  arabe e leitura kana japonesa.

## 8. Como seguir o programa de cima para baixo

Leia o arquivo como uma cadeia de etapas, e nao como uma unica funcao enorme:

```text
imports e configuracoes
        ↓
modelo do card e idiomas suportados
        ↓
funcoes de limpeza e conversao fonetica
        ↓
validadores e funcoes de API
        ↓
funcoes de cache e leitura do TSV
        ↓
funcoes de audio
        ↓
processar_banco_dados (coordenador)
        ↓
if __name__ == "__main__" (inicializador)
```

Uma definicao `def nome(...):` ensina ao Python como executar uma tarefa, mas
nao a executa naquele instante. A funcao so roda quando outra parte do programa
a chama. As excecoes sao instrucoes no nivel superior, como imports, constantes
e a criacao do modelo Anki: essas sao avaliadas quando o arquivo e importado.

## 9. Imports e variaveis: o que cada grupo prepara

No topo do script, cada instrucao `import` torna um modulo disponivel. Por
exemplo, `import json` permite chamar `json.load` e `json.dump`; `from X
import Y` importa um nome especifico, como `OpenAI` ou `lazy_pinyin`.

O arquivo importa `time` e `random` duas vezes. Isso nao cria duas copias
diferentes: o segundo import nao muda o resultado; e apenas redundancia.
`GoogleTranslator` tambem esta importado, mas o trecho que usaria esse tradutor
esta dentro de codigo comentado/string e nao e o caminho de traducao ativo.

`load_dotenv()` le variaveis locais do `.env` e as disponibiliza pelo ambiente.
`os.getenv("GEMINI_API_KEY")` busca a chave sem escrever o segredo no codigo.
`OpenAI(..., base_url=...)` cria o cliente usado para falar com o endpoint
compativel com OpenAI do Gemini. O nome da classe vem do SDK escolhido; o
provedor e o Gemini por causa do `base_url` e do `modelo_ia`.

`LM_STUDIO_FALLBACK` e uma opcao desligada por padrao. A expressao
`.strip().casefold()` remove espacos e ignora diferencas entre maiusculas e
minusculas para aceitar valores como `true` ou `YES`. So quando a variavel de
ambiente e explicitamente verdadeira o codigo cria um cliente local LM Studio.
Apesar de algumas mensagens antigas mencionarem Groq/xAI, o cliente ativo
principal neste arquivo e o Gemini; mensagens legadas nao alteram o provedor.

`BaseModel` e importado do Pydantic para definir formatos estruturados. As
classes `TraducaoCompleta`, `ItemTraducaoLote` e `RespostaTraducaoLote`
descrevem os campos esperados, mas o fluxo atual tambem valida respostas
manualmente. Sao como modelos/documentacao de tipos; a presenca delas nao
significa que cada JSON recebido esteja automaticamente convertido nelas.

`BATCH_SIZE = 10` significa que o codigo monta ate dez registros TSV de cada
vez. Cada um pode gerar uma entrada por idioma, portanto um lote de dez
registros pode representar ate 80 traducoes. `MAX_TENTATIVAS_CORRECAO_LOTE = 3`
e o numero de rodadas para respostas ausentes/invalidas de um lote. Isso e
diferente do retry de falhas de comunicacao do lote, que tambem tem seu proprio
limite.

## 10. Idiomas e modelo do Anki

`IDIOMAS_CONFIG` e um dicionario: cada chave (`ar`, `zh`, `ja`, etc.) aponta
para outro dicionario com nome, codigo do idioma, instrucoes de variante,
codigo do cache e voz TTS. Em `zh`, `fr` e `es`, `cache_key` e diferente ou
mais especifico que a chave curta. Essa configuracao e reutilizada para pedir
traducao, escolher voz, montar nome de pasta e gerar chaves JSON.

`normalizar_codigo_idioma` recebe o codigo que veio no JSON da API. Primeiro
garante que seja texto; depois tenta a chave curta e por fim compara codigos
normalizados como `zh-CN`/`zh_CN` com os codigos configurados. Se nao achar,
gera `ValueError` em vez de aceitar silenciosamente um idioma desconhecido.

`genanki.Model(...)` descreve o formato de uma nota Anki:

- `fields` define a ordem e os nomes dos campos.
- `templates` define o HTML/CSS da frente (`qfmt`) e do verso (`afmt`).
- `{{Romanizacao}}` e uma substituicao do template Anki, nao sintaxe Python.
- `{{#Romanizacao}} ... {{/Romanizacao}}` e uma secao condicional: o bloco
  so aparece quando o campo tem conteudo.
- `{{FrontSide}}` reaproveita a frente no verso.

No trecho atual, a nota preenche os campos de transliteracao tecnica com
strings vazias e os campos de romanizacao com os resultados calculados. O
template visivel mostra explicitamente a romanizacao, nao os campos tecnicos.
Assim, um campo `translit_` presente no cache nao significa necessariamente
que sera mostrado no card atual.

## 11. Limpeza, variantes e parsing da base

`limpar_texto(texto)` retorna vazio se receber texto falso/vazio; remove
algumas aspas tipograficas e troca sequencias de espacos/quebras por um unico
espaco. `re.sub(r'\s+', ' ', ...)` significa: encontre um ou mais caracteres
de espaco e substitua por um espaco.

`_substituir_forma(texto, origem, destino)` cria um padrao regex com limites de
palavra para nao trocar a sequencia dentro de uma palavra maior. A funcao
interna `substituir` preserva a capitalizacao inicial ou total do termo
original.

`aplicar_variante_regional` recebe uma traducao e seu texto original em ingles.
Ela aplica apenas substituicoes explicitamente listadas para frances e
espanhol. A frase original decide casos contextuais como juice → zumo, car →
coche e parking → aparcamiento. Nao e um tradutor geral nem um dicionario
linguistico completo; sao regras pontuais e, por isso, devem ser revisadas
quando a lista de vocabulario crescer.

`limpar_palavra_unica` atualmente faz apenas uma verificacao de vazio e
`strip()`. Apesar de seu comentario descrever uma limpeza mais ampla, o corpo
nao remove alternativas nem traduz palavras.

`normalizar_variantes_genero` so altera casos muito especificos: duas palavras
em espanhol/italiano com a mesma raiz e terminações a/o, ou um par frances
com uma forma terminada em e. Retorna as formas separadas por `/`. A funcao
nao tenta adivinhar genero em frases ou expressoes maiores.

`normalizar_cache_variantes_genero` percorre valores cujas chaves comecam em
`palavra_`, calcula uma forma normalizada e conta quantos valores mudaram. O
argumento `registros` existe, mas nao e usado pelo corpo atual.

`normalizar_cache_variantes_regionais` cria uma tabela ID → frase inglesa;
procura o sufixo de idioma no fim de cada chave; decide se o valor e espanhol
ou frances; aplica a regra regional e, para chaves de palavra, tenta separar
as variantes de genero. O retorno e a quantidade de campos modificados.

`extrair_partes_linha` tira terminadores de linha e divide primeiro por tab,
que e o separador normal de TSV. Se nao houver tab, tenta ponto e virgula;
caso contrario considera a linha inteira como uma coluna.

`validar_base_anki` e a ponte principal entre o TSV e o resto do programa:

1. Verifica que a quantidade de linhas e exatamente `TOTAL_REGISTROS`.
2. Usa `extrair_partes_linha` e exige nove colunas, com ID numerico.
3. Exige que o ID da linha 1 seja 1, da linha 2 seja 2 e assim por diante.
4. Exige tema preenchido e consistente em cada bloco de dez.
5. Valida a frase inglesa.
6. Converte cada linha em um dicionario com nomes claros (`ID`, `Tema`,
   `Palavra_EN`, `Palavra_PT`, `Frase_EN`, `Frase_PT`).

O codigo usa indices Python iniciados em zero: `partes[0]` e a primeira
coluna, `partes[4]` a quinta e `partes[6]` a setima. A funcao nao importa
diretamente as colunas de audio/IPA como conteudo de traducao; essas colunas
nao entram no dicionario final de registros.

Uma linha de fim de arquivo terminada por newline normalmente nao cria uma
linha vazia extra em `readlines()`. Ainda assim, a contagem declarada pelo
editor deve ser comparada com o que `validar_base_anki` efetivamente aceita:
6.081 linhas no arquivo e um indicio para conferir, mas o teste decisivo e
quantas linhas `readlines()` entrega e se a validacao passa.

### Exemplo: uma linha do TSV vira chaves do cache

Para a primeira linha mostrada no arquivo:

```text
ID=1
Palavra_EN=hello
Frase_EN=Hello, Mark! I didn't expect to see you here.
```

O gerador monta, por exemplo, para arabe:

```text
1_Hello, Mark! I didn't expect to see you here._ar
palavra_1_hello_ar
romanizacao_1_Hello, Mark! I didn't expect to see you here._ar
romanizacao_palavra_1_hello_ar
vocalizada_1_Hello, Mark! I didn't expect to see you here._ar
vocalizada_palavra_1_hello_ar
```

O ID evita misturar registros repetidos; a frase/palavra inglesas identificam
o conteudo; o sufixo identifica o idioma. Para mandarim, a chave usa
`zh_CN`; para frances, `fr_FR`; para espanhol, `es_ES`. O TSV nao e consultado
por uma busca textual arbitraria: ele e lido em ordem, convertido em
dicionarios e seus campos sao usados para construir essas chaves exatas.

Depois que a traducao, a vocalizacao e a romanizacao estao prontas, o codigo
usa os mesmos dados para preencher a nota Anki: numero e tema do TSV, frase e
palavra inglesas, traducao alvo do cache, romanizacao calculada, audio e
frase/palavra em portugues. Assim, o TSV fornece a estrutura/conteudo de
origem; o cache acrescenta as traducoes por idioma; os motores locais
acrescentam as leituras foneticas; `genanki` transforma o conjunto em cards.

## 12. A logica de transliteracao e romanizacao

### Diferenca entre os nomes

Neste projeto, **transliteracao tecnica** tenta representar caracteres do
idioma fonte usando convencoes de letras latinas especificas. **Romanizacao**
e o campo voltado a ajudar o estudante a ler/pronunciar. O script implementa
essas convencoes em tabelas e funcoes; nao chama um unico servico universal.

| Idioma | Fonte usada | Campo `translit_` | Campo `romanizacao_` |
|---|---|---|---|
| Arabe | texto arabe + vocalizacao do cache | Tabela interna chamada DIN 31635 | conversor ALA-LC/ONU interno, depois simplificado |
| Mandarim | caracteres chineses | fica vazio no motor tecnico atual | `pypinyin` com tons |
| Japones | texto traduzido + leitura kana | fica vazio no motor tecnico atual | SudachiPy + tabela interna kana → romaji |
| Russo | cirilico | tabela interna `_RU_ISO9` | pacote `transliterate` |
| Alemao, frances, espanhol, italiano | alfabeto latino | vazio | vazio |

O nome dado a uma tabela no codigo nao e certificacao externa de que toda a
norma foi implementada sem excecao. Por exemplo, `_RU_ISO9` e uma tabela
definida manualmente no projeto e deve ser tratada como o mapeamento adotado
pelo script, nao como validacao academica independente.

### Chines

`lazy_pinyin(texto, style=Style.TONE, ...)` converte caracteres reconhecidos
para silabas pinyin com marcas de tom. `errors=lambda trecho: [trecho]` manda
preservar trechos que a biblioteca nao reconhecer em vez de apaga-los.
`strict=False` relaxa algumas restricoes do conversor. Depois, o loop junta
silabas com espacos e tenta manter pontuacao junto ao trecho anterior.

O criterio e a presenca de caracteres no intervalo Unicode Han. Se a frase
nao contiver caracteres chineses, o motor retorna vazio. A romanizacao e
calculada localmente, nao pedida ao Gemini.

### Japones

O modelo precisa fornecer `frase_leitura_kana` e `palavra_leitura_kana`.
`validar_resultado_traducao` exige que esses campos tenham hiragana ou
katakana e rejeita caracteres kanji neles. A razao e que kanji podem ter
varias leituras; o texto de traducao sozinho nao determina sempre a pronuncia.

`_get_sudachi_tokenizer` cria o analisador japones uma vez e guarda-o na
variavel global `_SUDACHI_TOKENIZER`, evitando recarregar o dicionario a cada
frase. `_romanizar_japones` usa Sudachi para separar unidades e buscar a forma
de leitura de cada token; trata pontuacao, numeros, particulas, auxiliares,
algumas expressoes fixas e pequenas excecoes gramaticais. Em seguida,
`_romanizar_kana_japones` converte kana para letras latinas usando tabelas.
`っ` duplica a consoante seguinte, `ん` recebe apostrofo antes de certas vogais
e `ー`/sequencias de vogais podem virar vogais longas.

Se uma leitura de token vier como `*`, o programa so aceita usar a superficie
quando ela propria for kana; se houver kanji sem leitura, levanta erro em vez
de inventar pronuncia. Sudachi fornece analise/leitura; a tabela do projeto
faz a conversao final para romaji.

### Arabe

O texto traduzido e a forma vocalizada sao guardados separadamente. Antes de
romanizar, `_validar_vocalizacao_arabe` exige harakat e remove espacos/diacriticos
de ambos os textos para comparar as letras base. Se as letras diferirem, o
auxiliar e rejeitado: vocalizar nao pode trocar palavras.

`_converter_arabe_vocalizado` percorre cada caractere. Letras usam a tabela
tecnica ou a tabela de leitura; harakat determinam vogais curtas, tanwin e
algumas vogais longas; shadda duplica a consoante; espacos e pontuacao sao
preservados. `_transliterar_arabe_din31635` seleciona a tabela tecnica.
`_romanizar_arabe_vocalizado` seleciona a tabela de leitura. `gerar_romanizacao`
depois simplifica letras especiais (por exemplo, ḥ → h e ā → a) para facilitar
a leitura.

As formas vocalizadas sao geradas/fornecidas pelo modelo; as duas saidas
latinas sao calculadas pelo codigo Python. Se a forma vocalizada falhar na
validacao, `validar_resultado_traducao` pede uma tentativa separada de
correcao ao modelo e valida novamente. Essa chamada adicional tambem usa a
cota Gemini.

### Russo e idiomas de alfabeto latino

`_romanizar_russo` chama `transliterate_text(texto, 'ru', reversed=True)`.
O modo reverso especifica a direcao cirilico → latino para essa biblioteca.
O campo tecnico percorre letras e consulta `_RU_ISO9`; se um caractere nao
estiver no mapa (por exemplo, pontuacao), conserva o proprio caractere.

Para alemao, frances, espanhol e italiano, os textos ja usam alfabeto latino,
entao `gerar_transliteracao_tecnica` e `gerar_romanizacao` retornam `''`.
Esses vazios nao representam traducoes faltantes.

### Funcoes que conectam os motores ao cache

`gerar_campos_foneticos` retorna uma tupla na ordem
`(transliteracao_tecnica, romanizacao)`.
`atualizar_cache_fonetico` chama essa funcao para frase e palavra, monta as
chaves `translit_...`/`romanizacao_...`, atualiza apenas valores diferentes e
retorna `True` se houve alteracao.
`reparar_romanizacao_cache` percorre os registros e os quatro idiomas que
possuem romanizacao. So recalcula quando frase e palavra existem e, no caso de
arabe/japones, as leituras auxiliares tambem sao suficientes. Retorna o numero
de campos modificados; quem chama decide quando salvar.

`cache_idioma_completo` e um teste de elegibilidade: confere frase e palavra,
valida auxiliares especificos e tenta executar os conversores locais. Ele nao
compara a qualidade linguistica da traducao com uma referencia humana; valida
formato e possibilidade de gerar os campos esperados.

`validar_cache_completo` e uma barreira final. Para cada idioma exige frase e
palavra. Para arabe/chines/japones/russo tambem exige `romanizacao_` nao vazia;
para arabe exige vocalizacao; para japones exige leitura kana. Nao exige
`translit_` nao vazio, e isso e intencional: o motor tecnico retorna vazio
para mandarim/japones e para os idiomas latinos.

## 13. Regras de resposta do Gemini

`validar_resultado_traducao(resultado, idioma_destino)` verifica que a resposta
seja um dicionario e que os seis campos estejam presentes como texto:
traducao da frase/palavra, vocalizacao e leitura kana. Os campos auxiliares
nao usados por determinado idioma ainda precisam estar presentes como strings,
normalmente vazias. Frase e palavra traduzidas nao podem estar vazias nem conter
o marcador "erro de tradução".

O prompt de `traduzir_tudo_com_ia` pede uma traducao individual. O prompt de
`traduzir_lote_com_ia` pede uma lista de traducoes com ID/idioma para que a
resposta possa ser ligada ao pedido correto. Para entradas recuperadas, o
prompt tambem recebe `frase_existente`/`palavra_existente` e pede copia exata.
Assim, o modelo deve criar os auxiliares para o texto que sera mantido.

Depois que o JSON e analisado:

- JSON invalido vira `ValueError`.
- A chave `traducoes` precisa existir e conter uma lista.
- Cada item precisa ser um objeto.
- Cada item e ligado por `(id, lang)` ao pedido original.
- Um ID/idioma inesperado e tratado como erro, nao como resposta valida.
- Traducoes existentes validas sao preservadas; auxiliares sao validados contra
  o texto que de fato vai para o cache.
- Somente depois dessas verificacoes o texto e seus auxiliares sao gravados.

`aplicar_traducoes_lote` tambem retorna dois resultados: conjunto de respostas
aceitas e mapa de erros de validacao. O conjunto permite descobrir itens
ausentes; o mapa permite explicar por que cada resposta foi rejeitada.

### Quantas vezes ele tenta?

Existem dois mecanismos distintos:

1. `traduzir_lote_com_retentativas`: ate tres chamadas para falhas gerais que
   podem ser temporarias, com pausas de 5 e 10 segundos entre as chamadas.
   O codigo tambem espera 15 segundos depois da terceira falha antes de
   levantar erro, mesmo sem haver uma quarta tentativa. `ErroProvedorPermanente`
   e relancado sem retry.
2. `preencher_cache_com_lotes`: ate tres rodadas de correcao dos itens
   incompletos/invalidos. Cada rodada seguinte envia apenas os itens que
   faltaram na anterior.

Esses limites nao significam sempre nove chamadas. O erro de cota `429` vira
`ErroCotaProvedor`, que herda de `ErroProvedorPermanente`; portanto interrompe
as duas camadas. Um erro 503 comum cai na categoria generica e pode ser tentado
novamente. No exemplo do usuario, uma primeira chamada retornou 503 e uma
chamada posterior retornou 429, interrompendo o fluxo na segunda chamada.

### Indice de funcoes do arquivo

Este indice cobre os helpers em ordem aproximada de leitura; as secoes
anteriores detalham as regras mais importantes.

| Funcao | O que faz |
|---|---|
| `normalizar_codigo_idioma` | Converte variantes de codigo recebidas para a chave interna do idioma. |
| `limpar_texto` | Remove aspas selecionadas e normaliza espacos. |
| `_substituir_forma` | Troca uma palavra sem atingir partes de palavras maiores e preserva capitalizacao. |
| `aplicar_variante_regional` | Aplica substituicoes vocabulares pontuais para frances/frances da Franca e espanhol/espanhol da Espanha. |
| `limpar_palavra_unica` | No corpo atual, apenas retorna a palavra sem espacos nas pontas. |
| `normalizar_cache_variantes_genero` | Aplica a regra de variantes de genero aos valores de chaves de palavra. |
| `normalizar_variantes_genero` | Reconhece alguns pares curtos de formas de genero em espanhol, frances e italiano. |
| `normalizar_cache_variantes_regionais` | Aplica as variantes regionais aos textos ja guardados no cache. |
| `extrair_partes_linha` | Divide uma linha do TSV em colunas. |
| `_romanizar_kana_japones` | Converte kana em romaji pela tabela interna, incluindo casos especiais. |
| `_get_sudachi_tokenizer` | Cria e reutiliza a instancia Sudachi usada para analisar japones. |
| `_romanizar_japones` | Tokeniza japones, obtem leituras, trata particulas/pontuacao e combina o romaji. |
| `_romanizar_russo` | Chama `transliterate` para passar do cirilico ao alfabeto latino. |
| `gerar_transliteracao_tecnica` | Seleciona o motor tecnico; atualmente arabe e russo tem saida tecnica. |
| `_gerar_romanizacao_base` | Seleciona a romanizacao por idioma: pinyin, romaji, russo ou arabe. |
| `gerar_transliteracao` | Wrapper de compatibilidade que encaminha para a romanizacao-base. |
| `gerar_romanizacao` | Gera a leitura para estudante e simplifica simbolos arabes. |
| `gerar_campos_foneticos` | Devolve, em uma tupla, transliteracao tecnica e romanizacao. |
| `atualizar_cache_fonetico` | Recalcula e grava campos foneticos de frase e palavra no dicionario cache. |
| `reparar_romanizacao_cache` | Recalcula os campos foneticos dos registros existentes que tenham dados auxiliares validos. |
| `_converter_arabe_vocalizado` | Faz a conversao caractere a caractere do arabe vocalizado usando a tabela recebida. |
| `_romanizar_arabe_vocalizado` | Seleciona a tabela de leitura arabe. |
| `_transliterar_arabe_din31635` | Seleciona a tabela tecnica arabe. |
| `_validar_vocalizacao_arabe` | Garante harakat e letras-base iguais entre traducao e leitura. |
| `validar_resultado_traducao` | Verifica estrutura, tipos, texto nao vazio e regras arabe/japones. |
| `chamar_ia_com_fallback` | Envia prompt ao Gemini, conta chamadas e converte erros HTTP importantes. |
| `reparar_vocalizacao_arabe` | Pede ao modelo uma nova vocalizacao sem alterar as letras do texto arabe. |
| `traduzir_tudo_com_ia` | Faz uma chamada individual de traducao e valida o JSON. |
| `traduzir_lote_com_ia` | Faz traducao agrupada e garante formato de lista de respostas. |
| `traduzir_com_retentativas` | Repete uma traducao individual apos falhas genericas. |
| `traduzir_lote_com_retentativas` | Repete a chamada de lote apos falhas genericas. |
| `chave_cache_palavra` | Cria a chave padrao para palavra traduzida. |
| `preparar_pastas_audio` | Cria diretorios para os audios de cada idioma. |
| `carregar_cache` | Le o JSON do cache ou retorna um dicionario vazio. |
| `valor_cache_traducao_valido` | Testa se o valor e texto utilizavel. |
| `salvar_cache` | Salva o JSON em temporario e substitui o cache final atomicamente. |
| `cache_idioma_completo` | Decide se um registro/idioma pode ser considerado pronto. |
| `aplicar_traducoes_lote` | Associa respostas aos pedidos, valida, calcula campos e atualiza o cache. |
| `preencher_cache_com_lotes` | Descobre pendencias, chama API, tenta corrigir e registra falhas finais. |
| `validar_base_anki` | Valida as linhas TSV e monta a lista de registros usada pelo sistema. |
| `validar_cache_completo` | Bloqueia a geracao quando faltam campos obrigatorios. |
| `gerar_audio_com_insistencia` | Gera um MP3, valida o arquivo e tenta novamente quando falha. |
| `gerar_audios_frases_do_cache` | Gera somente audios para frases ja presentes no cache. |
| `processar_banco_dados` | Orquestra validacao, traducao, cache, audio, cards e pacotes. |

As funcoes com `_` inicial sao convencoes de nome para indicar que sao
detalhes internos do modulo. Python nao as torna privadas automaticamente:
outro arquivo ainda poderia importa-las, mas o projeto sinaliza que a
interface principal sao as funcoes sem esse prefixo.

## 14. Cache, salvamento e falhas

`DIRETORIO_BASE` e calculado a partir da localizacao real do script, nao da
pasta de trabalho atual do terminal. `CACHE_ARQUIVO` e entao formado ao lado
do script. `TOTAL_BLOCOS * FRASES_POR_BLOCO` define 6080 registros esperados.

`chave_cache_palavra` padroniza a chave da palavra em ingles com `.lower()`.
`preparar_pastas_audio` cria uma pasta principal e uma subpasta por idioma;
`exist_ok=True` significa que nao ha erro se a pasta ja existir.

`carregar_cache` retorna `{}` se o arquivo nao existir. Se existir, interpreta
o JSON e exige que a raiz seja um objeto/dicionario.
`valor_cache_traducao_valido` aceita apenas texto nao vazio e rejeita o
marcador de erro.

`salvar_cache` grava primeiro em `cache_traducoes.json.tmp`, usa `flush` e
`fsync` para pedir que os dados sejam enviados ao sistema de arquivos e chama
`os.replace` para substituir o cache final. Se houver bloqueio temporario
(`PermissionError`), tenta novamente algumas vezes; erros diferentes sao
propagados. A gravacao atomica protege o arquivo contra interrupcoes durante
uma escrita parcial.

`preencher_cache_com_lotes` percorre os registros em grupos, procura idiomas
incompletos, persiste reparos foneticos locais, pede traducoes ao Gemini e
salva cada rodada aceita. Se ainda houver pendencias, acrescenta uma linha em
`falhas_traducao.txt`. Essa funcao nao apaga linhas antigas do log. Se ocorrer
uma pausa por cota, o tratamento de erro no ponto de entrada encerra antes de
continuar; os itens ja salvos permanecem.

## 15. Audio, Anki e publicacao

`gerar_audio_com_insistencia` rejeita texto vazio, reaproveita um MP3 existente
nao vazio e gera o novo audio em um caminho temporario. Calcula um timeout
maior para frases longas, usa `asyncio.wait_for` para limitar a espera,
confere que o arquivo resultante tem bytes e troca o temporario pelo destino.
Em falha, remove o temporario e tenta novamente ate o limite; no fim levanta
erro explicito.

`gerar_audios_frases_do_cache` e um modo alternativo. Le e valida o TSV,
opcionalmente corta a lista com `--limite`, percorre cada frase ja traduzida
no cache e cria somente os audios de frase. Nao chama traducao, nao cria notas
e nao empacota decks. Guarda contagens para informar audios criados,
existentes, idiomas ignorados e falhas.

`processar_banco_dados` e o coordenador. `async def` permite usar `await` nas
geracoes de audio; `asyncio.run` no final inicia o event loop. Em modo normal,
preenche cache antes de construir os decks. Em modo Anki-only, nao chama o
preenchedor e valida que o cache esteja completo. Para cada idioma, cria um
deck e percorre todos os registros, mesmo que a traducao venha do cache.

Para uma nota, o fluxo busca a frase/palavra no cache ou usa a resposta recem
validada, obtem os campos foneticos, gera/reusa o audio e envia os campos para
`genanki.Note`. `baralho.add_note(nota)` acrescenta a nota ao deck em memoria.
Ao final, se qualquer registro/deck estiver incompleto, a publicacao e
interrompida. Caso contrario, `genanki.Package` grava `.apkg` e `zipfile`
agrupa pacotes, audios e cache.

`deck_id = abs(hash(...)) % (10**10)` produz um numero dentro do limite usado
pelo script, mas o `hash()` nativo do Python pode variar entre processos.
Para um identificador Anki estavel entre execucoes, normalmente seria melhor
usar um ID fixo por idioma; esta observacao e um ponto para estudar, nao uma
alteracao aplicada neste guia.

## 16. O que significa cada sintaxe comum

- `nome = valor`: atribui um valor a uma variavel.
- `nome: str`: anotacao dizendo que se espera texto; nao converte sozinha o
  valor em texto durante a execucao.
- `-> bool`: documenta que a funcao pretende retornar verdadeiro/falso.
- `f"texto {variavel}"`: f-string, que encaixa o valor da variavel no texto.
- `dicionario.get(chave, padrao)`: busca chave sem erro; retorna o padrao se
  a chave nao existir.
- `for item in lista`: executa o bloco para cada elemento.
- `enumerate(lista, 1)`: percorre elementos com contador iniciando em 1.
- `range(0, total, passo)`: cria indices espacados pelo tamanho do lote.
- `if / elif / else`: escolhe um caminho conforme as condicoes.
- `and` / `or` / `not`: e / ou / negacao logica.
- `try / except`: executa um trecho e trata classes especificas de erro.
- `raise`: sinaliza que a operacao nao pode continuar com seguranca.
- `continue`: encerra a iteracao atual do loop e segue para a proxima.
- `break`: encerra o loop atual.
- `return`: devolve um resultado e encerra a funcao.
- `with open(...)`: abre arquivo e garante que ele sera fechado ao sair do
  bloco, inclusive quando ocorre uma excecao.
- `async def` / `await`: declara e aguarda operacoes assincronas.
- `lambda x: ...`: funcao pequena sem nome, usada aqui em substituicoes.
- `isinstance(valor, str)`: testa o tipo do valor em tempo de execucao.
- `set(a) - set(b)`: calcula os elementos que estao em A mas nao em B.
- `dict | None`: anotacao para valor que pode ser dicionario ou `None`.

## 17. Roteiro de estudo sugerido

1. Leia `IDIOMAS_CONFIG`, `TOTAL_REGISTROS` e as chaves do cache. Tente
   escrever no papel uma chave de frase e uma de palavra para o registro 1.
2. Acompanhe `validar_base_anki`: relacione cada indice `partes[n]` com as
   colunas reais da primeira linha TSV.
3. Leia `cache_idioma_completo` e `validar_cache_completo`. Compare o que
   significa "pular a traducao" com o que significa "cache completo".
4. Estude primeiro o caminho chines (`lazy_pinyin`), depois russo e arabe.
   Para japones, leia as tabelas kana antes do analisador Sudachi.
5. Siga uma entrada hipotetica em `traduzir_lote_com_ia` →
   `aplicar_traducoes_lote` → `preencher_cache_com_lotes`.
6. Por fim, leia `processar_banco_dados` e o bloco `__main__` para entender
   como as funcoes sao conectadas.
7. Para experimentar sem gastar cota, escreva testes unitarios pequenos para
   funcoes puras (por exemplo, limpeza ou tabelas de kana) e use dados falsos.
   Nao invoque `processar_banco_dados` como teste ate ter certeza de que o
   cliente API nao sera chamado.

Este guia explica o codigo em blocos e a logica das linhas que carregam
decisoes. Linhas que apenas continuam uma chamada longa, fecham parenteses ou
formatam um dicionario sao explicadas pelo bloco ao qual pertencem, para que
o material ensine a ideia sem transformar cada sinal de pontuacao em um
comentario redundante.
