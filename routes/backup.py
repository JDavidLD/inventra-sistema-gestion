import csv
import io
import zipfile
from datetime import datetime
from flask import Blueprint, abort, send_file
from flask_login import current_user, login_required
from models.models import (Producto, Proveedor, Compra, DetalleCompra, Venta,
    DetalleVenta, MovimientoInventario, CierreCaja, ProductoImagen)

backup_bp = Blueprint('backup', __name__, url_prefix='/admin')

def add_csv(z, name, rows, fields):
    stream = io.StringIO()
    writer = csv.writer(stream)
    writer.writerow(fields)
    for obj in rows:
        writer.writerow([getattr(obj, field, '') for field in fields])
    z.writestr(name + '.csv', stream.getvalue().encode('utf-8-sig'))

@backup_bp.route('/respaldo')
@login_required
def respaldo():
    if current_user.role != 'admin':
        abort(403)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as z:
        add_csv(z, 'productos', Producto.query.all(),
            ['id', 'codigo_barras', 'nombre', 'descripcion', 'categoria',
             'precio_compra', 'precio_venta', 'stock', 'stock_minimo', 'unidad', 'proveedor_id'])
        add_csv(z, 'proveedores', Proveedor.query.all(),
            ['id', 'nombre', 'telefono', 'email', 'direccion'])
        add_csv(z, 'compras', Compra.query.all(),
            ['id', 'proveedor_id', 'fecha', 'total', 'notas'])
        add_csv(z, 'detalles_compra', DetalleCompra.query.all(),
            ['id', 'compra_id', 'producto_id', 'cantidad', 'precio_unitario'])
        add_csv(z, 'ventas', Venta.query.all(),
            ['id', 'fecha', 'total', 'ganancia', 'metodo_pago', 'notas'])
        add_csv(z, 'detalles_venta', DetalleVenta.query.all(),
            ['id', 'venta_id', 'producto_id', 'cantidad', 'precio_unitario', 'precio_compra'])
        add_csv(z, 'movimientos', MovimientoInventario.query.all(),
            ['id', 'producto_id', 'tipo', 'cantidad', 'stock_anterior', 'stock_nuevo',
             'motivo', 'fecha', 'compra_id', 'venta_id'])
        add_csv(z, 'cierres', CierreCaja.query.all(),
            ['id', 'fecha', 'efectivo_sistema', 'transferencias_sistema',
             'efectivo_declarado', 'diferencia', 'usuario_id', 'creado_en'])
        for picture in ProductoImagen.query.all():
            suffix = {'image/png': 'png', 'image/jpeg': 'jpg',
                      'image/webp': 'webp', 'image/gif': 'gif'}.get(picture.mime)
            if suffix:
                z.writestr(f'imagenes/producto_{picture.producto_id}.{suffix}', picture.datos)
        z.writestr('LEEME.txt', 'Respaldo de Inventra. Guarda este ZIP en un lugar privado. No incluye contraseñas.\n')
    buffer.seek(0)
    return send_file(buffer, as_attachment=True,
        download_name='inventra-respaldo-' + datetime.now().strftime('%Y%m%d') + '.zip',
        mimetype='application/zip')
