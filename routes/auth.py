from flask import Blueprint, render_template, redirect, url_for, request, flash, current_app, abort
from flask_login import login_user, logout_user, login_required
from werkzeug.security import check_password_hash, generate_password_hash
from models.user import User
import os
from werkzeug.utils import secure_filename
import uuid
from functools import wraps
from flask_login import current_user

auth_bp = Blueprint('auth', __name__)

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        user = User.query.filter_by(username=username).first()
        if user and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for('ventas.cajero' if user.role == 'cajero' else 'dashboard.index'))
        flash('Usuario o contraseña incorrectos.', 'danger')
    return render_template('login.html')


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if not current_app.config.get('ENABLE_REGISTRATION', False):
        abort(404)
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if not username or not password:
            flash('Usuario y contraseña son requeridos.', 'danger')
            return render_template('register.html')
        if User.query.filter_by(username=username).first():
            flash('El nombre de usuario ya existe.', 'danger')
            return render_template('register.html')
        user = User(username=username, password_hash=generate_password_hash(password))
        try:
            # import db lazily to avoid circular imports
            from app import db as _db
            _db.session.add(user)
            _db.session.commit()
        except Exception as e:
            flash('Error al crear usuario: ' + str(e), 'danger')
            return render_template('register.html')
        flash('Usuario creado correctamente. Ya puedes iniciar sesión.', 'success')
        return redirect(url_for('auth.login'))
    return render_template('register.html')

@auth_bp.route('/reset-db', methods=['POST'])
@login_required
def reset_db():
    if os.environ.get('ENABLE_DB_RESET', '').lower() != 'true':
        abort(404)
    from app import db, _seed_admin

    db.session.remove()
    db.engine.dispose()
    database_url = current_app.config.get('SQLALCHEMY_DATABASE_URI', '')
    if not database_url.startswith('sqlite:///'):
        flash('Reset solo disponible para SQLite.', 'danger')
        return redirect(url_for('dashboard.index'))

    try:
        db.drop_all()
        db.create_all()
        _seed_admin()
    except Exception as e:
        flash('No se pudo resetear la base de datos: ' + str(e), 'danger')
        return redirect(url_for('dashboard.index'))

    flash('Base de datos reiniciada. Inicia sesión nuevamente.', 'success')
    return redirect(url_for('auth.login'))


@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('auth.login'))


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not current_user.is_authenticated or current_user.role != 'admin':
            abort(403)
        return view(*args, **kwargs)
    return wrapped

@auth_bp.route('/usuarios', methods=['GET', 'POST'])
@login_required
@admin_required
def usuarios():
    from app import db
    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        if not username or len(password) < 12 or User.query.filter_by(username=username).first():
            flash('Usa un usuario nuevo y contraseña de al menos 12 caracteres.', 'danger')
        else:
            db.session.add(User(username=username, password_hash=generate_password_hash(password), role='cajero'))
            db.session.commit()
            flash('Cajero creado.', 'success')
        return redirect(url_for('auth.usuarios'))
    return render_template('usuarios.html', users=User.query.order_by(User.username).all())
