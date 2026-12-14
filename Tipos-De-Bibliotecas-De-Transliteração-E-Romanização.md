Vou organizar a resposta em partes para cobrir tudo com clareza e profundidade:

1. Usar transliteração e romanização juntos no mesmo aplicativo
É possível usar os dois juntos?
Sim, é possível e até recomendável usar transliteração e romanização em campos separados para o mesmo texto, especialmente em um aplicativo educacional de idiomas.
Como organizar?

Flashcards ou interface de aprendizado:  
Exibir a transliteração (mais técnica, precisa, com símbolos especiais) em um campo, geralmente acima ou ao lado.  
Exibir a romanização (mais simples, fonética, fácil para iniciantes) em outro campo, geralmente abaixo ou em destaque para facilitar a leitura.



Por que separar?

A transliteração ajuda usuários avançados a entender sons específicos e a escrita original.  
A romanização ajuda iniciantes a pronunciar e memorizar sem se confundir com símbolos complexos.

Misturar na mesma frase?

Não é recomendado misturar transliteração e romanização dentro da mesma frase, pois pode confundir o usuário.  
Use uma abordagem clara e consistente para cada campo.


2. Tipos de transliteração e romanização para os idiomas citados



Idioma
Transliteração (padrão profissional)
Romanização (padrão profissional)



Árabe
DIN 31635, ALA-LC, ISO 233
Buckwalter (computacional), romanização fonética simplificada


Chinês
Não aplicável (ideogramas)
Pinyin (oficial), Wade-Giles (antigo)


Japonês
Não aplicável (silabários e kanji)
Hepburn (mais usado), Kunrei-shiki, Nihon-shiki


Russo
ISO 9, GOST, ALA-LC
BGN/PCGN (mais fonética para falantes do inglês)



3. Bibliotecas Python gratuitas recomendadas para transliteração e romanização



Idioma
Biblioteca Python recomendada
Comentários



Árabe
camel-tools
Biblioteca robusta para análise e transliteração do árabe.


Chinês
pypinyin
Converte caracteres chineses em Pinyin.


Japonês
SudachiPy
Análise morfológica e romanização do japonês.


Russo
transliterate
Suporta transliteração do cirílico para o latino.


Multilíngue
Aksharamukha
Suporta transliteração entre vários sistemas de escrita.



4. Sobre a biblioteca que você usou (sudachipy, camel-tools, ruaccent, pypinyin)

Essas são boas bibliotecas, mas cada uma é especializada em um idioma.  
A transliteração/romanização profissional exige uso correto e padronizado dos sistemas, o que pode não estar garantido em todas as bibliotecas.  
A opção 2 que você mostrou parece resultado de uma transliteração mal configurada ou de uma biblioteca que não segue padrões profissionais.


5. Exemplo prático para árabe (frase dada)



Tipo
Exemplo (frase: نعم، إنه على بعد بلوكين فقط من هنا.)



Transliteração (ALA-LC)
naʿam, ʾinnahu ʿalā buʿdi bulūkayni faqaṭ min hunā


Romanização (simplificada)
na'am, innahu 'ala bu'di bulukayn faqat min huna



6. Resumo e recomendação para seu aplicativo

Use dois campos separados:  
Campo 1: Transliteração profissional (com símbolos especiais).  
Campo 2: Romanização simples e fonética (para iniciantes).


Não misture os dois na mesma frase.  
Use bibliotecas especializadas para cada idioma e valide os resultados.  
Para o árabe, camel-tools é uma boa opção para transliteração.  
Para chinês, pypinyin é padrão para romanização.  
Para japonês, SudachiPy é recomendado.  
Para russo, transliterate é uma boa biblioteca.


