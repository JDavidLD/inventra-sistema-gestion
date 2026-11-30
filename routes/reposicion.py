from datetime import datetime, timedelta
from math import ceil
from flask import Blueprint, render_template
from flask_login import login_required
from sqlalchemy import func
from app import db
from models.models import Producto, DetalleVenta, Venta

reposicion_bp = Blueprint('reposicion', __name__, url_prefix='/reposicion')

@reposicion_bp.route('/')
@login_required
def index():
    desde = datetime.now() - timedelta(days=30)
    vendidos = dict(db.session.query(DetalleVenta.producto_id, func.sum(DetalleVenta.cantidad))
        .join(Venta, DetalleVenta.venta_id == Venta.id)
        .filter(Venta.fecha >= desde)
        .group_by(DetalleVenta.producto_id).all())
    filas = []
    for producto in Producto.query.order_by(Producto.nombre).all():
        stock = float(producto.stock or 0)
        minimo = float(producto.stock_minimo or 0)
        ventas = float(vendidos.get(producto.id) or 0)
        demanda_diaria = ventas / 30
        dias = stock / demanda_diaria if demanda_diaria else None
        # Siete días para volver a comprar y siete días adicionales de reserva.
        punto_pedido = max(minimo, demanda_diaria * 7)
        if stock > 0 and stock > punto_pedido:
            continue
        objetivo = max(minimo, demanda_diaria * 14)
        cantidad = max(0, objetivo - stock)
        if stock == 0:
            cantidad = max(cantidad, 1 if producto.unidad == 'unidad' else .001)
        if producto.unidad == 'unidad':
            cantidad = int(ceil(cantidad))
        else:
            cantidad = round(ceil(cantidad * 1000) / 1000, 3)
        filas.append({'producto': producto, 'stock': stock, 'ventas': ventas,
            'dias': dias, 'cantidad': cantidad, 'agotado': stock <= 0,
            'prioridad': 0 if stock <= 0 else (1 if dias is not None and dias <= 3 else 2)})
    filas.sort(key=lambda fila: (fila['prioridad'], fila['dias'] if fila['dias'] is not None else 9999, -fila['ventas']))
    return render_template('reposicion/index.html', filas=filas,
        agotados=sum(fila['agotado'] for fila in filas),
        urgentes=sum(fila['prioridad'] == 1 for fila in filas))
