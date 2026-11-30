from flask import Blueprint, render_template, redirect, url_for, request, flash, current_app
from flask_login import login_required
from models.models import Compra, DetalleCompra, Producto, Proveedor, MovimientoInventario
from app import db
from datetime import datetime

compras_bp = Blueprint('compras', __name__, url_prefix='/compras')

@compras_bp.route('/')
@login_required
def index():
    compras = Compra.query.order_by(Compra.fecha.desc()).all()
    return render_template('compras/index.html', compras=compras, now=datetime.utcnow())

@compras_bp.route('/nueva', methods=['GET', 'POST'])
@login_required
def nueva():
    proveedores = Proveedor.query.order_by(Proveedor.nombre).all()
    productos = Producto.query.order_by(Producto.nombre).all()
    if request.method == 'POST':
        proveedor_id = request.form.get('proveedor_id') or None
        notas = request.form.get('notas', '').strip()
        producto_ids = request.form.getlist('producto_id[]')
        cantidades = request.form.getlist('cantidad[]')
        precios = request.form.getlist('precio_unitario[]')

        if not producto_ids or len(producto_ids) != len(cantidades) or len(producto_ids) != len(precios):
            flash('Agrega productos válidos a la compra.', 'danger')
            return render_template('compras/form.html', proveedores=proveedores, productos=productos)
        try:
            lineas = []
            for pid, cantidad, precio in zip(producto_ids, cantidades, precios):
                pid_int, cantidad_num, precio_float = int(pid), round(float(cantidad), 3), float(precio)
                if cantidad_num <= 0 or precio_float < 0 or not all(__import__('math').isfinite(v) for v in (cantidad_num, precio_float)):
                    raise ValueError
                product = Producto.query.get(pid_int)
                if not product or (product.unidad == 'unidad' and cantidad_num % 1):
                    raise ValueError
                lineas.append((pid_int, cantidad_num, precio_float))
            proveedor_id = int(proveedor_id) if proveedor_id else None
        except (TypeError, ValueError):
            flash('Verifica el proveedor, las cantidades y los precios de compra.', 'danger')
            return render_template('compras/form.html', proveedores=proveedores, productos=productos)

        productos_compra = Producto.query.filter(Producto.id.in_([linea[0] for linea in lineas])).with_for_update().all()
        por_id = {p.id: p for p in productos_compra}
        if len(por_id) != len({linea[0] for linea in lineas}):
            flash('Uno o más productos ya no existen. Actualiza la página e inténtalo de nuevo.', 'danger')
            return render_template('compras/form.html', proveedores=proveedores, productos=productos)
        if proveedor_id and not Proveedor.query.filter_by(id=proveedor_id).first():
            flash('El proveedor seleccionado no existe.', 'danger')
            return render_template('compras/form.html', proveedores=proveedores, productos=productos)

        compra = Compra(proveedor_id=proveedor_id, notas=notas)
        total = 0
        for pid, cantidad, precio in lineas:
            producto = por_id[pid]
            stock_anterior = producto.stock
            db.session.add(DetalleCompra(compra=compra, producto_id=pid,
                                         cantidad=cantidad, precio_unitario=precio))
            producto.stock += cantidad
            producto.precio_compra = precio
            db.session.add(MovimientoInventario(
                producto=producto, tipo='compra', cantidad=cantidad,
                stock_anterior=stock_anterior, stock_nuevo=producto.stock,
                motivo='Entrada por compra', compra=compra
            ))
            total += cantidad * precio
        compra.total = round(total, 2)
        try:
            db.session.add(compra)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception('No se pudo registrar la compra')
            flash('No se pudo registrar la compra. Intenta nuevamente.', 'danger')
            return render_template('compras/form.html', proveedores=proveedores, productos=productos)
        flash('Compra registrada y stock actualizado.', 'success')
        return redirect(url_for('compras.index'))
    return render_template('compras/form.html', proveedores=proveedores, productos=productos)

@compras_bp.route('/detalle/<int:id>')
@login_required
def detalle(id):
    compra = Compra.query.get_or_404(id)
    return render_template('compras/detalle.html', compra=compra)


@compras_bp.before_request
def exigir_admin():
    from flask_login import current_user
    from flask import abort
    if current_user.is_authenticated and current_user.role != 'admin':
        abort(403)
