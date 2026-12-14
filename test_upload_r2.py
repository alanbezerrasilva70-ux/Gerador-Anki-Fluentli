import os
import tempfile
import unittest
from unittest.mock import MagicMock

import upload_r2


class TestUploadR2(unittest.TestCase):
    def test_coleta_mapeia_en_plano_poliglota_e_palavras(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'audios'), exist_ok=True)
            os.makedirs(os.path.join(tmp, 'audios_poliglota', 'ar'), exist_ok=True)
            os.makedirs(os.path.join(tmp, 'audios_poliglota', 'palavras', 'ja'), exist_ok=True)

            with open(os.path.join(tmp, 'audios', 'en_1.mp3'), 'wb') as f:
                f.write(b'en1')
            with open(os.path.join(tmp, 'audios', 'pt_1.mp3'), 'wb') as f:
                f.write(b'pt1')
            with open(os.path.join(tmp, 'audios_poliglota', 'ar', 'ar_1.mp3'), 'wb') as f:
                f.write(b'ar1')
            with open(
                os.path.join(tmp, 'audios_poliglota', 'palavras', 'ja', 'ja_palavra_1.mp3'),
                'wb',
            ) as f:
                f.write(b'jap1')

            itens = upload_r2.coletar_arquivos_para_upload(tmp)
            chaves = {item.chave_remota for item in itens}
            self.assertEqual(
                chaves,
                {
                    'audios/en/en_1.mp3',
                    'audios/ar/ar_1.mp3',
                    'audios/palavras/ja/ja_palavra_1.mp3',
                },
            )

            itens_com_pt = upload_r2.coletar_arquivos_para_upload(tmp, incluir_pt=True)
            self.assertIn('audios/pt/pt_1.mp3', {item.chave_remota for item in itens_com_pt})

    def test_executar_upload_pula_manifesto_e_envia_novos_com_cache_header(self):
        with tempfile.TemporaryDirectory() as tmp:
            os.makedirs(os.path.join(tmp, 'audios_poliglota', 'zh'), exist_ok=True)
            arq1 = os.path.join(tmp, 'audios_poliglota', 'zh', 'zh_1.mp3')
            arq2 = os.path.join(tmp, 'audios_poliglota', 'zh', 'zh_2.mp3')
            with open(arq1, 'wb') as f:
                f.write(b'audio-1')
            with open(arq2, 'wb') as f:
                f.write(b'audio-2')

            manifesto = os.path.join(tmp, 'manifest.json')
            s3 = MagicMock()
            cfg = {
                'endpoint': 'https://example.r2.cloudflarestorage.com',
                'access_key_id': 'ak',
                'secret_access_key': 'sk',
                'bucket': 'voklara',
            }

            r1 = upload_r2.executar_upload_r2(
                diretorio_base=tmp,
                caminho_manifesto=manifesto,
                cliente_s3=s3,
                config_r2=cfg,
                workers=2,
            )
            self.assertEqual(r1['enviados'], 2)
            self.assertEqual(s3.upload_file.call_count, 2)
            _, kwargs = s3.upload_file.call_args
            self.assertEqual(kwargs['ExtraArgs']['ContentType'], 'audio/mpeg')
            self.assertIn('immutable', kwargs['ExtraArgs']['CacheControl'])

            s3.reset_mock()
            r2 = upload_r2.executar_upload_r2(
                diretorio_base=tmp,
                caminho_manifesto=manifesto,
                cliente_s3=s3,
                config_r2=cfg,
                workers=2,
            )
            self.assertEqual(r2['enviados'], 0)
            self.assertEqual(r2['pulados_manifesto'], 2)
            s3.upload_file.assert_not_called()


if __name__ == '__main__':
    unittest.main()
