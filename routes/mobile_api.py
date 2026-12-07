"""Small JSON endpoints used by the native Inventra app.

Every mutation validates the complete request before changing inventory.
"""
import json
import math
import uuid
from datetime import datetime, timedelta
from math import ceil
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app import db
from models.models import (CierreCaja, Compra, DetalleCompra, DetalleVenta, MovimientoInventario,
                           Producto, Proveedor, Venta)

mobile_bp = Blueprint('mobile', __name__, url_prefix='/api/mobile')


class MobileSaleRequest(db.Model):
    __tablename__ = 'mobile_sale_requests'
    token = db.Column(db.String(36), primary_key=True)
    venta_id = db.Column(db.Integer, db.ForeignKey('ventas.id'), nullable=False)
    recibido = db.Column(db.Float, nullable=False)
    creado_en = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


class MobilePurchaseRequest(db.Model):
    __tablename__ = 'mobile_purchase_requests'
    token = db.Column(db.String(36), primary_key=True)
    compra_id = db.Column(db.Integer, db.ForeignKey('compras.id'), nullable=False)
    creado_en = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)


@mobile_bp.post('/venta')
@login_required
def venta():
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get('items'), list) or not 1 <= len(data['items']) <= 100:
        return jsonify(ok=False, error='Agrega productos a la venta.'), 400
    try:
        token = str(uuid.UUID(str(data.get('request_id') or '')))
    except ValueError:
        return jsonify(ok=False, error='Identificador de venta inv�lido.'), 400
    previous = MobileSaleRequest.query.get(token)
    if previous:
        saved = Venta.query.get(previous.venta_id)
        return jsonify(ok=True, venta_id=saved.id, total=saved.total,
                       vuelto=round(previous.recibido - saved.total, 2), repetida=True)
    if CierreCaja.query.filter_by(fecha=datetime.now(ZoneInfo('America/Bogota')).date()).first():
        return jsonify(ok=False, error='La caja ya se cerr� hoy.'), 409
    payment_method = str(data.get('metodo_pago') or '')
    if payment_method not in {'Efectivo', 'Transferencia'}:
        return jsonify(ok=False, error='M�todo de pago inv�lido.'), 400
    try:
        received = finite_number(data.get('pago'), 'Pago recibido')
        quantities = {}
        for item in data['items']:
            pid = int(item['producto_id'])
            quantity = finite_number(item['cantidad'], 'Cantidad', minimum=.001, maximum=100_000)
            quantities[pid] = quantities.get(pid, 0) + quantity
    except (TypeError, KeyError, ValueError, OverflowError) as exc:
        return jsonify(ok=False, error=str(exc)), 400
    products = Producto.query.filter(Producto.id.in_(quantities)).with_for_update().all()
    by_id = {p.id: p for p in products}
    if len(by_id) != len(quantities):
        return jsonify(ok=False, error='Un producto ya no existe.'), 409
    for pid, quantity in quantities.items():
        p = by_id[pid]
        if p.unidad == 'unidad' and quantity % 1:
            return jsonify(ok=False, error=f'{p.nombre}: cantidad entera requerida.'), 400
        if float(p.stock) < quantity:
            return jsonify(ok=False, error=f'{p.nombre}: stock insuficiente.'), 409
    total = round(sum(quantities[pid] * float(p.precio_venta) for pid, p in by_id.items()), 2)
    if received < total:
        return jsonify(ok=False, error='El pago recibido no alcanza para la venta.'), 400
    sale = Venta(metodo_pago=payment_method, total=total,
                 ganancia=round(sum(quantities[pid] * (float(p.precio_venta) - float(p.precio_compra))
                                   for pid, p in by_id.items()), 2))
    try:
        db.session.add(sale)
        db.session.flush()
        for pid, quantity in quantities.items():
            p = by_id[pid]
            before = float(p.stock)
            p.stock = before - quantity
            db.session.add(DetalleVenta(venta_id=sale.id, producto_id=pid, cantidad=quantity,
                precio_unitario=float(p.precio_venta), precio_compra=float(p.precio_compra)))
            db.session.add(MovimientoInventario(producto_id=pid, tipo='venta', cantidad=-quantity,
                stock_anterior=before, stock_nuevo=float(p.stock), motivo='Venta m�vil', venta_id=sale.id))
        db.session.add(MobileSaleRequest(token=token, venta_id=sale.id, recibido=received))
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        previous = MobileSaleRequest.query.get(token)
        if previous:
            saved = Venta.query.get(previous.venta_id)
            return jsonify(ok=True, venta_id=saved.id, total=saved.total,
                           vuelto=round(previous.recibido - saved.total, 2), repetida=True)
        return jsonify(ok=False, error='La venta no pudo registrarse. Int�ntalo de nuevo.'), 409
    except Exception:
        db.session.rollback()
        return jsonify(ok=False, error='No se guard� la venta. Int�ntalo de nuevo.'), 500
    return jsonify(ok=True, venta_id=sale.id, total=sale.total,
                   vuelto=round(received - sale.total, 2))


def admin_required():
    if current_user.role != 'admin':
        return jsonify(ok=False, error='Solo el administrador puede hacer este cambio.'), 403
    return None


def finite_number(value, name, *, minimum=0, maximum=1_000_000_000):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(f'{name} debe ser un n�mero v�lido.')
    if not math.isfinite(number) or not minimum <= number <= maximum:
        raise ValueError(f'{name} est� fuera del rango permitido.')
    return number


@mobile_bp.get('/producto/<int:product_id>')
@login_required
def producto(product_id):
    p = Producto.query.get_or_404(product_id)
    return jsonify(id=p.id, nombre=p.nombre, codigo_barras=p.codigo_barras,
                   categoria=p.categoria or 'Otros', unidad=p.unidad,
                   precio_compra=p.precio_compra, precio_venta=p.precio_venta,
                   stock=float(p.stock), stock_minimo=float(p.stock_minimo),
                   proveedor_id=p.proveedor_id)


@mobile_bp.post('/producto/<int:product_id>')
@login_required
def editar_producto(product_id):
    denied = admin_required()
    if denied:
        return denied
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify(ok=False, error='Datos del producto inv�lidos.'), 400
    name = str(data.get('nombre') or '').strip()[:150]
    code = str(data.get('codigo_barras') or '').strip()[:50] or None
    reason = str(data.get('motivo_ajuste') or '').strip()[:300]
    category = str(data.get('categoria') or 'Otros').strip()[:80]
    if not name:
        return jsonify(ok=False, error='El nombre es obligatorio.'), 400
    try:
        cost = finite_number(data.get('precio_compra'), 'Precio de compra')
        price = finite_number(data.get('precio_venta'), 'Precio de venta')
        stock = finite_number(data.get('stock'), 'Stock')
        minimum = finite_number(data.get('stock_minimo'), 'Stock m�nimo')
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    p = Producto.query.filter_by(id=product_id).with_for_update().first_or_404()
    if p.unidad == 'unidad' and (stock % 1 or minimum % 1):
        return jsonify(ok=False, error='Las cantidades en unidades deben ser enteras.'), 400
    if code and Producto.query.filter(Producto.codigo_barras == code, Producto.id != product_id).first():
        return jsonify(ok=False, error='Ese c�digo ya pertenece a otro producto.'), 409
    previous = float(p.stock)
    if stock != previous and not reason:
        return jsonify(ok=False, error='Escribe el motivo para ajustar el stock.'), 400
    p.nombre, p.codigo_barras, p.categoria = name, code, category
    p.precio_compra, p.precio_venta = cost, price
    p.stock, p.stock_minimo = stock, minimum
    if stock != previous:
        db.session.add(MovimientoInventario(producto=p, tipo='ajuste',
            cantidad=stock - previous, stock_anterior=previous, stock_nuevo=stock,
            motivo=reason))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        return jsonify(ok=False, error='El c�digo de barras ya est� registrado.'), 409
    return jsonify(ok=True, id=p.id, stock=float(p.stock))


@mobile_bp.get('/reposicion')
@login_required
def reposicion():
    denied = admin_required()
    if denied:
        return denied
    since = datetime.now() - timedelta(days=30)
    sold = dict(db.session.query(DetalleVenta.producto_id, func.sum(DetalleVenta.cantidad))
        .join(Venta, DetalleVenta.venta_id == Venta.id)
        .filter(Venta.fecha >= since).group_by(DetalleVenta.producto_id).all())
    rows = []
    for p in Producto.query.order_by(Producto.nombre).all():
        stock, minimum = float(p.stock or 0), float(p.stock_minimo or 0)
        sales = float(sold.get(p.id) or 0)
        demand = sales / 30
        days = stock / demand if demand else None
        if stock > 0 and stock > max(minimum, demand * 7):
            continue
        amount = max(0, max(minimum, demand * 14) - stock)
        if stock == 0:
            amount = max(amount, 1 if p.unidad == 'unidad' else .001)
        amount = int(ceil(amount)) if p.unidad == 'unidad' else round(ceil(amount * 1000) / 1000, 3)
        rows.append(dict(id=p.id, nombre=p.nombre, stock=stock, vendidos_30d=sales,
                         dias_restantes=round(days, 1) if days is not None else None,
                         sugerido=amount, unidad=p.unidad, proveedor=p.proveedor.nombre if p.proveedor else 'Sin proveedor',
                         prioridad=0 if stock <= 0 else (1 if days is not None and days <= 3 else 2)))
    rows.sort(key=lambda r: (r['prioridad'], r['dias_restantes'] if r['dias_restantes'] is not None else 9999, -r['vendidos_30d']))
    return jsonify(items=rows, total=len(rows))


@mobile_bp.get('/proveedores')
@login_required
def proveedores():
    denied = admin_required()
    if denied:
        return denied
    return jsonify(items=[dict(id=p.id, nombre=p.nombre) for p in Proveedor.query.order_by(Proveedor.nombre).all()])


@mobile_bp.post('/compras/factura')
@login_required
def compra_factura():
    denied = admin_required()
    if denied:
        return denied
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get('items'), list) or not 1 <= len(data['items']) <= 100:
        return jsonify(ok=False, error='Revisa los renglones de la factura (m�ximo 100).'), 400
    try:
        token = str(uuid.UUID(str(data.get('request_id') or '')))
    except ValueError:
        return jsonify(ok=False, error='Identificador de compra inv�lido.'), 400
    previous = MobilePurchaseRequest.query.get(token)
    if previous:
        saved = Compra.query.get(previous.compra_id)
        return jsonify(ok=True, compra_id=saved.id, total=saved.total, productos=len(saved.detalles), repetida=True)
    supplier_id = data.get('proveedor_id')
    if supplier_id is not None:
        try:
            supplier_id = int(supplier_id)
        except (TypeError, ValueError):
            return jsonify(ok=False, error='Proveedor inv�lido.'), 400
        if not Proveedor.query.get(supplier_id):
            return jsonify(ok=False, error='El proveedor no existe.'), 400
    normalized = []
    seen_ids, seen_codes = set(), set()
    try:
        for item in data['items']:
            if not isinstance(item, dict):
                raise ValueError('Revisa los renglones de la factura.')
            pid = item.get('producto_id')
            pid = int(pid) if pid not in (None, '') else None
            name = str(item.get('nombre') or '').strip()[:150]
            code = str(item.get('codigo_barras') or '').strip()[:50] or None
            quantity = finite_number(item.get('cantidad'), 'Cantidad', minimum=.001, maximum=100_000)
            cost = finite_number(item.get('precio_compra'), 'Costo')
            price = finite_number(item.get('precio_venta'), 'Precio de venta') if pid is None else None
            if pid is not None:
                if pid in seen_ids:
                    raise ValueError('Un producto aparece dos veces; agrupa su cantidad.')
                seen_ids.add(pid)
            else:
                if not name:
                    raise ValueError('Escribe el nombre de cada producto nuevo.')
                if not code:
                    raise ValueError('Los productos nuevos requieren un c�digo para evitar duplicados.')
                if code in seen_codes:
                    raise ValueError('Hay c�digos repetidos en la factura.')
                seen_codes.add(code)
            normalized.append((pid, name, code, quantity, cost, price))
    except (TypeError, ValueError, OverflowError) as exc:
        return jsonify(ok=False, error=str(exc)), 400

    existing = Producto.query.filter(Producto.id.in_(seen_ids)).with_for_update().all() if seen_ids else []
    by_id = {p.id: p for p in existing}
    if len(by_id) != len(seen_ids):
        return jsonify(ok=False, error='Hay productos que ya no existen.'), 409
    if seen_codes and Producto.query.filter(Producto.codigo_barras.in_(seen_codes)).first():
        return jsonify(ok=False, error='Un c�digo nuevo ya est� registrado.'), 409
    for pid, _, _, quantity, _, _ in normalized:
        if pid is not None and by_id[pid].unidad == 'unidad' and quantity % 1:
            return jsonify(ok=False, error='Las cantidades por unidad deben ser enteras.'), 400
        if pid is None and quantity % 1:
            return jsonify(ok=False, error='Los productos nuevos se crean en unidades enteras.'), 400

    compra = Compra(proveedor_id=supplier_id, notas='Factura revisada en Inventra Android')
    total = 0
    try:
        db.session.add(compra)
        db.session.flush()
        for pid, name, code, quantity, cost, price in normalized:
            if pid is None:
                p = Producto(nombre=name, codigo_barras=code, categoria='Otros',
                    precio_compra=cost, precio_venta=price, stock=0, stock_minimo=5,
                    proveedor_id=supplier_id)
                db.session.add(p)
                db.session.flush()
            else:
                p = by_id[pid]
            previous = float(p.stock)
            p.stock = previous + quantity
            p.precio_compra = cost
            db.session.add(DetalleCompra(compra=compra, producto_id=p.id,
                cantidad=quantity, precio_unitario=cost))
            db.session.add(MovimientoInventario(producto_id=p.id, tipo='compra', cantidad=quantity,
                stock_anterior=previous, stock_nuevo=float(p.stock),
                motivo='Factura revisada en app', compra=compra))
            total += quantity * cost
        compra.total = round(total, 2)
        db.session.add(MobilePurchaseRequest(token=token, compra_id=compra.id))
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        previous = MobilePurchaseRequest.query.get(token)
        if previous:
            saved = Compra.query.get(previous.compra_id)
            return jsonify(ok=True, compra_id=saved.id, total=saved.total, productos=len(saved.detalles), repetida=True)
        return jsonify(ok=False, error='El c�digo de un producto ya existe. Revisa la factura.'), 409
    except Exception:
        db.session.rollback()
        return jsonify(ok=False, error='No se guard� la compra. Revisa c�digos y datos e int�ntalo otra vez.'), 409
    return jsonify(ok=True, compra_id=compra.id, total=compra.total, productos=len(normalized))


@mobile_bp.get('/catalogo/<code>')
@login_required
def catalogo(code):
    if not code.isdigit() or len(code) not in range(8, 15):
        return jsonify(found=False, error='C�digo de barras inv�lido.'), 400
    url = f'https://world.openfoodfacts.org/api/v2/product/{code}.json?fields=product_name,brands,quantity,image_front_url,image_url'
    try:
        req = Request(url, headers={'User-Agent': 'Inventra/0.6 (mobile inventory; product lookup)'})
        with urlopen(req, timeout=5) as response:
            result = json.load(response)
        p = result.get('product') or {}
        if result.get('status') != 1 or not p.get('product_name'):
            return jsonify(found=False)
        photo = p.get('image_front_url') or p.get('image_url') or ''
        if not photo.startswith('https://images.openfoodfacts.org/'):
            photo = ''
        return jsonify(found=True, nombre=p['product_name'][:150], marca=(p.get('brands') or '')[:80],
                       cantidad=(p.get('quantity') or '')[:60], image_url=photo,
                       source='Open Food Facts', image_credit='Open Food Facts � CC BY-SA')
    except (OSError, ValueError, KeyError):
        return jsonify(found=False)

