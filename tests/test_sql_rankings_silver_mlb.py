"""Eu testo os contratos estáticos da carga Silver sem acessar o Databricks."""

from pathlib import Path
import unittest

RAIZ = Path(__file__).resolve().parents[1]
SQL_AUDITORIA = RAIZ / "databricks/sql/auditar_rankings_silver_mlb.sql"
SQL_CARGA = RAIZ / "databricks/sql/criar_rankings_silver_mlb.sql"
HASH = "12b5595feaa8a2842c2c389eb08f3f58b37786f5f20a7deb3672c2ce01874959"
CAMINHO = "/Volumes/marketplace/bronze/arquivos_brutos/mercado_livre/rankings/ranking_MLB432825_20261208_170426_294609.json"
TABELA = "marketplace.silver.rankings_mercado_mlb"


class TestSQLRankingsSilverMLB(unittest.TestCase):
    def setUp(self):
        self.auditoria = SQL_AUDITORIA.read_text(encoding="utf-8")
        self.carga = SQL_CARGA.read_text(encoding="utf-8")

    def test_origem_e_hash_conferem_entre_os_roteiros(self):
        for roteiro in (self.auditoria, self.carga):
            with self.subTest(arquivo="sql"):
                self.assertIn(CAMINHO, roteiro)
                self.assertIn(HASH, roteiro)
                self.assertIn("format => 'binaryFile'", roteiro)

    def test_auditoria_e_somente_leitura(self):
        # Eu verifico que o roteiro de pré-validação não contém comandos persistentes.
        sql = self.auditoria.upper()
        for proibido in ("CREATE TABLE", "INSERT INTO", "MERGE INTO", "DROP TABLE", "DELETE FROM", "UPDATE ", "TRUNCATE"):
            with self.subTest(comando=proibido):
                self.assertNotIn(proibido, sql)
        self.assertIn("'VALIDADO'", sql)
        self.assertIn("'REPROVADO'", sql)

    def test_carga_cria_somente_nova_tabela_delta(self):
        sql = self.carga.upper()
        self.assertEqual(sql.count("CREATE TABLE IF NOT EXISTS"), 1)
        self.assertIn(f"CREATE TABLE IF NOT EXISTS {TABELA}".upper(), sql)
        self.assertIn("USING DELTA", sql)
        self.assertNotIn("CREATE OR REPLACE TABLE", sql)

    def test_merge_insere_sem_atualizar_ou_apagar(self):
        sql = self.carga.upper()
        self.assertEqual(sql.count("MERGE INTO"), 1)
        self.assertIn("WHEN NOT MATCHED THEN INSERT", sql)
        for proibido in ("WHEN MATCHED THEN UPDATE", "WHEN MATCHED THEN DELETE", "DROP TABLE", "TRUNCATE TABLE", "OVERWRITE", "DELETE FROM"):
            with self.subTest(comando=proibido):
                self.assertNotIn(proibido, sql)

    def test_valida_contagens_unicidade_e_divergencias(self):
        sql = self.carga
        for parte in (
            "COUNT(*) = 20",
            "COUNT(DISTINCT posicao_ranking) = 20",
            "COUNT(DISTINCT concat(tipo_entidade, ':', entidade_id)) = 20",
            "diferencas AS",
            "SELECT * FROM existentes EXCEPT SELECT * FROM candidatos",
            "SELECT * FROM candidatos EXCEPT SELECT * FROM existentes",
            "assert_true(",
            "snapshot_sha256",
        ):
            with self.subTest(parte=parte):
                self.assertIn(parte, sql)


if __name__ == "__main__":
    unittest.main()
