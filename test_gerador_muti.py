import asyncio
import importlib
import contextlib
import io
import json
import os
import tempfile
import unittest
from unittest.mock import Mock, patch


class ExtrairPartesLinhaTests(unittest.TestCase):
    def test_gemini_quota_error_is_not_retried_and_reports_retry_hint(self):
        gerador = importlib.import_module('gerador_muti')

        class QuotaError(Exception):
            status_code = 429

            def __str__(self):
                return (
                    "RESOURCE_EXHAUSTED. Please retry in 3h45m2.4s. "
                    "Quota exceeded for generate_content_free_tier_requests."
                )

        cliente_falso = Mock()
        cliente_falso.chat.completions.create.side_effect = QuotaError()
        with (
            patch.object(gerador, 'client', cliente_falso),
            patch.object(gerador, 'CHAMADAS_GEMINI_NA_EXECUCAO', 0),
        ):
            with self.assertRaises(gerador.ErroCotaProvedor) as erro:
                gerador.chamar_ia_com_fallback('prompt')

        self.assertIn('3h45m2.4s', str(erro.exception))
        self.assertIn('1 chamadas tentadas', str(erro.exception))
        cliente_falso.chat.completions.create.assert_called_once()

    def test_gemini_retries_once_after_short_explicit_quota_wait(self):
        gerador = importlib.import_module('gerador_muti')

        class QuotaError(Exception):
            status_code = 429

            def __str__(self):
                return 'RESOURCE_EXHAUSTED. Please retry in 16.9s.'

        resposta = Mock()
        resposta.choices = [Mock(message=Mock(content='{"ok": true}'))]
        cliente_falso = Mock()
        cliente_falso.chat.completions.create.side_effect = [
            QuotaError(),
            resposta,
        ]

        with (
            patch.object(gerador, 'client', cliente_falso),
            patch.object(gerador, 'cliente_lmstudio', None),
            patch.object(gerador, 'CHAMADAS_GEMINI_NA_EXECUCAO', 0),
            patch.object(gerador, 'GEMINI_COTA_ESGOTADA', False),
            patch.object(gerador.time, 'sleep') as dormir,
        ):
            resultado = gerador.chamar_ia_com_fallback('prompt')

        self.assertEqual(resultado, '{"ok": true}')
        self.assertEqual(cliente_falso.chat.completions.create.call_count, 2)
        dormir.assert_called_once_with(16.9)

    def test_gemini_stops_after_one_short_quota_retry(self):
        gerador = importlib.import_module('gerador_muti')

        class QuotaError(Exception):
            status_code = 429

            def __str__(self):
                return 'RESOURCE_EXHAUSTED. Please retry in 2s.'

        cliente_falso = Mock()
        cliente_falso.chat.completions.create.side_effect = QuotaError()

        with (
            patch.object(gerador, 'client', cliente_falso),
            patch.object(gerador, 'cliente_lmstudio', None),
            patch.object(gerador, 'CHAMADAS_GEMINI_NA_EXECUCAO', 0),
            patch.object(gerador, 'GEMINI_COTA_ESGOTADA', False),
            patch.object(gerador.time, 'sleep') as dormir,
        ):
            with self.assertRaises(gerador.ErroCotaProvedor):
                gerador.chamar_ia_com_fallback('prompt')

        self.assertEqual(cliente_falso.chat.completions.create.call_count, 2)
        dormir.assert_called_once_with(2.0)

    def test_normalizar_variantes_de_genero_mantem_separacao_clara(self):
        gerador = importlib.import_module('gerador_muti')

        self.assertEqual(
            gerador.normalizar_variantes_genero('Masiva Masivo', 'es'),
            'Masiva / Masivo',
        )
        self.assertEqual(
            gerador.normalizar_variantes_genero('spéciale spécial', 'fr'),
            'spéciale / spécial',
        )
        self.assertEqual(
            gerador.normalizar_variantes_genero('opposée opposé', 'fr'),
            'opposée / opposé',
        )
        self.assertEqual(
            gerador.normalizar_variantes_genero('bondée bondé', 'fr'),
            'bondée / bondé',
        )
        self.assertEqual(
            gerador.normalizar_variantes_genero('stanca stanco', 'it'),
            'stanca / stanco',
        )
        self.assertEqual(
            gerador.normalizar_variantes_genero('dolor de cabeza', 'es'),
            'dolor de cabeza',
        )
        self.assertEqual(
            gerador.normalizar_variantes_genero('Masiva Masivo', 'de'),
            'Masiva Masivo',
        )

    def test_normalizar_cache_toca_apenas_variantes_de_genero(self):
        gerador = importlib.import_module('gerador_muti')
        cache = {
            'palavra_1081_Massive_es': 'Masiva Masivo',
            'palavra_1081_Massive_fr': 'Massif',
            '1081_example_es': 'Esta enorme puerta.',
        }

        alteracoes = gerador.normalizar_cache_variantes_genero(cache)

        self.assertEqual(alteracoes, 1)
        self.assertEqual(cache['palavra_1081_Massive_es'], 'Masiva / Masivo')
        self.assertEqual(cache['palavra_1081_Massive_fr'], 'Massif')
        self.assertEqual(cache['1081_example_es'], 'Esta enorme puerta.')

    def test_limpar_palavra_unica_preserva_alternativas_com_pontuacao(self):
        gerador = importlib.import_module('gerador_muti')

        self.assertEqual(
            gerador.limpar_palavra_unica('bright, vivid', 'bright'),
            'bright, vivid',
        )
        self.assertEqual(
            gerador.limpar_palavra_unica('coche / automóvil', 'car'),
            'coche / automóvil',
        )

    def test_aplicar_variante_regional_frances_e_espanhol(self):
        gerador = importlib.import_module('gerador_muti')

        self.assertEqual(
            gerador.aplicar_variante_regional(
                'La computadora y el celular están cerca de la alberca.',
                'es',
            ),
            'El ordenador y el móvil están cerca de la piscina.',
        )
        self.assertEqual(
            gerador.aplicar_variante_regional(
                'Empecemos a desempacar estas computadoras.',
                'es',
                "Let's start unpacking these computers.",
            ),
            'Empecemos a desembalar estos ordenadores.',
        )
        self.assertEqual(
            gerador.aplicar_variante_regional(
                'Nous irons magasiner en fin de semaine.',
                'fr',
                'We will go shopping this weekend.',
            ),
            'Nous irons faire du shopping ce week-end.',
        )
        self.assertEqual(
            gerador.aplicar_variante_regional(
                'Les travaux finiront à la fin de semaine.',
                'fr',
                'The work will finish at the end of the week.',
            ),
            'Les travaux finiront à la fin de semaine.',
        )

    def test_normalizar_cache_regional_corrige_frases_et_mots(self):
        gerador = importlib.import_module('gerador_muti')
        cache = {
            '603_example_fr_FR': 'Je garde mon cellulaire pour magasiner en fin de semaine.',
            'palavra_603_final deadline_fr_FR': 'cellulaire',
            '603_example_es_ES': 'La computadora está cerca de la alberca.',
            '603_example_de': 'Die Frist endet morgen.',
        }
        registros = [{
            'ID': '603',
            'Frase_EN': 'I keep my cell phone for shopping over the weekend.',
        }]

        alteracoes = gerador.normalizar_cache_variantes_regionais(cache, registros)

        self.assertEqual(alteracoes, 3)
        self.assertEqual(
            cache['603_example_fr_FR'],
            'Je garde mon portable pour faire du shopping ce week-end.',
        )
        self.assertEqual(cache['palavra_603_final deadline_fr_FR'], 'portable')
        self.assertEqual(cache['603_example_es_ES'], 'El ordenador está cerca de la piscina.')
        self.assertEqual(cache['603_example_de'], 'Die Frist endet morgen.')

    def test_extrair_partes_preserva_ponto_e_virgula_no_texto(self):
        gerador = importlib.import_module('gerador_muti')

        linha = (
            '6070\tBloco 607 – Tema: Design de Interiores (Parte 2: Móveis, Acabamentos e Texturas)\t'
            'goldish\tdourados\tThey certainly will; we\'ve even added some goldish accents on the edges '
            'to tie the whole concept together.\t[sound:en_6070.mp3]\t'
            'Eles com certeza manterão; nós até adicionamos uns detalhes dourados nas bordas para amarrar '
            'o conceito inteiro.\t[sound:pt_6070.mp3]\t/ðeɪ ˈsɜrtənli wɪl; wiv ˈivɪn ˈædɪd/'
        )

        partes = gerador.extrair_partes_linha(linha)

        self.assertIsNotNone(partes)
        self.assertGreaterEqual(len(partes), 7)
        self.assertEqual(partes[4], "They certainly will; we've even added some goldish accents on the edges to tie the whole concept together.")
        self.assertEqual(partes[6], "Eles com certeza manterão; nós até adicionamos uns detalhes dourados nas bordas para amarrar o conceito inteiro.")

    def test_arabic_romanization_uses_vocalized_arabic(self):
        gerador = importlib.import_module('gerador_muti')

        translit = gerador.gerar_transliteracao(
            'مرحبا',
            'ar',
            'مَرْحَبًا',
        )

        self.assertEqual(translit, 'marḥaban')
        self.assertEqual(
            gerador.gerar_romanizacao('مرحبا', 'ar', 'مَرْحَبًا'),
            'marhaban',
        )
        self.assertEqual(
            gerador.gerar_romanizacao('مرحباً', 'ar', 'مَرْحَباً'),
            'marhaban',
        )
        self.assertEqual(
            gerador.gerar_transliteracao_tecnica(
                'مرحباً',
                'ar',
                'مَرْحَباً',
            ),
            'marḥaban',
        )
        self.assertEqual(
            gerador.gerar_transliteracao_tecnica(
                'ثجخ',
                'ar',
                'ثَجَخَ',
            ),
            'ṯaǧaḫa',
        )
        self.assertEqual(
            gerador.gerar_romanizacao('ثجخ', 'ar', 'ثَجَخَ'),
            'thajakha',
        )

    def test_arabic_romanization_requires_vocalization(self):
        gerador = importlib.import_module('gerador_muti')

        with self.assertRaisesRegex(ValueError, 'harakāt'):
            gerador.gerar_transliteracao('مرحبا', 'ar', 'مرحبا')

    def test_arabic_romanization_rejects_vocalization_that_changes_word(self):
        gerador = importlib.import_module('gerador_muti')

        with self.assertRaisesRegex(ValueError, 'alterou o texto traduzido'):
            gerador.gerar_transliteracao('مرحبا', 'ar', 'مُحَمَّدٌ')

    def test_arabic_vocalization_repair_is_called_and_revalidated(self):
        gerador = importlib.import_module('gerador_muti')
        resposta = {
            'frase_vocalizada': 'مَرْحَبًا',
            'palavra_vocalizada': 'مَرْحَبًا',
        }
        resultado = {
            'frase_traduzida': 'مرحبا',
            'palavra_traduzida': 'مرحبا',
            'frase_vocalizada': 'مرحبا',
            'palavra_vocalizada': 'مرحبا',
            'frase_leitura_kana': '',
            'palavra_leitura_kana': '',
        }

        with patch.object(
            gerador,
            'chamar_ia_com_fallback',
            return_value=json.dumps(resposta, ensure_ascii=False),
        ) as chamar_ia:
            resultado_validado = gerador.validar_resultado_traducao(
                resultado,
                'Modern Standard Arabic',
            )

        chamar_ia.assert_called_once()
        self.assertEqual(
            resultado_validado['frase_vocalizada'],
            'مَرْحَبًا',
        )
        self.assertEqual(
            resultado_validado['palavra_vocalizada'],
            'مَرْحَبًا',
        )

    def test_arabic_repair_keeps_other_valid_vocalization_unchanged(self):
        gerador = importlib.import_module('gerador_muti')
        resultado = {
            'frase_traduzida': 'مرحبا',
            'palavra_traduzida': 'محمد',
            'frase_vocalizada': 'مُحَمَّدٌ',
            'palavra_vocalizada': 'مُحَمَّدٌ',
            'frase_leitura_kana': '',
            'palavra_leitura_kana': '',
        }

        with patch.object(
            gerador,
            'reparar_vocalizacao_arabe',
            return_value=('مَرْحَبًا', 'مختلف'),
        ) as reparar:
            validado = gerador.validar_resultado_traducao(
                resultado,
                'Modern Standard Arabic',
            )

        reparar.assert_called_once_with('مرحبا', 'محمد')
        self.assertEqual(validado['frase_vocalizada'], 'مَرْحَبًا')
        self.assertEqual(validado['palavra_vocalizada'], 'مُحَمَّدٌ')

    def test_arabic_vocalization_allows_shadda_before_or_after_vowel(self):
        gerador = importlib.import_module('gerador_muti')

        gerador._validar_vocalizacao_arabe('محمد', 'مُحَمَّدٌ')
        self.assertEqual(
            gerador.gerar_transliteracao('محمد', 'ar', 'مُحَمَّدٌ'),
            'muḥammadun',
        )

    def test_arabic_vocalization_ignores_punctuation_and_spacing(self):
        gerador = importlib.import_module('gerador_muti')

        gerador._validar_vocalizacao_arabe(
            'مرحبا، بك!',
            'مَرْحَبًا بِكَ.',
        )

    def test_arabic_result_accepts_punctuation_variation_without_api_repair(self):
        gerador = importlib.import_module('gerador_muti')
        resultado = {
            'frase_traduzida': 'مرحبا، بك!',
            'palavra_traduzida': 'مرحبا',
            'frase_vocalizada': 'مَرْحَبًا بِكَ.',
            'palavra_vocalizada': 'مَرْحَبًا',
            'frase_leitura_kana': '',
            'palavra_leitura_kana': '',
        }

        with patch.object(gerador, 'chamar_ia_com_fallback') as chamar_ia:
            validado = gerador.validar_resultado_traducao(
                resultado,
                'Modern Standard Arabic',
            )

        self.assertEqual(validado, resultado)
        chamar_ia.assert_not_called()

    def test_arabic_romanization_preserves_consonant_waw_and_ta_marbuta(self):
        gerador = importlib.import_module('gerador_muti')

        self.assertEqual(
            gerador.gerar_transliteracao(
                'القهوة',
                'ar',
                'الْقَهْوَةَ',
            ),
            'alqahwata',
        )
        self.assertEqual(
            gerador.gerar_transliteracao('عادة', 'ar', 'عَادَةً'),
            'ʿādatan',
        )

    def test_arabic_cache_repair_transliterates_alif_wasl_after_article(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 1701,
            'Frase_EN': (
                'Hello, is this the front desk? I am calling about my suite.'
            ),
            'Palavra_EN': 'front desk',
        }
        chave_frase = (
            '1701_Hello, is this the front desk? '
            'I am calling about my suite._ar'
        )
        cache = {
            chave_frase: 'مرحبا، هل هذا مكتب الاستقبال؟ أنا أتصل بخصوص جناحي.',
            'palavra_1701_front desk_ar': 'مكتب الاستقبال',
            f'vocalizada_{chave_frase}': (
                'مَرْحَبًا، هَلْ هَذَا مَكْتَبُ الِاسْتِقْبَالِ؟ '
                'أَنَا أَتَّصِلُ بِخُصُوصِ جَنَاحِي.'
            ),
            'vocalizada_palavra_1701_front desk_ar': (
                'مَكْتَبُ الِاسْتِقْبَالِ'
            ),
        }

        alteracoes = gerador.reparar_romanizacao_cache([registro], cache)

        self.assertEqual(alteracoes, 4)
        self.assertEqual(
            cache[f'romanizacao_{chave_frase}'],
            "marhaban, hal hadha maktabu al-istiqbali? "
            "'ana 'attasilu bikhususi janahi.",
        )
        self.assertEqual(
            cache[f'translit_{chave_frase}'],
            "marḥaban، hal haḏā maktabu al-istiqbāli؟ "
            "ʾanā ʾattaṣilu biḫuṣūṣi ǧanāḥī.",
        )
        self.assertEqual(
            cache['romanizacao_palavra_1701_front desk_ar'],
            'maktabu al-istiqbali',
        )
        self.assertEqual(
            cache['translit_palavra_1701_front desk_ar'],
            'maktabu al-istiqbāli',
        )

    def test_translation_review_updates_cache_and_skips_unchanged_review(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 1,
            'Frase_EN': 'Good morning.',
            'Palavra_EN': 'morning',
        }
        cache = {
            '1_Good morning._fr': 'Bon matin.',
            'palavra_1_morning_fr': 'Matin',
        }
        resposta = {
            'id': 1,
            'lang': 'fr',
            'frase_traduzida': 'Bonjour.',
            'palavra_traduzida': 'matin',
            'frase_vocalizada': '',
            'palavra_vocalizada': '',
            'frase_leitura_kana': '',
            'palavra_leitura_kana': '',
        }

        with (
            patch.object(
                gerador,
                'IDIOMAS_CONFIG',
                {'fr': {'target': 'French as used in France'}},
            ),
            patch.object(
                gerador,
                'revisar_lote_com_retentativas',
                return_value=[resposta],
            ) as revisar,
            patch.object(gerador, 'salvar_cache'),
        ):
            revisados, corrigidos = gerador.revisar_cache_traducoes_com_ia(
                [registro],
                cache,
            )

            self.assertEqual((revisados, corrigidos), (1, 1))
            self.assertEqual(cache['1_Good morning._fr'], 'Bonjour.')
            self.assertEqual(cache['palavra_1_morning_fr'], 'matin')
            self.assertIn('revisao_traducao_v1_1_fr', cache)

            revisar.reset_mock()
            revisados, corrigidos = gerador.revisar_cache_traducoes_com_ia(
                [registro],
                cache,
            )

        self.assertEqual((revisados, corrigidos), (0, 0))
        revisar.assert_not_called()

    def test_translation_failure_log_parses_and_deduplicates_pending_entries(self):
        gerador = importlib.import_module('gerador_muti')
        with tempfile.TemporaryDirectory() as diretorio:
            caminho = os.path.join(diretorio, 'falhas_traducao.txt')
            with open(caminho, 'w', encoding='utf-8') as arquivo:
                arquivo.write(
                    'Lote incompleto/falho. Pendentes: 49/ar (vocalização).\n'
                )
                arquivo.write(
                    'Lote incompleto/falho. Pendentes: 49/ar, 86/ja.\n'
                )

            with patch.object(gerador, 'DIRETORIO_BASE', diretorio):
                falhas = gerador.carregar_falhas_traducao()

        self.assertEqual(falhas, {(49, 'ar'), (86, 'ja')})

    def test_failed_translation_entry_replaces_existing_cached_text(self):
        gerador = importlib.import_module('gerador_muti')
        entrada = {
            'id': 115,
            'lang': 'es',
            'idioma_destino': 'Spanish as used in Spain',
            'frase_ingles': 'Please call me tomorrow.',
            'palavra_ingles': 'tomorrow',
            'frase_existente': '',
            'palavra_existente': '',
            'forcar_retraducao': True,
        }
        cache = {
            '115_Please call me tomorrow._es': 'Llámame ayer.',
            'palavra_115_tomorrow_es': 'ayer',
        }
        resposta = {
            'id': 115,
            'lang': 'es',
            'frase_traduzida': 'Por favor, llámame mañana.',
            'palavra_traduzida': 'mañana',
            'frase_vocalizada': '',
            'palavra_vocalizada': '',
            'frase_leitura_kana': '',
            'palavra_leitura_kana': '',
        }

        with patch.object(
            gerador,
            'IDIOMAS_CONFIG',
            {'es': {'target': 'Spanish as used in Spain'}},
        ):
            recebidas, falhas = gerador.aplicar_traducoes_lote(
                [entrada],
                [resposta],
                cache,
            )

        self.assertEqual(recebidas, {(115, 'es')})
        self.assertEqual(falhas, {})
        self.assertEqual(
            cache['115_Please call me tomorrow._es'],
            'Por favor, llámame mañana.',
        )
        self.assertEqual(cache['palavra_115_tomorrow_es'], 'mañana')

    def test_fill_cache_processes_logged_failures_before_other_records(self):
        gerador = importlib.import_module('gerador_muti')
        registros = [
            {
                'ID': 1,
                'Frase_EN': 'The train is late.',
                'Palavra_EN': 'late',
            },
            {
                'ID': 49,
                'Frase_EN': 'Please call me tomorrow.',
                'Palavra_EN': 'tomorrow',
            },
        ]
        cache = {
            '49_Please call me tomorrow._es': 'Llámame ayer.',
            'palavra_49_tomorrow_es': 'ayer',
        }
        chamadas = []

        def responder(entradas):
            chamadas.append(entradas)
            return [
                {
                    'id': entrada['id'],
                    'lang': 'es',
                    'frase_traduzida': f"frase revisada {entrada['id']}",
                    'palavra_traduzida': 'mañana',
                    'frase_vocalizada': '',
                    'palavra_vocalizada': '',
                    'frase_leitura_kana': '',
                    'palavra_leitura_kana': '',
                }
                for entrada in entradas
            ]

        with (
            patch.object(
                gerador,
                'IDIOMAS_CONFIG',
                {'es': {'target': 'Spanish as used in Spain'}},
            ),
            patch.object(gerador, 'BATCH_SIZE', 1),
            patch.object(gerador, 'cache_idioma_completo', return_value=False),
            patch.object(
                gerador,
                'traduzir_lote_com_retentativas',
                side_effect=responder,
            ),
            patch.object(gerador, 'salvar_cache'),
            patch.object(gerador.time, 'sleep'),
        ):
            gerador.preencher_cache_com_lotes(
                registros,
                cache,
                {(49, 'es')},
            )

        self.assertEqual(chamadas[0][0]['id'], 49)
        self.assertTrue(chamadas[0][0]['forcar_retraducao'])
        self.assertEqual(chamadas[0][0]['frase_existente'], '')
        self.assertEqual(chamadas[1][0]['id'], 1)
        self.assertEqual(
            cache['49_Please call me tomorrow._es'],
            'frase revisada 49',
        )

    def test_complete_cache_validation_rejects_stale_phonetic_fields(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 7,
            'Frase_EN': 'Hello.',
            'Palavra_EN': 'coffee',
        }
        chave_frase = '7_Hello._ar'
        chave_palavra = 'palavra_7_coffee_ar'
        frase = 'مرحبا'
        palavra = 'القهوة'
        vocalizada_frase = 'مَرْحَبًا'
        vocalizada_palavra = 'الْقَهْوَةَ'
        translit_frase, romanizacao_frase = gerador.gerar_campos_foneticos(
            frase,
            'ar',
            vocalizada_frase,
        )
        translit_palavra, romanizacao_palavra = gerador.gerar_campos_foneticos(
            palavra,
            'ar',
            vocalizada_palavra,
        )
        cache = {
            chave_frase: frase,
            chave_palavra: palavra,
            f'vocalizada_{chave_frase}': vocalizada_frase,
            f'vocalizada_{chave_palavra}': vocalizada_palavra,
            f'translit_{chave_frase}': translit_frase,
            f'romanizacao_{chave_frase}': romanizacao_frase,
            f'translit_{chave_palavra}': translit_palavra,
            f'romanizacao_{chave_palavra}': romanizacao_palavra,
        }

        with patch.object(gerador, 'IDIOMAS_CONFIG', {'ar': {'target': 'Arabic'}}):
            gerador.validar_cache_completo([registro], cache)
            cache[f'romanizacao_{chave_frase}'] = 'incorrect'
            with self.assertRaisesRegex(
                ValueError,
                'Campos fonéticos inconsistentes',
            ):
                gerador.validar_cache_completo([registro], cache)

    def test_japanese_cache_rejects_a_kana_reading_that_contains_kanji(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 9,
            'Frase_EN': 'A sample sentence.',
            'Palavra_EN': 'sample',
        }
        cache = {
            '9_A sample sentence._ja': 'サンプル文です。',
            'palavra_9_sample_ja': 'サンプル',
            'leitura_kana_9_A sample sentence._ja': 'サンプル文です',
            'leitura_kana_palavra_9_sample_ja': 'サンプル',
        }

        with patch.object(
            gerador,
            'IDIOMAS_CONFIG',
            {'ja': {'target': 'Standard Japanese as used in Japan'}},
        ):
            self.assertFalse(
                gerador.cache_idioma_completo(registro, 'ja', cache)
            )

    def test_phonetic_cache_repair_scans_all_supported_languages_and_texts(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 8,
            'Frase_EN': 'A sample sentence.',
            'Palavra_EN': 'sample',
        }
        configs = {
            'ar': {'target': 'Arabic'},
            'zh': {'target': 'Mandarin', 'cache_key': 'zh_CN'},
            'ja': {'target': 'Japanese'},
            'ru': {'target': 'Russian'},
        }
        cache = {}
        for lang, config in configs.items():
            cache_lang = config.get('cache_key', lang)
            chave_frase = f'8_A sample sentence._{cache_lang}'
            chave_palavra = f'palavra_8_sample_{cache_lang}'
            cache[chave_frase] = f'phrase-{lang}'
            cache[chave_palavra] = f'word-{lang}'
            if lang == 'ar':
                cache[f'vocalizada_{chave_frase}'] = 'vocalized phrase'
                cache[f'vocalizada_{chave_palavra}'] = 'vocalized word'
            elif lang == 'ja':
                cache[f'leitura_kana_{chave_frase}'] = 'かな'
                cache[f'leitura_kana_{chave_palavra}'] = 'かな'

        def gerar(texto, lang, leitura=''):
            return f'translit-{lang}-{texto}', f'roman-{lang}-{texto}'

        with (
            patch.object(gerador, 'IDIOMAS_CONFIG', configs),
            patch.object(gerador, 'gerar_campos_foneticos', side_effect=gerar),
            patch.object(gerador, '_validar_vocalizacao_arabe'),
        ):
            alteracoes = gerador.reparar_romanizacao_cache(
                [registro],
                cache,
            )

        self.assertEqual(alteracoes, 16)
        for lang, config in configs.items():
            cache_lang = config.get('cache_key', lang)
            for chave in (
                f'8_A sample sentence._{cache_lang}',
                f'palavra_8_sample_{cache_lang}',
            ):
                self.assertEqual(
                    cache[f'translit_{chave}'],
                    f'translit-{lang}-{cache[chave]}',
                )
                self.assertEqual(
                    cache[f'romanizacao_{chave}'],
                    f'roman-{lang}-{cache[chave]}',
                )

    def test_cache_palavra_usa_chave_sem_diferenca_de_caixa(self):
        gerador = importlib.import_module('gerador_muti')

        self.assertEqual(
            gerador.chave_cache_palavra(1, 'Hello', 'ar'),
            'palavra_1_hello_ar',
        )

    def test_preparar_pastas_audio_cria_uma_pasta_por_idioma(self):
        gerador = importlib.import_module('gerador_muti')

        with tempfile.TemporaryDirectory(
            dir=gerador.DIRETORIO_BASE
        ) as diretorio_base:
            raiz, pastas = gerador.preparar_pastas_audio(diretorio_base)

            self.assertTrue(os.path.isdir(raiz))
            self.assertEqual(set(pastas), set(gerador.IDIOMAS_CONFIG))
            self.assertTrue(all(os.path.isdir(pasta) for pasta in pastas.values()))
            self.assertFalse(os.path.isdir(os.path.join(raiz, 'palavras')))

    def test_audio_generator_writes_phrase_audio_in_mp3(self):
        gerador = importlib.import_module('gerador_muti')

        class FakeCommunicate:
            def __init__(self, text, voice):
                self.text = text
                self.voice = voice

            async def save(self, path):
                with open(path, 'wb') as audio:
                    audio.write(b'fake-mp3-content')

        with tempfile.TemporaryDirectory(
            dir=gerador.DIRETORIO_BASE
        ) as diretorio:
            caminho = os.path.join(diretorio, 'ar_1.mp3')
            with patch.object(
                gerador.edge_tts,
                'Communicate',
                FakeCommunicate,
            ):
                resultado = asyncio.run(
                    gerador.gerar_audio_com_insistencia(
                        'مرحباً، كيف حالك؟',
                        caminho,
                        'ar-SA-HamedNeural',
                    )
                )

            self.assertTrue(resultado)
            self.assertTrue(os.path.isfile(caminho))
            self.assertGreater(os.path.getsize(caminho), 0)

    def test_audio_cache_mode_generates_only_cached_phrases(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 1,
            'Tema': 'Test',
            'Palavra_EN': 'hello',
            'Palavra_PT': 'olá',
            'Frase_EN': 'Hello there.',
            'Frase_PT': 'Olá.',
        }
        cache = {
            '1_Hello there._ar': 'مرحباً',
            'palavra_1_hello_ar': 'مرحباً',
        }
        class FakeCommunicate:
            def __init__(self, text, voice):
                self.text = text
                self.voice = voice

            async def save(self, path):
                with open(path, 'wb') as audio:
                    audio.write(b'fake-mp3-content')

        with tempfile.TemporaryDirectory(
            dir=gerador.DIRETORIO_BASE
        ) as diretorio:
            tsv = os.path.join(diretorio, 'input.tsv')
            with open(tsv, 'w', encoding='utf-8') as arquivo:
                arquivo.write('fixture')
            with (
                patch.object(gerador, 'validar_base_anki', return_value=[registro]),
                patch.object(gerador.edge_tts, 'Communicate', FakeCommunicate),
            ):
                resumo = asyncio.run(
                    gerador.gerar_audios_frases_do_cache(
                        tsv,
                        cache=cache,
                        diretorio_base=diretorio,
                    )
                )

            self.assertEqual(resumo['audios_gerados'], 1)
            self.assertEqual(resumo['idiomas_ignorados'], 7)
            self.assertTrue(
                os.path.isfile(
                    os.path.join(diretorio, 'audios_poliglota', 'ar', 'ar_1.mp3')
                )
            )

    def test_mandarin_romanization_uses_tone_marked_pinyin(self):
        gerador = importlib.import_module('gerador_muti')

        self.assertEqual(
            gerador.gerar_transliteracao('你好，世界！', 'zh'),
            'nǐ hǎo， shì jiè！',
        )
        self.assertEqual(
            gerador.gerar_transliteracao('重庆银行', 'zh'),
            'chóng qìng yín háng',
        )

    def test_japanese_romaji_converts_kana_reading_to_hepburn(self):
        gerador = importlib.import_module('gerador_muti')

        self.assertEqual(
            gerador.gerar_transliteracao(
                'こんにちは！これは市内で最高の家です。',
                'ja',
                'コンニチハ！コレハシナイデサイコウノイエデス。',
            ),
            'Konnichiwa! Kore wa shinai de saikō no ie desu.',
        )
        self.assertEqual(
            gerador.gerar_transliteracao(
                'こんにちは、マーク！ここで会うとは思いませんでした。',
                'ja',
                'コンニチハ、マーク！ココデアウトハオモイマセンデシタ。',
            ),
            'Konnichiwa, māku! Koko de au to wa omoimasendeshita.',
        )
        self.assertEqual(
            gerador.gerar_transliteracao('スーパー', 'ja', 'スーパー'),
            'Sūpā',
        )
        self.assertEqual(
            gerador.gerar_transliteracao(
                'おはよう、ポール！いつもここでコーヒーを買っています。',
                'ja',
                'オハヨウ、ポール！イツモココデコーヒーヲカッテイマス。',
            ),
            'Ohayō, pōru! Itsumo koko de kōhī o katte imasu.',
        )

    def test_japanese_te_form_stays_attached_before_iru_auxiliary(self):
        gerador = importlib.import_module('gerador_muti')

        casos = (
            (
                '\u53d6\u308a\u7d44\u3093\u3067\u3044\u307e\u3059',
                '\u30c8\u30ea\u30af\u30f3\u30c7\u30a4\u30de\u30b9',
                'Torikunde imasu',
            ),
            (
                '\u8cb7\u3063\u3066\u3044\u307e\u3059',
                '\u30ab\u30c3\u30c6\u30a4\u30de\u30b9',
                'Katte imasu',
            ),
            (
                '\u98f2\u3093\u3067\u3044\u307e\u3059',
                '\u30ce\u30f3\u30c7\u30a4\u30de\u30b9',
                'Nonde imasu',
            ),
        )
        for traducao, leitura, esperado in casos:
            with self.subTest(esperado=esperado):
                self.assertEqual(
                    gerador.gerar_romanizacao(traducao, 'ja', leitura),
                    esperado,
                )

    def test_russian_romanization_uses_student_friendly_latin(self):
        gerador = importlib.import_module('gerador_muti')

        self.assertEqual(
            gerador.gerar_transliteracao('Привет, Елена!', 'ru'),
            'Privet, Elena!',
        )
        self.assertEqual(
            gerador.gerar_transliteracao_tecnica('Ёж, Юлия', 'ru'),
            'Ëž, Ûliâ',
        )

    def test_cache_keeps_romanization_separate_from_transliteration(self):
        gerador = importlib.import_module('gerador_muti')
        cache = {
            '1_你好_zh_CN': '你好',
            'palavra_1_hello_zh_CN': '你好',
        }

        alterou = gerador.atualizar_cache_fonetico(
            cache,
            '1_你好_zh_CN',
            'palavra_1_hello_zh_CN',
            'zh',
            '你好',
            '你好',
        )

        self.assertTrue(alterou)
        self.assertEqual(cache['translit_1_你好_zh_CN'], '')
        self.assertEqual(cache['romanizacao_1_你好_zh_CN'], 'nǐ hǎo')
        self.assertEqual(cache['1_你好_zh_CN'], '你好')
        self.assertEqual(cache['palavra_1_hello_zh_CN'], '你好')

    def test_cache_fill_adds_romanization_for_existing_translations(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 1,
            'Frase_EN': 'Hello.',
            'Palavra_EN': 'hello',
        }
        chave_frase = '1_Hello._zh_CN'
        chave_palavra = 'palavra_1_hello_zh_CN'
        cache = {
            chave_frase: '你好',
            chave_palavra: '你好',
        }

        with (
            patch.object(gerador, 'IDIOMAS_CONFIG', {
                'zh': gerador.IDIOMAS_CONFIG['zh'],
            }),
            patch.object(gerador, 'salvar_cache') as salvar_cache,
        ):
            gerador.preencher_cache_com_lotes([registro], cache)

        salvar_cache.assert_called_once_with(cache)
        self.assertEqual(cache[f'translit_{chave_frase}'], '')
        self.assertEqual(cache[f'romanizacao_{chave_frase}'], 'nǐ hǎo')
        self.assertEqual(cache[f'romanizacao_{chave_palavra}'], 'nǐ hǎo')

    def test_repair_cache_fills_blank_student_romanization(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 1,
            'Frase_EN': 'Hello.',
            'Palavra_EN': 'hello',
        }
        chave_frase = '1_Hello._zh_CN'
        chave_palavra = 'palavra_1_hello_zh_CN'
        cache = {
            chave_frase: '你好',
            chave_palavra: '你好',
            f'romanizacao_{chave_frase}': '',
            f'romanizacao_{chave_palavra}': '',
            f'translit_{chave_frase}': 'legacy',
        }

        reparadas = gerador.reparar_romanizacao_cache([registro], cache)

        self.assertEqual(reparadas, 4)
        self.assertEqual(cache[f'romanizacao_{chave_frase}'], 'nǐ hǎo')
        self.assertEqual(cache[f'romanizacao_{chave_palavra}'], 'nǐ hǎo')
        self.assertEqual(cache[f'translit_{chave_frase}'], '')

    def test_anki_model_has_separate_transliteration_and_romanization_fields(self):
        gerador = importlib.import_module('gerador_muti')

        nomes = [campo['name'] for campo in gerador.MODELO_POLIGLOTA.fields]

        self.assertEqual(len(nomes), 14)
        self.assertIn('Transliteracao', nomes)
        self.assertIn('Romanizacao', nomes)
        self.assertIn('TransliteracaoPalavra', nomes)
        self.assertIn('RomanizacaoPalavra', nomes)
        self.assertNotIn('AudioPalavra', nomes)
        self.assertNotIn('AudioPalavra', gerador.MODELO_POLIGLOTA.templates[0]['qfmt'])
        self.assertNotEqual(gerador.MODELO_POLIGLOTA.model_id, 1987392400)
        self.assertNotIn('Transliteracao', gerador.MODELO_POLIGLOTA.templates[0]['qfmt'])
        self.assertIn('Como ler a palavra', gerador.MODELO_POLIGLOTA.templates[0]['qfmt'])

    def test_french_translation_and_speech_are_set_to_france(self):
        gerador = importlib.import_module('gerador_muti')
        config = gerador.IDIOMAS_CONFIG['fr']

        self.assertEqual(config['locale'], 'fr-FR')
        self.assertEqual(config['cache_key'], 'fr_FR')
        self.assertIn('not Canadian French', config['target'])
        self.assertEqual(config['voz'], 'fr-FR-DeniseNeural')

    def test_carregar_cache_reporta_json_corrompido(self):
        gerador = importlib.import_module('gerador_muti')

        cache_path = 'cache_traducoes_test.json'
        original = gerador.CACHE_ARQUIVO
        gerador.CACHE_ARQUIVO = cache_path

        try:
            with open(cache_path, 'w', encoding='utf-8') as f:
                f.write('{"valid": true, "broken": "partial')

            with self.assertRaises(json.JSONDecodeError):
                gerador.carregar_cache()
        finally:
            gerador.CACHE_ARQUIVO = original
            if os.path.exists(cache_path):
                os.remove(cache_path)

    def test_salvar_cache_retries_on_permission_error(self):
        gerador = importlib.import_module('gerador_muti')

        cache_path = 'cache_traducoes_retry_test.json'
        original = gerador.CACHE_ARQUIVO
        gerador.CACHE_ARQUIVO = cache_path
        real_replace = gerador.os.replace
        calls = []

        def fake_replace(src, dst):
            calls.append((src, dst))
            if len(calls) == 1:
                raise PermissionError(13, 'Acesso negado')
            return real_replace(src, dst)

        gerador.os.replace = fake_replace

        try:
            gerador.salvar_cache({'ok': True})
            with open(cache_path, 'r', encoding='utf-8') as f:
                self.assertEqual(json.load(f), {'ok': True})
            self.assertGreaterEqual(len(calls), 2)
        finally:
            gerador.os.replace = real_replace
            gerador.CACHE_ARQUIVO = original
            for nome in (cache_path, f'{cache_path}.tmp'):
                if os.path.exists(nome):
                    os.remove(nome)

    def test_modo_somente_anki_rejeita_cache_incompleto(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 1,
            'Frase_EN': 'Hello there.',
            'Palavra_EN': 'hello',
        }

        with self.assertRaisesRegex(ValueError, 'Cache incompleto'):
            gerador.validar_cache_completo([registro], {})

    def test_gemini_sem_chave_exibe_instrucao_de_configuracao(self):
        gerador = importlib.import_module('gerador_muti')

        with (
            patch.object(gerador, 'client', None),
            patch.object(gerador, 'cliente_lmstudio', None),
        ):
            with self.assertRaisesRegex(
                gerador.ErroProvedorPermanente,
                'Chave da API ausente',
            ):
                gerador.chamar_ia_com_fallback('{"traducoes": []}')

    def test_gemini_usa_endpoint_chat_json_e_modelo_configurado(self):
        gerador = importlib.import_module('gerador_muti')
        resposta = type(
            'Resposta',
            (),
            {
                'choices': [
                    type(
                        'Escolha',
                        (),
                        {
                            'message': type(
                                'Mensagem',
                                (),
                                {'content': '{"traducoes": []}'},
                            )(),
                        },
                    )(),
                ],
            },
        )()
        chamadas = []

        class Completions:
            def create(self, **kwargs):
                chamadas.append(kwargs)
                return resposta

        class Cliente:
            chat = type(
                'Chat',
                (),
                {'completions': Completions()},
            )()

        with (
            patch.object(gerador, 'client', Cliente()),
            patch.object(gerador, 'modelo_ia', 'gemini-test-model'),
            patch.object(gerador, 'GEMINI_COTA_ESGOTADA', False),
        ):
            texto = gerador.chamar_ia_com_fallback('Translate this.')

        self.assertEqual(texto, '{"traducoes": []}')
        self.assertEqual(len(chamadas), 1)
        self.assertEqual(chamadas[0]['model'], 'gemini-test-model')
        self.assertEqual(
            chamadas[0]['response_format'],
            {'type': 'json_object'},
        )

    def test_gemini_404_interrompe_sem_tentar_fallback_local(self):
        gerador = importlib.import_module('gerador_muti')

        class Completions:
            def create(self, **kwargs):
                erro = RuntimeError('model_not_found')
                erro.status_code = 404
                raise erro

        cliente = type(
            'Cliente',
            (),
            {'chat': type('Chat', (), {'completions': Completions()})()},
        )()

        with (
            patch.object(gerador, 'client', cliente),
            patch.object(gerador, 'cliente_lmstudio', None),
            patch.object(gerador, 'GEMINI_COTA_ESGOTADA', False),
        ):
            with self.assertRaisesRegex(
                gerador.ErroProvedorPermanente,
                'HTTP 404',
            ):
                gerador.chamar_ia_com_fallback('Translate this.')

    def test_xai_model_not_found_nao_repete_chamadas_ao_lote(self):
        gerador = importlib.import_module('gerador_muti')

        with (
            patch.object(
                gerador,
                'traduzir_lote_com_ia',
                side_effect=gerador.ErroProvedorPermanente(
                    'API xAI recusou a solicitação (HTTP 404).'
                ),
            ) as traduzir,
            patch.object(gerador.time, 'sleep') as dormir,
        ):
            with self.assertRaisesRegex(
                gerador.ErroProvedorPermanente,
                'HTTP 404',
            ):
                gerador.traduzir_lote_com_retentativas(
                    [{'id': 1, 'lang': 'ar'}],
                )

        traduzir.assert_called_once()
        dormir.assert_not_called()

    def test_retentativa_de_lote_repete_falha_de_rede_transitoria(self):
        gerador = importlib.import_module('gerador_muti')
        resposta = [{'id': 1, 'lang': 'fr'}]
        saida = io.StringIO()

        with (
            patch.object(
                gerador,
                'traduzir_lote_com_ia',
                side_effect=[
                    TimeoutError('simulated network timeout'),
                    resposta,
                ],
            ) as traduzir,
            patch.object(gerador.time, 'sleep') as dormir,
            contextlib.redirect_stdout(saida),
        ):
            resultado = gerador.traduzir_lote_com_retentativas(
                [{'id': 1, 'lang': 'fr'}],
            )

        self.assertEqual(resultado, resposta)
        self.assertEqual(traduzir.call_count, 2)
        dormir.assert_called_once_with(5)
        self.assertIn('simulated network timeout', saida.getvalue())

    def test_preencher_cache_envia_lotes_de_dez_registros(self):
        gerador = importlib.import_module('gerador_muti')
        registros = [
            {
                'ID': numero,
                'Frase_EN': f'Hello {numero}.',
                'Palavra_EN': 'hello',
            }
            for numero in range(1, 12)
        ]
        cache = {}
        tamanhos_lotes = []

        def traduzir_lote(entradas):
            tamanhos_lotes.append(len(entradas))
            return [
                {
                    'id': entrada['id'],
                    'lang': entrada['lang'],
                    'frase_traduzida': f"Bonjour {entrada['id']}.",
                    'palavra_traduzida': 'bonjour',
                    'frase_vocalizada': '',
                    'palavra_vocalizada': '',
                    'frase_leitura_kana': '',
                    'palavra_leitura_kana': '',
                }
                for entrada in entradas
            ]

        with (
            patch.object(gerador, 'IDIOMAS_CONFIG', {
                'fr': gerador.IDIOMAS_CONFIG['fr'],
            }),
            patch.object(
                gerador,
                'traduzir_lote_com_retentativas',
                side_effect=traduzir_lote,
            ),
            patch.object(gerador, 'salvar_cache') as salvar_cache,
        ):
            gerador.preencher_cache_com_lotes(registros, cache)

        self.assertEqual(tamanhos_lotes, [10, 1])
        self.assertEqual(salvar_cache.call_count, 2)
        self.assertEqual(cache['1_Hello 1._fr_FR'], 'Bonjour 1.')
        self.assertEqual(cache['palavra_11_hello_fr_FR'], 'bonjour')

    def test_preencher_cache_normaliza_idioma_locale_da_resposta(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 1,
            'Frase_EN': 'Hello.',
            'Palavra_EN': 'hello',
        }
        cache = {}
        traducao = {
            'id': 1,
            'lang': 'es-ES',
            'frase_traduzida': 'Hola.',
            'palavra_traduzida': 'hola',
            'frase_vocalizada': '',
            'palavra_vocalizada': '',
            'frase_leitura_kana': '',
            'palavra_leitura_kana': '',
        }

        with (
            patch.object(gerador, 'IDIOMAS_CONFIG', {
                'es': gerador.IDIOMAS_CONFIG['es'],
            }),
            patch.object(
                gerador,
                'traduzir_lote_com_retentativas',
                return_value=[traducao],
            ),
            patch.object(gerador, 'salvar_cache'),
        ):
            gerador.preencher_cache_com_lotes([registro], cache)

        self.assertEqual(cache['1_Hello._es_ES'], 'Hola.')
        self.assertEqual(cache['palavra_1_hello_es_ES'], 'hola')

    def test_lote_com_cache_arabe_incompleto_preserva_traducao_existente(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 1,
            'Frase_EN': 'Hello.',
            'Palavra_EN': 'hello',
        }
        cache = {
            '1_Hello._ar': 'مرحبا',
            'palavra_1_hello_ar': 'مرحبا',
        }
        resultado_lote = [{
            'id': 1,
            'lang': 'ar',
            'frase_traduzida': 'مرحبا',
            'palavra_traduzida': 'مرحبا',
            'frase_vocalizada': 'مَرْحَبًا',
            'palavra_vocalizada': 'مَرْحَبًا',
            'frase_leitura_kana': '',
            'palavra_leitura_kana': '',
        }]

        with (
            patch.object(gerador, 'IDIOMAS_CONFIG', {
                'ar': gerador.IDIOMAS_CONFIG['ar'],
            }),
            patch.object(
                gerador,
                'traduzir_lote_com_retentativas',
                return_value=resultado_lote,
            ),
            patch.object(gerador, 'salvar_cache'),
        ):
            gerador.preencher_cache_com_lotes([registro], cache)

        self.assertEqual(cache['1_Hello._ar'], 'مرحبا')
        self.assertEqual(cache['palavra_1_hello_ar'], 'مرحبا')
        self.assertEqual(cache['vocalizada_1_Hello._ar'], 'مَرْحَبًا')
        self.assertEqual(cache['translit_1_Hello._ar'], 'marḥaban')
        self.assertEqual(cache['romanizacao_1_Hello._ar'], 'marhaban')

    def test_cache_japones_sem_leitura_kana_permanece_incompleto(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 1,
            'Frase_EN': 'Hello.',
            'Palavra_EN': 'hello',
        }
        cache = {
            '1_Hello._ja': 'こんにちは',
            'palavra_1_hello_ja': 'こんにちは',
        }

        self.assertFalse(
            gerador.cache_idioma_completo(registro, 'ja', cache)
        )

    def test_lote_incompleto_registra_pendencias_e_continua(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 1,
            'Frase_EN': 'Hello.',
            'Palavra_EN': 'hello',
        }
        cache = {}

        with (
            patch.object(gerador, 'IDIOMAS_CONFIG', {
                'fr': gerador.IDIOMAS_CONFIG['fr'],
            }),
            patch.object(
                gerador,
                'traduzir_lote_com_retentativas',
                return_value=[],
            ),
            patch.object(gerador, 'salvar_cache') as salvar_cache,
        ):
            with (
                patch('builtins.open', return_value=io.StringIO()),
                contextlib.redirect_stdout(io.StringIO()) as saida,
            ):
                gerador.preencher_cache_com_lotes([registro], cache)

        salvar_cache.assert_not_called()
        self.assertEqual(cache, {})
        self.assertIn('lote incompleto', saida.getvalue())

    def test_lote_salva_itens_validos_e_registra_arabe_pendente(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 1,
            'Frase_EN': 'Hello.',
            'Palavra_EN': 'hello',
        }
        cache = {}
        resposta = [
            {
                'id': 1,
                'lang': 'fr',
                'frase_traduzida': 'Bonjour.',
                'palavra_traduzida': 'bonjour',
                'frase_vocalizada': '',
                'palavra_vocalizada': '',
                'frase_leitura_kana': '',
                'palavra_leitura_kana': '',
            },
            {
                'id': 1,
                'lang': 'ar',
                'frase_traduzida': 'مرحبا',
                'palavra_traduzida': 'مرحبا',
                'frase_vocalizada': '',
                'palavra_vocalizada': '',
                'frase_leitura_kana': '',
                'palavra_leitura_kana': '',
                '_erro_validacao': 'harakāt ausentes',
            },
        ]

        with (
            patch.object(gerador, 'IDIOMAS_CONFIG', {
                'fr': gerador.IDIOMAS_CONFIG['fr'],
                'ar': gerador.IDIOMAS_CONFIG['ar'],
            }),
            patch.object(
                gerador,
                'traduzir_lote_com_retentativas',
                return_value=resposta,
            ),
            patch.object(gerador, 'salvar_cache') as salvar_cache,
            patch.object(gerador.time, 'sleep'),
        ):
            with (
                patch('builtins.open', return_value=io.StringIO()),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                gerador.preencher_cache_com_lotes([registro], cache)

        salvar_cache.assert_called_once()
        self.assertEqual(cache['1_Hello._fr_FR'], 'Bonjour.')
        self.assertNotIn('1_Hello._ar', cache)









    def test_validar_cache_exige_chaves_com_locale_especifico(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 1,
            'Frase_EN': 'Hello there.',
            'Palavra_EN': 'hello',
        }
        amostras = {
            'ar': ('مرحبا', 'مرحب', 'مَرْحَبًا', 'مَرْحَب'),
            'zh': ('你好。', '你好', '', ''),
            'ja': ('こんにちは', 'ハロー', 'コンニチワ', 'ハロー'),
            'ru': ('Привет.', 'привет', '', ''),
        }
        cache = {}
        for lang, config in gerador.IDIOMAS_CONFIG.items():
            cache_lang = config.get('cache_key', lang)
            frase, palavra, leitura_frase, leitura_palavra = amostras.get(
                lang,
                ('Tradução da frase', 'Tradução da palavra', '', ''),
            )
            chave_frase = f"1_{registro['Frase_EN']}_{cache_lang}"
            chave_palavra = f"palavra_1_hello_{cache_lang}"
            cache[chave_frase] = frase
            cache[chave_palavra] = palavra
            if lang == 'ar':
                cache[f"vocalizada_{chave_frase}"] = leitura_frase
                cache[f"vocalizada_{chave_palavra}"] = leitura_palavra
            elif lang == 'ja':
                cache[f"leitura_kana_{chave_frase}"] = leitura_frase
                cache[f"leitura_kana_{chave_palavra}"] = leitura_palavra
            if lang in {'ar', 'zh', 'ja', 'ru'}:
                gerador.atualizar_cache_fonetico(
                    cache,
                    chave_frase,
                    chave_palavra,
                    lang,
                    frase,
                    palavra,
                    leitura_frase,
                    leitura_palavra,
                )

        gerador.validar_cache_completo([registro], cache)
        cache['1_Hello there._fr'] = cache.pop('1_Hello there._fr_FR')

        with self.assertRaisesRegex(ValueError, 'Cache incompleto'):
            gerador.validar_cache_completo([registro], cache)

    def test_deck_informa_que_conteudo_e_interno_e_nao_revisado(self):
        gerador = importlib.import_module('gerador_muti')
        qfmt = gerador.MODELO_POLIGLOTA.templates[0]['qfmt']

        self.assertEqual(gerador.STATUS_PACOTE, 'INTERNO_NAO_REVISADO')
        self.assertIn('MATERIAL INTERNO', qfmt)
        self.assertIn('Como ler a palavra', qfmt)
        self.assertIn('Como ler a frase', qfmt)
        self.assertIsNone(gerador._RE_EMOJI.search(qfmt))
        self.assertEqual(
            gerador.aplicar_variante_regional(
                'en la pantalla de la computadora.',
                'es',
                'on the computer screen.',
            ),
            'en la pantalla del ordenador.',
        )
        with self.assertRaisesRegex(ValueError, 'tag metalinguística'):
            gerador.validar_resultado_traducao(
                {
                    'frase_traduzida': 'Hola amigo (informal).',
                    'palavra_traduzida': 'amigo',
                    'frase_vocalizada': '',
                    'palavra_vocalizada': '',
                    'frase_leitura_kana': '',
                    'palavra_leitura_kana': '',
                },
                'Spanish as used in Spain (es-ES)',
            )

    def test_romanizacoes_corrigem_casos_criticos_ja_zh_ar(self):
        gerador = importlib.import_module('gerador_muti')

        # Japonês: números com sufixo, katakana estendido, partícula て e 駅/私
        self.assertEqual(
            gerador.gerar_romanizacao('シェフの2人のプロジェクト', 'ja', 'シェフノフタリノプロジェクト'),
            'Shefu no futari no purojekuto',
        )
        self.assertEqual(
            gerador.gerar_romanizacao('中央駅で3日待つ', 'ja', 'チュウオウエキデミッカマツ'),
            'Chūōeki de mikka matsu',
        )
        self.assertEqual(
            gerador.gerar_romanizacao('何を食べますか？', 'ja', 'ナニヲタベマスカ？'),
            'Nani o tabemasu ka?',
        )
        self.assertEqual(
            gerador.gerar_romanizacao('50万円', 'ja', '50マンエン'),
            '50-man en',
        )

        # Mandarim: neutros 地/得 vs compostos substantivos/verbais
        self.assertEqual(
            gerador.gerar_romanizacao('他安全地到达了。', 'zh'),
            'tā ān quán de dào dá le.',
        )
        self.assertEqual(
            gerador.gerar_romanizacao('我得走了，他说得对！', 'zh'),
            'wǒ děi zǒu le, tā shuō de duì!',
        )
        self.assertIn('dì fāng', gerador.gerar_romanizacao('这是个好地方。', 'zh'))

        # Árabe: assimilação solar, tā marbūṭa sem 'aa', alif maqṣūra e alif inicial
        self.assertEqual(
            gerador.gerar_romanizacao('الشمس', 'ar', 'الشَّمْسُ'),
            'ash-shamsu',
        )
        self.assertEqual(
            gerador.gerar_romanizacao('منطقة على مقهى', 'ar', 'مِنْطَقَةٌ عَلَى مَقْهًى'),
            "mintaqatun 'ala maqhan",
        )
        self.assertEqual(
            gerador.gerar_romanizacao('منطقة', 'ar', 'مِنْطَقَة'),
            'mintaqa',
        )
        self.assertEqual(
            gerador.gerar_romanizacao('على', 'ar', 'عَلَى'),
            "'ala",
        )
        self.assertTrue(
            gerador.gerar_romanizacao('استرداد', 'ar', 'اسْتِرْدَادًا').startswith('istirdad'),
        )

    def test_reconciliar_falhas_e_audios_palavras_cache(self):
        gerador = importlib.import_module('gerador_muti')
        registro = {
            'ID': 1,
            'Tema': 'Saudação',
            'Palavra_EN': 'hello',
            'Palavra_PT': 'olá',
            'Frase_EN': 'Hello there.',
            'Frase_PT': 'Olá.',
        }
        cache = {
            '1_Hello there._fr_FR': 'Bonjour.',
            'palavra_1_hello_fr_FR': 'bonjour',
        }

        class FakeCommunicate:
            def __init__(self, text, voice, rate='+0%'):
                self.text = text
                self.voice = voice
                self.rate = rate

            async def save(self, path):
                with open(path, 'wb') as audio:
                    audio.write(b'fake-mp3-word')

        with tempfile.TemporaryDirectory(dir=gerador.DIRETORIO_BASE) as diretorio:
            log = os.path.join(diretorio, 'falhas_traducao.txt')
            with open(log, 'w', encoding='utf-8') as arquivo:
                arquivo.write('Lote incompleto/falho. Pendentes: 1/fr, 1652/ar\n')

            resolvidas, restantes = gerador.reconciliar_falhas_traducao(
                [registro],
                cache,
                caminho=log,
            )
            self.assertEqual((resolvidas, restantes), (1, 1))
            with open(log, 'r', encoding='utf-8') as arquivo:
                self.assertEqual(arquivo.read().strip(), 'Lote incompleto/falho. Pendentes: 1652/ar')

            tsv = os.path.join(diretorio, 'input.tsv')
            with open(tsv, 'w', encoding='utf-8') as arquivo:
                arquivo.write('fixture')
            with (
                patch.object(gerador, 'validar_base_anki', return_value=[registro]),
                patch.object(gerador.edge_tts, 'Communicate', FakeCommunicate),
            ):
                resumo = asyncio.run(
                    gerador.gerar_audios_palavras_do_cache(
                        tsv,
                        cache=cache,
                        diretorio_base=diretorio,
                        idiomas={'fr'},
                    )
                )
            self.assertEqual(resumo['audios_gerados'], 1)
            self.assertTrue(
                os.path.isfile(
                    os.path.join(diretorio, 'audios_poliglota', 'palavras', 'fr', 'fr_palavra_1.mp3')
                )
            )


class RotacaoVozBlocoTests(unittest.TestCase):
    def test_selecionar_voz_bloco_mantem_consistencia_no_bloco_e_alterna_genero(self):
        gerador = importlib.import_module('gerador_muti')
        for lang, config in gerador.IDIOMAS_CONFIG.items():
            vozes = config.get('vozes', [])
            self.assertGreaterEqual(len(vozes), 2, msg=f'{lang} precisa de par masculino/feminino')
            bloco_1 = {gerador.selecionar_voz_bloco(i, config) for i in range(1, 11)}
            bloco_2 = {gerador.selecionar_voz_bloco(i, config) for i in range(11, 21)}
            self.assertEqual(bloco_1, {vozes[0]})
            self.assertEqual(bloco_2, {vozes[1]})
            self.assertNotEqual(bloco_1, bloco_2)

    def test_audio_cache_frases_arabe_usa_forma_vocalizada_e_voz_do_bloco(self):
        gerador = importlib.import_module('gerador_muti')
        chamadas = []

        async def fake_gerar(texto, caminho, voz, rate='+0%'):
            chamadas.append((texto, os.path.basename(caminho), voz))

        cache = {
            '1_Hello_ar': 'مرحبا',
            'vocalizada_1_Hello_ar': 'مَرْحَبًا',
            '11_World_ar': 'عالم',
            'vocalizada_11_World_ar': 'عَالَمٌ',
        }
        registros = [
            {'ID': '1', 'Frase_EN': 'Hello', 'Palavra_EN': 'hi'},
            {'ID': '11', 'Frase_EN': 'World', 'Palavra_EN': 'earth'},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            caminho_tsv = os.path.join(tmp, 'teste.tsv')
            with open(caminho_tsv, 'w', encoding='utf-8') as f:
                f.write('')
            with (
                patch.object(gerador, 'validar_base_anki', return_value=registros),
                patch.object(gerador, 'gerar_audio_com_insistencia', side_effect=fake_gerar),
            ):
                estat = asyncio.run(
                    gerador.gerar_audios_frases_do_cache(
                        caminho_tsv,
                        cache=cache,
                        diretorio_base=tmp,
                        idiomas={'ar'},
                        concorrencia=2,
                    )
                )

        self.assertEqual(
            chamadas,
            [
                ('مَرْحَبًا', 'ar_1.mp3', 'ar-SA-HamedNeural'),
                ('عَالَمٌ', 'ar_11.mp3', 'ar-SA-ZariyahNeural'),
            ],
        )


class NanoGPTMultiProviderAndGuardsTests(unittest.TestCase):
    def test_resolver_config_provedor_seleciona_nanogpt_sem_gemini_key(self):
        gerador = importlib.import_module('gerador_muti')
        with (
            patch.object(gerador, '_PROVEDOR_FORCADO', ''),
            patch.object(gerador, '_GEMINI_API_KEY', ''),
            patch.object(gerador, '_NANOGPT_API_KEY', 'sk-nano-teste'),
            patch.object(gerador, '_OPENAI_API_KEY', ''),
            patch.object(gerador, '_CUSTOM_BASE_URL', ''),
            patch.dict(os.environ, {}, clear=False),
        ):
            provedor, key, base_url, modelo, pausa = (
                gerador._resolver_config_provedor()
            )

        self.assertEqual(provedor, 'nanogpt')
        self.assertEqual(key, 'sk-nano-teste')
        self.assertEqual(base_url, 'https://nano-gpt.com/api/v1')
        self.assertEqual(modelo, 'openai/gpt-5-mini')
        self.assertEqual(pausa, 0.5)

    def test_validacao_bloqueia_eco_em_ingles_e_escrita_errada_em_zh(self):
        gerador = importlib.import_module('gerador_muti')
        invalido = {
            'frase_traduzida': "Indeed, I'm often at my desk well before the city fully stirs.",
            'palavra_traduzida': 'To stir',
            'frase_vocalizada': '',
            'palavra_vocalizada': '',
            'frase_leitura_kana': '',
            'palavra_leitura_kana': '',
        }
        with self.assertRaisesRegex(ValueError, 'escrita esperada'):
            gerador.validar_resultado_traducao(
                invalido,
                'Standard Mandarin as used in mainland China',
                frase_ingles="Indeed, I'm often at my desk well before the city fully stirs.",
                palavra_ingles='To stir',
            )

        registro = {
            'ID': 1914,
            'Frase_EN': "Indeed, I'm often at my desk well before the city fully stirs.",
            'Palavra_EN': 'To stir',
        }
        cache_eco = {
            "1914_Indeed, I'm often at my desk well before the city fully stirs._zh_CN":
                "Indeed, I'm often at my desk well before the city fully stirs.",
            'palavra_1914_to stir_zh_CN': 'To stir',
        }
        self.assertFalse(
            gerador.cache_idioma_completo(registro, 'zh', cache_eco)
        )

        def responder_corrigido(itens, modelo=None):
            return [
                {
                    'id': 1914,
                    'lang': 'zh',
                    'frase_traduzida': '的确，我常常在城市完全苏醒前就坐在办公桌前了。',
                    'palavra_traduzida': '苏醒',
                    'frase_vocalizada': '',
                    'palavra_vocalizada': '',
                    'frase_leitura_kana': '',
                    'palavra_leitura_kana': '',
                }
            ]

        with (
            patch.object(
                gerador,
                'IDIOMAS_CONFIG',
                {'zh': gerador.IDIOMAS_CONFIG['zh']},
            ),
            patch.object(
                gerador,
                'traduzir_lote_com_retentativas',
                side_effect=responder_corrigido,
            ),
            patch.object(gerador, 'salvar_cache'),
            patch.object(gerador.time, 'sleep'),
        ):
            gerador.preencher_cache_com_lotes([registro], cache_eco)

        self.assertIn(
            '的确',
            cache_eco["1914_Indeed, I'm often at my desk well before the city fully stirs._zh_CN"],
        )
        self.assertEqual(cache_eco['palavra_1914_to stir_zh_CN'], '苏醒')

    def test_divisao_binaria_divide_lote_grande_ao_meio_antes_de_isolar_um_a_um(self):
        gerador = importlib.import_module('gerador_muti')
        entradas = [
            {
                'id': idx,
                'lang': 'fr',
                'idioma_destino': 'French as used in France (fr-FR)',
                'frase_ingles': f'Hello sentence {idx}.',
                'palavra_ingles': 'hello',
            }
            for idx in range(1, 9)
        ]
        tamanhos_chamados = []

        def fake_traduzir(itens, modelo=None):
            tamanhos_chamados.append(len(itens))
            if len(itens) > 4:
                raise ValueError('JSON truncado')
            return [
                {
                    'id': item['id'],
                    'lang': item['lang'],
                    'frase_traduzida': f"Bonjour {item['id']}.",
                    'palavra_traduzida': 'bonjour',
                    'frase_vocalizada': '',
                    'palavra_vocalizada': '',
                    'frase_leitura_kana': '',
                    'palavra_leitura_kana': '',
                }
                for item in itens
            ]

        cache = {}
        with (
            patch.object(
                gerador,
                'traduzir_lote_com_retentativas',
                side_effect=fake_traduzir,
            ),
            patch.object(gerador, 'salvar_cache'),
            patch.object(gerador.time, 'sleep'),
        ):
            rec, fal, dividiu = gerador._executar_sublote_com_divisao_binaria(
                entradas,
                cache,
            )

        self.assertTrue(dividiu)
        self.assertEqual(fal, {})
        self.assertEqual(len(rec), 8)
        self.assertEqual(tamanhos_chamados, [8, 4, 4])

    def test_modo_hibrido_agrupa_idiomas_por_modelo_na_nanogpt(self):
        gerador = importlib.import_module('gerador_muti')
        registros = [
            {
                'ID': 1,
                'Frase_EN': 'Good morning, how are you?',
                'Palavra_EN': 'morning',
            }
        ]
        modelos_chamados = []

        def responder(itens, modelo=None):
            modelos_chamados.append((modelo, [i['lang'] for i in itens]))
            return [
                {
                    'id': item['id'],
                    'lang': item['lang'],
                    'frase_traduzida': (
                        'صباح الخير'
                        if item['lang'] == 'ar'
                        else ('おはようございます' if item['lang'] == 'ja' else 'Guten Morgen.')
                    ),
                    'palavra_traduzida': (
                        'صباح'
                        if item['lang'] == 'ar'
                        else ('朝' if item['lang'] == 'ja' else 'Morgen')
                    ),
                    'frase_vocalizada': 'صَبَاحُ الْخَيْرِ' if item['lang'] == 'ar' else '',
                    'palavra_vocalizada': 'صَبَاحٌ' if item['lang'] == 'ar' else '',
                    'frase_leitura_kana': 'オハヨウゴザイマス' if item['lang'] == 'ja' else '',
                    'palavra_leitura_kana': 'アサ' if item['lang'] == 'ja' else '',
                }
                for item in itens
            ]

        cache = {}
        configs_subset = {
            k: gerador.IDIOMAS_CONFIG[k]
            for k in ('ar', 'ja', 'de')
        }
        with (
            patch.object(gerador, 'PROVEDOR_IA', 'nanogpt'),
            patch.object(gerador, 'IDIOMAS_CONFIG', configs_subset),
            patch.object(
                gerador,
                'traduzir_lote_com_retentativas',
                side_effect=responder,
            ),
            patch.object(gerador, 'salvar_cache'),
            patch.object(gerador.time, 'sleep'),
        ):
            gerador.preencher_cache_com_lotes(
                registros,
                cache,
                hibrido=True,
            )

        self.assertEqual(
            modelos_chamados,
            [
                ('gemini-2.5-flash-lite', ['ar']),
                ('google/gemini-3-flash-preview', ['ja']),
                ('deepseek/deepseek-v4.1-flash', ['de']),
            ],
        )

    def test_http_402_saldo_insuficiente_interrompe_com_erro_permanente(self):
        gerador = importlib.import_module('gerador_muti')

        class BalanceError(Exception):
            status_code = 402

        cliente_falso = Mock()
        cliente_falso.chat.completions.create.side_effect = BalanceError()
        with (
            patch.object(gerador, 'client', cliente_falso),
            patch.object(gerador, 'cliente_lmstudio', None),
            patch.object(gerador, 'GEMINI_COTA_ESGOTADA', False),
        ):
            with self.assertRaisesRegex(
                gerador.ErroProvedorPermanente,
                'HTTP 402',
            ):
                gerador.chamar_ia_com_fallback('prompt')

    def test_nanogpt_429_temporario_faz_backoff_e_recupera(self):
        gerador = importlib.import_module('gerador_muti')

        class RateLimitError(Exception):
            status_code = 429

        resposta_ok = type(
            'Resposta',
            (),
            {
                'choices': [
                    type(
                        'Escolha',
                        (),
                        {
                            'message': type(
                                'Mensagem',
                                (),
                                {'content': '{"traducoes": []}'},
                            )(),
                        },
                    )(),
                ],
            },
        )()
        cliente_falso = Mock()
        cliente_falso.chat.completions.create.side_effect = [
            RateLimitError('Too many requests'),
            RateLimitError('Too many requests'),
            resposta_ok,
        ]
        with (
            patch.object(gerador, 'PROVEDOR_IA', 'nanogpt'),
            patch.object(gerador, 'client', cliente_falso),
            patch.object(gerador, 'cliente_lmstudio', None),
            patch.object(gerador, 'GEMINI_COTA_ESGOTADA', False),
            patch.object(gerador.time, 'sleep') as dormir,
        ):
            texto = gerador.chamar_ia_com_fallback('prompt')

        self.assertEqual(texto, '{"traducoes": []}')
        self.assertEqual(cliente_falso.chat.completions.create.call_count, 3)
        self.assertEqual(
            [c.args[0] for c in dormir.call_args_list],
            [3.0, 6.0],
        )

    def test_validacao_rejeita_kana_japonesa_truncada_da_palavra(self):
        gerador = importlib.import_module('gerador_muti')
        invalido = {
            'frase_traduzida': 'サムソナイトというブランドの、大きくて黒いスーツケースです。',
            'palavra_traduzida': 'ブランド',
            'frase_vocalizada': '',
            'palavra_vocalizada': '',
            'frase_leitura_kana': 'ブランド',
            'palavra_leitura_kana': 'ブランド',
        }
        with self.assertRaisesRegex(ValueError, 'truncado'):
            gerador.validar_resultado_traducao(
                invalido,
                'Standard Japanese as used in Japan',
            )

    def test_nanogpt_http_400_content_policy_faz_fallback_para_deepseek(self):
        gerador = importlib.import_module('gerador_muti')

        class ContentPolicyError(Exception):
            status_code = 400

        resposta_ok = type(
            'Resposta',
            (),
            {
                'choices': [
                    type(
                        'Escolha',
                        (),
                        {
                            'message': type(
                                'Mensagem',
                                (),
                                {'content': '{"traducoes": [{"id": 4434}]}'},
                            )(),
                        },
                    )(),
                ],
            },
        )()
        cliente_falso = Mock()
        cliente_falso.chat.completions.create.side_effect = [
            ContentPolicyError('content_policy_violation blocked by safety filters'),
            resposta_ok,
        ]
        with (
            patch.object(gerador, 'PROVEDOR_IA', 'nanogpt'),
            patch.object(gerador, 'client', cliente_falso),
            patch.object(gerador, 'cliente_lmstudio', None),
            patch.object(gerador, 'GEMINI_COTA_ESGOTADA', False),
        ):
            texto = gerador.chamar_ia_com_fallback(
                'prompt',
                modelo='openai/gpt-4o-mini',
            )

        self.assertEqual(texto, '{"traducoes": [{"id": 4434}]}')
        self.assertEqual(cliente_falso.chat.completions.create.call_count, 2)
        self.assertEqual(
            cliente_falso.chat.completions.create.call_args_list[0].kwargs['model'],
            'openai/gpt-4o-mini',
        )
        self.assertEqual(
            cliente_falso.chat.completions.create.call_args_list[1].kwargs['model'],
            gerador.MODELOS_HIBRIDOS_NANOGPT['de'],
        )

    def test_reparar_vocalizacao_arabe_usa_fallback_gemini3_se_divergir(self):
        gerador = importlib.import_module('gerador_muti')
        bruto = {
            'frase_traduzida': 'ذهب الرجل إلى السوق الكبير',
            'palavra_traduzida': 'السوق',
            'frase_vocalizada': 'كلمة مختلفة تماما',
            'palavra_vocalizada': 'السوق',
            'frase_leitura_kana': '',
            'palavra_leitura_kana': '',
        }
        with (
            patch.object(gerador, 'PROVEDOR_IA', 'nanogpt'),
            patch.object(
                gerador,
                'reparar_vocalizacao_arabe',
                side_effect=[
                    ('كلمة أخرى خاطئة', 'السُّوقِ'),
                    ('ذَهَبَ الرَّجُلُ إِلَى السُّوقِ الْكَبِيرِ', 'السُّوقِ'),
                ],
            ) as reparador,
        ):
            res = gerador.validar_resultado_traducao(
                bruto,
                'Modern Standard Arabic',
            )

        self.assertEqual(res['frase_vocalizada'], 'ذَهَبَ الرَّجُلُ إِلَى السُّوقِ الْكَبِيرِ')
        self.assertEqual(reparador.call_count, 2)
        self.assertEqual(
            reparador.call_args_list[1].kwargs['modelo'],
            'google/gemini-3-flash-preview',
        )


if __name__ == '__main__':
    unittest.main()
