import json
import math
import os
import re
from io import BytesIO
from PIL import Image
import secrets
import unicodedata
from functools import wraps
from pathlib import Path
from uuid import uuid4

from dotenv import load_dotenv
from flask import Flask, jsonify, redirect, render_template, request, session, url_for
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.security import check_password_hash
import base64
from werkzeug.utils import secure_filename

from catalog_seed import CATALOGO_INICIAL
from models import Marmita, Pedido, PEDIDO_STATUS, db


BASE_DIR = Path(__file__).resolve().parent
INSTANCE_DIR = BASE_DIR / "instance"
STATIC_DIR = BASE_DIR / "static"
UPLOAD_DIR = STATIC_DIR / "uploads"
INSTANCE_DIR.mkdir(exist_ok=True)
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

load_dotenv(BASE_DIR / ".env")

app = Flask(__name__, instance_path=str(INSTANCE_DIR))
app.config.update(
    SECRET_KEY=os.getenv("SECRET_KEY", "altere-esta-chave-em-producao"),
    SQLALCHEMY_TRACK_MODIFICATIONS=False,
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=os.getenv("SESSION_COOKIE_SECURE", "false").lower() == "true",
)

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"sqlite:///{(INSTANCE_DIR / 'so_sabor.db').as_posix()}",
)
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)
# Garante compatibilidade caso a URL venha sem especificar o driver
if DATABASE_URL.startswith("postgresql://") and not DATABASE_URL.startswith("postgresql+"):
    # SQLAlchemy usará psycopg2 ou psycopg instalado
    pass

app.config["SQLALCHEMY_DATABASE_URI"] = DATABASE_URL
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_pre_ping": True,
    "pool_recycle": 300,
}

# Em produção, defina ADMIN_PASSWORD como senha forte ou hash Werkzeug no .env.
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "sosaboradmin")
ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp", "gif"}
CATEGORIES = ("frango", "carne", "porco", "peixe", "lowcarb", "outros")
CATEGORY_LABELS = {
    "frango": "Frango",
    "carne": "Carne",
    "porco": "Porco",
    "peixe": "Peixe",
    "lowcarb": "Low Carb",
    "outros": "Outros",
}
PAYMENT_METHODS = {"pix", "dinheiro", "credito", "debito"}

db.init_app(app)


def slugify(value):
    normalized = unicodedata.normalize("NFKD", value)
    ascii_value = normalized.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_value).strip("-")
    return slug or "marmita"


def unique_slug(name, current_id=None):
    base = slugify(name)
    slug = base
    suffix = 2
    while True:
        query = Marmita.query.filter_by(slug=slug)
        if current_id is not None:
            query = query.filter(Marmita.id != current_id)
        if not query.first():
            return slug
        slug = f"{base}-{suffix}"
        suffix += 1


def allowed_image(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_IMAGE_EXTENSIONS


def is_supported_image(upload):
    """Valida as assinaturas dos formatos aceitos de forma tolerante a metadados."""
    try:
        signature = upload.stream.read(1024)
        upload.stream.seek(0)
        return (
            b"\xff\xd8\xff" in signature
            or b"\x89PNG\r\n\x1a\n" in signature
            or b"GIF87a" in signature
            or b"GIF89a" in signature
            or (b"RIFF" in signature and b"WEBP" in signature)
        )
    except Exception:
        return True


def save_image(upload):
    if not upload or not upload.filename:
        return None
    if not allowed_image(upload.filename) or not is_supported_image(upload):
        raise ValueError("Envie uma imagem válida nos formatos JPG, JPEG, PNG, WEBP ou GIF.")

    try:
        from io import BytesIO
        from PIL import Image

        file_bytes = upload.read()
        upload.seek(0)
        
        image = Image.open(BytesIO(file_bytes))
        if image.mode in ("RGBA", "P"):
            image = image.convert("RGB")
        
        # Redimensiona mantendo proporção para máximo de 600x600 pixels (compatível com versões antigas e novas do Pillow)
        resample_filter = getattr(Image, "Resampling", Image).LANCZOS
        image.thumbnail((600, 600), resample_filter)
        
        buffer = BytesIO()
        image.save(buffer, format="JPEG", quality=80, optimize=True)
        buffer.seek(0)
        
        encoded = base64.b64encode(buffer.read()).decode("utf-8")
        return f"data:image/jpeg;base64,{encoded}"
    except Exception as e:
        # Fallback caso ocorra qualquer erro com PIL, codifica o arquivo original
        try:
            upload.stream.seek(0)
            file_bytes = upload.read()
            upload.seek(0)
            encoded = base64.b64encode(file_bytes).decode("utf-8")
            return f"data:image/jpeg;base64,{encoded}"
        except Exception:
            raise ValueError(f"Erro ao processar imagem: {str(e)}")


def remove_image(image_path):
    # Com armazenamento em Base64 no banco, remoção de arquivos locais não é necessária.
    pass


def validate_marmita_form(form):
    nome = (form.get("nome") or "").strip()
    descricao = (form.get("descricao") or "").strip()
    categoria = (form.get("categoria") or "outros").strip().lower()
    raw_estoque = form.get("estoque")

    if not 2 <= len(nome) <= 120:
        raise ValueError("O nome deve ter entre 2 e 120 caracteres.")
    if not 3 <= len(descricao) <= 2000:
        raise ValueError("A descrição deve ter entre 3 e 2.000 caracteres.")
    if categoria not in CATEGORIES:
        raise ValueError("Selecione uma categoria válida.")

    try:
        estoque = int(raw_estoque) if raw_estoque is not None and str(raw_estoque).strip() != "" else 0
        if estoque < 0:
            raise ValueError("O estoque não pode ser negativo.")
    except (ValueError, TypeError):
        raise ValueError("Informe um valor numérico válido para o estoque.")

    return nome, descricao, categoria, estoque


def validate_pedido_payload(payload):
    """Valida e normaliza os dados públicos enviados pelo checkout."""
    if not isinstance(payload, dict):
        raise ValueError("Dados do pedido inválidos.")

    def text(field):
        value = payload.get(field, "")
        return value.strip() if isinstance(value, str) else ""

    def required(field, label, maximum):
        value = text(field)
        if not value:
            raise ValueError(f"Informe {label}.")
        if len(value) > maximum:
            raise ValueError(f"{label.capitalize()} deve ter no máximo {maximum} caracteres.")
        return value

    nome = required("nome", "o nome", 120)
    telefone = required("telefone", "o telefone/WhatsApp", 25)
    telefone_digits = re.sub(r"\D", "", telefone)
    if len(telefone_digits) not in {10, 11}:
        raise ValueError("Informe um telefone/WhatsApp válido com DDD.")

    cep_digits = re.sub(r"\D", "", required("cep", "o CEP", 9))
    if len(cep_digits) != 8:
        raise ValueError("Informe um CEP válido.")

    bairro = required("bairro", "o bairro", 120)
    rua = required("rua", "a rua", 180)
    numero = required("numero", "o número", 20)
    forma_pagamento = text("pagamento")
    if forma_pagamento not in PAYMENT_METHODS:
        raise ValueError("Selecione uma forma de pagamento válida.")

    observacoes = text("observacoes")
    if len(observacoes) > 2000:
        raise ValueError("As observações devem ter no máximo 2.000 caracteres.")

    raw_itens = payload.get("itens")
    itens_limpos = []
    if raw_itens is not None:
        if not isinstance(raw_itens, list):
            raise ValueError("Lista de itens do pedido inválida.")
        for item in raw_itens:
            if not isinstance(item, dict):
                raise ValueError("Item do pedido inválido.")
            item_nome = item.get("nome", "")
            item_nome = item_nome.strip() if isinstance(item_nome, str) else ""
            if not item_nome or len(item_nome) > 120:
                raise ValueError("Nome de marmita inválido no pedido.")
            try:
                qtd = int(item.get("qtd", 0))
            except (TypeError, ValueError):
                raise ValueError("Quantidade inválida no pedido.")
            if qtd <= 0 or qtd > 1000:
                raise ValueError("A quantidade de cada marmita deve ser entre 1 e 1.000.")
            item_id = item.get("id", "")
            item_id = item_id.strip()[:150] if isinstance(item_id, str) else ""
            item_cat = item.get("categoria", "")
            item_cat = item_cat.strip().lower()[:30] if isinstance(item_cat, str) else ""
            itens_limpos.append({
                "id": item_id,
                "nome": item_nome,
                "categoria": item_cat,
                "qtd": qtd,
            })

    feijao = bool(payload.get("feijao", False))
    combo_titulo = text("combo_titulo")[:120]

    raw_valor_total = payload.get("valor_total")
    valor_total = None
    if raw_valor_total is not None and raw_valor_total != "":
        try:
            valor_total = float(raw_valor_total)
        except (TypeError, ValueError):
            raise ValueError("Valor total do pedido inválido.")
        if not math.isfinite(valor_total) or valor_total < 0:
            raise ValueError("Valor total do pedido inválido.")
        valor_total = round(valor_total, 2)

    return {
        "nome": nome,
        "telefone": telefone,
        "cep": f"{cep_digits[:5]}-{cep_digits[5:]}",
        "bairro": bairro,
        "rua": rua,
        "numero": numero,
        "forma_pagamento": forma_pagamento,
        "observacoes": observacoes,
        "itens_json": json.dumps(itens_limpos, ensure_ascii=False),
        "feijao": feijao,
        "combo_titulo": combo_titulo,
        "valor_total": valor_total,
    }


def csrf_token():
    token = session.get("csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token
    return token


def validar_csrf_valor(token):
    expected = session.get("csrf_token", "")
    return isinstance(token, str) and bool(token) and bool(expected) and secrets.compare_digest(token, expected)


def validar_csrf():
    return validar_csrf_valor(request.form.get("csrf_token", ""))


def senha_admin_valida(password):
    if ADMIN_PASSWORD.startswith(("pbkdf2:", "scrypt:")):
        return check_password_hash(ADMIN_PASSWORD, password)
    return secrets.compare_digest(password, ADMIN_PASSWORD)


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("admin_login"))
        return view(*args, **kwargs)

    return wrapped


def render_admin(*, editar=None, erro=None, status=200, form_data=None):
    pedidos = Pedido.query.order_by(Pedido.criado_em.desc()).all()
    return render_template(
        "admin_painel.html",
        marmitas=Marmita.query.order_by(Marmita.nome.asc()).all(),
        pedidos=pedidos,
        pedidos_json=json.dumps([p.to_dict() for p in pedidos]),
        editar=editar,
        erro=erro,
        sucesso=request.args.get("sucesso"),
        categorias=CATEGORIES,
        category_labels=CATEGORY_LABELS,
        form_data=form_data or {},
    ), status


@app.context_processor
def inject_template_helpers():
    return {"csrf_token": csrf_token}


@app.errorhandler(RequestEntityTooLarge)
def handle_large_upload(_error):
    return "O arquivo enviado excede o limite de 5 MB.", 413


@app.get("/")
def home():
    return render_template("index.html")


@app.get("/api/health")
def health():
    return jsonify({"status": "ok", "app": "Só Sabor"})


@app.get("/api/init-db")
def init_db_manual():
    """Rota utilitária para testar, atualizar colunas e forçar a criação das tabelas."""
    try:
        db.create_all()
        migrar_colunas()
        seed_catalog()
        total = Marmita.query.count()
        return jsonify({"status": "sucesso", "mensagem": "Tabelas e coluna de estoque verificadas com sucesso!", "total_marmitas": total})
    except Exception as e:
        import traceback
        return jsonify({"status": "erro", "detalhes": str(e), "traceback": traceback.format_exc()}), 500



@app.post("/api/pedidos")
def criar_pedido_api():
    """Registra os dados preenchidos pelo cliente no checkout."""
    try:
        dados = validate_pedido_payload(request.get_json(silent=True))
    except ValueError as error:
        return jsonify({"erro": str(error)}), 400

    try:
        pedido = Pedido(**dados)
        db.session.add(pedido)
        db.session.commit()
        return jsonify({"id": pedido.id, "mensagem": "Pedido salvo com sucesso."}), 201
    except Exception:
        db.session.rollback()
        app.logger.exception("Não foi possível salvar o pedido.")
        return jsonify({"erro": "Não foi possível salvar o pedido. Tente novamente."}), 500


@app.get("/api/admin/pedidos")
@admin_required
def listar_pedidos_api():
    """Retorna todos os pedidos para o quadro Kanban do painel."""
    pedidos = Pedido.query.order_by(Pedido.criado_em.desc()).all()
    return jsonify({"pedidos": [p.to_dict() for p in pedidos]})


@app.get("/api/admin/pedidos/<int:pedido_id>")
@admin_required
def detalhe_pedido_api(pedido_id):
    """Retorna os detalhes de um pedido específico."""
    pedido = db.get_or_404(Pedido, pedido_id)
    return jsonify(pedido.to_dict())


@app.patch("/api/admin/pedidos/<int:pedido_id>/status")
@admin_required
def atualizar_status_pedido(pedido_id):
    """Atualiza o status de um pedido (usado pelo drag-and-drop do Kanban)."""
    pedido = db.get_or_404(Pedido, pedido_id)
    payload = request.get_json(silent=True)
    if not payload or "status" not in payload:
        return jsonify({"erro": "Informe o novo status."}), 400

    novo_status = payload["status"]
    if novo_status not in PEDIDO_STATUS:
        return jsonify({"erro": f"Status inválido. Use: {', '.join(PEDIDO_STATUS)}"}), 400

    pedido.status = novo_status
    db.session.commit()
    return jsonify({"mensagem": "Status atualizado.", "pedido": pedido.to_dict()})


@app.get("/api/marmitas")
def listar_marmitas_api():
    marmitas = Marmita.query.filter_by(disponivel=True).order_by(Marmita.nome.asc()).all()
    return jsonify({"marmitas": [marmita.to_dict() for marmita in marmitas]})


@app.post("/api/admin/marmitas/estoque")
@admin_required
def atualizar_estoque_em_lote():
    """Atualiza a quantidade em estoque das marmitas selecionadas no painel."""
    payload = request.get_json(silent=True) or {}
    token = request.headers.get("X-CSRF-Token") or payload.get("csrf_token", "")
    if not validar_csrf_valor(token):
        return jsonify({"erro": "Sessão expirada. Atualize a página e tente novamente."}), 400

    raw_ids = payload.get("marmita_ids")
    if not isinstance(raw_ids, list) or not raw_ids:
        return jsonify({"erro": "Selecione ao menos uma marmita para atualizar o estoque."}), 400

    try:
        marmita_ids = list({int(mid) for mid in raw_ids})
    except (TypeError, ValueError):
        return jsonify({"erro": "IDs de marmitas inválidos."}), 400

    raw_estoque = payload.get("estoque")
    if raw_estoque is None or isinstance(raw_estoque, bool):
        return jsonify({"erro": "Informe uma quantidade válida para o estoque."}), 400
    try:
        novo_estoque = int(raw_estoque)
    except (TypeError, ValueError):
        return jsonify({"erro": "Informe um número inteiro válido para o estoque."}), 400
    if novo_estoque < 0 or novo_estoque > 100000:
        return jsonify({"erro": "O estoque deve ser entre 0 e 100.000."}), 400

    marmitas = Marmita.query.filter(Marmita.id.in_(marmita_ids)).all()
    if not marmitas:
        return jsonify({"erro": "Nenhuma marmita encontrada para os IDs informados."}), 404

    for marmita in marmitas:
        marmita.estoque = novo_estoque
        marmita.disponivel = novo_estoque > 0

    db.session.commit()
    return jsonify({
        "mensagem": f"Estoque atualizado para {novo_estoque} em {len(marmitas)} marmita(s).",
        "marmitas": [m.to_dict() for m in marmitas],
    })


@app.get("/admin/login")
def admin_login():
    if session.get("admin"):
        return redirect(url_for("admin_painel"))
    return render_template("admin_login.html", erro=None)


@app.post("/admin/login")
def admin_login_post():
    if not validar_csrf():
        return render_template("admin_login.html", erro="Sessão expirada. Atualize a página e tente novamente."), 400
    if not senha_admin_valida(request.form.get("password", "")):
        return render_template("admin_login.html", erro="Senha incorreta."), 401

    session.clear()
    session["admin"] = True
    csrf_token()
    return redirect(url_for("admin_painel"))


@app.post("/admin/logout")
@admin_required
def admin_logout():
    if not validar_csrf():
        return "Requisição inválida.", 400
    session.clear()
    return redirect(url_for("admin_login"))


@app.get("/admin")
@admin_required
def admin_painel():
    return render_admin()


@app.post("/admin/marmitas")
@admin_required
def criar_marmita():
    if not validar_csrf():
        return "Requisição inválida.", 400

    image_path = None
    try:
        nome, descricao, categoria, estoque = validate_marmita_form(request.form)
        image_path = save_image(request.files.get("imagem"))
        if not image_path:
            raise ValueError("Selecione uma imagem para a marmita.")

        # Se estoque for 0, marca automaticamente como indisponível
        disponivel_marcado = request.form.get("disponivel") == "on"
        disponivel_final = disponivel_marcado and (estoque > 0)

        db.session.add(
            Marmita(
                slug=unique_slug(nome),
                nome=nome,
                descricao=descricao,
                imagem=image_path,
                categoria=categoria,
                estoque=estoque,
                disponivel=disponivel_final,
            )
        )
        db.session.commit()
        return redirect(url_for("admin_painel", sucesso="Marmita cadastrada com sucesso."))
    except ValueError as error:
        db.session.rollback()
        remove_image(image_path)
        return render_admin(erro=str(error), status=400, form_data=request.form.to_dict())


@app.get("/admin/marmitas/<int:marmita_id>/editar")
@admin_required
def editar_marmita(marmita_id):
    return render_admin(editar=db.get_or_404(Marmita, marmita_id))


@app.post("/admin/marmitas/<int:marmita_id>")
@admin_required
def atualizar_marmita(marmita_id):
    if not validar_csrf():
        return "Requisição inválida.", 400

    marmita = db.get_or_404(Marmita, marmita_id)
    new_image = None
    try:
        nome, descricao, categoria, estoque = validate_marmita_form(request.form)
        new_image = save_image(request.files.get("imagem"))
        old_image = marmita.imagem

        marmita.nome = nome
        marmita.slug = unique_slug(nome, current_id=marmita.id)
        marmita.descricao = descricao
        marmita.categoria = categoria
        marmita.estoque = estoque
        
        # Se estoque for 0, fica indisponível automaticamente
        disponivel_marcado = request.form.get("disponivel") == "on"
        marmita.disponivel = disponivel_marcado and (estoque > 0)

        if new_image:
            marmita.imagem = new_image

        db.session.commit()
        if new_image:
            remove_image(old_image)
        return redirect(url_for("admin_painel", sucesso="Marmita atualizada com sucesso."))
    except ValueError as error:
        db.session.rollback()
        remove_image(new_image)
        return render_admin(
            editar=marmita,
            erro=str(error),
            status=400,
            form_data=request.form.to_dict(),
        )


@app.post("/admin/marmitas/<int:marmita_id>/excluir")
@admin_required
def excluir_marmita(marmita_id):
    if not validar_csrf():
        return "Requisição inválida.", 400

    marmita = db.get_or_404(Marmita, marmita_id)
    image_path = marmita.imagem
    db.session.delete(marmita)
    db.session.commit()
    remove_image(image_path)
    return redirect(url_for("admin_painel", sucesso="Marmita excluída com sucesso."))



def seed_catalog():
    """Cria o cardápio original apenas na primeira inicialização do banco."""
    if Marmita.query.first() is not None:
        return

    for nome, descricao, categoria, imagem in CATALOGO_INICIAL:
        db.session.add(
            Marmita(
                slug=unique_slug(nome),
                nome=nome,
                descricao=descricao,
                categoria=categoria,
                imagem=imagem,
                disponivel=True,
            )
        )
    db.session.commit()


def migrar_colunas():
    """Garante colunas adicionadas ao modelo em bancos existentes."""
    try:
        with db.engine.begin() as conn:
            tabelas = set(db.inspect(conn).get_table_names())
            dialect_name = db.engine.dialect.name
            if "marmitas" in tabelas:
                colunas = {coluna["name"] for coluna in db.inspect(conn).get_columns("marmitas")}
                if "estoque" not in colunas:
                    conn.execute(db.text("ALTER TABLE marmitas ADD COLUMN estoque INTEGER DEFAULT 10"))
                conn.execute(db.text("UPDATE marmitas SET disponivel = FALSE WHERE estoque <= 0"))

                if dialect_name == "postgresql":
                    try:
                        conn.execute(db.text("ALTER TABLE marmitas ALTER COLUMN imagem TYPE TEXT USING imagem::TEXT"))
                    except Exception:
                        pass
            if "pedidos" in tabelas:
                colunas_pedidos = {coluna["name"] for coluna in db.inspect(conn).get_columns("pedidos")}
                if "status" not in colunas_pedidos:
                    conn.execute(db.text("ALTER TABLE pedidos ADD COLUMN status VARCHAR(20) DEFAULT 'aguardando' NOT NULL"))
                if "itens_json" not in colunas_pedidos:
                    conn.execute(db.text("ALTER TABLE pedidos ADD COLUMN itens_json TEXT DEFAULT '[]' NOT NULL"))
                if "feijao" not in colunas_pedidos:
                    conn.execute(db.text("ALTER TABLE pedidos ADD COLUMN feijao BOOLEAN DEFAULT FALSE NOT NULL"))
                if "combo_titulo" not in colunas_pedidos:
                    conn.execute(db.text("ALTER TABLE pedidos ADD COLUMN combo_titulo VARCHAR(120) DEFAULT '' NOT NULL"))
                if "valor_total" not in colunas_pedidos:
                    conn.execute(db.text("ALTER TABLE pedidos ADD COLUMN valor_total FLOAT"))
                # Garante que todos os pedidos tenham status válido
                conn.execute(db.text("UPDATE pedidos SET status = 'aguardando' WHERE status IS NULL OR status = ''"))
    except Exception as e:
        import logging
        logging.warning(f"Aviso na migração automática de colunas: {e}")


try:
    with app.app_context():
        db.create_all()
        migrar_colunas()
        seed_catalog()
except Exception as e:
    import logging
    logging.exception(f"Erro ao inicializar o banco de dados: {e}")



if __name__ == "__main__":
    app.run(
        host=os.getenv("FLASK_HOST", "127.0.0.1"),
        port=int(os.getenv("FLASK_PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG", "false").lower() == "true",
    )
