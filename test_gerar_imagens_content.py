import base64
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import gerar_imagens_content as gic


class FakeResponse:
    def __init__(self, status_code=200, json_data=None, content=b"raw-img-bytes", text=""):
        self.status_code = status_code
        self._json_data = json_data or {}
        self.content = content
        self.text = text

    def json(self):
        return self._json_data

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class GerarImagensContentTests(unittest.TestCase):
    def test_catalogo_completo_possui_135_imagens_unicas_e_45_por_idioma(self):
        validacao = gic.validar_catalogo_completo()
        self.assertTrue(validacao["valido"])
        self.assertEqual(validacao["total_cenas_base"], 45)
        self.assertEqual(validacao["total_idiomas"], 3)
        self.assertEqual(validacao["total_imagens"], 135)
        self.assertEqual(validacao["caminhos_unicos"], 135)
        self.assertEqual(validacao["duplicados"], [])
        self.assertEqual(validacao["prompts_vazios"], [])

    def test_prompts_tem_adaptacao_cultural_e_trava_anti_distorcao(self):
        itens = gic.construir_catalogo_completo(idiomas=["ar", "zh", "ru"])
        amostras = {it["idioma"]: it for it in itens if it["numero_cena"] == 17}

        self.assertIn("Dubai, UAE", amostras["ar"]["prompt"])
        self.assertIn("Dubai city taxi", amostras["ar"]["prompt"])
        self.assertIn("Beijing, China", amostras["zh"]["prompt"])
        self.assertIn("Beijing city taxi", amostras["zh"]["prompt"])
        self.assertIn("Moscow, Russia", amostras["ru"]["prompt"])
        self.assertIn("Moscow city taxi", amostras["ru"]["prompt"])

        for it in amostras.values():
            self.assertIn("35mm DSLR", it["prompt"])
            self.assertIn("gibberish text", it["prompt"])
            self.assertIn("no extra limbs", it["prompt"])

    def test_espelhamento_com_en_content_map_mantem_todas_45_cenas(self):
        content_ts = (Path(__file__).resolve().parent.parent / "constants" / "content.ts").read_text(
            encoding="utf-8"
        )
        for cena in gic.CENAS_BASE:
            self.assertIn(cena.subpath_en, content_ts)

    def test_dry_run_nao_faz_chamadas_pagas_e_nao_escreve_arquivos(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            with mock.patch.object(gic, "ICONS_DIR", Path(tmp_dir)):
                itens = gic.construir_catalogo_completo(idiomas=["ar"])
                chamado = mock.Mock()
                resumo = gic.executar_lote(
                    itens=itens,
                    executar=False,
                    provedor="nanogpt",
                    modelo="seedream-v4",
                    api_key="",
                    formato="jpg",
                    limite=5,
                    inicio=1,
                    atraso=0,
                    sobrescrever=False,
                    gerador_fn=chamado,
                )
                chamado.assert_not_called()
                self.assertEqual(resumo["selecionados"], 5)
                self.assertEqual(resumo["simuladas"], 5)
                self.assertEqual(resumo["geradas"], 0)
                self.assertEqual(list(Path(tmp_dir).rglob("*")), [])

    def test_execucao_simulada_pula_arquivos_existentes_e_salva_novos(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            with mock.patch.object(gic, "ICONS_DIR", tmp_path):
                itens = gic.construir_catalogo_completo(idiomas=["ru"], formato="webp")
                primeiro_destino = Path(itens[0]["caminho_absoluto"])
                primeiro_destino.parent.mkdir(parents=True, exist_ok=True)
                primeiro_destino.write_bytes(b"existing-file")

                if gic.Image is not None:
                    buf = gic.io.BytesIO()
                    gic.Image.new("RGB", (60, 40), color=(30, 60, 90)).save(buf, format="WEBP")
                    fake_img_bytes = buf.getvalue()
                else:
                    fake_img_bytes = b"fake-webp-bytes"
                chamado = mock.Mock(return_value=fake_img_bytes)
                resumo = gic.executar_lote(
                    itens=itens,
                    executar=True,
                    provedor="nanogpt",
                    modelo="seedream-v4",
                    api_key="fake-key",
                    formato="webp",
                    limite=2,
                    inicio=1,
                    atraso=0,
                    sobrescrever=False,
                    gerador_fn=chamado,
                )
                self.assertEqual(resumo["puladas"], 1)
                self.assertEqual(resumo["geradas"], 1)
                chamado.assert_called_once()
                segundo_destino = Path(itens[1]["caminho_absoluto"])
                self.assertTrue(segundo_destino.exists())
                self.assertEqual(primeiro_destino.read_bytes(), b"existing-file")

    def test_cliente_nanogpt_suporta_b64_e_402(self):
        fake_session = mock.Mock()
        encoded = base64.b64encode(b"hello-jpeg").decode("ascii")
        fake_session.post.return_value = FakeResponse(
            status_code=200,
            json_data={"data": [{"b64_json": encoded}]},
        )
        out = gic.gerar_imagem_via_nanogpt("test prompt", api_key="k", session=fake_session)
        self.assertEqual(out, b"hello-jpeg")

        fake_session.post.return_value = FakeResponse(status_code=402, text="Insufficient balance")
        with self.assertRaises(RuntimeError) as ctx:
            gic.gerar_imagem_via_nanogpt("test prompt", api_key="k", session=fake_session)
        self.assertIn("402", str(ctx.exception))

    def test_cliente_nanobanana_extrai_inline_data_e_429(self):
        fake_session = mock.Mock()
        encoded = base64.b64encode(b"banana-jpeg").decode("ascii")
        fake_session.post.return_value = FakeResponse(
            status_code=200,
            json_data={"candidates": [{"content": {"parts": [{"text": "ok"}, {"inlineData": {"data": encoded}}]}}]},
        )
        out = gic.gerar_imagem_via_nanobanana("prompt", api_key="k", session=fake_session)
        self.assertEqual(out, b"banana-jpeg")
        url = fake_session.post.call_args[0][0]
        self.assertIn("gemini-2.5-flash-image:generateContent", url)

        fake_session.post.return_value = FakeResponse(status_code=429, text="quota")
        with self.assertRaises(RuntimeError) as ctx:
            gic.gerar_imagem_via_nanobanana("prompt", api_key="k", session=fake_session)
        self.assertIn("429", str(ctx.exception))

    def test_cliente_replicate_e_fallback_automatico_em_402(self):
        buf = gic.io.BytesIO()
        if gic.Image is not None:
            gic.Image.new("RGB", (60, 40), color=(20, 40, 80)).save(buf, format="JPEG")
            jpg_bytes = buf.getvalue()
        else:
            jpg_bytes = b"fake-jpg"

        fake_session = mock.Mock()
        fake_session.post.return_value = FakeResponse(
            status_code=201,
            json_data={"status": "succeeded", "output": ["https://cdn.example/out.jpg"]},
        )
        fake_session.get.return_value = FakeResponse(status_code=200, content=jpg_bytes)
        out = gic.gerar_imagem_via_replicate("prompt", api_key="rep_key", session=fake_session)
        self.assertEqual(out, jpg_bytes)
        self.assertIn("api.replicate.com/v1/models/", fake_session.post.call_args[0][0])

        with tempfile.TemporaryDirectory() as tmp_dir:
            with mock.patch.object(gic, "ICONS_DIR", Path(tmp_dir)):
                itens = gic.construir_catalogo_completo(idiomas=["ru"])
                falha_principal = mock.Mock(side_effect=RuntimeError("HTTP 402: Saldo insuficiente"))
                reserva_ok = mock.Mock(return_value=jpg_bytes)
                resumo = gic.executar_lote(
                    itens=itens,
                    executar=True,
                    provedor="nanogpt",
                    modelo="nano-banana-3",
                    api_key="nanogpt_k",
                    formato="jpg",
                    limite=1,
                    inicio=1,
                    atraso=0,
                    sobrescrever=False,
                    gerador_fn=falha_principal,
                    fallback_provedor="replicate",
                    fallback_api_key="rep_k",
                    fallback_fn=reserva_ok,
                )
                self.assertEqual(resumo["geradas"], 1)
                self.assertEqual(resumo["geradas_fallback"], 1)
                reserva_ok.assert_called_once()

    def test_cliente_cloudflare_base64_e_parada_segura_429(self):
        buf = gic.io.BytesIO()
        if gic.Image is not None:
            gic.Image.new("RGB", (60, 40), color=(40, 80, 120)).save(buf, format="JPEG")
            jpg_bytes = buf.getvalue()
        else:
            jpg_bytes = b"fake-cf-jpg"

        fake_session = mock.Mock()
        encoded = base64.b64encode(jpg_bytes).decode("ascii")
        fake_session.post.return_value = FakeResponse(
            status_code=200,
            json_data={"success": True, "result": {"image": encoded}},
        )
        out = gic.gerar_imagem_via_cloudflare(
            "prompt teste",
            api_token="cf_tok",
            account_id="acct123",
            session=fake_session,
        )
        self.assertEqual(out, jpg_bytes)
        url = fake_session.post.call_args[0][0]
        self.assertEqual(
            url,
            "https://api.cloudflare.com/client/v4/accounts/acct123/ai/run/@cf/leonardo/phoenix-1.0",
        )
        sent_payload = fake_session.post.call_args.kwargs.get("json") or {}
        self.assertEqual(sent_payload.get("num_steps"), 25)
        self.assertEqual(sent_payload.get("width"), 768)
        self.assertEqual(sent_payload.get("height"), 1024)
        self.assertIn("text", sent_payload.get("negative_prompt", ""))
        self.assertIn("strictly NO signs", gic.ANTI_DISTORTION_SUFFIX)

        fake_session.post.return_value = FakeResponse(status_code=429, text="quota exceeded")
        with self.assertRaises(gic.ErroLimiteCotaDiaria):
            gic.gerar_imagem_via_cloudflare(
                "prompt teste",
                api_token="cf_tok",
                account_id="acct123",
                session=fake_session,
            )

        with tempfile.TemporaryDirectory() as tmp_dir:
            with mock.patch.object(gic, "ICONS_DIR", Path(tmp_dir)):
                itens = gic.construir_catalogo_completo(idiomas=["ar", "zh", "ru"])
                amostras = gic.selecionar_amostras_balanceadas(itens, 3)
                self.assertEqual([a["idioma"] for a in amostras], ["ar", "zh", "ru"])

                chamadas = {"n": 0}
                def fake_gen(_prompt):
                    chamadas["n"] += 1
                    if chamadas["n"] == 2:
                        raise gic.ErroLimiteCotaDiaria("HTTP 429 cota diaria")
                    return jpg_bytes

                resumo = gic.executar_lote(
                    itens=itens,
                    executar=True,
                    provedor="cloudflare",
                    modelo=gic.DEFAULT_CLOUDFLARE_MODEL,
                    api_key="cf_tok",
                    formato="jpg",
                    limite=None,
                    inicio=1,
                    atraso=0,
                    sobrescrever=False,
                    gerador_fn=fake_gen,
                    amostras=3,
                )
                self.assertEqual(resumo["geradas"], 1)
                self.assertTrue(resumo["interrompido_por_cota"])
                self.assertTrue(bool(resumo["proxima_cena_pendente"]))

    def test_export_prompts_escreve_documento_completo_com_135_entradas(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            doc_path = Path(tmp_dir) / "catalogo.md"
            gic.gerar_documento_catalogo(doc_path, formato="jpg")
            texto = doc_path.read_text(encoding="utf-8")
            self.assertIn("`01/45`", texto)
            self.assertIn("`45/45`", texto)
            self.assertIn("Lote Manual 01/05", texto)
            self.assertEqual(texto.count("- **Salvar em:**"), 135)
            self.assertEqual(texto.count("- **Prompt:**"), 135)

    def test_agrupar_em_lotes_divide_45_cenas_de_10_em_10(self):
        itens = gic.construir_catalogo_completo(idiomas=["ar"])
        lotes = gic.agrupar_em_lotes(itens, tamanho_lote=10)
        self.assertEqual([len(l) for l in lotes], [10, 10, 10, 10, 5])
        self.assertEqual(lotes[0][0]["numero_cena"], 1)
        self.assertEqual(lotes[0][-1]["numero_cena"], 10)
        self.assertEqual(lotes[-1][-1]["numero_cena"], 45)

    def test_resumir_status_assets_detecta_arquivo_existente_e_acima_150kb(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            with mock.patch.object(gic, "ICONS_DIR", tmp_path):
                itens = gic.construir_catalogo_completo(idiomas=["ar"])
                destino_grande = Path(itens[8]["caminho_absoluto"])
                destino_grande.parent.mkdir(parents=True, exist_ok=True)
                destino_grande.write_bytes(b"x" * (160 * 1024))

                resumo = gic.resumir_status_assets(idiomas=["ar"])
                self.assertEqual(resumo["total"], 45)
                self.assertEqual(resumo["existentes"], 1)
                self.assertEqual(resumo["pendentes"], 44)
                self.assertEqual(resumo["acima_150kb"], 1)


if __name__ == "__main__":
    unittest.main()
