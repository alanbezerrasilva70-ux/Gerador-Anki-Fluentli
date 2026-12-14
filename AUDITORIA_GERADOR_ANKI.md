# Auditoria do gerador de decks Anki

**Data:** 2026-10-02  
**Arquivos verificados:** `gerador_muti.py`, `anki_principal_v2.tsv`,
`cache_traducoes.json`, `requirements.txt` e `test_gerador_muti.py`.

## Conclusão executiva

O TSV passou nas verificações estruturais que o gerador executa: há 6.080
registros, todos com nove colunas e IDs sequenciais de 1 a 6.080. Isso confirma
formato e sequência, não a exatidão linguística do conteúdo.

**O gerador não oferece garantia de tradução correta, romanização correta ou
prontidão comercial.** Usa um modelo generativo para traduções e, para árabe,
vocalização; japonês recebe leituras em kana geradas pelo modelo. Pinyin, a
conversão kana→romaji, a romanização árabe e a transliteração russa são feitas
localmente. As leituras contextuais geradas por IA e as regras de romanização
precisam de revisão. Não há validação semântica automática; o schema JSON
limita o formato, não comprova a verdade linguística.

No momento da auditoria, `cache_traducoes.json` contém 54 chaves: os registros
1 e 2 têm 24 chaves cada (frase, palavra e transliteração para oito idiomas);
o registro 3 tem seis chaves. Portanto, o cache cobre apenas parte dos três
primeiros registros, não a base inteira.

**Recomendação:** não publicar os decks como conteúdo revisado ou confiável sem
um processo de validação linguística. Não rode uma geração completa esperando
que o script, sozinho, detecte traduções ou romanizações inventadas.

## Como o fluxo funciona

1. O programa abre `anki_principal_v2.tsv` como texto UTF-8
   (`gerador_muti.py`, `processar_banco_dados`).
2. Cada linha é dividida por tabulação. A validação requer nove colunas,
   exatamente 6.080 linhas, IDs consecutivos e o mesmo tema em cada grupo de
   dez registros (`validar_base_anki`).
3. As colunas são usadas assim:

   | Coluna | Conteúdo | Uso no gerador |
   |---|---|---|
   | 1 | ID | Identificador sequencial |
   | 2 | Tema | Campo do card |
   | 3 | Palavra em inglês | Palavra-alvo e parte da chave do cache |
   | 4 | Palavra em português | Verso do card |
   | 5 | Frase em inglês | Entrada para tradução e parte da chave do cache |
   | 6 | Áudio em inglês | Não é usado pelo gerador |
   | 7 | Frase em português | Verso do card |
   | 8 | Áudio em português | Não é usado pelo gerador |
   | 9 | Pronúncia em inglês | Não é usada pelo gerador |

4. O cache é lido de `cache_traducoes.json`. Para cada registro e cada um dos
   oito idiomas configurados, o script procura uma frase traduzida e uma
   palavra traduzida. Se ambas existirem, forem textos não vazios e não
   contiverem o marcador de erro, considera o par utilizável.
5. Quando falta uma dessas traduções, o gerador solicita à API da xAI (Grok) a frase e a
   palavra isolada. A resposta passa por parsing JSON e validação de campos;
   se válida, frase e palavra são gravadas no cache.
6. O Grok fornece também diacríticos de leitura árabe e kana de leitura
   japonesa; esses dois resultados são convertidos localmente para letras
   latinas. `pypinyin` gera Pinyin com tons para mandarim; uma tabela local
   translitera russo. O card exibe romanização da palavra e da frase.
7. O script gera áudio para a frase traduzida com Edge TTS e monta um card por
   idioma. A frase portuguesa e a palavra portuguesa do TSV são mostradas no
   verso.
8. Ao final, tenta gravar até oito decks (somente os que têm cards) e um ZIP
   com decks, áudios e cache.

Uma geração completa representa até **48.640 cards** (6.080 registros × oito
idiomas). O gerador agora agrupa até dez registros por solicitação e pede à
xAI somente os pares de registro/idioma que faltam no cache. Com o cache
vazio, isso reduz o máximo teórico de 48.640 chamadas individuais para cerca de
**608 chamadas em lote**. O lote pode conter até 80 traduções e leituras
auxiliares; limites de tokens e respostas inválidas ainda podem exigir retomar
ou dividir o trabalho. O agrupamento reduz solicitações, mas não aumenta nem
remove os limites nem eventuais custos da API xAI.

## Riscos encontrados

### Críticos para qualidade linguística

- **Romanização é guia automático, não autoridade de pronúncia.** Mandarim
  usa `pypinyin`; japonês usa leitura em katakana solicitada ao Grok e
  conversão local para Hepburn; árabe usa texto com harakāt solicitado ao
  Grok e mapeamento local; russo usa uma tabela prática, sem acento tônico.
  Todas as saídas exigem revisão, especialmente kanji, vocalização árabe,
  nomes próprios e tonicidade russa.
- **O cache pode perpetuar respostas incorretas.** Uma vez presentes frase e
  palavra, elas são reutilizadas sem avaliação linguística. A validação de
  cache completo verifica presença e marcadores, não a qualidade linguística;
  agora ela é executada antes do empacotamento em geração normal e também no
  modo de usar somente o cache.
- **As normalizações regionais são substituições heurísticas.** O código
  contém regras de vocabulário francês/espanhol. Elas não equivalem a solicitar
  e revisar uma tradução nativa de `fr-FR` ou `es-ES`, e podem alterar contexto,
  concordância ou sentido. Essas funções não são mais aplicadas automaticamente
  no caminho principal de geração.
- **A normalização de gênero é heurística.** Mesmo limitada a pares de formas
  com sufixos conhecidos, a regra pode não entender a gramática completa de
  uma frase; por isso a normalização ampla não deve ser tratada como revisão
  linguística.

### Críticos para integridade do resultado

- **A falha de tradução podia ser ignorada no loop.** A execução continuava
  para o próximo idioma/registro e não verificava todos os cards antes de
  empacotar. A seção “Ajustes aplicados após a auditoria” registra as proteções
  adicionadas depois deste diagnóstico.
- **“Cache completo” não significa “conteúdo aprovado”.** A validação atual
  verifica campos de frase e palavra; não verifica a romanização, a língua
  detectada, correspondência de significado nem revisão humana.
- **O identificador dos decks é instável entre execuções.** O ID é calculado
  com `hash(...)`, cujo resultado pode mudar entre processos Python. Isso pode
  fazer o Anki tratar execuções do mesmo deck como decks diferentes.
- **O mecanismo de retomada descrito nos comentários não retoma do checkpoint.**
  `linha_inicial` é sempre zero, e o arquivo `progresso.txt` não é lido nesse
  fluxo. A execução recomeça no primeiro registro e depende do cache para
  evitar chamadas repetidas.

### Instalação e operação

- `requirements.txt` declara `google-genai`, usado pelo gerador e pelo revisor,
  além de `pydantic` para os schemas JSON estruturados.
- O gerador e o revisor foram migrados de `google.generativeai` para
  `google-genai`; o fluxo mantém o modelo `gemini-2.5-flash`, temperatura zero
  e validação estruturada em JSON. Ainda é necessário testar uma chamada real
  após instalar a dependência e configurar uma chave válida.
- `pypinyin` agora consta em `requirements.txt` e é usado para Pinyin. Outros
  conversores ainda não são dependências ativas.
- O limite está definido como `500 * 3600` segundos (500 horas), embora o
  comentário diga 5,5 horas.
- A geração de áudio repete indefinidamente em caso de erro. Uma falha
  persistente de rede/serviço pode deixar o processo preso sem terminar.

## Testes executados

Na auditoria inicial, 12 testes foram executados: nove passaram, dois deram
erro e um falhou por asserção. Após investigar e corrigir as causas e adicionar
testes de Pinyin, romanização, locale, provedor xAI e processamento em lote, a
suíte contém 29 testes. Consulte o relatório para o resultado e os limites de
cada verificação.

## O que é necessário antes de comercializar

1. Corrigir os defeitos de integridade: impedir a publicação/empacotamento se
   qualquer tradução ou card estiver faltando; usar IDs estáveis; corrigir
   retomada, dependências e política de timeout.
2. Revisar e validar a leitura/romanização de cada idioma com especialistas.
   As convenções práticas atuais não devem ser descritas como certificadas ou
   oficiais, e as saídas de IA devem permanecer marcadas como não revisadas.
3. Armazenar a procedência de cada valor (modelo/versão, data, idioma/locale,
   prompt e estado de revisão) e separar “gerado” de “aprovado”.
4. Adicionar verificações automáticas para JSON/schema, campos vazios,
   idioma, caracteres inesperados, alinhamento palavra/frase e cobertura
   completa. Elas reduzem erros, mas não substituem revisão linguística.
5. Fazer revisão por falantes nativos/localizadores por idioma e um processo de
   amostragem contínua com correção e reprocessamento do cache. Para um produto
   pago, revisão automatizada isolada não permite prometer zero erro.
6. Corrigir e ampliar os testes para cobrir cache parcial, falhas de API,
   interrupção antes do pacote final, estabilidade de IDs e resultados de
   romanização.

## Ajustes de segurança aplicados após a auditoria

- O Grok recebe instruções de locale explícitas para mandarim simplificado
  da China continental (`zh-CN`), francês da França (`fr-FR`) e espanhol da
  Espanha (`es-ES`). As chaves de cache desses idiomas agora incluem o locale,
  para que traduções antigas salvas apenas como `zh`, `fr` ou `es` não sejam
  consideradas traduções geradas com a nova especificação.
- Timeout/conexão e outros erros transitórios são repetidos com espera
  crescente; erros HTTP permanentes como chave inválida ou modelo não
  encontrado interrompem sem repetir a mesma chamada. O LM Studio não é
  acionado automaticamente: é preciso habilitar explicitamente
  `LM_STUDIO_FALLBACK=1`. Isso evita mascarar erros de configuração da API xAI.
- Antes de criar pacotes, o programa exige frase e palavra válidas para todos
  os registros/idiomas e um card por registro em cada deck. Se a validação
  falhar, o script não cria os pacotes finais. Traduções concluídas continuam
  salvas no cache para retomada.
- O processamento em lote envia até dez registros por requisição, incluindo
  somente os pares idioma/registro incompletos. Respostas estruturadas são
  identificadas por ID e idioma, validadas com as mesmas regras linguísticas e
  gravadas no cache ao final de cada lote. Respostas incompletas interrompem o
  fluxo; itens não retornados não são marcados como concluídos. Limites,
  disponibilidade e preços da API xAI continuam externos ao gerador; lotes não
  garantem uso gratuito.
- A romanização da palavra e da frase é produzida localmente. Mandarim usa
  `pypinyin`; japonês usa leitura kana gerada pelo Grok e conversão Hepburn
  local; árabe usa vocalização gerada pelo Grok e conversão local; russo usa
  uma tabela didática local. Harakāt/leitura kana ausentes ou árabe que não
  corresponda ao texto traduzido interrompem o processamento. Isso não prova
  que a leitura fornecida pela IA esteja correta.
- Os nomes dos decks e do ZIP levam `INTERNO_NAO_REVISADO`; cada card exibe um
  aviso de que o conteúdo foi gerado por IA e não foi revisado. Isso se aplica
  também às traduções, não apenas às romanizações.
- O usuário informou que realizou uma geração integral com o Gemini antes da
  migração para Grok. Essa execução não foi repetida durante esta atualização.
  Nenhum arquivo `.apkg`
  foi localizado no workspace, então a integridade, a contagem de cards e a
  qualidade linguística do resultado integral não puderam ser validadas
  independentemente nesta sessão.

### Configuração do provedor xAI

- Configure `XAI_API_KEY` (ou `GROK_API_KEY`) nas variáveis de ambiente do
  Windows antes de abrir/reiniciar o VS Code. O código nunca deve conter a
  chave. `XAI_MODEL` pode substituir o padrão `grok-4.7`.
- A API xAI é distinta do produto de chat Grok e tem sua própria autenticação,
  acesso a modelos e cobrança por uso. Confira a conta e a tabela oficial de
  preços antes de iniciar uma geração integral.
- A chave Groq que estava hard-coded foi removida. Como ficou exposta no
  arquivo-fonte, deve ser revogada no painel Groq; apagar do arquivo não torna
  segura uma chave já exposta.

Essas proteções evitam avançar silenciosamente com falhas e reduzem mistura
regional, mas **não provam que uma tradução está correta nem certificam uma
romanização**. Para material comercial, escolha um padrão de romanização por
idioma, use ferramentas que implementem esse padrão quando disponíveis e faça
revisão especializada dos casos ambíguos. Conteúdo gerado por IA deve continuar
marcado como não revisado até passar por esse processo.

## Referências do projeto

- [Gerador](./gerador_muti.py)
- [Base TSV](./anki_principal_v2.tsv)
- [Cache atual](./cache_traducoes.json)
- [Dependências](./requirements.txt)
- [Testes](./test_gerador_muti.py)
- [Documentação oficial da API xAI](https://docs.x.ai/overview)
- [Modelos e preços oficiais xAI](https://docs.x.ai/developers/models)
