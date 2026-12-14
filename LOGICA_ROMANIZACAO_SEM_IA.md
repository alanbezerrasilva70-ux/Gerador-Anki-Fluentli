# Como criar romanizacao sem IA

Este material explica como projetar um conversor fonetico profissional sem
pedir ao Gemini ou a outro modelo para inventar as leituras. A ideia central:
**a conversao pode ser deterministica, mas ela precisa receber a leitura
correta como dado de entrada**. Uma tabela de letras nao consegue resolver
todas as ambiguidades de um idioma.

## 1. Primeiro: separar tarefas diferentes

Um sistema de cartoes pode fazer varias tarefas que parecem uma so:

1. **Traduzir**: decidir o significado de uma frase e expressa-lo em outro idioma.
2. **Obter a leitura**: descobrir como uma palavra escrita deve ser pronunciada.
3. **Romanizar/transliterar**: converter uma escrita ou leitura para letras latinas.
4. **Limpar/formatar**: ajustar espacos e pontuacao sem mudar a pronuncia.
5. **Validar**: verificar se o resultado esta completo e coerente.

Uma IA pode ajudar com traducao e leitura, mas tambem pode errar. Um programa
deterministico nao tem opiniao: aplica regras e dicionarios exatamente como
foram configurados. Para um fluxo profissional, a meta e reduzir a dependencia
de geracao livre:

```text
texto traduzido validado
        ↓
leitura confiavel obtida de dicionario/regra
        ↓
transdutor deterministico
        ↓
validacao automatica + amostra revisada por pessoa
        ↓
campo do Anki
```

Uma leitura auxiliar tambem pode ser revisada por um linguista e guardada no
cache. Depois disso, a romanizacao local pode ser refeita quantas vezes for
necessario sem novas chamadas a IA.

## 2. Como faria sem Gemini

### Passo 1 — Escolher uma convencao por idioma

Antes de programar, escrever uma decisao explicita para cada idioma:

| Idioma | Convencao de leitura sugerida | Dado que resolve ambiguidade |
|---|---|---|
| Arabe | escolher uma romanizacao pedagogica ou um padrao tecnico documentado | texto vocalizado por pessoa/dicionario; o arabe sem vogais e ambiguo |
| Mandarim | Hanyu Pinyin, com tons | dicionario com leitura por palavra/contexto para caracteres polifonicos |
| Japones | Hepburn ou outra convencao escolhida, sem misturar sistemas | leitura kana por palavra/contexto; kanji sozinho pode ter varias leituras |
| Russo | escolher ISO 9, BGN/PCGN ou outra convencao e usar sempre a mesma | transliteracao letra a letra; conservar pontuacao e capitalizacao |

O nome de uma norma nao basta. E preciso registrar a versao/regras adotadas,
os casos especiais, os caracteres sem correspondencia e exemplos aprovados.
O mesmo texto nao deve alternar entre convencoes dentro de um deck.

### Passo 2 — Obter dados de pronuncia confiaveis

Sem IA, nao significa sem dados. As opcoes sao:

- Dicionario offline ou pacote linguistico mantido por especialistas.
- Biblioteca de idioma que inclui dicionarios e analisadores.
- Tabela revisada manualmente para um vocabulario limitado.
- Leitura fornecida pela equipe editorial e validada antes de publicar.
- Servico externo de pronunciacao, se a regra permitir rede; nesse caso ainda
  existe dependencia de um servico, embora nao seja um modelo generativo.

Para japones, a fonte deve devolver leitura em kana para cada palavra. Para
arabe, deve fornecer vocalizacao/harakat ou outra pronunciacao validada. Para
mandarim, precisa escolher a leitura pelo contexto, nao apenas por caractere.
Esses dados podem ser revisados uma vez e persistidos no cache.

### Passo 3 — Implementar a conversao como funcao pura

Uma funcao pura recebe texto e configuracao e devolve texto convertido, sem
chamar rede, ler arquivos ou alterar o cache:

```python
def romanizar(texto, idioma, leitura=None):
    ...
```

Separar a funcao do cache permite testar centenas de exemplos rapidamente.
Outra funcao trata validacao; outra salva resultados. Assim um defeito na
gravacao nao se confunde com um defeito na regra linguistica.

### Passo 4 — Validar, nao confiar cegamente

Para cada idioma, manter testes com:

- caracteres comuns e todos os caracteres suportados;
- pontuacao, numeros, acentos e maiusculas;
- palavra isolada e frase completa;
- casos ambiguos com a leitura esperada indicada;
- caracteres desconhecidos: o comportamento deve ser erro explicito ou
  preservacao deliberada, nunca desaparecer silenciosamente;
- exemplos de entrada/saida aprovados por pessoa competente no idioma.

Tambem se pode medir cobertura: quantas entradas foram convertidas, quantas
foram preservadas sem conversao e quantas falharam. Um campo nao deve parecer
completo apenas porque a funcao retornou uma string.

## 3. O que os nomes dos mapas fazem no script atual

### `_KANA_ROMANIZACAO`

E um dicionario Python: a chave e um kana e o valor e a sequencia latina.
Por exemplo, `か` mapeia para `ka`, `し` para `shi` e `ん` para `n`. O algoritmo
percorre a leitura kana e consulta o dicionario. Esse mapa cobre silabas
basicas, mas nao decide a leitura de kanji.

### `_KANA_CONTRACTED`

Representa pares de kana que juntos formam uma silaba, como `きゃ` → `kya`.
O algoritmo precisa verificar o par antes de converter um caractere isolado;
caso contrario poderia produzir algo como `kiya`, que nao e a silaba
contraida pretendida. O `dict` comprehension constroi combinacoes a partir
das listas de bases, sons e vogais. O `.update(...)` acrescenta casos
adicionais de katakana usados em sons estrangeiros.

### `_RU_ISO9`

E um mapa manual de caracteres cirilicos para caracteres latinos. No script,
ele alimenta a transliteracao tecnica caractere a caractere. A capitalizacao
e copiada do caractere original e caracteres que nao estao no mapa ficam como
estavam. Isso e uma escolha implementada pelo projeto; nao garante, sozinho,
que toda a norma ISO 9 esteja coberta ou que a saida de `transliterate` seja
identica ao mapa.

O codigo usa duas vias para russo: a tabela `_RU_ISO9` para
`gerar_transliteracao_tecnica` e a biblioteca `transliterate` para
`_romanizar_russo`. Como as convencoes podem divergir, o padrao pedagogico
profissional seria escolher uma convencao unica ou explicar claramente por
que os dois campos sao diferentes.

### `_AR_DIN31635`, `_AR_ROMANIZACAO` e `_AR_DIACRITICOS`

Os dois primeiros mapas relacionam letras arabes a representacoes latinas:
um conjunto para a saida tecnica e outro para a leitura simplificada. O mapa
de diacriticos relaciona sinais de vogal curta/tanwin com sons latinos.
`_converter_arabe_vocalizado` percorre texto e sinais, consulta esses mapas e
combina a letra com a vogal detectada.

O nome DIN 31635 no codigo descreve a intencao da tabela, mas uma tabela
pequena nao prova conformidade completa com uma norma. Normas podem exigir
regras contextuais para hamza, artigo, nomes, ta marbuta, alif maqṣura,
vogais longas, assimilacao e outras situacoes. Uma implementacao profissional
precisa comparar o algoritmo inteiro com a especificacao escolhida e com
exemplos revisados.

## 4. Como tratar cada idioma de forma deterministica

### 4.1 Japones: primeiro leitura, depois romaji

Kanji nao tem conversao geral letra-por-letra para romaji. O mesmo kanji pode
ter leituras diferentes em palavras diferentes. O processo correto e:

1. Tokenizar a frase para reconhecer palavras e limites.
2. Consultar dicionario/analisador para obter a leitura de cada palavra.
3. Usar contexto gramatical para particulas e formas conjugadas.
4. Converter kana em romaji pela convencao escolhida.
5. Preservar pontuacao e unir sufixos conforme regra definida.

No gerador, SudachiPy faz a analise/tokenizacao e fornece leituras. As tabelas
locais transformam kana em romaji. O Gemini nao e necessario para converter
uma leitura kana conhecida, mas o script atual pede ao modelo
`frase_leitura_kana` e `palavra_leitura_kana`. Sem IA, esse campo teria de vir
do Sudachi/dicionario e passar por revisao nos casos em que o analisador
falhasse.

Exemplo conceitual:

```text
kanji da frase → Sudachi identifica palavra → leitura em kana → romaji
```

Nao se deve aplicar apenas substituicoes de caracteres a uma frase japonesa
com kanji. Isso nao revela a leitura.

### 4.2 Mandarim: pinyin com tom e contexto lexical

Cada silaba pinyin inclui inicial, final e tom. `pypinyin` pode gerar pinyin
com marcas de tom a partir dos caracteres e tem dados lexicais, mas caracteres
polifonicos podem exigir contexto. Um fluxo melhor:

1. Segmentar em palavras ou usar conversor que considera frases.
2. Buscar pronuncia lexical com tom.
3. Aplicar regras de mudanca de tom (por exemplo, sandhi) apenas se a saida
   pretendida exigir pronuncia de fala, e nao a forma de dicionario.
4. Aplicar pontuacao e espacamento com regra consistente.
5. Testar caracteres polifonicos e nomes proprios.

O parametro `Style.TONE` pede tons marcados (por exemplo, `nǐ`). O script nao
implementa, no trecho mostrado, um sistema completo de sandhi contextual; ele
aceita a saida da biblioteca e organiza silabas/pontuacao.

### 4.3 Arabe: vocalizacao e transliteracao sao etapas separadas

O arabe frequentemente e escrito sem vogais curtas. A mesma sequencia de
consoantes pode corresponder a palavras/pronuncias diferentes. Portanto:

1. Obter texto traduzido correto.
2. Obter forma vocalizada com harakat de dicionario ou revisao humana.
3. Comparar as letras-base da forma vocalizada com o texto original.
4. Aplicar uma convencao de romanizacao/transliteracao.
5. Validar sinais, hamza, shadda, tanwin e letras especiais com casos de teste.

`_validar_vocalizacao_arabe` tenta garantir que a leitura nao mudou letras
base. Isso detecta algumas divergencias, mas nao prova que os sinais estao
linguisticamente corretos. O algoritmo local consegue converter sinais ja
presentes; nao consegue deduzir sozinho a vocalizacao correta de texto sem
marcas.

Para eliminar a dependencia do Gemini, a vocalizacao pode ser:

- fornecida por um dicionario arabe offline com cobertura adequada;
- preparada e revisada por especialista para o conjunto de frases;
- armazenada como anotacao editorial no cache.

Se uma frase nao estiver na fonte, deve ser sinalizada como pendente, nao
preenchida com vogais adivinhadas.

### 4.4 Russo: tabela reversivel e convencao consistente

O russo costuma permitir transliteracao mais direta a partir do cirilico, mas
ha varias convencoes latinas. O trabalho manual seria:

1. Escolher uma convencao documentada.
2. Criar uma tabela completa incluindo maiusculas/minusculas e letras especiais.
3. Definir o que fazer com sinais duros/macios, `ё`, pontuacao, nomes e
   caracteres estrangeiros.
4. Aplicar a tabela sem perder capitalizacao.
5. Testar palavras e textos comparando com a referencia dessa convencao.

O mapa do script pode servir para aprender o padrao de lookup, mas antes de
publicar seria necessario auditar cada par com a norma escolhida. Uma
biblioteca tambem pode ser usada offline; a dependencia da API e diferente
da dependencia de um pacote instalado.

## 5. Como uma tabela vira algoritmo

Uma tabela so guarda correspondencias; o algoritmo define a ordem e as
excecoes:

```python
def converter(texto, mapa):
    saida = []
    for caractere in texto:
        if caractere in mapa:
            saida.append(mapa[caractere])
        else:
            saida.append(caractere)
    return ''.join(saida)
```

Passo a passo:

1. `saida = []` cria uma lista vazia para acumular partes.
2. `for caractere in texto` visita os caracteres na ordem.
3. `caractere in mapa` pergunta se existe conversao cadastrada.
4. `mapa[caractere]` recupera a saida latina correspondente.
5. O `else` decide explicitamente o destino de um caractere sem mapa.
6. `''.join(saida)` junta as partes sem inserir separador.

Para japonês, esse exemplo simples e insuficiente por causa de pares kana,
kanji e contexto. Para arabe, tambem e insuficiente porque sinais se ligam a
letras e vogais longas dependem de sequencias. Mas o padrao de acumulacao
continua o mesmo: percorrer, consultar, aplicar regra contextual e validar.

## 6. Como montar os dados sem inventar regras

Para cada mapa, manter uma fonte verificavel:

```text
entrada | saida | regra/fonte | exemplo revisado | teste automatizado
```

Fluxo recomendado:

1. Definir a convencao exata e a finalidade (tecnica ou pedagogica).
2. Obter a tabela de uma especificacao/dicionario confiavel ou de uma
   biblioteca reconhecida.
3. Registrar a origem e a versao junto ao projeto.
4. Importar os dados de forma automatizada quando a licenca e o formato
   permitirem; caso contrario, transcrever com revisao independente.
5. Criar testes unitarios para cada correspondencia e cada excecao.
6. Comparar a saida com exemplos de referencia aprovados por especialista.
7. Registrar casos nao resolvidos como erro/pendencia.
8. Guardar a leitura humana revisada no cache, separada da saida calculada.

Nao e necessario memorizar milhares de caracteres. Programadores profissionais
normalmente especificam o formato, escolhem dados confiaveis, implementam
conversao e testes, e consultam especialistas para regras linguisticas
especializadas. A habilidade importante e saber quais dados faltam e nao
deixar o programa fingir certeza.

## 7. Controle de qualidade para decks Anki

Antes de gerar um deck completo:

- Validar que cada frase/palavra traducida existe.
- Validar que cada idioma com escrita nao latina tem leitura suficiente.
- Nunca tratar string vazia como sucesso quando a romanizacao e obrigatoria.
- Guardar no cache a origem da leitura e a convencao usada, se possivel.
- Criar amostras de teste por idioma, incluindo texto longo, nomes e pontuacao.
- Fazer revisao humana por falantes competentes; algoritmo testa consistencia,
  nao garante qualidade pedagogica.
- Usar uma versao local da biblioteca/dicionario para que atualizacoes nao
  mudem silenciosamente a saida dos decks.
- Nao publicar campos rotulados como “tecnicos” sem auditoria da norma.

O Anki pode mostrar transliteracao e romanizacao em campos separados. Um bom
cartao deve informar ao estudante qual convencao esta usando; nao chamar
simplesmente qualquer aproximacao de “pronuncia oficial”.

## 8. O que o Gemini faz e o que nao faz neste projeto

O fluxo do gerador usa Gemini para criar traducao e, em arabe/japones,
informacoes auxiliares como vocalizacao e leitura kana. Isso consome cota e
pode produzir respostas incompletas, que precisam de validacao.

Os campos latinos sao produzidos localmente por Python e bibliotecas:

- `pypinyin` ajuda a gerar pinyin.
- SudachiPy e seu dicionario ajudam a obter leituras/tokenizar japones.
- `transliterate` ajuda na conversao do russo.
- Tabelas e funcoes do projeto convertem kana/arabe/russo conforme as regras
  codificadas.

Sem IA, o gerador ainda poderia produzir romanizacao se as leituras de entrada
vierem de dicionarios offline ou dados editoriais revisados. O que nao pode
fazer de forma confiavel e descobrir sozinho a traducao correta ou a leitura
ambigua que nao esteja em suas regras/dicionarios.

## 9. Plano pratico de evolucao do projeto

1. Primeiro, documentar por idioma o padrao usado e separar “leitura auxiliar”
   de “romanizacao calculada”.
2. Depois, escrever testes unitarios para cada mapa e motor.
3. Comparar o russo manual (`_RU_ISO9`) com a biblioteca `transliterate` e
   escolher se os dois campos realmente precisam de saidas diferentes.
4. Auditar o mapa arabe e nao chama-lo de implementacao completa da norma
   ate validar todos os contextos exigidos.
5. Avaliar se a versao instalada de SudachiPy cobre o vocabulario do TSV;
   listar tokens sem leitura e revisar esses casos.
6. Avaliar caracteres chineses polifonicos com frases reais da base e registrar
   excecoes lexicais.
7. Criar um modo “somente conversao local” que nunca chama API: processa
   cache conhecido, relata itens sem leitura e nao sobrescreve traducao.
8. So entao gerar um lote piloto, revisar os cards e aumentar a producao.

## 10. Ideia principal

**IA nao e o algoritmo de conversao.** A conversao profissional e feita por
regras, tabelas, dicionarios, bibliotecas e testes. O desafio e obter a leitura
correta quando a escrita e ambigua, escolher uma convencao e provar que o
resultado cobre os casos do projeto. Uma vez que esses dados estao validados,
o computador faz a conversao de forma repetivel, barata e sem consumir cota
generativa.
