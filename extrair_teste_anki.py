import json
import os
import genanki

IDIOMAS = {"ar": "Arabe", "zh": "Chines", "ja": "Japones", "ru": "Russo", "de": "Alemao", "fr": "Frances", "es": "Espanhol", "it": "Italiano"}
CACHE_IDIOMAS = {"zh": "zh_CN", "fr": "fr_FR", "es": "es_ES"}


def resumir_ids(ids):
    if not ids:
        return ""
    numeros = sorted({int(numero) for numero in ids})
    intervalos = []
    inicio = anterior = numeros[0]
    for numero in numeros[1:]:
        if numero == anterior + 1:
            anterior = numero
            continue
        intervalos.append(str(inicio) if inicio == anterior else f"{inicio}-{anterior}")
        inicio = anterior = numero
    intervalos.append(str(inicio) if inicio == anterior else f"{inicio}-{anterior}")
    return ", ".join(intervalos)

# Keep preview fields aligned with the production generator.
MODELO_POLIGLOTA = genanki.Model(
    1987392402,
    'Modelo Fluentli Multi-Idiomas Preview Completo',
    fields=[
        {'name': 'Numero'},
        {'name': 'Tema'},
        {'name': 'PalavraIngles'},
        {'name': 'FraseIngles'},
        {'name': 'IdiomaAlvo'},
        {'name': 'FraseAlvo'},
        {'name': 'PalavraAlvo'},
        {'name': 'TransliteracaoPalavra'},
        {'name': 'Transliteracao'},
        {'name': 'RomanizacaoPalavra'},
        {'name': 'Romanizacao'},
        {'name': 'AudioAlvo'},
        {'name': 'PalavraPortugues'},
        {'name': 'FrasePortugues'},
    ],
    templates=[{
        'name': 'Card Poliglota Direto',
        'qfmt': '''
            <div style="font-family: Arial; text-align: center; margin-top: 20px;">
                <div style="font-size: 12px; color: #b03a2e; font-weight: bold; margin-bottom: 12px;">MATERIAL INTERNO - CONTEUDO GERADO POR IA, NAO REVISADO</div>
                <div style="font-size: 14px; color: #7f8c8d; margin-bottom: 15px; font-weight: bold;">{{Tema}} - {{IdiomaAlvo}}</div>
                <div style="font-size: 24px; margin-bottom: 15px; color: #2c3e50;">{{FraseAlvo}}</div>
                <div style="font-size: 18px; font-weight: bold; color: #e67e22; margin-bottom: 15px;">{{PalavraAlvo}}</div>
                {{#TransliteracaoPalavra}}
                    <div style="color: #7f8c8d; font-size: 12px;">Transliteracao tecnica da palavra</div>
                    <div style="font-style: italic; font-size: 16px;">{{TransliteracaoPalavra}}</div>
                {{/TransliteracaoPalavra}}
                {{#RomanizacaoPalavra}}
                    <div style="color: #7f8c8d; font-size: 12px;">Como ler a palavra</div>
                    <div style="font-style: italic; font-size: 18px; margin-bottom: 12px;">{{RomanizacaoPalavra}}</div>
                {{/RomanizacaoPalavra}}
                {{#Transliteracao}}
                    <div style="color: #7f8c8d; font-size: 12px;">Transliteracao tecnica da frase</div>
                    <div style="font-style: italic; font-size: 16px;">{{Transliteracao}}</div>
                {{/Transliteracao}}
                {{#Romanizacao}}
                    <div style="color: #7f8c8d; font-size: 12px;">Como ler a frase</div>
                    <div style="font-style: italic; font-size: 22px; margin-bottom: 20px;">{{Romanizacao}}</div>
                {{/Romanizacao}}
                <div>{{AudioAlvo}}</div>
            </div>
        ''',
        'afmt': '''
            {{FrontSide}}
            <hr id="answer" style="border-top: 1px solid #ccc; margin: 25px 0;">
            <div style="font-size: 22px; color: #2ecc71; text-align: center;">{{FrasePortugues}}</div>
            <br>
            <div style="font-size: 18px; color: #e65729; text-align: center;">Palavra em portugues: {{PalavraPortugues}}</div>
        ''',
    }],
    css='''.card {
        font-family: arial;
        font-size: 20px;
        line-height: 1.5;
        text-align: center;
        color: black;
        background-color: white;
    }''',
)

# 1. Lê o seu Cache atual
with open('cache_traducoes.json', 'r', encoding='utf-8') as f:
    cache = json.load(f)

# 2. Lê a base TSV
with open('anki_principal_v2.tsv', 'r', encoding='utf-8') as f:
    todas_linhas = f.readlines()
linhas = todas_linhas

baralhos = {lang: genanki.Deck(abs(hash(f"Fluentli_{lang}")) % (10**10), f"Fluentli TESTE - {nome}") for lang, nome in IDIOMAS.items()}
cartas_incompletas = {lang: [] for lang in IDIOMAS}
audios_por_idioma = {lang: [] for lang in IDIOMAS}
audios_ausentes = {lang: [] for lang in IDIOMAS}
progresso_cache = {
    lang: {"completas": 0, "pendencias": {"frase e palavra": [], "frase": [], "palavra": []}}
    for lang in IDIOMAS
}

for linha in todas_linhas:
    partes = linha.rstrip('\n').split('\t')
    if len(partes) < 7:
        continue
    num = partes[0].strip()
    palavra_en = partes[2].strip()
    frase_en = partes[4].strip()
    for lang in IDIOMAS:
        cache_lang = CACHE_IDIOMAS.get(lang, lang)
        frase_alvo = cache.get(f"{num}_{frase_en}_{cache_lang}")
        palavra_alvo = cache.get(f"palavra_{num}_{palavra_en.lower()}_{cache_lang}")
        if frase_alvo and palavra_alvo:
            progresso_cache[lang]["completas"] += 1
        elif not frase_alvo and not palavra_alvo:
            progresso_cache[lang]["pendencias"]["frase e palavra"].append(num)
        elif not frase_alvo:
            progresso_cache[lang]["pendencias"]["frase"].append(num)
        else:
            progresso_cache[lang]["pendencias"]["palavra"].append(num)

# 3. Monta as cartas do Anki apenas para o que já existe no Cache
registros_processados = 0
linhas_invalidas = []

for numero_linha, linha in enumerate(linhas, start=1):
    partes = linha.rstrip('\n').split('\t')
    if len(partes) < 7:
        linhas_invalidas.append(numero_linha)
        continue
    registros_processados += 1
    
    num, tema, palavra_en, palavra_pt, frase_en = partes[0].strip(), partes[1].strip(), partes[2].strip(), partes[3].strip(), partes[4].strip()
    frase_pt = partes[6].strip()
    
    for lang in IDIOMAS.keys():
        cache_lang = CACHE_IDIOMAS.get(lang, lang)
        frase_alvo = cache.get(f"{num}_{frase_en}_{cache_lang}")
        palavra_alvo = cache.get(f"palavra_{num}_{palavra_en.lower()}_{cache_lang}")
        
        chave_frase = f"{num}_{frase_en}_{cache_lang}"
        chave_palavra = f"palavra_{num}_{palavra_en.lower()}_{cache_lang}"
        transliteracao = cache.get(f"translit_{chave_frase}", "") or ""
        transliteracao_palavra = cache.get(f"translit_{chave_palavra}", "") or ""
        romanizacao = cache.get(f"romanizacao_{chave_frase}", "") or ""
        romanizacao_palavra = cache.get(f"romanizacao_{chave_palavra}", "") or ""

        faltantes = []
        if not frase_alvo:
            faltantes.append("frase")
        if not palavra_alvo:
            faltantes.append("palavra")
        if lang in {"ar", "ru"}:
            if not transliteracao:
                faltantes.append("transliteracao da frase")
            if not transliteracao_palavra:
                faltantes.append("transliteracao da palavra")
        if lang in {"ar", "zh", "ja", "ru"}:
            if not romanizacao:
                faltantes.append("romanizacao da frase")
            if not romanizacao_palavra:
                faltantes.append("romanizacao da palavra")
        if faltantes:
            cartas_incompletas[lang].append((num, faltantes))
            continue

        caminho_audio = os.path.join(
            "audios_poliglota",
            lang,
            f"{lang}_{num}.mp3",
        )
        if os.path.isfile(caminho_audio) and os.path.getsize(caminho_audio) > 0:
            audio_alvo = f"[sound:{lang}_{num}.mp3]"
            audios_por_idioma[lang].append(caminho_audio)
        else:
            audio_alvo = ""
            audios_ausentes[lang].append(num)

        nota = genanki.Note(
            model=MODELO_POLIGLOTA,
            fields=[
                num,
                tema,
                palavra_en,
                frase_en,
                IDIOMAS[lang],
                frase_alvo,
                palavra_alvo,
                transliteracao_palavra,
                transliteracao,
                romanizacao_palavra,
                romanizacao,
                audio_alvo,
                palavra_pt,
                frase_pt,
            ],
        )
        baralhos[lang].add_note(nota)

# 4. Exporta os arquivos .apkg com um resumo detalhado por idioma
print(
    f"Base processada: {len(linhas)} linhas lidas, "
    f"{registros_processados} registros v\u00e1lidos."
)
if linhas_invalidas:
    print(
        f"Linhas ignoradas por terem menos de 7 colunas: "
        f"{', '.join(map(str, linhas_invalidas))}"
    )

registros_base_validos = sum(
    len(linha.rstrip('\n').split('\t')) >= 7
    for linha in todas_linhas
)
print(f"\nProgresso do cache na base completa ({registros_base_validos} registros):")
for lang, status in progresso_cache.items():
    completas = status["completas"]
    pendentes = registros_base_validos - completas
    print(f"  {IDIOMAS[lang]} ({lang}): {completas}/{registros_base_validos} completas; {pendentes} pendentes.")
    for campo, ids in status["pendencias"].items():
        if ids:
            print(f"    Sem {campo}: {len(ids)}; IDs: {resumir_ids(ids)}")

for lang, baralho in baralhos.items():
    incompletas = cartas_incompletas[lang]
    prontas = len(baralho.notes)
    percentual = prontas / registros_processados * 100 if registros_processados else 0
    nome_arquivo = f"Pacote_TESTE_{lang}.apkg"

    print(f"\n{IDIOMAS[lang]} ({lang}): {prontas}/{registros_processados} cartas prontas ({percentual:.1f}%).")
    if prontas:
        genanki.Package(
            baralho,
            media_files=audios_por_idioma[lang],
        ).write_to_file(nome_arquivo)
        print(f"  Exportado: {nome_arquivo} - {prontas} cartas com os campos disponiveis.")
    else:
        print(f"  N\u00e3o exportado: nenhuma carta completa para {lang}.")

    if incompletas:
        pendencias_por_campo = {}
        for numero, campos in incompletas:
            for campo in campos:
                pendencias_por_campo.setdefault(campo, []).append(numero)
        print(f"  Cartas omitidas por campos obrigatorios ausentes: {len(incompletas)}.")
        for campo, ids in pendencias_por_campo.items():
            print(f"    Sem {campo}: {len(ids)} - IDs: {resumir_ids(ids)}")
    else:
        print("  Campos obrigatorios: completos.")

    if audios_ausentes[lang]:
        ids_audio = audios_ausentes[lang]
        print(
            f"  Audio indisponivel (carta exportada sem som): {len(ids_audio)} "
            f"- IDs: {resumir_ids(ids_audio)}"
        )
    else:
        print("  Audio: disponivel para todas as cartas exportadas.")
