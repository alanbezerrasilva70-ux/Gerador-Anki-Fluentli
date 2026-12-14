import json
import re
from collections import Counter
from pathlib import Path

from auditor_nlp import AuditorNLP as AuditorNLPBibliotecas


BASE_DIR = Path(__file__).resolve().parent
CAMINHO_RELATORIO_ALERTAS = BASE_DIR / "relatorio_alertas_nlp.json"
CAMINHO_LAUDO = BASE_DIR / "relatorio_auditoria_nlp.json"
IDIOMAS_COM_ROMANIZACAO = {
    "zh_CN": "zh_CN",
    "ar": "ar",
    "ja": "ja",
    "ru": "ru",
}
SCRIPTS_ORIGINAIS = {
    "zh_CN": r"[\u3400-\u4dbf\u4e00-\u9fff]",
    "ar": r"[\u0600-\u06ff]",
    "ja": r"[\u3040-\u30ff\u3400-\u9fff]",
    "ru": r"[\u0400-\u04ff]",
}
SCRIPTS_TRADUCAO = {
    "zh_CN": r"[\u3400-\u4dbf\u4e00-\u9fff]",
    "ar": r"[\u0600-\u06ff]",
    "ja": r"[\u3040-\u30ff\u3400-\u9fff]",
    "ru": r"[\u0400-\u04ff]",
}
SUFIXOS_TRADUCAO = {
    "zh_CN": "zh_CN", "ar": "ar", "ja": "ja", "ru": "ru",
    "de": "de", "fr_FR": "fr_FR", "es_ES": "es_ES", "it": "it",
}
MARCADORES_REGIONAIS = {
    "fr_FR": re.compile(
        r"\b(?:fin\s+de\s+semaine|d\u00e9panneur|cellulaire|magasinage|tuque|courriel)\b",
        re.IGNORECASE,
    ),
    "es_ES": re.compile(
        r"\b(?:computadoras?|celulares?|albercas?|platic\w*|chamarras?)\b",
        re.IGNORECASE,
    ),
}
PALAVRAS_CAPITALIZADAS_COMUNS = {
    "A", "An", "And", "Are", "At", "But", "Can", "Do", "Does", "For",
    "Good", "Have", "He", "Hello", "Here", "How", "I", "It", "Let",
    "My", "No", "Oh", "Please", "She", "So", "The", "There", "They",
    "This", "We", "What", "When", "Where", "Why", "Yes", "You",
}


def _idioma_da_chave(chave):
    for idioma in IDIOMAS_COM_ROMANIZACAO:
        if chave.endswith(f"_{idioma}"):
            return idioma
    return None


def _auditar_qualidade_traducoes(cache):
    """Run objective script/locale checks; semantic correctness needs reviewers."""
    contagens = Counter()
    revisoes = []
    prefixos_nao_traducao = (
        "translit_", "romanizacao_", "vocalizada_", "leitura_kana_",
    )
    for chave, valor in cache.items():
        if chave.startswith(prefixos_nao_traducao):
            continue
        idioma = next(
            (
                sufixo
                for sufixo in sorted(SUFIXOS_TRADUCAO, key=len, reverse=True)
                if chave.endswith(f"_{sufixo}")
            ),
            None,
        )
        if idioma is None:
            continue
        chave_sem_idioma = chave[: -(len(idioma) + 1)]
        if not re.match(r"(?:palavra_)?\d+_.+", chave_sem_idioma):
            continue
        tipo = "palavra" if chave_sem_idioma.startswith("palavra_") else "frase"
        contagens[f"{idioma}.{tipo}.campos"] += 1
        if not isinstance(valor, str) or not valor.strip():
            contagens[f"{idioma}.{tipo}.vazios"] += 1
            revisoes.append({
                "chave_cache": chave,
                "idioma": idioma,
                "tipo": tipo,
                "motivo": "traducao_vazia_ou_invalida",
                "corrigir_automaticamente": False,
            })
            continue
        contagens[f"{idioma}.{tipo}.preenchidos"] += 1
        script = SCRIPTS_TRADUCAO.get(idioma)
        if script and not re.search(script, valor):
            contagens[f"{idioma}.{tipo}.sem_script_esperado"] += 1
            revisoes.append({
                "chave_cache": chave,
                "idioma": idioma,
                "tipo": tipo,
                "motivo": "traducao_sem_escrita_esperada",
                "texto": valor,
                "corrigir_automaticamente": False,
            })
        marcador = MARCADORES_REGIONAIS.get(idioma)
        if marcador:
            termos = sorted({match.group(0) for match in marcador.finditer(valor)})
            if termos:
                contagens[f"{idioma}.{tipo}.marcadores_regionais_suspeitos"] += 1
                revisoes.append({
                    "chave_cache": chave,
                    "idioma": idioma,
                    "tipo": tipo,
                    "motivo": "vocabulario_regional_para_revisao",
                    "termos": termos,
                    "texto": valor,
                    "corrigir_automaticamente": False,
                })
    return {
        "escopo": (
            "Checagens mecanicas de campos vazios, escrita-alvo e marcadores "
            "regionais conhecidos. Nao certifica fidelidade semantica, "
            "gramatica nem naturalidade; esses pontos exigem revisao humana."
        ),
        "contagens": dict(contagens),
        "total_revisoes": len(revisoes),
        "revisoes": revisoes,
    }


class AuditorNLPExecutor:
    def __init__(
        self,
        caminho_cache=BASE_DIR / "cache_traducoes.json",
        caminho_alertas=CAMINHO_RELATORIO_ALERTAS,
        caminho_laudo=CAMINHO_LAUDO,
    ):
        self.caminho_cache = Path(caminho_cache)
        self.caminho_alertas = Path(caminho_alertas)
        self.caminho_laudo = Path(caminho_laudo)
        self.auditor = AuditorNLPBibliotecas()
        metodos_necessarios = ("auditar_campo", "biblioteca_usada")
        metodos_ausentes = [
            nome
            for nome in metodos_necessarios
            if not callable(getattr(self.auditor, nome, None))
        ]
        if metodos_ausentes:
            raise RuntimeError(
                "O auditor_nlp.py carregado não implementa a interface "
                f"necessária ({', '.join(metodos_ausentes)}). "
                "Verifique se o arquivo foi salvo e reinicie o processo."
            )

    def executar_auditoria(self):
        with self.caminho_cache.open("r", encoding="utf-8") as arquivo:
            cache = json.load(arquivo)
        if not isinstance(cache, dict):
            raise ValueError("O cache precisa conter um objeto JSON.")

        alertas = []
        campos_auditados_por_tipo = Counter()
        campos_auditados_por_idioma = Counter()
        fontes_vazias = []
        falhas_conversao = []
        revisoes_manuais = []
        for campo_cache, valor_atual in cache.items():
            if campo_cache.startswith("romanizacao_"):
                prefixo = "romanizacao_"
                tipo_campo = "romanizacao"
            elif campo_cache.startswith("translit_"):
                prefixo = "translit_"
                tipo_campo = "romanizacao_legada"
            else:
                continue

            chave_cache = campo_cache[len(prefixo):]
            idioma = _idioma_da_chave(chave_cache)
            if idioma is None or chave_cache not in cache:
                continue
            if (
                tipo_campo == "romanizacao_legada"
                and f"romanizacao_{chave_cache}" in cache
            ):
                continue

            texto_traduzido = cache[chave_cache]
            if not isinstance(texto_traduzido, str):
                raise ValueError(
                    f"O texto-fonte '{chave_cache}' precisa ser texto."
                )
            if not isinstance(valor_atual, str):
                raise ValueError(
                    f"O campo fonético '{campo_cache}' precisa ser texto."
                )
            if not texto_traduzido.strip():
                fontes_vazias.append(chave_cache)
                continue
            campos_auditados_por_tipo[tipo_campo] += 1
            campos_auditados_por_idioma[idioma] += 1

            leitura = ""
            if idioma == "ar":
                leitura = cache.get(f"vocalizada_{chave_cache}", "")
            elif idioma == "ja":
                leitura = cache.get(f"leitura_kana_{chave_cache}", "")
            if not isinstance(leitura, str):
                raise ValueError(
                    f"A leitura auxiliar usada para '{campo_cache}' "
                    "precisa ser texto."
                )

            valor_esperado = self.auditor.auditar_campo(
                tipo_campo,
                idioma,
                texto_traduzido,
                leitura,
            )
            if (
                re.search(
                    SCRIPTS_ORIGINAIS[idioma],
                    texto_traduzido,
                )
                and not valor_esperado.strip()
            ):
                falhas_conversao.append(
                    {
                        "chave_cache": chave_cache,
                        "idioma": idioma,
                        "motivo": "conversor_gerou_resultado_vazio",
                    }
                )
                continue
            if valor_atual == valor_esperado:
                continue

            alertas.append(
                {
                    "chave_cache": chave_cache,
                    "idioma": idioma,
                    "campo_alterado": campo_cache,
                    "tipo_campo": tipo_campo,
                    "motivo_alerta": (
                        "romanizacao_legada_divergente"
                        if tipo_campo == "romanizacao_legada"
                        else "romanizacao_divergente"
                    ),
                    "biblioteca": self.auditor.biblioteca_usada(
                        idioma,
                        tipo_campo,
                    ),
                    "antes": valor_atual,
                    "depois": valor_esperado,
                }
            )

        campos_ausentes = []
        for chave_cache in cache:
            if chave_cache.startswith(
                ("translit_", "romanizacao_", "vocalizada_", "leitura_kana_")
            ):
                continue
            idioma = _idioma_da_chave(chave_cache)
            if idioma is None or not isinstance(cache[chave_cache], str):
                continue
            chave_romanizacao = f"romanizacao_{chave_cache}"
            if chave_romanizacao not in cache:
                campos_ausentes.append(chave_romanizacao)

        auditoria_traducoes = _auditar_qualidade_traducoes(cache)
        laudo = {
            "arquivo_auditado": str(self.caminho_cache),
            "auditoria_traducoes": auditoria_traducoes,
            "escopo": (
                "Romanizações para os quatro idiomas não latinos. Campos "
                "formais translit_* não são considerados conteúdo do card."
            ),
            "metodo": (
                "Cada romanizacao_* foi comparada com o conversor local "
                "configurado para seu idioma. translit_* sem romanizacao_* "
                "correspondente e verificado como romanizacao legada. A "
                "romanizacao chinesa usa selecao de leitura pelo contexto; "
                "multiplas leituras possiveis de um caractere isolado nao "
                "sao tratadas como erro. Nomes em katakana sao romanizados "
                "pela pronuncia japonesa. A correspondencia com o conversor "
                "nao certifica, por si so, a qualidade editorial."
            ),
            "bibliotecas": {
                idioma: {
                    tipo: self.auditor.biblioteca_usada(idioma, tipo)
                    for tipo in ("translit", "romanizacao")
                }
                for idioma in IDIOMAS_COM_ROMANIZACAO
            },
            "total_campos_auditados": sum(
                campos_auditados_por_tipo.values()
            ),
            "total_por_tipo": dict(campos_auditados_por_tipo),
            "total_por_idioma": dict(campos_auditados_por_idioma),
            "total_campos_foneticos_ausentes": len(campos_ausentes),
            "campos_foneticos_ausentes": campos_ausentes,
            "total_fontes_de_traducao_vazias": len(fontes_vazias),
            "fontes_de_traducao_vazias": fontes_vazias,
            "total_falhas_de_conversao": len(falhas_conversao),
            "falhas_de_conversao": falhas_conversao,
            "total_pontos_revisao_manual": 0,
            "pontos_revisao_manual": [],
            "total_divergencias": len(alertas),
            "divergencias_por_idioma": dict(
                Counter(alerta["idioma"] for alerta in alertas)
            ),
            "divergencias": alertas,
        }
        self._salvar_json(self.caminho_alertas, alertas)
        self._salvar_json(self.caminho_laudo, laudo)

        print(
            f"Romanizações auditadas: {laudo['total_campos_auditados']}"
        )
        print(f"Romanizações divergentes: {len(alertas)}")
        print(f"Romanizações ausentes: {len(campos_ausentes)}")
        print(f"Fontes de tradução vazias: {len(fontes_vazias)}")
        print(f"Falhas de conversão: {len(falhas_conversao)}")
        print(
            "Revisoes de traducao por escrita/regiao: "
            f"{auditoria_traducoes['total_revisoes']}"
        )
        print(
            "Nota: o auditor nao certifica fidelidade semantica nem "
            "naturalidade das traducoes."
        )
        print(f"Laudo detalhado salvo em: {self.caminho_laudo}")
        return alertas

    @staticmethod
    def _salvar_json(caminho, dados):
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho_temporario = caminho.with_name(caminho.name + ".tmp")
        try:
            with caminho_temporario.open(
                "w",
                encoding="utf-8",
                newline="\n",
            ) as arquivo:
                json.dump(dados, arquivo, ensure_ascii=False, indent=2)
                arquivo.write("\n")
            caminho_temporario.replace(caminho)
        finally:
            if caminho_temporario.exists():
                caminho_temporario.unlink()


if __name__ == "__main__":
    AuditorNLPExecutor().executar_auditoria()
