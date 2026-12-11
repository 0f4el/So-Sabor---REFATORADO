import json
import re
from datetime import datetime, timezone

from flask import url_for
from flask_sqlalchemy import SQLAlchemy


db = SQLAlchemy()


def agora_utc():
    """Retorna a data atual em UTC para os registros persistidos."""
    return datetime.now(timezone.utc)


PEDIDO_STATUS = ("aguardando", "preparando", "entregue", "cancelado")


class Pedido(db.Model):
    """Dados informados pelo cliente ao finalizar um pedido."""

    __tablename__ = "pedidos"

    id = db.Column(db.Integer, primary_key=True)
    nome = db.Column(db.String(120), nullable=False)
    telefone = db.Column(db.String(25), nullable=False)
    cep = db.Column(db.String(9), nullable=False)
    bairro = db.Column(db.String(120), nullable=False)
    rua = db.Column(db.String(180), nullable=False)
    numero = db.Column(db.String(20), nullable=False)
    forma_pagamento = db.Column(db.String(20), nullable=False)
    observacoes = db.Column(db.Text, nullable=False, default="")
    itens_json = db.Column(db.Text, nullable=False, default="[]")
    feijao = db.Column(db.Boolean, nullable=False, default=False)
    combo_titulo = db.Column(db.String(120), nullable=False, default="")
    valor_total = db.Column(db.Float, nullable=True)
    status = db.Column(db.String(20), nullable=False, default="aguardando", index=True)
    criado_em = db.Column(db.DateTime(timezone=True), nullable=False, default=agora_utc, index=True)

    @property
    def itens(self):
        """Retorna a lista de marmitas escolhidas no pedido."""
        try:
            data = json.loads(self.itens_json or "[]")
            return data if isinstance(data, list) else []
        except (TypeError, ValueError):
            return []

    @property
    def total_marmitas(self) -> int:
        """Soma a quantidade total de marmitas do pedido."""
        return sum(
            int(item.get("qtd", 0))
            for item in self.itens
            if isinstance(item, dict) and isinstance(item.get("qtd"), (int, float))
        )

    @property
    def whatsapp_url(self) -> str:
        """Gera link direto para iniciar conversa no WhatsApp com o cliente."""
        digitos = re.sub(r"\D", "", self.telefone or "")
        if not digitos:
            return ""
        if len(digitos) in (10, 11):
            digitos = "55" + digitos
        return f"https://wa.me/{digitos}"

    def to_dict(self):
        """Formato consumido pelo painel administrativo (Kanban)."""
        pagamento_labels = {
            "pix": "Pix",
            "dinheiro": "Dinheiro",
            "credito": "Crédito",
            "debito": "Débito",
        }
        itens = self.itens
        return {
            "id": self.id,
            "nome": self.nome,
            "telefone": self.telefone,
            "whatsapp_url": self.whatsapp_url,
            "cep": self.cep,
            "bairro": self.bairro,
            "rua": self.rua,
            "numero": self.numero,
            "forma_pagamento": self.forma_pagamento,
            "forma_pagamento_label": pagamento_labels.get(self.forma_pagamento, self.forma_pagamento),
            "observacoes": self.observacoes,
            "itens": itens,
            "total_marmitas": self.total_marmitas,
            "feijao": bool(self.feijao),
            "combo_titulo": self.combo_titulo or "",
            "valor_total": round(float(self.valor_total), 2) if self.valor_total is not None else None,
            "status": self.status,
            "criado_em": self.criado_em.isoformat() if self.criado_em else None,
        }


class Marmita(db.Model):
    """Produto exibido no catálogo público da Só Sabor."""

    __tablename__ = "marmitas"

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(150), unique=True, nullable=False, index=True)
    nome = db.Column(db.String(120), nullable=False, index=True)
    descricao = db.Column(db.Text, nullable=False)
    imagem = db.Column(db.String(255), nullable=False)
    categoria = db.Column(db.String(30), nullable=False, default="outros", index=True)
    estoque = db.Column(db.Integer, nullable=False, default=10)
    disponivel = db.Column(db.Boolean, nullable=False, default=True, index=True)
    criado_em = db.Column(db.DateTime(timezone=True), nullable=False, default=agora_utc)
    atualizado_em = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=agora_utc,
        onupdate=agora_utc,
    )

    def to_dict(self):
        """Formato consumido pelo catálogo JavaScript e pelo painel."""
        return {
            "id": self.slug,
            "database_id": self.id,
            "nome": self.nome,
            "descricao": self.descricao,
            "imagem": self.imagem if (self.imagem and self.imagem.startswith("data:")) else url_for("static", filename=self.imagem),
            "categoria": self.categoria,
            "estoque": int(self.estoque) if self.estoque is not None else 0,
            "disponivel": bool(self.disponivel and (self.estoque is None or self.estoque > 0)),
            "criado_em": self.criado_em.isoformat() if self.criado_em else None,
            "atualizado_em": self.atualizado_em.isoformat() if self.atualizado_em else None,
        }
