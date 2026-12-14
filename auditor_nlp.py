"""Reference conversions for the cache's separate phonetic fields."""

import gerador_muti


IDIOMAS_COM_CONVERSAO = {
    "zh_CN": "zh",
    "ar": "ar",
    "ja": "ja",
    "ru": "ru",
}

BIBLIOTECAS_POR_CAMPO = {
    ("zh_CN", "romanizacao"): "pypinyin (Hanyu Pinyin, tons)",
    ("zh_CN", "translit"): "Não aplicável ao mandarim",
    ("ar", "romanizacao"): "Romanização simplificada a partir de harakāt",
    ("ar", "translit"): "Tabela técnica DIN 31635 local (não usada no card)",
    ("ja", "romanizacao"): "SudachiPy/SudachiDict-core + Hepburn",
    ("ja", "translit"): "Não aplicável ao japonês neste modelo",
    ("ru", "romanizacao"): "transliterate (idioma ru)",
    ("ru", "translit"): "Tabela local ISO 9:1995",
}


class AuditorNLP:
    """Recalculate transliteration or romanization for a cache source value."""

    def auditar_campo(
        self,
        campo: str,
        idioma: str,
        texto: str,
        texto_leitura: str = "",
    ) -> str:
        if not isinstance(texto, str):
            raise TypeError("O texto-fonte precisa ser uma string.")
        if not isinstance(texto_leitura, str):
            raise TypeError("A leitura auxiliar precisa ser uma string.")
        if idioma not in IDIOMAS_COM_CONVERSAO:
            raise ValueError(f"Idioma sem conversão fonética: {idioma}")
        if campo not in {"translit", "romanizacao", "romanizacao_legada"}:
            raise ValueError(f"Tipo de campo fonético inválido: {campo}")

        idioma_gerador = IDIOMAS_COM_CONVERSAO[idioma]
        if campo in {"romanizacao", "romanizacao_legada"}:
            return gerador_muti.gerar_romanizacao(
                texto,
                idioma_gerador,
                texto_leitura,
            )
        return gerador_muti.gerar_transliteracao_tecnica(
            texto,
            idioma_gerador,
            texto_leitura,
        )

    def auditar_linha(self, id_flashcard, idioma, texto, texto_leitura=""):
        """Backward-compatible alias for the learner-oriented romanization."""
        return self.auditar_campo(
            "romanizacao",
            idioma,
            texto,
            texto_leitura,
        )

    @staticmethod
    def biblioteca_usada(idioma: str, campo: str = "romanizacao") -> str:
        if campo == "romanizacao_legada":
            campo = "romanizacao"
        try:
            return BIBLIOTECAS_POR_CAMPO[(idioma, campo)]
        except KeyError as erro:
            raise ValueError(
                f"Não há biblioteca/sistema configurado para {idioma}/{campo}."
            ) from erro
