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

    def test_cria_pedido_com_marmitas_e_exibe_nos_detalhes_admin(self):
        response = self.client.post(
            "/api/pedidos",
            json={
                "nome": "João Oliveira",
                "telefone": "(31) 98888-4321",
                "cep": "30140-110",
                "bairro": "Funcionários",
                "rua": "Av. Brasil",
                "numero": "100",
                "pagamento": "credito",
                "observacoes": "Sem cebola.",
                "itens": [
                    {"id": "f1", "nome": "Strogonoff de Frango", "categoria": "frango", "qtd": 3},
                    {"id": "c2", "nome": "Carne de Panela com Mandioca", "categoria": "carne", "qtd": 2},
                ],
                "feijao": True,
                "combo_titulo": "Combo 5",
                "valor_total": 147.0,
            },
        )

        self.assertEqual(response.status_code, 201)
        pedido_id = response.get_json()["id"]

        with self.client.session_transaction() as sess:
            sess["admin"] = True

        detalhe_resp = self.client.get(f"/api/admin/pedidos/{pedido_id}")
        self.assertEqual(detalhe_resp.status_code, 200)
        detalhe = detalhe_resp.get_json()
        self.assertEqual(detalhe["total_marmitas"], 5)
        self.assertTrue(detalhe["feijao"])
        self.assertEqual(detalhe["combo_titulo"], "Combo 5")
        self.assertEqual(detalhe["valor_total"], 147.0)
        self.assertEqual(
            detalhe["itens"],
            [
                {"id": "f1", "nome": "Strogonoff de Frango", "categoria": "frango", "qtd": 3},
                {"id": "c2", "nome": "Carne de Panela com Mandioca", "categoria": "carne", "qtd": 2},
            ],
        )

        painel_resp = self.client.get("/admin")
        self.assertEqual(painel_resp.status_code, 200)
        self.assertIn("Strogonoff de Frango", painel_resp.get_data(as_text=True))

    def test_rejeita_pedido_com_item_invalido(self):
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
                "itens": [{"nome": "Strogonoff de Frango", "qtd": 0}],
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.get_json()["erro"],
            "A quantidade de cada marmita deve ser entre 1 e 1.000.",
        )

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
