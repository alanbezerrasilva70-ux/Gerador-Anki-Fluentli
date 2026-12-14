# Guia de transliteração, romanização e variantes regionais

**Data:** 2026-10-02  
**Código analisado:** `gerador_muti.py`

## Resumo importante

O gerador não afirma buscar pronúncia em um site oficial. Para mandarim, agora
usa localmente a biblioteca `pypinyin`, que converte caracteres para Hanyu
Pinyin com marcas de tom usando dados de pronúncia/dicionário. É mais
determinístico que pedir a romanização ao Grok, mas não é consulta a uma
autoridade oficial nem garantia de leitura correta em todo contexto.
Para japonês e russo, o gerador usa conversores locais. Para árabe, a frase e
a palavra são vocalizadas pelo Grok e romanizadas com regras locais
simplificadas para estudantes. A vocalização gerada por IA precisa de revisão.

O provedor de tradução atual é a API xAI (Grok), configurada com
`XAI_API_KEY` ou `GROK_API_KEY` no ambiente. A API do Grok é separada do chat
Grok e pode ter cobrança por uso; consulte a conta e os preços oficiais antes
de gerar milhares de entradas.

Tradução e romanização são tarefas diferentes:

- **Tradução:** expressa o significado da frase e da palavra em outro idioma.
- **Romanização/transliteração:** representa com caracteres latinos uma forma
  originalmente escrita em outro alfabeto. Ela não prova o significado nem
  garante, sozinha, a pronúncia correta.

## Fluxo atual de romanização

1. O Grok gera frase e palavra de destino em lotes de até dez registros,
   cobrindo somente os idiomas ausentes no cache. Para árabe, também fornece
   as formas com harakāt; para japonês, as leituras em katakana. Não gera
   diretamente as letras latinas da romanização. Cada resposta é validada e
   salva no cache por lote; limites e preços da API xAI continuam aplicáveis.
2. Para mandarim (`zh`), `gerar_romanizacao` chama `pypinyin` com estilo
   `Style.TONE`, preserva conteúdo não convertido e separa sílabas com espaços.
   O campo `translit_*` fica vazio: este modelo não trata Pinyin como
   transliteração formal.
3. Para árabe (`ar`), `romanizacao_*` converte a leitura vocalizada em letras
   latinas simples para estudantes, sem exibir os diacríticos acadêmicos.
   A transliteração técnica usa a tabela local DIN 31635. CAMeL Tools não é
   dependência do conversor atual. `translit_*` técnico permanece no cache por
   compatibilidade, mas não aparece nos cards.
4. Para japonês (`ja`), SudachiPy fornece a leitura e as regras locais convertem
   kana para romaji Hepburn. `translit_*` fica vazio; a leitura ainda pode
   precisar de revisão.
5. Para russo (`ru`), `romanizacao_*` usa o pacote `transliterate` para uma
   leitura latina acessível. `translit_*` técnico permanece no cache por
   compatibilidade, mas não aparece nos cards.
6. Para alemão, francês, espanhol e italiano, ambos os campos ficam vazios porque a
   escrita já usa o alfabeto latino.
7. O modelo Anki mostra a tradução original e a romanização de estudante; os
   campos formais de transliteração não são apresentados.
8. Ao processar traduções existentes ou recém-geradas, o gerador recalcula e
   grava `romanizacao_{chave}` e atualiza `translit_{chave}` legado sem alterar
   a tradução. A auditoria compara primeiro o campo usado no card.

## Auditoria de qualidade e revisão humana

`auditor_nlp_executor.py` compara as romanizações com os conversores locais e
também registra no laudo caracteres mandarins com várias leituras possíveis e
possíveis nomes próprios em katakana. Esses avisos são pedidos de revisão, não
erros confirmados. `corretor_cache.py` aplica somente divergências
determinísticas validadas e substitui os campos fonéticos existentes; ele não
reescreve traduções nem escolhe uma leitura contextual por palpite.

No árabe, a tabela de romanização trata o alif de suporte do tanwin fatḥ como
ortográfico: `مَرْحَباً` passa a `marhaban`, em vez de `marhabaan`.
Para nomes japoneses, como `Mark` escrito `マーク`, `māku` representa a leitura
em Romaji. Preservar a grafia latina `Mark` é uma decisão editorial separada e
deve ser feita por glossário/revisão, não por substituição automática.

Se a resposta inicial vier sem harakāt ou divergir das letras traduzidas, o
gerador solicita uma vocalização corretiva e valida novamente o resultado.
Se a correção continuar inválida, a validação falha e a entrada não é gravada.
A vocalização pode estar errada mesmo quando contém diacríticos; recomenda-se
revisão por pessoa fluente antes de uso comercial.

## Idiomas e romanização

O gerador configura oito idiomas de destino:

| Chave | Destino pedido | Romanização no fluxo atual |
|---|---|---|
| `ar` | Árabe padrão moderno (`الفصحى`) | Romanização didática sem diacríticos acadêmicos; a leitura vocalizada requer revisão. |
| `zh` | Mandarim padrão da China continental, caracteres simplificados (`zh-CN`) | Hanyu Pinyin com tons em `romanizacao_*`. |
| `ja` | Japonês padrão do Japão | Hepburn em `romanizacao_*`. |
| `ru` | Russo padrão da Rússia | `transliterate` em `romanizacao_*`, sem alegação de conformidade BGN/PCGN. |
| `de` | Alemão padrão da Alemanha | Ambos os campos vazios por usar alfabeto latino. |
| `fr` | Francês da França (`fr-FR`) | Ambos os campos vazios por usar alfabeto latino. |
| `es` | Espanhol da Espanha (`es-ES`) | Ambos os campos vazios por usar alfabeto latino. |
| `it` | Italiano padrão da Itália | Ambos os campos vazios por usar alfabeto latino. |

No cache, `romanizacao_` é o campo usado pelo estudante. `translit_` permanece
armazenado para não descartar dados antigos e para manter compatibilidade, mas
não é mostrado no card nem usado para declarar erro de romanização quando há
uma chave `romanizacao_` correspondente. O gerador preenche/atualiza
automaticamente romanizações ausentes; o corretor substitui somente campos
existentes.

O objetivo é uma experiência didática inspirada em práticas comuns de apps de
idiomas, não reproduzir um algoritmo interno do Duolingo. Em uso comercial,
mostre primeiro a escrita original, deixe a romanização como apoio opcional e
permita ao aluno ocultá-la à medida que progride. Inclua também áudio para a
frase e para a palavra-alvo; a revisão por falantes nativos continua necessária,
especialmente para leituras contextuais de kanji, caracteres polifônicos e
vocalização árabe.

## Gerar áudio somente para o cache existente

O modo normal pode traduzir a base inteira antes de chegar à geração de áudio;
já o modo de montar decks exige que o cache esteja completo. Para sintetizar
apenas as traduções já disponíveis, sem chamar o serviço de tradução nem criar
decks:

```powershell
.\.venv\Scripts\python.exe .\gerador_muti.py --gerar-audios-frases-cache --limite 1
.\.venv\Scripts\python.exe .\gerador_muti.py --gerar-audios-frases-cache
```

O nome antigo `--gerar-audios-cache` também é aceito como alias e agora gera
somente áudio de frase.

O `--limite 1` testa o primeiro registro. Sem `--limite`, o gerador percorre o
TSV e cria áudio somente para as frases presentes no cache em
`audios_poliglota/{idioma}`. Não é gerado áudio isolado da palavra e o modo não
empacota `.apkg`; a geração normal do Anki adiciona os áudios de frase ao pacote.

## Cota gratuita da API Gemini

A cota é medida em requisições do projeto/modelo, não em frases gravadas no
cache. Uma chamada pode pedir várias entradas e idiomas em lote; vocalizações
árabes inválidas podem acionar chamadas de reparo adicionais, e erros 503
temporários podem levar a novas tentativas. A pausa de cinco segundos entre
lotes ajuda apenas com limites de velocidade; ela não aumenta nem reinicia a
cota diária.

Quando o Gemini retorna HTTP 429, o gerador agora encerra a etapa de tradução
sem repetir a requisição, informa o intervalo de nova tentativa fornecido pela
API e termina sem traceback. Os lotes concluídos permanecem salvos no cache;
depois da liberação indicada pela API, pode-se executar novamente o mesmo
comando. O erro HTTP 503 continua usando retentativas limitadas. Não é
necessário habilitar faturamento para usar o modo de áudio do cache, que não
chama o Gemini.

Uma conversão determinística reproduz as regras/dados da biblioteca escolhida;
isso não faz da biblioteca uma autoridade certificadora. Idiomas com leituras
dependentes do contexto exigem revisão, mesmo quando a saída vem de dicionário.

## O que significa “oficial” no caso do mandarim

Hanyu Pinyin é o sistema padrão de romanização do mandarim na China
continental. O gerador usa a biblioteca local `pypinyin`, não consulta uma
base oficial do governo em tempo de execução. A biblioteca mantém dados de
pronúncia e frases; seu README informa que frases ajudam a escolher leituras
de caracteres polifônicos e que o usuário pode acrescentar dicionário
personalizado. Ainda podem ocorrer erros em nomes próprios, termos fora do
dicionário e contexto que exija leitura específica.

Para maior rigor, mantenha o conversor e os dados de pronúncia versionados,
adicione testes de regressão para o vocabulário do curso e revise
automaticamente ou por especialista os caracteres ambíguos e nomes próprios.
Isso melhora a consistência, mas não elimina todos os erros de leitura
contextual.

Para árabe, japonês e russo, o produto deve escolher e registrar o padrão antes
de chamar qualquer saída de “oficial”. Exemplos de decisões possíveis:

- japonês: Hepburn ou Kunrei-shiki;
- russo: ISO 9, GOST ou BGN/PCGN, conforme o público e a finalidade;
- árabe: mapeamento de leitura com diacríticos ou uma norma formal como ISO
  233. O fluxo atual oferece um guia simplificado, não conformidade certificada
  com a ISO.

As opções adotadas abaixo são convenções práticas de estudo, não certificações
de conformidade. A escolha da norma também precisa considerar público,
pronúncia pretendida e consistência de nomes próprios.

### Opções pesquisadas para os outros idiomas

| Idioma | Norma/referência reconhecida | Opção técnica para avaliar | Decisão segura neste código |
|---|---|---|---|
| Japonês | ISO 3602:1989 é uma norma reconhecida para romanização do japonês; o fluxo adota Hepburn por ser mais familiar a estudantes. | O Grok gera leituras em katakana; uma tabela local converte kana em Hepburn, incluindo combinações comuns, geminação e vogais longas. | Conversão kana→romaji determinística; leitura de kanji gerada por IA não é oficial e precisa de revisão. |
| Russo | ISO 9:1995 é transliteração formal, mas não é necessariamente a mais intuitiva para estudantes. | O fluxo usa tabela local com valores como `ж → zh`, `ш → sh`, `я → ya`; não acrescenta acentos de palavra. | Implementado como convenção didática, não como conformidade ISO nem transcrição fonética completa. |
| Árabe | ISO 233:1984 é norma reconhecida para transliteração de caracteres árabes; isso não equivale à pronúncia de estudante. | O Grok acrescenta harakāt à frase e palavra; conversão local mapeia letras e sinais vocálicos para uma forma latina simplificada. | Implementado com falha fechada se faltarem harakāt; ainda requer revisão humana, pois o Grok pode vocalizar incorretamente. |

Uma norma publicada não significa que uma biblioteca a implemente ou esteja
certificada nela. As normas ISO podem ter termos de acesso/licença próprios.
MIT, BSD e Apache-2.0 normalmente permitem uso comercial sob as condições e
avisos aplicáveis; GPL/LGPL podem impor obrigações adicionais conforme a forma
de distribuição. Verifique a licença das versões e dos dados efetivamente
incluídos no aplicativo; nenhuma dessas bibliotecas certifica a correção
linguística do resultado.

## Como o código especifica francês, espanhol e chinês

`IDIOMAS_CONFIG` passa descrições completas ao prompt:

- Francês: **French as used in France (`fr-FR`), not Canadian French**.
- Espanhol: **Spanish as used in Spain (`es-ES`), not Latin American Spanish**.
- Chinês: **Standard Mandarin as used in mainland China, Simplified Chinese
  characters (`zh-CN`)**.

Para esses idiomas, o programa usa chaves de cache diferentes:

| Destino | Chaves novas |
|---|---|
| China continental | sufixo `_zh_CN` |
| França | sufixo `_fr_FR` |
| Espanha | sufixo `_es_ES` |

Assim, valores antigos com sufixos genéricos `_zh`, `_fr` e `_es` continuam no
arquivo de cache, mas não são tratados pelo gerador como se o locale estivesse
comprovado. Eles **não são apagados**. As chaves novas coexistem com as
antigas; frase, palavra e sugestão de romanização precisam ser regeneradas sob
as chaves específicas para esses três destinos.

Além disso, entradas antigas de árabe sem as formas vocalizadas e de japonês
sem as leituras em kana não contam como completas: o gerador volta a solicitar
ao Grok os campos auxiliares necessários e os grava no cache. Nenhuma chave
ou tradução antiga é apagada.

O código envia os idiomas de destino e a variante no prompt para o Grok; o
idioma/locale não é inferido a partir do arquivo TSV. O locale configura a
intenção da tradução, mas não é uma garantia automática de que toda escolha
lexical ou gramatical esteja correta. O modelo pode ocasionalmente misturar
variantes, então uma revisão de fluência local ainda é necessária.

## Política adotada para os pacotes atuais

O Grok não produz a romanização diretamente. Pinyin, conversão Hepburn de
kana, conversão russa e romanização árabe simplificada são calculados
localmente. A vocalização árabe e a leitura em katakana do japonês são
fornecidas pelo Grok e exigem revisão. Todos os pacotes seguem
identificados como internos e não revisados:

- os nomes dos decks e do ZIP incluem `INTERNO_NAO_REVISADO`;
- cada card informa que o conteúdo foi gerado por IA e ainda não foi revisado;
- cards com romanização também identificam a conversão como não revisada.

Esse aviso abrange traduções também: uma execução completa e estruturalmente
válida não é equivalente a uma revisão linguística. Esses arquivos não devem
ser apresentados como conteúdo comercial aprovado.

## Processo profissional recomendado

1. Definir por escrito a convenção de romanização de cada idioma não latino e
   registrar a versão do conversor, deixando explícito quando se trata de
   estilo didático, e não de norma oficial.
2. Preferir ferramentas ou bases específicas do sistema escolhido; não
   apresentar uma resposta generativa como “oficial”.
3. Guardar procedência e estado de revisão no cache, por exemplo: modelo e
   versão, locale solicitado, norma, data e `gerado`/`revisado`/`aprovado`.
4. Revisar por falantes nativos/localizadores, com atenção a nomes próprios,
   polissemia, concordância, regionalismos e pronúncia.
5. Gerar pacotes de produção apenas a partir de entradas com aprovação
   registrada; manter os pacotes atuais como internos.

Validar formato, idioma provável ou resultado de back-translation pode ajudar
a priorizar revisão, mas não garante verdade semântica. Uma segunda IA também
pode concordar com um erro da primeira.

## Referências do projeto

- [Gerador](./gerador_muti.py)
- [Cache atual](./cache_traducoes.json)
- [Relatório de testes](./RELATORIO_TESTES_GERADOR_ANKI.md)
- [Auditoria geral](./AUDITORIA_GERADOR_ANKI.md)
- [Hanyu Pinyin — Ministério da Educação da China (1958)](https://www.moe.gov.cn/jyb_sjzl/ziliao/A19/195802/t19580201_186000.html)
- [ISO 7098 — Romanization of Chinese](https://www.iso.org/obp/ui/en/#iso:std:iso:7098:ed-3:v1:en)
- [ISO 3602 — Romanization of Japanese](https://www.iso.org/obp/ui/en/#iso:std:iso:3602:ed-2:v1:en)
- [ISO 9 — Transliteration of Cyrillic characters](https://www.iso.org/standard/3589.html)
- [ISO 233 — Transliteration of Arabic characters](https://www.iso.org/obp/ui/en/#iso:std:iso:233:ed-1:v1:en)
- [pypinyin: dados de Pinyin, frases e licença MIT](https://github.com/mozillazg/python-pinyin)
- [transliterate](https://github.com/barseghyanartur/transliterate)
- [Licença do transliterate (GPL-2.0-only OR LGPL-2.1-or-later)](https://github.com/barseghyanartur/transliterate#license)
- [PyKakasi — documentação e licença GPL-3.0-or-later](https://pykakasi.readthedocs.io/en/latest/)
