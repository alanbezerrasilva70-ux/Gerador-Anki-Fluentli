import json
import os
import shutil
from datetime import datetime
from pathlib import Path

from auditor_nlp import AuditorNLP


BASE_DIR = Path(__file__).resolve().parent
IDIOMAS_CORRIGIVEIS = ("zh_CN", "ar", "ja", "ru")


def _idioma_da_chave(chave):
    for idioma in IDIOMAS_CORRIGIVEIS:
        if chave.endswith(f"_{idioma}"):
            return idioma
    return None


class CorretorCache:
    def __init__(
        self,
        caminho_cache=BASE_DIR / "cache_traducoes.json",
        caminho_relatorio=BASE_DIR / "relatorio_alertas_nlp.json",
        caminho_relatorio_correcoes=BASE_DIR / "relatorio_correcoes_aplicadas.json",
    ):
        self.caminho_cache = Path(caminho_cache)
        self.caminho_relatorio = Path(caminho_relatorio)
        self.caminho_relatorio_correcoes = Path(caminho_relatorio_correcoes)
        self.auditor = AuditorNLP()

    def executar_correcao(self):
        with self.caminho_relatorio.open("r", encoding="utf-8") as arquivo:
            alertas = json.load(arquivo)
        with self.caminho_cache.open("r", encoding="utf-8") as arquivo:
            cache = json.load(arquivo)

        if not isinstance(alertas, list):
            raise ValueError("O relatório de auditoria precisa conter uma lista.")
        if not isinstance(cache, dict):
            raise ValueError("O cache precisa conter um objeto JSON.")

        correcoes = {}
        relatorio_correcoes = []
        for alerta in alertas:
            if not isinstance(alerta, dict):
                raise ValueError("Cada alerta precisa ser um objeto JSON.")

            chave_cache = alerta.get("chave_cache")
            campo_alterado = alerta.get("campo_alterado")
            idioma = alerta.get("idioma")
            tipo_campo = alerta.get("tipo_campo")
            prefixo_campo = {
                "translit": "translit_",
                "romanizacao": "romanizacao_",
                "romanizacao_legada": "translit_",
            }.get(tipo_campo)
            if (
                not isinstance(chave_cache, str)
                or not isinstance(idioma, str)
                or idioma not in IDIOMAS_CORRIGIVEIS
                or _idioma_da_chave(chave_cache) != idioma
                or prefixo_campo is None
                or campo_alterado != f"{prefixo_campo}{chave_cache}"
                or campo_alterado not in cache
            ):
                raise ValueError(
                    "A auditoria só pode corrigir um campo fonético existente "
                    "dos quatro idiomas suportados."
                )

            valor_atual = cache[campo_alterado]
            if valor_atual != alerta.get("antes"):
                raise ValueError(
                    f"O relatório está desatualizado para '{campo_alterado}'; "
                    "nenhuma alteração foi salva."
                )

            valor_novo = alerta.get("depois")
            if not isinstance(valor_novo, str) or not valor_novo.strip():
                raise ValueError(
                    f"O valor proposto para '{campo_alterado}' não é texto "
                    "válido e não vazio."
                )
            texto_traduzido = cache.get(chave_cache)
            if not isinstance(texto_traduzido, str):
                raise ValueError(
                    f"O texto-base '{chave_cache}' precisa ser texto."
                )
            texto_leitura = ""
            if idioma == "ar":
                texto_leitura = cache.get(f"vocalizada_{chave_cache}", "")
            elif idioma == "ja":
                texto_leitura = cache.get(f"leitura_kana_{chave_cache}", "")
            if not isinstance(texto_leitura, str):
                raise ValueError(
                    f"A leitura auxiliar para '{campo_alterado}' "
                    "precisa ser texto."
                )
            valor_calculado = self.auditor.auditar_campo(
                tipo_campo,
                idioma,
                texto_traduzido,
                texto_leitura,
            )
            if valor_novo != valor_calculado:
                raise ValueError(
                    f"O valor proposto para '{campo_alterado}' não confere "
                    "com a saída atual do conversor configurado."
                )
            if campo_alterado in correcoes:
                raise ValueError(
                    f"O relatório contém mais de uma correção para "
                    f"'{campo_alterado}'."
                )
            correcoes[campo_alterado] = valor_novo
            relatorio_correcoes.append(
                {
                    "chave_cache": chave_cache,
                    "idioma": idioma,
                    "campo_alterado": campo_alterado,
                    "tipo_campo": tipo_campo,
                    "biblioteca": self.auditor.biblioteca_usada(
                        idioma,
                        tipo_campo,
                    ),
                    "motivo": alerta.get("motivo_alerta", ""),
                    "antes": valor_atual,
                    "depois": valor_novo,
                    "status": "corrigido",
                }
            )

        if correcoes:
            chaves_originais = set(cache)
            for chave, valor in correcoes.items():
                cache[chave] = valor
            if set(cache) != chaves_originais:
                raise RuntimeError("A correção alterou o conjunto de chaves do cache.")
            self._criar_backup()
            self._salvar_json_atomico(self.caminho_cache, cache)

        self._salvar_json_atomico(
            self.caminho_relatorio_correcoes,
            {
                "arquivo_corrigido": str(self.caminho_cache),
                "total_correcoes": len(relatorio_correcoes),
                "correcoes": relatorio_correcoes,
            },
        )
        if correcoes:
            print(
                "Campos foneticos corrigidos no cache selecionado: "
                f"{len(correcoes)}"
            )
        else:
            print("Nenhuma divergência fonética; o cache não foi alterado.")
        print(
            "Relatório antes/depois salvo em: "
            f"{self.caminho_relatorio_correcoes}"
        )
        return len(correcoes)

    def _criar_backup(self):
        backup = self.caminho_cache.with_name(
            self.caminho_cache.name + ".pre-correction.bak"
        )
        if backup.exists():
            timestamp = datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            backup = self.caminho_cache.with_name(
                f"{self.caminho_cache.name}.{timestamp}.pre-correction.bak"
            )
        shutil.copy2(self.caminho_cache, backup)
        print(f"Backup do cache original salvo em: {backup}")

    @staticmethod
    def _salvar_json_atomico(caminho, dados):
        caminho_temporario = caminho.with_name(caminho.name + ".tmp")
        try:
            with caminho_temporario.open(
                "w",
                encoding="utf-8",
                newline="\n",
            ) as arquivo:
                json.dump(dados, arquivo, ensure_ascii=False, indent=4)
                arquivo.write("\n")
            os.replace(caminho_temporario, caminho)
        finally:
            if caminho_temporario.exists():
                caminho_temporario.unlink()


if __name__ == "__main__":
    CorretorCache().executar_correcao()
