
import os
import unittest
import json

from unittest.mock import MagicMock, patch
from urllib.error import HTTPError

from src.autenticacao import armazenamento_tokens_databricks as armazenamento


class TestArmazenamentoTokensDatabricks(unittest.TestCase):

    def setUp(self):
        # Simulo as credenciais de acesso para testar o módulo sem me conectar ao Databricks real.
        ambiente = patch.dict(
            os.environ,
            {
                "DATABRICKS_HOST": "https://dbc-teste.invalid",
                "DATABRICKS_TOKEN": "token_ficticio"
            }
        )

        ambiente.start()
        self.addCleanup(ambiente.stop)

    def test_salvar_arquivo(self):
        # Confirmo que o upload utiliza PUT e impede a sobrescrita de arquivos existentes.
        resposta = MagicMock()
        resposta.__enter__.return_value.status = 204

        with patch.object(
            armazenamento,
            "urlopen",
            return_value=resposta
        ) as requisicao:
            armazenamento.salvar_arquivo_criptografado(
                "teste.enc",
                b"conteudo_ficticio"
            )

            chamada = requisicao.call_args.args[0]

            self.assertEqual(chamada.get_method(), "PUT")
            self.assertIn("overwrite=false", chamada.full_url)
            self.assertEqual(chamada.data, b"conteudo_ficticio")

    def test_carregar_arquivo(self):
        # Simulo o download e verifico se o conteúdo recebido é devolvido sem alterações.
        resposta = MagicMock()
        resposta.__enter__.return_value.read.return_value = (
            b"conteudo_ficticio"
        )

        with patch.object(
            armazenamento,
            "urlopen",
            return_value=resposta
        ) as requisicao:
            conteudo = armazenamento.carregar_arquivo_criptografado(
                "teste.enc"
            )

            chamada = requisicao.call_args.args[0]

            self.assertEqual(chamada.get_method(), "GET")
            self.assertEqual(conteudo, b"conteudo_ficticio")

    def test_rejeitar_nome_invalido(self):
        # Impedo que o nome do arquivo permita acessar caminhos fora da pasta de controle.
        with self.assertRaises(ValueError):
            armazenamento.preparar_acesso("../tokens.enc")

    def test_arquivo_nao_encontrado(self):
        # Verifico se uma resposta HTTP 404 é identificada sem expor dados de autenticação.
        erro = HTTPError(
            url="https://dbc-teste.invalid",
            code=404,
            msg="Not Found",
            hdrs=None,
            fp=None
        )

        with patch.object(
            armazenamento,
            "urlopen",
            side_effect=erro
        ):
            with self.assertRaises(FileNotFoundError):
                armazenamento.carregar_arquivo_criptografado(
                    "inexistente.enc"
                )
    def test_listar_arquivos_com_paginacao(self):
        # Simulo duas páginas para confirmar que recupero todos os arquivos criptografados do diretório.
        primeira_pagina = {
            "contents": [
                {
                    "name": "oauth_versao_1.enc",
                    "is_directory": False
                },
                {
                    "name": "arquivo.txt",
                    "is_directory": False
                },
                {
                    "name": "pasta.enc",
                    "is_directory": True
                }
            ],
            "next_page_token": "pagina_2"
        }

        segunda_pagina = {
            "contents": [
                {
                    "name": "oauth_versao_2.enc",
                    "is_directory": False
                }
            ]
        }

        respostas = []

        for pagina in (primeira_pagina, segunda_pagina):
            resposta = MagicMock()
            resposta.__enter__.return_value.read.return_value = (
                json.dumps(pagina).encode("utf-8")
            )
            respostas.append(resposta)

        with patch.object(
            armazenamento,
            "urlopen",
            side_effect=respostas
        ) as requisicao:
            arquivos = armazenamento.listar_arquivos_criptografados()

        self.assertEqual(
            arquivos,
            ["oauth_versao_1.enc", "oauth_versao_2.enc"]
        )

        self.assertEqual(requisicao.call_count, 2)

        segunda_requisicao = requisicao.call_args_list[1].args[0]

        self.assertIn(
            "page_token=pagina_2",
            segunda_requisicao.full_url
        )

    def test_listar_diretorio_vazio(self):
        # Confirmo que uma pasta sem arquivos retorna uma lista vazia, sem provocar erro.
        resposta = MagicMock()
        resposta.__enter__.return_value.read.return_value = (
            b'{"contents": []}'
        )

        with patch.object(
            armazenamento,
            "urlopen",
            return_value=resposta
        ):
            arquivos = armazenamento.listar_arquivos_criptografados()

        self.assertEqual(arquivos, [])
    def test_carregar_manifesto_valido(self):
        # Simulo um manifesto remoto válido para confirmar
        # que consigo identificar a versão ativa.
        manifesto = {
            "versao_ativa": (
                "oauth_20261118T110000000000Z_bbbbbbbbbbbbbbbb.enc"
            ),
            "versao_anterior": None,
            "confirmado_em_utc": "2026-11-18T11:00:00+00:00"
        }

        resposta = MagicMock()
        resposta.__enter__.return_value.read.return_value = (
            json.dumps(manifesto).encode("utf-8")
        )

        ambiente = {
            "DATABRICKS_HOST": "https://teste.cloud.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict("os.environ", ambiente):
            with patch.object(
                armazenamento,
                "urlopen",
                return_value=resposta
            ):
                resultado = armazenamento.carregar_manifesto_remoto()

        self.assertEqual(resultado, manifesto)

    def test_manifesto_remoto_inexistente(self):
        # Confirmo que um manifesto ainda não publicado é identificado corretamente pelo sistema.
        erro = HTTPError(
            "https://teste.cloud.databricks.com",
            404,
            "Not Found",
            None,
            None
        )

        ambiente = {
            "DATABRICKS_HOST": "https://teste.cloud.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict("os.environ", ambiente):
            with patch.object(
                armazenamento,
                "urlopen",
                side_effect=erro
            ):
                with self.assertRaises(FileNotFoundError):
                    armazenamento.carregar_manifesto_remoto()

    def test_rejeitar_manifesto_remoto_invalido(self):
        # Rejeito um manifesto que não identifica corretamente a versão ativa dos tokens.
        resposta = MagicMock()
        resposta.__enter__.return_value.read.return_value = (
            b'{"versao_ativa": "../token_oauth.json"}'
        )

        ambiente = {
            "DATABRICKS_HOST": "https://teste.cloud.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict("os.environ", ambiente):
            with patch.object(
                armazenamento,
                "urlopen",
                return_value=resposta
            ):
                with self.assertRaises(RuntimeError):
                    armazenamento.carregar_manifesto_remoto()

    def test_salvar_manifesto_versionado(self):
        # Simulo uma publicação bem-sucedida e confirmo que não permito sobrescrever arquivos existentes.
        manifesto = {
            "versao_ativa": (
                "oauth_20261118T110000000000Z_bbbbbbbbbbbbbbbb.enc"
            ),
            "versao_anterior": None,
            "confirmado_em_utc": "2026-11-18T11:00:00+00:00"
        }

        resposta = MagicMock()
        resposta.__enter__.return_value.status = 204

        ambiente = {
            "DATABRICKS_HOST": "https://teste.cloud.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict("os.environ", ambiente):
            with patch.object(
                armazenamento,
                "urlopen",
                return_value=resposta
            ) as requisicao:
                nome = armazenamento.salvar_manifesto_versionado(
                    manifesto
                )

        self.assertEqual(
            nome,
            "manifesto_20261118T110000000000Z_bbbbbbbbbbbbbbbb.json"
        )

        objeto_requisicao = requisicao.call_args.args[0]

        self.assertEqual(
            objeto_requisicao.get_method(),
            "PUT"
        )

        self.assertIn(
            "overwrite=false",
            objeto_requisicao.full_url
        )

        self.assertEqual(
            json.loads(objeto_requisicao.data),
            manifesto
        )

    def test_rejeitar_manifesto_duplicado(self):
        # Confirmo que uma falha de publicação não é interpretada como sucesso.
        manifesto = {
            "versao_ativa": (
                "oauth_20261118T110000000000Z_bbbbbbbbbbbbbbbb.enc"
            ),
            "versao_anterior": None,
            "confirmado_em_utc": "2026-11-18T11:00:00+00:00"
        }

        erro = HTTPError(
            "https://teste.cloud.databricks.com",
            409,
            "Conflict",
            None,
            None
        )

        ambiente = {
            "DATABRICKS_HOST": "https://teste.cloud.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict("os.environ", ambiente):
            with patch.object(
                armazenamento,
                "urlopen",
                side_effect=erro
            ):
                with self.assertRaises(RuntimeError):
                    armazenamento.salvar_manifesto_versionado(
                        manifesto
                    )

    def test_impedir_publicacao_com_credenciais(self):
        # Valido o conteúdo antes de enviar a requisição, impedindo que tokens sejam publicados no manifesto.
        manifesto = {
            "versao_ativa": (
                "oauth_20261118T110000000000Z_bbbbbbbbbbbbbbbb.enc"
            ),
            "versao_anterior": None,
            "confirmado_em_utc": "2026-11-18T11:00:00+00:00",
            "refresh_token": "token_ficticio"
        }

        with patch.object(
            armazenamento,
            "urlopen"
        ) as requisicao:
            with self.assertRaises(ValueError):
                armazenamento.salvar_manifesto_versionado(
                    manifesto
                )

        requisicao.assert_not_called()

    def test_carregar_manifesto_versionado_valido(self):
        # Confirmo que o manifesto remoto corresponde exatamente à versão OAuth solicitada.
        nome = (
            "manifesto_20261118T110000000000Z_"
            "bbbbbbbbbbbbbbbb.json"
        )

        manifesto = {
            "versao_ativa": (
                "oauth_20261118T110000000000Z_"
                "bbbbbbbbbbbbbbbb.enc"
            ),
            "versao_anterior": None,
            "confirmado_em_utc": "2026-11-18T11:00:00+00:00"
        }

        resposta = MagicMock()
        resposta.__enter__.return_value.read.return_value = (
            json.dumps(manifesto).encode("utf-8")
        )

        ambiente = {
            "DATABRICKS_HOST": "https://teste.cloud.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict("os.environ", ambiente):
            with patch.object(
                armazenamento,
                "urlopen",
                return_value=resposta
            ) as requisicao:
                resultado = armazenamento.carregar_manifesto_versionado(
                    nome
                )

        self.assertEqual(resultado, manifesto)
        self.assertIn(
            nome,
            requisicao.call_args.args[0].full_url
        )

    def test_rejeitar_manifesto_de_outra_versao(self):
        # Impedo que um manifesto aponte para um token diferente daquele indicado no nome.
        nome = (
            "manifesto_20261118T110000000000Z_"
            "bbbbbbbbbbbbbbbb.json"
        )

        manifesto = {
            "versao_ativa": (
                "oauth_20261117T110000000000Z_"
                "aaaaaaaaaaaaaaaa.enc"
            ),
            "versao_anterior": None,
            "confirmado_em_utc": "2026-11-18T11:00:00+00:00"
        }

        resposta = MagicMock()
        resposta.__enter__.return_value.read.return_value = (
            json.dumps(manifesto).encode("utf-8")
        )

        ambiente = {
            "DATABRICKS_HOST": "https://teste.cloud.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict("os.environ", ambiente):
            with patch.object(
                armazenamento,
                "urlopen",
                return_value=resposta
            ):
                with self.assertRaises(RuntimeError):
                    armazenamento.carregar_manifesto_versionado(
                        nome
                    )

    def test_rejeitar_nome_manifesto_invalido(self):
        # Bloqueio caminhos não autorizados antes de realizar qualquer requisição remota.
        with patch.object(
            armazenamento,
            "urlopen"
        ) as requisicao:
            with self.assertRaises(ValueError):
                armazenamento.carregar_manifesto_versionado(
                    "../manifesto_oauth.json"
                )

        requisicao.assert_not_called()

    def test_salvar_registro_confirmacao(self):
        # Simulo a gravação de uma revisão e verifico se o arquivo não poderá ser sobrescrito.
        registro = {
            "revisao": 2,
            "manifesto": (
                "manifesto_20261118T110000000000Z_"
                "bbbbbbbbbbbbbbbb.json"
            )
        }

        resposta = MagicMock()
        resposta.__enter__.return_value.status = 204

        ambiente = {
            "DATABRICKS_HOST": "https://teste.cloud.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict("os.environ", ambiente):
            with patch.object(
                armazenamento,
                "urlopen",
                return_value=resposta
            ) as requisicao:
                nome = armazenamento.salvar_registro_confirmacao(
                    registro
                )

        self.assertEqual(
            nome,
            "confirmacao_000000000002.json"
        )

        objeto_requisicao = requisicao.call_args.args[0]

        self.assertEqual(objeto_requisicao.get_method(), "PUT")
        self.assertIn(
            "overwrite=false",
            objeto_requisicao.full_url
        )
        self.assertEqual(
            json.loads(objeto_requisicao.data),
            registro
        )

    def test_rejeitar_confirmacao_duplicada(self):
        # Confirmo que um conflito na gravação não será interpretado como sucesso.
        registro = {
            "revisao": 2,
            "manifesto": (
                "manifesto_20261118T110000000000Z_"
                "bbbbbbbbbbbbbbbb.json"
            )
        }

        erro = HTTPError(
            "https://teste.cloud.databricks.com",
            409,
            "Conflict",
            None,
            None
        )

        ambiente = {
            "DATABRICKS_HOST": "https://teste.cloud.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict("os.environ", ambiente):
            with patch.object(
                armazenamento,
                "urlopen",
                side_effect=erro
            ):
                with self.assertRaises(RuntimeError):
                    armazenamento.salvar_registro_confirmacao(
                        registro
                    )

    def test_impedir_credenciais_na_confirmacao(self):
        # Rejeito informações sensíveis antes de realizar qualquer requisição.
        registro = {
            "revisao": 2,
            "manifesto": (
                "manifesto_20261118T110000000000Z_"
                "bbbbbbbbbbbbbbbb.json"
            ),
            "refresh_token": "token_ficticio"
        }

        with patch.object(
            armazenamento,
            "urlopen"
        ) as requisicao:
            with self.assertRaises(ValueError):
                armazenamento.salvar_registro_confirmacao(
                    registro
                )

        requisicao.assert_not_called()

    def test_carregar_registro_confirmacao_valido(self):
        # Simulo uma confirmação válida e verifico se a revisão solicitada corresponde ao conteúdo.
        registro = {
            "revisao": 2,
            "manifesto": (
                "manifesto_20261118T110000000000Z_"
                "bbbbbbbbbbbbbbbb.json"
            )
        }

        resposta = MagicMock()
        resposta.__enter__.return_value.read.return_value = (
            json.dumps(registro).encode("utf-8")
        )

        ambiente = {
            "DATABRICKS_HOST": "https://teste.cloud.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict("os.environ", ambiente):
            with patch.object(
                armazenamento,
                "urlopen",
                return_value=resposta
            ) as requisicao:
                resultado = armazenamento.carregar_registro_confirmacao(2)

        self.assertEqual(resultado, registro)
        self.assertIn(
            "confirmacao_000000000002.json",
            requisicao.call_args.args[0].full_url
        )

    def test_rejeitar_confirmacao_com_revisao_divergente(self):
        # Não aceito um registro cujo conteúdo informe uma revisão diferente da solicitada.
        registro = {
            "revisao": 3,
            "manifesto": (
                "manifesto_20261118T110000000000Z_"
                "bbbbbbbbbbbbbbbb.json"
            )
        }

        resposta = MagicMock()
        resposta.__enter__.return_value.read.return_value = (
            json.dumps(registro).encode("utf-8")
        )

        ambiente = {
            "DATABRICKS_HOST": "https://teste.cloud.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict("os.environ", ambiente):
            with patch.object(
                armazenamento,
                "urlopen",
                return_value=resposta
            ):
                with self.assertRaises(RuntimeError):
                    armazenamento.carregar_registro_confirmacao(2)

    def test_confirmacao_remota_nao_encontrada(self):
        # Trato separadamente a ausência de uma confirmação no armazenamento remoto.
        erro = HTTPError(
            "https://teste.cloud.databricks.com",
            404,
            "Not Found",
            None,
            None
        )

        ambiente = {
            "DATABRICKS_HOST": "https://teste.cloud.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict("os.environ", ambiente):
            with patch.object(
                armazenamento,
                "urlopen",
                side_effect=erro
            ):
                with self.assertRaises(FileNotFoundError):
                    armazenamento.carregar_registro_confirmacao(2)

    def test_rejeitar_numero_revisao_invalido(self):
        # Bloqueio números e tipos inválidos antes de realizar qualquer requisição.
        revisoes_invalidas = [
            0, -1, True, "2", None, 1000000000000
        ]

        with patch.object(
            armazenamento,
            "urlopen"
        ) as requisicao:
            for revisao in revisoes_invalidas:
                with self.subTest(revisao=revisao):
                    with self.assertRaises(ValueError):
                        armazenamento.carregar_registro_confirmacao(
                            revisao
                        )

        requisicao.assert_not_called()

    def test_listar_revisoes_com_paginacao(self):
        # Simulo duas páginas e verifico se recupero todas as revisões em ordem crescente.
        paginas = [
            {
                "contents": [
                    {
                        "name": "confirmacao_000000000003.json",
                        "is_directory": False
                    },
                    {
                        "name": "manifesto_oauth.json",
                        "is_directory": False
                    }
                ],
                "next_page_token": "pagina_2"
            },
            {
                "contents": [
                    {
                        "name": "confirmacao_000000000001.json",
                        "is_directory": False
                    },
                    {
                        "name": "confirmacao_000000000002.json",
                        "is_directory": False
                    }
                ]
            }
        ]

        respostas = []

        for pagina in paginas:
            resposta = MagicMock()
            resposta.__enter__.return_value.read.return_value = (
                json.dumps(pagina).encode("utf-8")
            )
            respostas.append(resposta)

        ambiente = {
            "DATABRICKS_HOST": "https://teste.cloud.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict("os.environ", ambiente):
            with patch.object(
                armazenamento,
                "urlopen",
                side_effect=respostas
            ) as requisicao:
                revisoes = armazenamento.listar_revisoes_confirmadas()

        self.assertEqual(revisoes, [1, 2, 3])
        self.assertEqual(requisicao.call_count, 2)

        segunda_requisicao = requisicao.call_args_list[1].args[0]

        self.assertIn(
            "page_token=pagina_2",
            segunda_requisicao.full_url
        )

    def test_rejeitar_revisoes_duplicadas_no_diretorio(self):
        # Impedo que arquivos duplicados sejam aceitos como registros independentes de confirmação.
        pagina = {
            "contents": [
                {
                    "name": "confirmacao_000000000002.json",
                    "is_directory": False
                },
                {
                    "name": "confirmacao_000000000002.json",
                    "is_directory": False
                }
            ]
        }

        resposta = MagicMock()
        resposta.__enter__.return_value.read.return_value = (
            json.dumps(pagina).encode("utf-8")
        )

        ambiente = {
            "DATABRICKS_HOST": "https://teste.cloud.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict("os.environ", ambiente):
            with patch.object(
                armazenamento,
                "urlopen",
                return_value=resposta
            ):
                with self.assertRaises(RuntimeError):
                    armazenamento.listar_revisoes_confirmadas()

    def test_listar_revisoes_diretorio_vazio(self):
        # Confirmo que a ausência de confirmações retorna uma lista vazia.
        resposta = MagicMock()
        resposta.__enter__.return_value.read.return_value = (
            b'{"contents": []}'
        )

        ambiente = {
            "DATABRICKS_HOST": "https://teste.cloud.databricks.com",
            "DATABRICKS_TOKEN": "token_ficticio"
        }

        with patch.dict("os.environ", ambiente):
            with patch.object(
                armazenamento,
                "urlopen",
                return_value=resposta
            ):
                revisoes = armazenamento.listar_revisoes_confirmadas()

        self.assertEqual(revisoes, [])

if __name__ == "__main__":
    unittest.main()
