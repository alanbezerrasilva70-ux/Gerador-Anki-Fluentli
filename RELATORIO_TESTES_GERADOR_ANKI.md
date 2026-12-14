# Relatório de testes e melhorias do gerador Anki

**Data da execução:** 2026-10-03  
**Escopo:** `gerador_muti.py`, `test_gerador_muti.py`,
`anki_principal_v2.tsv` e `cache_traducoes.json`.

## Resultado geral

| Verificação | Resultado |
|---|---|
| Compilação sintática dos arquivos Python migrados | Aprovada |
| Diagnósticos Pylance nos arquivos Python migrados | Nenhum erro reportado |
| Leitura/validação do TSV pelo próprio código | Aprovada: 6.080 registros |
| Leitura do cache JSON | Aprovada: 54 entradas |
| Suíte `unittest` | 29 testes: aprovados |
| Chamada real à API xAI | Não executada; exige uma chave xAI válida no ambiente |
| Geração integral | Não executada; requer validação de custo/cota e revisão do cache |

O TSV tem nove colunas por registro e IDs em sequência de 1 a 6.080. O cache
verificado contém os registros 1 e 2 completos e parte do registro 3. Esses
testes confirmam estrutura e comportamento do código; **não provam que uma
tradução ou romanização esteja linguisticamente correta**.

O usuário informou que uma geração integral com Gemini foi realizada antes da
mudança de provedor. Nesta sessão não repetimos a geração. O cache presente no workspace ainda contém
54 chaves referentes apenas aos três primeiros registros e nenhum arquivo
`.apkg` foi localizado. Portanto, estes arquivos locais não são evidência da
geração integral informada; não foi possível confirmar a quantidade final de
cards nem inspecionar os decks. A geração pode ter sido feita em outro
diretório ou ambiente.

## Como reproduzir os testes

No PowerShell, na pasta do projeto:

```powershell
.\.venv\Scripts\python.exe -m unittest test_gerador_muti -v
```

O comando executado após as correções do provedor terminou com:

```text
Ran 29 tests
OK
```

## Testes aprovados: 29

Os testes aprovados verificaram:

- normalização de formas de gênero em espanhol, francês e italiano;
- substituições regionais auxiliares para francês e espanhol;
- extração dos campos de uma linha TSV, inclusive pontuação;
- rejeição de cache JSON corrompido;
- preservação de traduções alternativas separadas por vírgula ou barra;
- romanização local de mandarim com tons e pontuação, incluindo leituras em
  expressões de teste;
- romanização árabe dependente de harakāt, falha se as vogais estiverem
  ausentes ou se a forma vocalizada alterar o texto traduzido;
- aceitação de shadda junto com vogais em ordens válidas de sinais;
- conversão local de leitura japonesa em katakana para Hepburn e conversão
  russa com convenção legível para estudantes;
- configuração de texto e voz do francês da França (`fr-FR`), não francês
  canadense;
- chamada xAI simulada usando modelo configurável e resposta JSON;
- orientação clara para configurar `XAI_API_KEY`/`GROK_API_KEY`;
- interrupção imediata para `model_not_found` HTTP 404, sem retry e sem acionar
  o fallback local;
- repetição simulada de falha de rede transitória antes de avançar;
- geração simulada em lotes de até dez registros, com identificação por ID e
  idioma, validação de resposta parcial e preservação de traduções árabes já
  existentes ao acrescentar harakāt; itens válidos são preservados no cache
  quando outro item do mesmo lote falha;
- rejeição de cache japonês que ainda não contém leitura em kana;
- rejeição de cache incompleto no modo “somente Anki”;
- regras existentes de cache regional e salvamento atômico;
- exigência das novas chaves de cache com locale (`fr_FR`, `es_ES`, `zh_CN`);
- indicação visual de conteúdo interno e não revisado nos cards.

As respostas xAI nesses testes foram simuladas. Nenhum teste contatou o serviço
ou avaliou uma tradução contra um dicionário, corpus ou revisor humano.
O modelo padrão configurado é `grok-4.7`; confirme o acesso na sua conta xAI.

## Causas das falhas encontradas e correções

1. **A função de romanização estava dentro de uma string.** O código não a
   definia como função, então o teste recebia `AttributeError`. Foi criada uma
   função ativa: usa `pypinyin` para mandarim, mapeamento local para russo e
   árabe vocalizado e conversão de kana para romaji Hepburn para japonês.
   Vocalização árabe e leitura kana japonesa são solicitadas no mesmo lote
   JSON que contém as traduções.

2. **O teste de normalização de cache usava a assinatura antiga.** A função
   exigia `registros`, embora essa lógica não precisasse de dados do TSV.
   A função foi simplificada e o argumento passou a ser opcional.

3. **A normalização apagava uma das formas de gênero.** A implementação
   retornava somente a primeira forma; o teste e a necessidade linguística
   exigem preservar as duas quando o par corresponde a um padrão restrito.
   Agora produz, por exemplo, `Masiva / Masivo` para pares compatíveis e não
   altera expressões não identificadas com segurança.

4. **Uma chamada de teste revelou incompatibilidade com a versão instalada de
   `pypinyin`.** `lazy_pinyin` não aceita o argumento `heteronym`. O argumento
   foi removido e a conversão foi verificada novamente com os testes locais.
5. **A limpeza da palavra descartava alternativas por vírgula ou barra.** A
   pontuação não prova duplicação; essa limpeza foi removida para preservar
   conteúdo lexical válido.

## Defeitos identificados e melhorias implementadas

| Antes | Mudança | O que a mudança protege | O que não prova |
|---|---|---|---|
| A tradução podia retornar um marcador de erro que fazia o loop pular o idioma e continuar. | Erros não são convertidos em uma resposta com formato de sucesso; falhas permanentes ou desconhecidas interrompem o processamento. | Não avançar silenciosamente após falha. | A validade semântica de uma resposta que passou pelo formato. |
| Erros transitórios não tinham uma política de retry que impedisse o avanço. | Timeout, falha de conexão, 429 e alguns 5xx são repetidos com espera crescente até obter resposta. | Não pular o registro/idioma por falhas transitórias conhecidas. | Que a quota eventualmente volte ou que o provedor fique disponível. |
| Cache era aceito se a frase estivesse preenchida, ainda que a palavra tivesse um marcador de falha. | Frase e palavra precisam ser textos não vazios e não conter o marcador de erro. | Uso de valores vazios ou marcados como erro. | Que os textos estejam corretos. |
| Não havia verificação final global dos cards antes dos pacotes. | O código valida todas as traduções necessárias e exige 6.080 cards por deck antes de empacotar. | Bloqueia pacote incompleto por falta de frase, palavra ou card. | Qualidade linguística de cada card. |
| As chaves `zh`, `fr` e `es` não registravam região solicitada. | Novas chaves usam `zh_CN`, `fr_FR` e `es_ES`; as instruções especificam China continental, França e Espanha. | Evita reutilizar automaticamente conteúdo antigo sem proveniência de locale como se fosse produzido para esses locais. | Que o modelo respeite o locale em todos os casos. |
| O modelo gerava romanizações sem política separada por sistema de escrita. | Romanização é convertida localmente; o modelo fornece harakāt árabes e kana japonês como entradas auxiliares, validadas estruturalmente antes da conversão. | Evita tratar texto latino livre do modelo como transliteração oficial; evita gerar silenciosamente romanização árabe sem vogais. | Que a tradução, vocalização árabe ou leitura de kanji estejam corretas; que o russo tenha acento tônico correto. |
| O pacote não sinalizava a falta de revisão. | Nome dos arquivos e aviso no card identificam material interno/não revisado. | Reduz o risco de confundir um resultado de desenvolvimento com um produto aprovado. | Impede tecnicamente que alguém distribua o arquivo. |

## Limites e riscos ainda abertos

- Erros de lote são repetidos no máximo três vezes. Erros permanentes xAI,
  como HTTP 400/401/403/404/422, interrompem imediatamente sem retries; uma
  falha interrompe a geração antes da publicação e o cache concluído pode ser
  reaproveitado ao executar novamente.
- O pipeline envia até dez registros por chamada, com todos os pares de
  idioma/registro ausentes nesse grupo. Para cache vazio, o teto teórico cai de
  48.640 chamadas para cerca de 608. Isso reduz o consumo de solicitações, mas
  não remove limites nem custos da API xAI. Cada lote concluído é salvo no
  cache e pode ser reaproveitado após interrupção.
- A indicação de região é uma instrução ao modelo, não uma garantia. A revisão
  especializada continua necessária para material comercial.
- Pinyin é convertido localmente; russo usa uma tabela simples sem acento
  tônico; japonês depende da leitura em kana do Grok; árabe depende da
  vocalização em harakāt do Grok. Todas podem conter erros e exigem revisão.
- A validação árabe aceita shadda antes ou depois da vogal curta, pois ambas
  as ordenações de sinais combinantes ocorrem em texto Unicode. A forma-base
  continua comparada à tradução para impedir divergência lexical.
- O gerador usa o SDK OpenAI compatível com o endpoint oficial xAI (`https://api.x.ai/v1`),
  `XAI_API_KEY` ou `GROK_API_KEY` e modelo padrão `grok-4.7`. O fallback LM
  Studio está desabilitado por padrão e só é ativado com
  `LM_STUDIO_FALLBACK=1`. Testes simulados validam a chamada, não uma conexão
  ou tradução real.
- Embora o usuário informe ter feito uma geração integral, o resultado não foi
  reaberto nem validado nesta sessão. Sem os arquivos `.apkg` no workspace, a
  contagem real de cards e o conteúdo gerado seguem sem confirmação
  independente. Mantenha os pacotes como internos e não revisados até inspeção
  linguística.
- A antiga chave Groq que estava escrita no código foi removida. Como uma chave
  hard-coded fica exposta, ela deve ser revogada no painel Groq. A chave xAI
  deve ser configurada somente no ambiente, nunca no fonte.
- Cache legado de árabe sem harakāt e japonês sem leituras em kana será tratado
  como incompleto para esses idiomas e completado por novas respostas do Grok;
  as entradas antigas não são apagadas.

## Artefatos relacionados

- [Auditoria geral do gerador](./AUDITORIA_GERADOR_ANKI.md)
- [Guia de transliteração e locales](./GUIA_TRANSLITERACAO_E_LOCALES.md)
- [Gerador](./gerador_muti.py)
- [Testes](./test_gerador_muti.py)
