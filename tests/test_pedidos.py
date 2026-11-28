import os
import tempfile
import unittest
from pathlib import Path


TEMP_DIR = tempfile.TemporaryDirectory()
DATABASE_PATH = Path(TEMP_DIR.name) / "pedidos_test.db"
os.environ["DATABASE_URL"] = f"sqlite:///{DATABASE_PATH.as_posix()}"

from app import app  # noqa: E402
from models import Pedido, db  # noqa: E402


class PedidosApiTestCase(unittest.TestCase):
    @classmethod
    def tearDownClass(cls):
        with app.app_context():
            db.session.remove()
            db.engine.dispose()
        TEMP_DIR.cleanup()

    def setUp(self):
        app.config.update(TESTING=True)
        self.client = app.test_client()
        with app.app_context():
            db.session.query(Pedido).delete()
            db.session.commit()

    def test_cria_pedido_com_dados_do_checkout(self):
        response = self.client.post(
            "/api/pedidos",
            json={
                "nome": "Maria da Silva",
                "telefone": "(31) 99999-1234",
                "cep": "30140-110",
                "bairro": "Savassi",
                "rua": "Rua Pernambuco",
                "numero": "345",
                "pagamento": "pix",
                "observacoes": "Entregar após as 18h.",
            },
        )

        self.assertEqual(response.status_code, 201)
        pedido_id = response.get_json()["id"]
        self.assertIsInstance(pedido_id, int)
        self.assertGreater(pedido_id, 0)

        with app.app_context():
            pedido = db.session.get(Pedido, pedido_id)
            self.assertIsNotNone(pedido)
            self.assertEqual(pedido.nome, "Maria da Silva")
            self.assertEqual(pedido.telefone, "(31) 99999-1234")
            self.assertEqual(pedido.cep, "30140-110")
            self.assertEqual(pedido.bairro, "Savassi")
            self.assertEqual(pedido.rua, "Rua Pernambuco")
            self.assertEqual(pedido.numero, "345")
            self.assertEqual(pedido.forma_pagamento, "pix")
            self.assertEqual(pedido.observacoes, "Entregar após as 18h.")

    def test_rejeita_pedido_sem_telefone(self):
        response = self.client.post(
            "/api/pedidos",
            json={
                "nome": "Maria da Silva",
                "cep": "30140-110",
                "bairro": "Savassi",
                "rua": "Rua Pernambuco",
                "numero": "345",
                "pagamento": "pix",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.get_json()["erro"], "Informe o telefone/WhatsApp.")


if __name__ == "__main__":
    unittest.main()
