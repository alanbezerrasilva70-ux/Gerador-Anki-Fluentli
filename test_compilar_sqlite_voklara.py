import json
import os
import sqlite3
import tempfile
import unittest

import compilar_sqlite_voklara as compiler


class CompilarSqliteVoklaraTests(unittest.TestCase):
    def test_compila_sqlite_normalizado_com_audio_e_sem_html_sujo(self):
        with tempfile.TemporaryDirectory() as tmp:
            tsv_path = os.path.join(tmp, 'anki.tsv')
            cache_path = os.path.join(tmp, 'cache.json')
            sqlite_path = os.path.join(tmp, 'voklara_content.sqlite')
            os.makedirs(os.path.join(tmp, 'audios'), exist_ok=True)
            os.makedirs(os.path.join(tmp, 'audios_poliglota', 'ja'), exist_ok=True)
            os.makedirs(os.path.join(tmp, 'audios_poliglota', 'es'), exist_ok=True)

            # 608 blocos x 10 = 6080 linhas válidas exigidas por validar_base_anki
            tsv_lines = []
            cache = {}
            for idx in range(1, 6081):
                bloco = (idx - 1) // 10 + 1
                tsv_lines.append(
                    f'{idx}\tBloco {bloco} - Tema: Saudacao {bloco}\thello{idx}\tola{idx}\t'
                    f'Hello number {idx}.\t[sound:en_{idx}.mp3]\t'
                    f'Olá número {idx}.\t[sound:pt_{idx}.mp3]\t/həˈloʊ/\n'
                )
                if idx <= 10:
                    with open(os.path.join(tmp, 'audios', f'en_{idx}.mp3'), 'wb') as f:
                        f.write(b'en-audio')

            # Somente card 1 tem áudio em ja; es tem cache mas sem áudio local (deve ser filtrado quando somente_com_audio=True)
            with open(os.path.join(tmp, 'audios_poliglota', 'ja', 'ja_1.mp3'), 'wb') as f:
                f.write(b'ja-audio')

            cache['1_Hello number 1._ja'] = 'こんにちは1。'
            cache['palavra_1_hello1_ja'] = 'こんにちは'
            cache['leitura_kana_1_Hello number 1._ja'] = 'コンニチハイチ。'
            cache['leitura_kana_palavra_1_hello1_ja'] = 'コンニチハ'
            cache['translit_1_Hello number 1._ja'] = 'コンニチハ イチ'
            cache['romanizacao_1_Hello number 1._ja'] = 'Konnichiwa 1.'
            cache['romanizacao_palavra_1_hello1_ja'] = 'Konnichiwa'

            cache['1_Hello number 1._es_ES'] = 'Hola número 1.'
            cache['palavra_1_hello1_es_ES'] = 'hola'

            with open(tsv_path, 'w', encoding='utf-8') as f:
                f.writelines(tsv_lines)
            with open(cache_path, 'w', encoding='utf-8') as f:
                json.dump(cache, f, ensure_ascii=False)

            resumo = compiler.compilar_sqlite_voklara(
                caminho_tsv=tsv_path,
                caminho_cache=cache_path,
                caminho_saida=sqlite_path,
                diretorio_audios=tmp,
                somente_com_audio=True,
            )

            self.assertEqual(resumo['total_blocos'], 608)
            self.assertEqual(resumo['por_idioma']['en'], 10)
            self.assertEqual(resumo['por_idioma']['ja'], 1)
            self.assertEqual(resumo['por_idioma']['es'], 0)

            conn = sqlite3.connect(sqlite_path)
            try:
                self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
                row_ja = conn.execute(
                    "SELECT id, stable_content_id, language_code, block_id, source_number, transliteracao, romanizacao_frase, audio_filename "
                    "FROM voklara_cards WHERE stable_content_id = 'ja:1'"
                ).fetchone()
                self.assertEqual(
                    row_ja,
                    ('ja_1.mp3', 'ja:1', 'ja', 1, 1, 'コンニチハ イチ', 'Konnichiwa 1.', 'ja_1.mp3'),
                )
                row_en = conn.execute(
                    "SELECT transliteracao, audio_filename FROM voklara_cards WHERE stable_content_id = 'en:1'"
                ).fetchone()
                self.assertEqual(row_en, ('/həˈloʊ/', 'en_1.mp3'))
                meta = dict(conn.execute('SELECT key, value FROM app_meta').fetchall())
                self.assertEqual(meta['content_version'], compiler.CONTENT_VERSION)
            finally:
                conn.close()


if __name__ == '__main__':
    unittest.main()
