import unittest
from unittest.mock import patch

import extrator_principal


class GerarAudioTests(unittest.TestCase):
    def test_gerar_audio_preserva_arquivo_existente(self):
        caminho = 'audio_existente.mp3'
        with (
            patch('extrator_principal.os.path.exists', return_value=True),
            patch('extrator_principal.os.makedirs'),
            patch('extrator_principal.edge_tts.Communicate') as communicate,
        ):
            coroutine = extrator_principal.gerar_audio('novo', 'voz', caminho)
            with self.assertRaises(StopIteration):
                coroutine.send(None)
            communicate.assert_not_called()


class ExtrairCartoesTests(unittest.TestCase):
    def test_fonte_tem_608_temas_e_6080_frases(self):
        cartoes, temas = extrator_principal.extrair_cartoes_da_fonte()

        self.assertEqual(len(temas), 608)
        self.assertEqual(set(temas), set(range(1, 609)))
        self.assertEqual(len(cartoes), 6080)
        self.assertEqual(
            temas[23],
            'Bloco 23 - Tema: Descrevendo Pessoas (Diálogo de Rotina) 👤',
        )
        self.assertNotIn('Indefinido', ''.join(temas.values()))
        for numero_bloco in range(1, 609):
            primeiro_id = (numero_bloco - 1) * 10 + 1
            ultimo_id = numero_bloco * 10
            self.assertEqual(
                [cartao['ID'] for cartao in cartoes[primeiro_id - 1:ultimo_id]],
                list(range(primeiro_id, ultimo_id + 1)),
            )

    def test_selecionar_voz_ingles_alterna_masculino_e_feminino_por_bloco(self):
        self.assertEqual(
            {extrator_principal.selecionar_voz_ingles(i) for i in range(1, 11)},
            {'en-US-BrianMultilingualNeural'},
        )
        self.assertEqual(
            {extrator_principal.selecionar_voz_ingles(i) for i in range(11, 21)},
            {'en-US-AvaMultilingualNeural'},
        )
        self.assertEqual(
            extrator_principal.selecionar_voz_ingles(21),
            'en-US-ChristopherNeural',
        )
        self.assertEqual(
            extrator_principal.selecionar_voz_ingles(31),
            'en-US-EmmaMultilingualNeural',
        )
        self.assertEqual(
            extrator_principal.selecionar_voz_ingles(41),
            'en-US-AndrewMultilingualNeural',
        )
        self.assertEqual(
            extrator_principal.selecionar_voz_ingles(51),
            'en-US-JennyNeural',
        )


if __name__ == '__main__':
    unittest.main()
