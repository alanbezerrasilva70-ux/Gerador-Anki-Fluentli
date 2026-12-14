import json
import os
from pathlib import Path

import gerador_muti


BASE_DIR = Path(__file__).resolve().parent
ARQUIVO_TSV = BASE_DIR / "anki_principal_v2.tsv"
ARQUIVO_CACHE = BASE_DIR / "cache_traducoes.json"


def corrigir_cache(caminho_tsv=ARQUIVO_TSV, caminho_cache=ARQUIVO_CACHE):
    caminho_tsv = Path(caminho_tsv)
    caminho_cache = Path(caminho_cache)
    registros = gerador_muti.validar_base_anki(
        caminho_tsv.read_text(encoding="utf-8").splitlines()
    )
    cache = json.loads(caminho_cache.read_text(encoding="utf-8"))
    if not isinstance(cache, dict):
        raise ValueError("O cache precisa conter um objeto JSON.")

    alteracoes = 0
    transliteracoes_corrigidas = 0
    registros_no_cache = set()

    for registro in registros:
        numero = registro["ID"]
        frase_ingles = registro["Frase_EN"]
        palavra_ingles = registro["Palavra_EN"]
        frase_base = f"{numero}_{frase_ingles}"
        registros_no_cache.update(
            (numero, lang)
            for lang, config in gerador_muti.IDIOMAS_CONFIG.items()
            if gerador_muti.valor_cache_traducao_valido(
                cache.get(
                    f"{frase_base}_{config.get('cache_key', lang)}"
                )
            )
        )

        for lang, config in gerador_muti.IDIOMAS_CONFIG.items():
            cache_lang = config.get("cache_key", lang)
            chave_frase = f"{frase_base}_{cache_lang}"
            chave_palavra = gerador_muti.chave_cache_palavra(
                numero,
                palavra_ingles,
                cache_lang,
            )
            chave_palavra_legada = (
                f"palavra_{numero}_{palavra_ingles}_{cache_lang}"
            )

            if chave_palavra not in cache and chave_palavra_legada in cache:
                cache[chave_palavra] = cache[chave_palavra_legada]
                alteracoes += 1

            for prefixo in ("vocalizada_", "leitura_kana_"):
                chave_nova = f"{prefixo}{chave_palavra}"
                chave_antiga = f"{prefixo}{chave_palavra_legada}"
                if chave_nova not in cache and chave_antiga in cache:
                    cache[chave_nova] = cache[chave_antiga]
                    alteracoes += 1
                if chave_antiga != chave_nova and chave_antiga in cache:
                    del cache[chave_antiga]
                    alteracoes += 1

            chave_translit_palavra = f"translit_{chave_palavra}"
            chaves_translit_legadas = {
                f"translit_palavra_{chave_palavra_legada}",
                f"translit_{chave_palavra_legada}",
            }
            if chave_translit_palavra not in cache:
                for chave_legada in chaves_translit_legadas:
                    if chave_legada in cache:
                        cache[chave_translit_palavra] = cache[chave_legada]
                        alteracoes += 1
                        break
            for chave_legada in chaves_translit_legadas:
                if chave_legada != chave_translit_palavra and chave_legada in cache:
                    del cache[chave_legada]
                    alteracoes += 1

            translit_frase_key = f"translit_{chave_frase}"
            texto_frase = cache.get(chave_frase)
            texto_palavra = cache.get(chave_palavra)
            if not (
                gerador_muti.valor_cache_traducao_valido(texto_frase)
                and gerador_muti.valor_cache_traducao_valido(texto_palavra)
            ):
                continue

            if lang == "ar":
                leitura_frase = cache.get(f"vocalizada_{chave_frase}", "")
                leitura_palavra = cache.get(f"vocalizada_{chave_palavra}", "")
            elif lang == "ja":
                leitura_frase = cache.get(f"leitura_kana_{chave_frase}", "")
                leitura_palavra = cache.get(f"leitura_kana_{chave_palavra}", "")
            else:
                leitura_frase = ""
                leitura_palavra = ""

            try:
                nova_translit_frase = gerador_muti.gerar_transliteracao(
                    texto_frase,
                    lang,
                    leitura_frase,
                )
                nova_translit_palavra = gerador_muti.gerar_transliteracao(
                    texto_palavra,
                    lang,
                    leitura_palavra,
                )
            except (TypeError, ValueError) as erro:
                print(
                    f"[!] Registro {numero}/{lang}: transliteração não "
                    f"recalculada ({erro})."
                )
                continue

            if cache.get(translit_frase_key) != nova_translit_frase:
                cache[translit_frase_key] = nova_translit_frase
                alteracoes += 1
                transliteracoes_corrigidas += 1
            if cache.get(chave_translit_palavra) != nova_translit_palavra:
                cache[chave_translit_palavra] = nova_translit_palavra
                alteracoes += 1
                transliteracoes_corrigidas += 1

    if alteracoes:
        backup = caminho_cache.with_suffix(caminho_cache.suffix + ".bak")
        if not backup.exists():
            backup.write_bytes(caminho_cache.read_bytes())

        temporario = caminho_cache.with_suffix(caminho_cache.suffix + ".tmp")
        try:
            temporario.write_text(
                json.dumps(cache, ensure_ascii=False, indent=4) + "\n",
                encoding="utf-8",
            )
            os.replace(temporario, caminho_cache)
        finally:
            if temporario.exists():
                temporario.unlink()

    print(
        f"Cache revisado: {len(cache)} chaves; "
        f"{len(registros_no_cache)} registros/idiomas com tradução; "
        f"{transliteracoes_corrigidas} transliterações recalculadas; "
        f"{alteracoes} alterações."
    )
    return alteracoes


if __name__ == "__main__":
    corrigir_cache()
