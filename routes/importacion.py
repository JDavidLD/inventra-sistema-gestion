import csv
import io
import math
from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import login_required
from app import db
from models.models import Producto, MovimientoInventario

importacion_bp = Blueprint('importacion', __name__, url_prefix='/productos/importar')
MAX_ROWS = 200
MAX_BYTES = 1024 * 1024

@importacion_bp.route('/', methods=['GET', 'POST'])
@login_required
def index():
    if request.method == 'GET':
        return render_template('productos/importar.html', items=None)
    file = request.files.get('archivo')
    if not file or not file.filename.lower().endswith('.csv'):
        flash('Selecciona un archivo CSV.', 'danger')
        return redirect(url_for('importacion.index'))
    data = file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        flash('El CSV supera 1 MB.', 'danger')
        return redirect(url_for('importacion.index'))
    try:
        reader = csv.DictReader(io.StringIO(data.decode('utf-8-sig')))
        items = [dict(row) for _, row in zip(range(MAX_ROWS + 1), reader)]
    except (ValueError, UnicodeError, csv.Error):
        flash('No se pudo leer el CSV. Guárdalo como UTF-8.', 'danger')
        return redirect(url_for('importacion.index'))
    if not items or len(items) > MAX_ROWS:
        flash('El CSV debe contener entre 1 y 200 filas.', 'danger')
        return redirect(url_for('importacion.index'))
    return render_template('productos/importar.html', items=items)

@importacion_bp.route('/confirmar', methods=['POST'])
@login_required
def confirmar():
    fields = [request.form.getlist(key) for key in
              ('nombre[]', 'codigo_barras[]', 'cantidad[]', 'precio_compra[]', 'precio_venta[]')]
    if len({len(items) for items in fields}) != 1 or not 1 <= len(fields[0]) <= MAX_ROWS:
        flash('Lista de productos inválida.', 'danger')
        return redirect(url_for('importacion.index'))
    rows, seen = [], set()
    try:
        for name, code, quantity, cost, price in zip(*fields):
            name, code = name.strip()[:150], code.strip()[:50]
            quantity, cost, price = int(quantity), float(cost), float(price)
            if not name or quantity <= 0 or quantity > 100000 or min(cost, price) < 0:
                raise ValueError
            if not all(map(math.isfinite, (cost, price))) or code and code in seen:
                raise ValueError
            seen.add(code)
            rows.append((name, code, quantity, cost, price))
    except (ValueError, OverflowError):
        flash('Corrige los nombres, códigos duplicados, cantidades y precios.', 'danger')
        return redirect(url_for('importacion.index'))
    try:
        for name, code, quantity, cost, price in rows:
            product = Producto.query.filter_by(codigo_barras=code).with_for_update().first() if code else None
            if product is None:
                product = Producto(nombre=name, codigo_barras=code or None, categoria='Otros',
                    precio_compra=cost, precio_venta=price, stock=0, stock_minimo=5)
                db.session.add(product)
                db.session.flush()
            else:
                product.precio_compra = cost
                if price:
                    product.precio_venta = price
            before = product.stock
            product.stock += quantity
            db.session.add(MovimientoInventario(producto=product, tipo='importacion',
                cantidad=quantity, stock_anterior=before, stock_nuevo=product.stock,
                motivo='Carga masiva revisada'))
        db.session.commit()
    except Exception:
        db.session.rollback()
        current_app.logger.exception('Carga masiva fallida')
        flash('No se guardó ningún cambio; revisa los datos.', 'danger')
        return redirect(url_for('importacion.index'))
    flash(f'{len(rows)} productos procesados.', 'success')
    return redirect(url_for('productos.index'))


@importacion_bp.before_request
def exigir_admin():
    from flask_login import current_user
    from flask import abort
    if current_user.is_authenticated and current_user.role != 'admin':
        abort(403)
