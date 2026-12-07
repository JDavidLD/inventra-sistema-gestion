from flask import Blueprint, render_template, redirect, url_for, request, flash, jsonify, current_app
from flask_login import login_required
from models.models import Venta, DetalleVenta, Producto, MovimientoInventario, CierreCaja
from app import db
from datetime import datetime
from datetime import timedelta
from zoneinfo import ZoneInfo
import math

ventas_bp = Blueprint('ventas', __name__, url_prefix='/ventas')

@ventas_bp.route('/')
@login_required
def index():
    # Filtrar por fecha (parámetro ?date=YYYY-MM-DD). Por defecto muestra ventas del día actual.
    date_str = request.args.get('date')
    if date_str:
        try:
            selected_date = datetime.strptime(date_str, '%Y-%m-%d').date()
        except Exception:
            selected_date = datetime.now().date()
    else:
        selected_date = datetime.now().date()

    start_dt = datetime.combine(selected_date, datetime.min.time())
    end_dt = start_dt + timedelta(days=1)
    ventas = Venta.query.filter(Venta.fecha >= start_dt, Venta.fecha < end_dt).order_by(Venta.fecha.desc()).all()

    # Estadísticas del mes (para la tarjeta de resumen)
    month_start = datetime(selected_date.year, selected_date.month, 1)
    if selected_date.month == 12:
        month_end = datetime(selected_date.year + 1, 1, 1)
    else:
        month_end = datetime(selected_date.year, selected_date.month + 1, 1)
    month_ventas = Venta.query.filter(Venta.fecha >= month_start, Venta.fecha < month_end).all()
    month_total = sum((v.total or 0) for v in month_ventas)
    month_gan = sum((v.ganancia or 0) for v in month_ventas)

    return render_template('ventas/index.html', ventas=ventas, now=datetime.now(), selected_date=selected_date,
                           month_total=month_total, month_gan=month_gan)

@ventas_bp.route('/nueva', methods=['GET', 'POST'])
@login_required
def nueva():
    productos = Producto.query.order_by(Producto.nombre).all()
    from flask_login import current_user
    if request.method == 'GET' and current_user.role != 'admin':
        return redirect(url_for('ventas.cajero'))
    if request.method == 'POST':
        if CierreCaja.query.filter_by(fecha=datetime.now(ZoneInfo('America/Bogota')).date()).first():
            error = 'La caja ya se cerró hoy. Las ventas se reanudan mañana.'
            if current_user.role == 'cajero' or request.form.get('cajero') == '1':
                return jsonify(ok=False, error=error), 409
            flash(error, 'warning')
            return redirect(url_for('caja.cierres'))
        notas = request.form.get('notas', '').strip()
        metodo_pago = request.form.get('metodo_pago', 'Efectivo').strip() or 'Efectivo'
        producto_ids = request.form.getlist('producto_id[]')
        cantidades = request.form.getlist('cantidad[]')

        es_cajero = current_user.role == 'cajero' or request.form.get('cajero') == '1'

        if not producto_ids or len(producto_ids) != len(cantidades):
            if es_cajero:
                return jsonify(ok=False, error='Agrega productos válidos a la venta.')
            flash('Agrega productos válidos a la venta.', 'danger')
            return render_template('ventas/form.html', productos=productos)
        if metodo_pago not in {'Efectivo', 'Transferencia'}:
            metodo_pago = 'Efectivo'

        # Validate the entire cart first. The browser's submitted prices are
        # intentionally ignored; the database is the source of truth.
        cantidades_por_producto = {}
        try:
            for pid, cantidad in zip(producto_ids, cantidades):
                pid_int, cantidad_int = int(pid), round(float(cantidad), 3)
                if not math.isfinite(cantidad_int) or cantidad_int <= 0 or cantidad_int > 100000:
                    raise ValueError
                cantidades_por_producto[pid_int] = cantidades_por_producto.get(pid_int, 0) + cantidad_int
        except (TypeError, ValueError):
            error = 'Verifica que los productos y cantidades sean válidos y mayores que cero.'
            if es_cajero:
                return jsonify(ok=False, error=error)
            flash(error, 'danger')
            return render_template('ventas/form.html', productos=productos)

        productos_venta = Producto.query.filter(Producto.id.in_(cantidades_por_producto)).with_for_update().all()
        por_id = {p.id: p for p in productos_venta}
        errores = []
        if len(por_id) != len(cantidades_por_producto):
            errores.append('Uno o más productos ya no existen.')
        for pid, cantidad in cantidades_por_producto.items():
            producto = por_id.get(pid)
            if producto and producto.unidad == 'unidad' and cantidad % 1:
                errores.append(f'Cantidad entera requerida para {producto.nombre}.')
            if producto and producto.stock < cantidad:
                errores.append(f'Stock insuficiente para "{producto.nombre}" (disponible: {producto.stock}).')
        if errores:
            error = ' '.join(errores)
            if es_cajero:
                return jsonify(ok=False, error=error)
            flash(error, 'danger')
            return render_template('ventas/form.html', productos=productos)

        venta = Venta(notas=notas, metodo_pago=metodo_pago)
        total = 0
        ganancia_total = 0
        for pid, cantidad in cantidades_por_producto.items():
            producto = por_id[pid]
            precio = float(producto.precio_venta)
            costo = float(producto.precio_compra)
            stock_anterior = producto.stock
            db.session.add(DetalleVenta(venta=venta, producto_id=pid,
                                        cantidad=cantidad, precio_unitario=precio,
                                        precio_compra=costo))
            producto.stock -= cantidad
            db.session.add(MovimientoInventario(
                producto=producto, tipo='venta', cantidad=-cantidad,
                stock_anterior=stock_anterior, stock_nuevo=producto.stock,
                motivo='Salida por venta', venta=venta
            ))
            total += cantidad * precio
            ganancia_total += cantidad * (precio - costo)

        venta.total = round(total, 2)
        venta.ganancia = round(ganancia_total, 2)
        if es_cajero:
            try:
                recibido = float(request.form.get('pago', '0'))
                if not math.isfinite(recibido) or recibido < venta.total:
                    db.session.rollback()
                    return jsonify(ok=False, error='El valor recibido no puede ser menor que el total de la venta.')
            except (TypeError, ValueError):
                db.session.rollback()
                return jsonify(ok=False, error='Ingresa un valor de pago válido.')
        try:
            db.session.add(venta)
            db.session.commit()
        except Exception:
            db.session.rollback()
            current_app.logger.exception('No se pudo registrar la venta')
            if es_cajero:
                return jsonify(ok=False, error='No se pudo registrar la venta. Intenta nuevamente.')
            flash('No se pudo registrar la venta. Intenta nuevamente.', 'danger')
            return render_template('ventas/form.html', productos=productos)
        if es_cajero:
            return jsonify(ok=True, venta_id=venta.id, total=venta.total,
                           vuelto=round(recibido - venta.total, 2))
        flash('Venta registrada correctamente.', 'success')
        return redirect(url_for('ventas.index'))
    return render_template('ventas/form.html', productos=productos)

@ventas_bp.route('/detalle/<int:id>')
@login_required
def detalle(id):
    venta = Venta.query.get_or_404(id)
    return render_template('ventas/detalle.html', venta=venta)

@ventas_bp.route('/cajero')
@login_required
def cajero():
    productos = Producto.query.filter(Producto.stock > 0).order_by(Producto.nombre).all()
    cerrada = CierreCaja.query.filter_by(fecha=datetime.now(ZoneInfo('America/Bogota')).date()).first() is not None
    return render_template('ventas/cajero.html', productos=productos, cerrada=cerrada)


@ventas_bp.before_request
def restringir_ventas():
    from flask_login import current_user
    from flask import abort
    if current_user.is_authenticated and current_user.role != 'admin' and request.endpoint not in {'ventas.cajero', 'ventas.nueva'}:
        abort(403)
