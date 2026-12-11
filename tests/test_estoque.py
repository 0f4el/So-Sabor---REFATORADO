import atexit
import os
import tempfile
import unittest
from pathlib import Path


TEMP_DIR = tempfile.TemporaryDirectory()
DATABASE_PATH = Path(TEMP_DIR.name) / "estoque_test.db"
os.environ.setdefault("DATABASE_URL", f"sqlite:///{DATABASE_PATH.as_posix()}")

from app import app  # noqa: E402
from models import Marmita, db  # noqa: E402


def _cleanup_test_db():
    with app.app_context():
        db.session.remove()
        db.engine.dispose()
    TEMP_DIR.cleanup()


atexit.register(_cleanup_test_db)


class EstoqueLoteApiTestCase(unittest.TestCase):

    def setUp(self):
        app.config.update(TESTING=True)
        self.client = app.test_client()
        with app.app_context():
            db.session.query(Marmita).delete()
            m1 = Marmita(
                slug="marmita-teste-1",
                nome="Marmita Teste 1",
                descricao="Descrição 1",
                imagem="images/logo.jpeg",
                categoria="frango",
                estoque=10,
                disponivel=True,
            )
            m2 = Marmita(
                slug="marmita-teste-2",
                nome="Marmita Teste 2",
                descricao="Descrição 2",
                imagem="images/logo.jpeg",
                categoria="carne",
                estoque=0,
                disponivel=False,
            )
            db.session.add_all([m1, m2])
            db.session.commit()
            self.m1_id = m1.id
            self.m2_id = m2.id

        with self.client.session_transaction() as sess:
            sess["admin"] = True
            sess["csrf_token"] = "token-teste-csrf"

    def test_atualiza_estoque_em_lote_e_zera_disponibilidade(self):
        resp_zero = self.client.post(
            "/api/admin/marmitas/estoque",
            headers={"X-CSRF-Token": "token-teste-csrf"},
            json={"marmita_ids": [self.m1_id], "estoque": 0},
        )
        self.assertEqual(resp_zero.status_code, 200)
        data_zero = resp_zero.get_json()
        self.assertEqual(len(data_zero["marmitas"]), 1)
        self.assertEqual(data_zero["marmitas"][0]["estoque"], 0)
        self.assertFalse(data_zero["marmitas"][0]["disponivel"])

        with app.app_context():
            m1 = db.session.get(Marmita, self.m1_id)
            self.assertEqual(m1.estoque, 0)
            self.assertFalse(m1.disponivel)

        resp_restock = self.client.post(
            "/api/admin/marmitas/estoque",
            headers={"X-CSRF-Token": "token-teste-csrf"},
            json={"marmita_ids": [self.m1_id, self.m2_id], "estoque": 15},
        )
        self.assertEqual(resp_restock.status_code, 200)
        with app.app_context():
            m1 = db.session.get(Marmita, self.m1_id)
            m2 = db.session.get(Marmita, self.m2_id)
            self.assertEqual(m1.estoque, 15)
            self.assertTrue(m1.disponivel)
            self.assertEqual(m2.estoque, 15)
            self.assertTrue(m2.disponivel)

    def test_rejeita_sem_marmitas_ou_estoque_negativo(self):
        resp_vazio = self.client.post(
            "/api/admin/marmitas/estoque",
            headers={"X-CSRF-Token": "token-teste-csrf"},
            json={"marmita_ids": [], "estoque": 5},
        )
        self.assertEqual(resp_vazio.status_code, 400)

        resp_neg = self.client.post(
            "/api/admin/marmitas/estoque",
            headers={"X-CSRF-Token": "token-teste-csrf"},
            json={"marmita_ids": [self.m1_id], "estoque": -1},
        )
        self.assertEqual(resp_neg.status_code, 400)


if __name__ == "__main__":
    unittest.main()
