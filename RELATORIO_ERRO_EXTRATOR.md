# Relatório: extração dos 608 blocos e integração dos baralhos

**Data da análise:** 30/09/2026

## Revisão de qualidade do cache de traduções — 01/10/2026

O cache atualizado tinha 17.484 chaves e nenhuma chave JSON duplicada. As traduções de palavras verificadas estavam vinculadas ao ID e à palavra do TSV, sem IDs ausentes no trecho armazenado. Foi encontrado, porém, um problema de apresentação: algumas traduções isoladas continham as formas feminina e masculina concatenadas sem separador, por exemplo `Masiva Masivo`.

A auditoria encontrou 84 casos claros desse padrão em espanhol, 23 em francês e 24 em italiano (131 entradas corrigidas). As formas foram separadas com `/`, sem substituir nem apagar traduções. A normalização também foi integrada ao gerador para novas traduções e para caches já existentes. Ela só atua quando reconhece um par simples de flexões de gênero; traduções compostas legítimas, como `dolor de cabeza`, ficam intactas.

Exemplos após a correção: `Masiva / Masivo`, `spéciale / spécial` e `stanca / stanco`. Isso melhora a leitura, mas não equivale a uma revisão semântica completa por falante nativo nem escolhe automaticamente o gênero exigido pelo contexto da frase.

### Auditoria adicional de palavras isoladas — 01/10/2026

Uma nova varredura das 1.092–1.093 entradas de palavra por idioma encontrou IDs contínuos desde 1, sem traduções vazias, texto explícito de erro, chave apontando para palavra diferente do TSV ou chaves JSON duplicadas. A revisão contextual encontrou estes erros:

- Árabe, ID 603, `final deadline`: a palavra e a frase repetiam `النهائي`; removida a repetição.
- Francês, ID 33, `pain`: corrigido para `douleur` no sentido de dor física; `pain` em francês significa pão.
- Chinês, ID 519, `prefer`: corrigido do inglês não traduzido `prefer` para `更喜欢`.
- Italiano, ID 4, `fine`: corrigido para `bene` no contexto “Everything's fine”.
- Espanhol, IDs 190 e 447, `paramount`: corrigido de inglês não traduzido para `primordial`.
- IDs 850 e 1020, `Paramount`: a frase usa o sentido de “de suma importância”, não o nome próprio. Corrigidas as entradas isoladas nos oito idiomas, usando a tradução apropriada a cada língua.
- Francês, 11 pares de gênero sem separador: IDs 198, 375, 387, 424, 547, 624, 815, 834, 875, 876 e 889. Foi corrigida a regra que não reconhecia pares acentuados terminados em `é`/`ée`.

As correções foram aplicadas ao cache: 33 entradas de palavras isoladas e a frase árabe do ID 603. Uma comparação literal da palavra inglesa com a tradução apontou ainda vários cognatos, empréstimos e nomes próprios legítimos em alemão, francês, espanhol e italiano; esses valores não foram alterados em massa. Repetições em expressões árabes que oferecem traduções alternativas separadas por `/` e preposições repetidas em locuções francesas foram revisadas como construções legítimas, não erros.

### Variantes regionais de francês e espanhol

O `gerador_muti.py` envia `fr` e `es` aos motores Bing, Google e Yandex. Esses códigos não especificam `fr-FR` ou `es-ES`; a voz regional do Edge TTS não determina a variante do texto traduzido. Por isso, a resposta antiga do ID 603 (`date limite finale`) não prova, por si só, que seja francês canadense: a expressão é compreensível nos dois locais.

Para deixar o cartão 603 mais natural na variante desejada, a frase foi atualizada para `C’est préoccupant, d’autant plus que l’échéance finale a été avancée de façon inattendue à ce vendredi.` e a palavra para `échéance finale`. O gerador também normaliza, no cache existente e nas novas traduções, um conjunto explícito de regionalismos reconhecíveis (por exemplo, `cellulaire` → `portable`, `fin de semaine` → `week-end`, `computadora` → `ordenador` e `alberca` → `piscina`), tanto em frases quanto em palavras.

Essa normalização corrige termos conhecidos, mas **não é uma garantia completa de dialeto**: os três motores usados não recebem uma instrução regional explícita por essas chamadas e uma lista lexical não cobre todas as escolhas sintáticas e vocabulares. A simulação encontrou duas traduções espanholas com `computadora(s)`; ambas foram corrigidas no cache, incluindo `desempacar` → `desembalar` no ID 433. Não foram encontradas ocorrências dos termos franceses cobertos nessa varredura. Não se deve interpretar isso como revisão nativa de todas as 17.484 traduções.

## Conclusão

O arquivo-fonte contém os 608 blocos e as 6.080 frases esperadas, numeradas de 1 a 6.080, com dez frases por bloco. No Anki atual também havia 6.080 IDs únicos e sequenciais: as frases não estavam ausentes. O erro identificado era a associação do tema: 31 blocos tinham sido gravados como `Tema Indefinido`, porque o extrator reconhecia somente um formato específico de cabeçalho.

O cabeçalho antigo procurava `Bloco N - Tema:` e encerrava o tema usando uma lista fixa de emojis. No Markdown há variações como `Cenário:`, `Cenário 21:` e títulos descritivos sem a palavra `Tema`. Por isso, apenas 577 cabeçalhos eram reconhecidos; os outros 31 cartões por bloco continuavam no Anki, mas sem o tema correto.

## Blocos que precisavam de correção

| Bloco | IDs no TSV |
|---:|---:|
| 23–24 | 221–240 |
| 171 | 1701–1710 |
| 173–191 | 1721–1910 |
| 193–200 | 1921–2000 |
| 307 | 3061–3070 |

Lista exata: **23, 24, 171, 173, 174, 175, 176, 177, 178, 179, 180, 181, 182, 183, 184, 185, 186, 187, 188, 189, 190, 191, 193, 194, 195, 196, 197, 198, 199, 200 e 307**.

Cada grupo conserva suas dez frases e IDs. Por exemplo, o bloco 23 corresponde aos IDs 221–230 e ao tema “Descrevendo Pessoas (Diálogo de Rotina)”.

## Relação entre os três arquivos

- [`extrator_principal.py`](./extrator_principal.py) lê `blocos/BLOCOS.md` e gera/atualiza `anki_principal_v2.tsv`. Ele não lê nem grava `cache_traducoes.json`.
- [`gerador_muti.py`](./gerador_muti.py) lê o TSV pelas nove colunas: ID, Tema, palavra em inglês, palavra em português, frase em inglês, áudio em inglês, frase em português, áudio em português e IPA. O campo Tema corrigido do TSV é usado nos oito baralhos de idioma.
- `gerador_muti.py` usa `cache_traducoes.json` para as traduções. As chaves são baseadas no ID, na frase em inglês e na palavra; como a correção alterou somente Tema, as chaves existentes continuam válidas.

Na análise, o cache tinha 15.414 entradas. A verificação das chaves contra cada linha do TSV não encontrou lacunas antes do ponto de pausa nem frases/palavras ligadas a outro ID. Ele cobre sequencialmente os IDs 1–964 em árabe, chinês e japonês, e 1–963 em russo, alemão, francês, espanhol e italiano; depois disso, ainda faltam traduções até 6.080. **Não apagar nem recriar esse cache.** Com `APENAS_GERAR_ANKI = False`, o gerador consulta o cache existente antes de traduzir o que falta. A geração de áudio também verifica se cada MP3 já existe e não o substitui.

O checkpoint atual é `220`. O gerador foi ajustado para remontar os pacotes com todos os registros, incluindo os anteriores ao checkpoint; traduções em cache são reutilizadas e áudios existentes são pulados. Se o limite de execução interromper o processamento, ele não empacota um baralho parcial como se estivesse completo.

Os arquivos `TESTE_*.apkg` que já existiam são snapshots da execução anterior e não precisam ser apagados nem servem como prova de conclusão. Ao terminar a tradução completa com `APENAS_GERAR_ANKI = False`, o gerador cria os pacotes completos `Pacote_Fluentli_*.apkg` e o ZIP correspondente. Mantenha o cache durante a geração; apague apenas algum pacote antigo se desejar fazê-lo manualmente, não como requisito para continuar.

## Correções aplicadas

1. A extração agora valida todos os IDs de 1 a 6.080, os 608 temas e dez frases por bloco antes de gerar áudios ou atualizar o TSV.
2. O reconhecimento de tema aceita formatos `Tema` e `Cenário`, além de um título descritivo como fallback. A extração falha explicitamente se algum bloco ou tema não puder ser validado.
3. Foram adicionados os modos `--validar` e `--corrigir-temas`. O segundo atualiza somente a coluna Tema do Anki e não gera áudio nem escreve no cache.
4. O TSV foi corrigido: **310 linhas, distribuídas pelos 31 blocos acima**. As demais oito colunas foram verificadas como inalteradas; os 12.160 arquivos de áudio e `cache_traducoes.json` também permaneceram inalterados.
5. O gerador multi-idioma valida os 6.080 IDs, as nove colunas e a consistência do tema entre as dez frases do bloco. No modo de montagem somente pelo cache, agora interrompe com erro explícito se faltarem traduções, em vez de criar pacotes incompletos silenciosamente.
6. Erros de leitura/gravação do cache agora são reportados; a gravação mantém a tentativa de recuperação temporária para falhas de permissão, mas não ignora falhas definitivas.
7. O timeout do gerador grava o checkpoint e encerra antes de empacotar baralhos parciais; na próxima execução, remonta do registro 1 para que o resultado final contenha todos os cartões, reutilizando as traduções e os áudios que já existem.

## Como continuar com segurança

Para validar a extração sem mexer nos arquivos de áudio:

```powershell
.\.venv\Scripts\python.exe .\extrator_principal.py --validar
```

Para corrigir novamente apenas os temas do TSV, sem gerar áudio:

```powershell
.\.venv\Scripts\python.exe .\extrator_principal.py --corrigir-temas
```

Para continuar gerando os oito idiomas, mantenha `APENAS_GERAR_ANKI = False` em `gerador_muti.py`. O gerador reutiliza traduções do cache e pula MP3s já existentes. Não use o modo somente Anki enquanto o cache estiver incompleto: agora ele interrompe antes de produzir pacotes parciais.
