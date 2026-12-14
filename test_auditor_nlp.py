import json
import tempfile
import unittest
from pathlib import Path

from auditor_nlp_executor import AuditorNLPExecutor, _auditar_qualidade_traducoes
from corretor_cache import CorretorCache


class AuditorNLPWorkflowTests(unittest.TestCase):
    def test_audit_targets_student_romanization_not_technical_transliteration(self):
        with tempfile.TemporaryDirectory(
            dir=Path(__file__).resolve().parent
        ) as diretorio:
            pasta = Path(diretorio)
            arquivo_cache = pasta / "cache.json"
            arquivo_alertas = pasta / "alertas.json"
            arquivo_laudo = pasta / "laudo.json"
            chave = "1_مرحبا_ar"
            arquivo_cache.write_text(
                json.dumps({
                    chave: "مرحبا",
                    f"vocalizada_{chave}": "مَرْحَبًا",
                    f"translit_{chave}": "intentionally ignored technical value",
                    f"romanizacao_{chave}": "",
                }, ensure_ascii=False),
                encoding="utf-8",
            )

            alertas = AuditorNLPExecutor(
                arquivo_cache,
                arquivo_alertas,
                arquivo_laudo,
            ).executar_auditoria()

            self.assertEqual(len(alertas), 1)
            self.assertEqual(alertas[0]["campo_alterado"], f"romanizacao_{chave}")
            self.assertEqual(alertas[0]["depois"], "marhaban")
            laudo = json.loads(arquivo_laudo.read_text(encoding="utf-8"))
            self.assertEqual(laudo["total_por_tipo"], {"romanizacao": 1})

    def test_default_auditor_and_corrector_target_production_cache(self):
        from corretor_cache import CorretorCache

        self.assertEqual(
            AuditorNLPExecutor().caminho_cache.name,
            "cache_traducoes.json",
        )
        self.assertEqual(
            CorretorCache().caminho_cache.name,
            "cache_traducoes.json",
        )

    def test_japanese_te_form_romanization_divergence_is_detected(self):
        with tempfile.TemporaryDirectory(
            dir=Path(__file__).resolve().parent
        ) as diretorio:
            pasta = Path(diretorio)
            arquivo_cache = pasta / "cache.json"
            chave = (
                "201_I'm grappling with my new investment plan today._ja"
            )
            arquivo_cache.write_text(
                json.dumps({
                    chave: "\u4eca\u65e5\u3001\u79c1\u306f"
                    "\u65b0\u3057\u3044\u6295\u8cc7\u8a08\u753b"
                    "\u306b\u53d6\u308a\u7d44\u3093\u3067"
                    "\u3044\u307e\u3059\u3002",
                    f"leitura_kana_{chave}": (
                        "\u30ad\u30e7\u30a6\u3001\u30ef"
                        "\u30bf\u30b7\u30cf\u30a2\u30bf"
                        "\u30e9\u30b7\u30a4\u30c8\u30a6"
                        "\u30b7\u30b1\u30a4\u30ab\u30af"
                        "\u30cb\u30c8\u30ea\u30af\u30f3"
                        "\u30c7\u30a4\u30de\u30b9\u3002"
                    ),
                    f"romanizacao_{chave}": (
                        "Ky\u014d, watakushi wa atarash\u012b "
                        "t\u014dshi keikaku ni torikun de imasu."
                    ),
                }, ensure_ascii=True),
                encoding="utf-8",
            )
            alertas = AuditorNLPExecutor(
                arquivo_cache,
                pasta / "alertas.json",
                pasta / "laudo.json",
            ).executar_auditoria()

            alerta = next(
                alerta for alerta in alertas
                if alerta["campo_alterado"] == f"romanizacao_{chave}"
            )
            self.assertIn("torikunde imasu", alerta["depois"])
            self.assertIn("torikun de imasu", alerta["antes"])

    def test_translation_audit_flags_script_and_regional_candidates(self):
        resultado = _auditar_qualidade_traducoes({
            "1_We are meeting this weekend._fr_FR": (
                "On se voit en fin de semaine."
            ),
            "2_computer_es_ES": "computadora",
            "3_Hello._ja": "Hello.",
        })

        motivos = {item["motivo"] for item in resultado["revisoes"]}
        self.assertEqual(resultado["total_revisoes"], 3)
        self.assertIn("vocabulario_regional_para_revisao", motivos)
        self.assertIn("traducao_sem_escrita_esperada", motivos)
        self.assertIn("Nao certifica fidelidade semantica", resultado["escopo"])

    def test_legacy_translit_key_is_audited_as_romanization(self):
        with tempfile.TemporaryDirectory(
            dir=Path(__file__).resolve().parent
        ) as diretorio:
            pasta = Path(diretorio)
            arquivo_cache = pasta / "cache.json"
            arquivo_alertas = pasta / "alertas.json"
            arquivo_laudo = pasta / "laudo.json"
            chave_fonte = "1_你好_zh_CN"
            arquivo_cache.write_text(
                json.dumps({
                    chave_fonte: "你好",
                    f"translit_{chave_fonte}": "wrong",
                }, ensure_ascii=False),
                encoding="utf-8",
            )

            alertas = AuditorNLPExecutor(
                arquivo_cache,
                arquivo_alertas,
                arquivo_laudo,
            ).executar_auditoria()

            self.assertEqual(len(alertas), 1)
            self.assertEqual(
                alertas[0]["tipo_campo"],
                "romanizacao_legada",
            )
            self.assertEqual(alertas[0]["depois"], "nǐ hǎo")

    def test_contextual_mandarin_readings_do_not_create_manual_review_tasks(self):
        with tempfile.TemporaryDirectory(
            dir=Path(__file__).resolve().parent
        ) as diretorio:
            pasta = Path(diretorio)
            arquivo_cache = pasta / "cache.json"
            chave = "1_Hello, Mark!_zh_CN"
            arquivo_cache.write_text(
                json.dumps({
                    chave: "\u4f60\u597d\uff0c\u9a6c\u514b\uff01"
                    "\u6ca1\u60f3\u5230\u4f1a\u5728\u8fd9\u91cc"
                    "\u89c1\u5230\u4f60\u3002",
                    f"romanizacao_{chave}": (
                        "n\u01d0 h\u01ceo, m\u01ce k\u00e8! "
                        "m\u00e9i xi\u01ceng d\u00e0o hu\u00ec z\u00e0i "
                        "zh\u00e8 l\u01d0 ji\u00e0n d\u00e0o n\u01d0."
                    ),
                }, ensure_ascii=True),
                encoding="utf-8",
            )

            alertas = AuditorNLPExecutor(
                arquivo_cache,
                pasta / "alertas.json",
                pasta / "laudo.json",
            ).executar_auditoria()

            laudo = json.loads((pasta / "laudo.json").read_text(encoding="utf-8"))
            self.assertEqual(alertas, [])
            self.assertEqual(laudo["total_divergencias"], 0)
            self.assertEqual(laudo["total_pontos_revisao_manual"], 0)
            self.assertIn("selecao de leitura pelo contexto", laudo["metodo"])

    def test_japanese_proper_name_katakana_is_not_a_manual_review_task(self):
        with tempfile.TemporaryDirectory(
            dir=Path(__file__).resolve().parent
        ) as diretorio:
            pasta = Path(diretorio)
            arquivo_cache = pasta / "cache.json"
            chave = "1_Hello, Mark!_ja"
            arquivo_cache.write_text(
                json.dumps({
                    chave: "\u3053\u3093\u306b\u3061\u306f\u3001"
                    "\u30de\u30fc\u30af\uff01",
                    f"leitura_kana_{chave}": (
                        "\u30b3\u30f3\u30cb\u30c1\u30cf\u3001"
                        "\u30de\u30fc\u30af\uff01"
                    ),
                    f"romanizacao_{chave}": "Konnichiwa, m\u0101ku!",
                }, ensure_ascii=True),
                encoding="utf-8",
            )

            AuditorNLPExecutor(
                arquivo_cache,
                pasta / "alertas.json",
                pasta / "laudo.json",
            ).executar_auditoria()

            laudo = json.loads((pasta / "laudo.json").read_text(encoding="utf-8"))
            self.assertEqual(laudo["total_pontos_revisao_manual"], 0)
            self.assertEqual(laudo["pontos_revisao_manual"], [])
            self.assertIn("pronuncia japonesa", laudo["metodo"])

    def test_audit_and_correction_replace_only_student_romanization(self):
        with tempfile.TemporaryDirectory(
            dir=Path(__file__).resolve().parent
        ) as diretorio:
            pasta = Path(diretorio)
            arquivo_cache = pasta / "cache.json"
            arquivo_alertas = pasta / "alertas.json"
            arquivo_laudo = pasta / "laudo.json"
            arquivo_correcoes = pasta / "correcoes.json"
            chave_fonte = "1_Ёж, Юлия_ru"
            cache_inicial = {
                chave_fonte: "Ёж, Юлия",
                f"translit_{chave_fonte}": "wrong transliteration",
                f"romanizacao_{chave_fonte}": "wrong romanization",
            }
            arquivo_cache.write_text(
                json.dumps(cache_inicial, ensure_ascii=False),
                encoding="utf-8",
            )

            executor = AuditorNLPExecutor(
                arquivo_cache,
                arquivo_alertas,
                arquivo_laudo,
            )
            alertas = executor.executar_auditoria()

            self.assertEqual(len(alertas), 1)
            self.assertEqual(
                {alerta["tipo_campo"] for alerta in alertas},
                {"romanizacao"},
            )

            corretor = CorretorCache(
                arquivo_cache,
                arquivo_alertas,
                arquivo_correcoes,
            )
            self.assertEqual(corretor.executar_correcao(), 1)

            cache_corrigido = json.loads(
                arquivo_cache.read_text(encoding="utf-8")
            )
            relatorio = json.loads(
                arquivo_correcoes.read_text(encoding="utf-8")
            )
            self.assertEqual(set(cache_corrigido), set(cache_inicial))
            backup = pasta / "cache.json.pre-correction.bak"
            self.assertEqual(
                json.loads(backup.read_text(encoding="utf-8")),
                cache_inicial,
            )
            self.assertEqual(cache_corrigido[chave_fonte], "Ёж, Юлия")
            self.assertEqual(
                cache_corrigido[f"translit_{chave_fonte}"],
                "wrong transliteration",
            )
            self.assertEqual(
                cache_corrigido[f"romanizacao_{chave_fonte}"],
                "Ezh, Julija",
            )
            linhas_json = arquivo_cache.read_text(
                encoding="utf-8"
            ).splitlines()
            self.assertTrue(linhas_json[1].startswith("    "))
            self.assertEqual(relatorio["total_correcoes"], 1)


if __name__ == "__main__":
    unittest.main()
