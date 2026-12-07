import os
import sqlite3
import secrets
from flask import Flask
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager

db = SQLAlchemy()
login_manager = LoginManager()

def create_app():
    app = Flask(__name__, instance_relative_config=True)
    secret_key = os.environ.get('SECRET_KEY')
    if not secret_key and os.environ.get('RENDER'):
        raise RuntimeError('Configura SECRET_KEY en las variables de entorno de producción.')
    app.config['SECRET_KEY'] = secret_key or secrets.token_hex(32)
    app.config['ENABLE_REGISTRATION'] = os.environ.get('ENABLE_REGISTRATION', '').lower() == 'true'
    os.makedirs(app.instance_path, exist_ok=True)
    
    database_url = os.environ.get('DATABASE_URL')
    if not database_url:
        database_url = 'sqlite:///' + os.path.join(app.instance_path, 'inventario.db')
    # Fix for Render PostgreSQL URL format
    if database_url.startswith('postgres://'):
        database_url = database_url.replace('postgres://', 'postgresql://', 1)
    app.config['SQLALCHEMY_DATABASE_URI'] = database_url
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

    db.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Inicia sesión para acceder.'
    login_manager.login_message_category = 'warning'

    from routes.auth import auth_bp
    from routes.dashboard import dashboard_bp
    from routes.productos import productos_bp
    from routes.proveedores import proveedores_bp
    from routes.compras import compras_bp
    from routes.ventas import ventas_bp
    from routes.importacion import importacion_bp
    from routes.caja import caja_bp
    from routes.backup import backup_bp
    from routes.reposicion import reposicion_bp
    from routes.mobile_api import mobile_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(productos_bp)
    app.register_blueprint(proveedores_bp)
    app.register_blueprint(compras_bp)
    app.register_blueprint(ventas_bp)
    app.register_blueprint(importacion_bp)
    app.register_blueprint(caja_bp)
    app.register_blueprint(backup_bp)
    app.register_blueprint(reposicion_bp)
    app.register_blueprint(mobile_bp)

    with app.app_context():
        db.create_all()
        _ensure_sqlite_schema(app)
        _ensure_role_schema()
        _ensure_weight_schema()
        _ensure_image_credit_schema()
        _seed_admin()

    return app


def _ensure_sqlite_schema(app):
    database_url = app.config.get('SQLALCHEMY_DATABASE_URI', '')
    if not database_url.startswith('sqlite:///'):
        return
    path = database_url.replace('sqlite:///', '', 1)
    if not os.path.isabs(path):
        path = os.path.join(app.root_path, path)
    try:
        conn = sqlite3.connect(path)
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(productos)")
        columns = [row[1] for row in cursor.fetchall()]
        if 'categoria' not in columns:
            cursor.execute("ALTER TABLE productos ADD COLUMN categoria VARCHAR(80) DEFAULT 'Otros';")
            conn.commit()
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass
def _seed_admin():
    from models.user import User
    from werkzeug.security import generate_password_hash
    username = os.environ.get('ADMIN_USERNAME', 'admin').strip() or 'admin'
    configured_password = os.environ.get('ADMIN_PASSWORD')
    admin = User.query.filter_by(username=username).first()
    if not admin:
        password = configured_password or secrets.token_urlsafe(18)
        admin = User(username=username, password_hash=generate_password_hash(password))
        db.session.add(admin)
        db.session.commit()
        if not configured_password:
            print(f'Cuenta inicial creada: usuario={username}; contraseña temporal={password}')
    elif configured_password:
        admin.password_hash = generate_password_hash(configured_password)
        db.session.commit()


def _ensure_role_schema():
    from sqlalchemy import inspect, text
    if 'role' not in {column['name'] for column in inspect(db.engine).get_columns('users')}:
        db.session.execute(text("ALTER TABLE users ADD COLUMN role VARCHAR(20) NOT NULL DEFAULT 'admin'"))
        db.session.commit()


def _ensure_weight_schema():
    from sqlalchemy import inspect, text
    tables = {'productos': ['stock', 'stock_minimo'],
              'detalles_venta': ['cantidad'], 'detalles_compra': ['cantidad'],
              'movimientos_inventario': ['cantidad', 'stock_anterior', 'stock_nuevo']}
    dialect = db.engine.dialect.name
    with db.engine.begin() as connection:
        if 'unidad' not in {column['name'] for column in inspect(connection).get_columns('productos')}:
            connection.execute(text("ALTER TABLE productos ADD COLUMN unidad VARCHAR(12) NOT NULL DEFAULT 'unidad'"))
        if dialect == 'postgresql':
            for table, names in tables.items():
                columns = {column['name']: str(column['type']).upper() for column in inspect(connection).get_columns(table)}
                for name in names:
                    if name in columns and not columns[name].startswith('NUMERIC'):
                        connection.execute(text(f"ALTER TABLE {table} ALTER COLUMN {name} TYPE NUMERIC(12,3) USING {name}::NUMERIC"))


def _ensure_image_credit_schema():
    from sqlalchemy import inspect, text
    with db.engine.begin() as connection:
        existing = {column['name'] for column in inspect(connection).get_columns('producto_imagenes')}
        if 'fuente_url' not in existing:
            connection.execute(text('ALTER TABLE producto_imagenes ADD COLUMN fuente_url VARCHAR(400)'))
        if 'licencia' not in existing:
            connection.execute(text('ALTER TABLE producto_imagenes ADD COLUMN licencia VARCHAR(80)'))
