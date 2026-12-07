import os
import uuid
import sqlite3
from flask import Blueprint, render_template, redirect, url_for, request, flash, jsonify, current_app
from werkzeug.utils import secure_filename
from flask_login import login_required
from models.models import Producto, Proveedor, MovimientoInventario, ProductoImagen
from app import db

productos_bp = Blueprint('productos', __name__, url_prefix='/productos')

ALLOWED_EXT = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
CATEGORIAS = ['Bebidas', 'Alimentos', 'Limpieza', 'Otros']


def ensure_producto_schema():
    database_url = current_app.config.get('SQLALCHEMY_DATABASE_URI', '')
    if not database_url.startswith('sqlite:///'):
        return
    path = database_url.replace('sqlite:///', '', 1)
    if not os.path.isabs(path):
        path = os.path.join(current_app.root_path, path)
    conn = None
    try:
        conn = sqlite3.connect(path)
        cursor = conn.cursor()
        cursor.execute("PRAGMA table_info(productos)")
        columns = {row[1]: row for row in cursor.fetchall()}
        if 'categoria' not in columns:
            cursor.execute("ALTER TABLE productos ADD COLUMN categoria VARCHAR(80)")
            conn.commit()
            cursor.execute("PRAGMA table_info(productos)")
            columns = {row[1]: row for row in cursor.fetchall()}
        if 'codigo_barras' in columns and columns['codigo_barras'][3] == 1 and 'unidad' not in columns:
            cursor.execute("PRAGMA foreign_keys=off")
            cursor.execute("BEGIN TRANSACTION")
            cursor.execute("CREATE TABLE productos_new (\n"
                           "\tid INTEGER NOT NULL, \n"
                           "\tcodigo_barras VARCHAR(50), \n"
                           "\tnombre VARCHAR(150) NOT NULL, \n"
                           "\tdescripcion VARCHAR(300), \n"
                           "\tprecio_compra FLOAT NOT NULL, \n"
                           "\tprecio_venta FLOAT NOT NULL, \n"
                           "\tstock NUMERIC(12,3) NOT NULL, \n"
                           "\tstock_minimo NUMERIC(12,3) NOT NULL, \n"
                           "\tunidad VARCHAR(12) NOT NULL DEFAULT 'unidad', \n"
                           "\tproveedor_id INTEGER, \n"
                           "\tcategoria VARCHAR(80), \n"
                           "\tcreado_en DATETIME, \n"
                           "\timage_filename VARCHAR(200), \n"
                           "\tPRIMARY KEY (id), \n"
                           "\tUNIQUE (codigo_barras), \n"
                           "\tFOREIGN KEY(proveedor_id) REFERENCES proveedores (id)\n"
                           ")")
            cursor.execute("INSERT INTO productos_new (id, codigo_barras, nombre, descripcion, precio_compra, precio_venta, stock, stock_minimo, proveedor_id, categoria, creado_en, image_filename) "
                           "SELECT id, codigo_barras, nombre, descripcion, precio_compra, precio_venta, stock, stock_minimo, proveedor_id, categoria, creado_en, image_filename FROM productos")
            cursor.execute("DROP TABLE productos")
            cursor.execute("ALTER TABLE productos_new RENAME TO productos")
            cursor.execute("PRAGMA foreign_keys=on")
            conn.commit()
    except Exception:
        if conn:
            conn.rollback()
    finally:
        if conn:
            conn.close()

def save_image(file_storage):
    raw = file_storage.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        return None
    if raw.startswith(b'\x89PNG\r\n\x1a\n'):
        mime = 'image/png'
    elif raw.startswith(b'\xff\xd8\xff'):
        mime = 'image/jpeg'
    elif raw.startswith((b'GIF87a', b'GIF89a')):
        mime = 'image/gif'
    elif raw[:4] == b'RIFF' and raw[8:12] == b'WEBP':
        mime = 'image/webp'
    else:
        return None
    return raw, mime

@productos_bp.route('/imagen/<int:id>')
@login_required
def imagen(id):
    from flask import Response
    picture = ProductoImagen.query.filter_by(producto_id=id).first_or_404()
    return Response(picture.datos, mimetype=picture.mime,
        headers={'Cache-Control': 'private, max-age=3600', 'X-Content-Type-Options': 'nosniff'})

def image_url(product):
    if product.image_filename == 'db':
        return url_for('productos.imagen', id=product.id)
    if product.image_filename:
        return url_for('static', filename='img/products/' + product.image_filename)
    return None

@productos_bp.route('/')
@login_required
def index():
    ensure_producto_schema()
    q = request.args.get('q', '').strip()
    categoria = request.args.get('categoria', '').strip()
    query = Producto.query
    if q:
        query = query.filter(
            (Producto.nombre.ilike(f'%{q}%')) | (Producto.codigo_barras.ilike(f'%{q}%'))
        )
    if categoria:
        query = query.filter(Producto.categoria == categoria)
    productos = query.order_by(Producto.nombre).all()
    return render_template('productos/index.html', productos=productos, q=q, categoria=categoria, categorias=CATEGORIAS)

@productos_bp.route('/movimientos')
@login_required
def movimientos():
    registros = MovimientoInventario.query.order_by(MovimientoInventario.fecha.desc()).limit(200).all()
    return render_template('productos/movimientos.html', movimientos=registros)

@productos_bp.route('/nuevo', methods=['GET', 'POST'])
@login_required
def nuevo():
    ensure_producto_schema()
    proveedores = Proveedor.query.order_by(Proveedor.nombre).all()
    if request.method == 'POST':
        codigo = request.form.get('codigo_barras', '').strip() or None
        if codigo and Producto.query.filter_by(codigo_barras=codigo).first():
            flash('Ya existe un producto con ese código de barras.', 'danger')
            return render_template('productos/form.html', proveedores=proveedores, categorias=CATEGORIAS)
        try:
            stock_inicial = float(request.form.get('stock', 0))
            precio_compra = float(request.form.get('precio_compra', 0))
            precio_venta = float(request.form.get('precio_venta', 0))
            stock_minimo = float(request.form.get('stock_minimo', 5))
            proveedor_id = int(request.form.get('proveedor_id')) if request.form.get('proveedor_id') else None
            if request.form.get('unidad', 'unidad') == 'unidad' and (stock_inicial % 1 or stock_minimo % 1):
                raise ValueError
            if stock_inicial < 0 or precio_compra < 0 or precio_venta < 0 or stock_minimo < 0:
                raise ValueError
        except (TypeError, ValueError):
            flash('Stock, precios y mínimo deben ser números válidos y no negativos.', 'danger')
            return render_template('productos/form.html', proveedores=proveedores, producto=None, categorias=CATEGORIAS)
        if proveedor_id and not Proveedor.query.filter_by(id=proveedor_id).first():
            flash('El proveedor seleccionado no existe.', 'danger')
            return render_template('productos/form.html', proveedores=proveedores, producto=None, categorias=CATEGORIAS)
        p = Producto(
            codigo_barras=codigo,
            nombre=request.form.get('nombre', '').strip(),
            descripcion=request.form.get('descripcion', '').strip(),
            categoria=request.form.get('categoria') or None,
            precio_compra=precio_compra,
            precio_venta=precio_venta,
            stock=stock_inicial,
            unidad=request.form.get('unidad', 'unidad') if request.form.get('unidad') in {'unidad', 'kg'} else 'unidad',
            stock_minimo=stock_minimo,
            proveedor_id=proveedor_id
        )
        # handle image upload
        img = request.files.get('imagen')
        if img and img.filename:
            saved = save_image(img)
            if saved:
                db.session.add(ProductoImagen(producto=p, datos=saved[0], mime=saved[1],
                    fuente_url=request.form.get('fuente_url', '')[:400] if request.form.get('fuente_url', '').startswith('https://images.openfoodfacts.org/') else None,
                    licencia='CC BY-SA' if request.form.get('fuente_url', '').startswith('https://images.openfoodfacts.org/') else None))
                p.image_filename = 'db'
        db.session.add(p)
        db.session.flush()
        if stock_inicial > 0:
            db.session.add(MovimientoInventario(
                producto=p, tipo='stock_inicial', cantidad=stock_inicial,
                stock_anterior=0, stock_nuevo=stock_inicial,
                motivo='Existencias al crear el producto'
            ))
        db.session.commit()
        flash('Producto creado correctamente.', 'success')
        return redirect(url_for('productos.index'))
    return render_template('productos/form.html', proveedores=proveedores, producto=None, categorias=CATEGORIAS)

@productos_bp.route('/editar/<int:id>', methods=['GET', 'POST'])
@login_required
def editar(id):
    ensure_producto_schema()
    p = Producto.query.get_or_404(id)
    proveedores = Proveedor.query.order_by(Proveedor.nombre).all()
    if request.method == 'POST':
        codigo = request.form.get('codigo_barras', '').strip() or None
        existente = None
        if codigo:
            existente = Producto.query.filter_by(codigo_barras=codigo).first()
        if existente and existente.id != p.id:
            flash('Ya existe otro producto con ese código de barras.', 'danger')
            return render_template('productos/form.html', producto=p, proveedores=proveedores, categorias=CATEGORIAS)
        try:
            stock_nuevo = float(request.form.get('stock', 0))
            precio_compra = float(request.form.get('precio_compra', 0))
            precio_venta = float(request.form.get('precio_venta', 0))
            stock_minimo = float(request.form.get('stock_minimo', 5))
            proveedor_id = int(request.form.get('proveedor_id')) if request.form.get('proveedor_id') else None
            if request.form.get('unidad', 'unidad') == 'unidad' and (stock_nuevo % 1 or stock_minimo % 1):
                raise ValueError
            if stock_nuevo < 0 or precio_compra < 0 or precio_venta < 0 or stock_minimo < 0:
                raise ValueError
        except (TypeError, ValueError):
            flash('Stock, precios y mínimo deben ser números válidos y no negativos.', 'danger')
            return render_template('productos/form.html', producto=p, proveedores=proveedores, categorias=CATEGORIAS)
        if proveedor_id and not Proveedor.query.filter_by(id=proveedor_id).first():
            flash('El proveedor seleccionado no existe.', 'danger')
            return render_template('productos/form.html', producto=p, proveedores=proveedores, categorias=CATEGORIAS)
        stock_anterior = p.stock
        if stock_nuevo != stock_anterior and not request.form.get('motivo_ajuste', '').strip():
            flash('Escribe el motivo para dejar registro del ajuste de inventario.', 'danger')
            return render_template('productos/form.html', producto=p, proveedores=proveedores, categorias=CATEGORIAS)
        p.codigo_barras = codigo
        p.nombre = request.form.get('nombre', '').strip()
        p.descripcion = request.form.get('descripcion', '').strip()
        p.categoria = request.form.get('categoria') or None
        p.precio_compra = precio_compra
        p.precio_venta = precio_venta
        p.stock = stock_nuevo
        p.unidad = request.form.get('unidad', 'unidad') if request.form.get('unidad') in {'unidad', 'kg'} else 'unidad'
        p.stock_minimo = stock_minimo
        p.proveedor_id = proveedor_id
        if stock_nuevo != stock_anterior:
            db.session.add(MovimientoInventario(
                producto=p, tipo='ajuste', cantidad=stock_nuevo - stock_anterior,
                stock_anterior=stock_anterior, stock_nuevo=stock_nuevo,
                motivo=request.form.get('motivo_ajuste', '').strip()
            ))
        # handle image upload/replace
        img = request.files.get('imagen')
        if img and img.filename:
            saved = save_image(img)
            if saved:
                picture = ProductoImagen.query.filter_by(producto_id=p.id).first()
                if picture:
                    picture.datos, picture.mime = saved
                    picture.fuente_url = request.form.get('fuente_url', '')[:400] if request.form.get('fuente_url', '').startswith('https://images.openfoodfacts.org/') else None
                    picture.licencia = 'CC BY-SA' if picture.fuente_url else None
                else:
                    source = request.form.get('fuente_url', '')
                    db.session.add(ProductoImagen(producto=p, datos=saved[0], mime=saved[1],
                        fuente_url=source[:400] if source.startswith('https://images.openfoodfacts.org/') else None,
                        licencia='CC BY-SA' if source.startswith('https://images.openfoodfacts.org/') else None))
                p.image_filename = 'db'
        db.session.commit()
        flash('Producto actualizado.', 'success')
        return redirect(url_for('productos.index'))
    return render_template('productos/form.html', producto=p, proveedores=proveedores, categorias=CATEGORIAS)

@productos_bp.route('/eliminar/<int:id>', methods=['POST'])
@login_required
def eliminar(id):
    p = Producto.query.get_or_404(id)
    if p.detalles_venta or p.detalles_compra or p.movimientos_stock:
        flash('Este producto tiene movimientos históricos y no se puede eliminar. Desactívalo o déjalo con stock cero.', 'warning')
        return redirect(url_for('productos.index'))
    picture = ProductoImagen.query.filter_by(producto_id=p.id).first()
    if picture:
        db.session.delete(picture)
    # delete image file if exists
    if p.image_filename and p.image_filename != 'db':
        try:
            path = os.path.join(current_app.static_folder, 'img', 'products', p.image_filename)
            if os.path.exists(path):
                os.remove(path)
        except Exception:
            pass
    db.session.delete(p)
    db.session.commit()
    flash('Producto eliminado.', 'success')
    return redirect(url_for('productos.index'))

@productos_bp.route('/buscar_codigo')
@login_required
def buscar_codigo():
    codigo = request.args.get('codigo', '').strip()
    p = Producto.query.filter_by(codigo_barras=codigo).first()
    if p:
        return jsonify({'found': True, 'id': p.id, 'nombre': p.nombre,
                        'precio_venta': p.precio_venta, 'precio_compra': p.precio_compra,
                        'stock': p.stock, 'unidad': p.unidad,
                        'image_url': image_url(p),
                        'image_credit': 'Open Food Facts · CC BY-SA' if p.imagen_guardada and p.imagen_guardada.fuente_url else None})
    return jsonify({'found': False})

@productos_bp.route('/buscar_nombre')
@login_required
def buscar_nombre():
    q = request.args.get('q', '').strip()
    if not q:
        return jsonify([])
    resultados = Producto.query.filter(
        Producto.nombre.ilike(f'%{q}%')
    ).order_by(Producto.nombre).limit(12).all()
    return jsonify([{
        'id': p.id,
        'nombre': p.nombre,
        'codigo_barras': p.codigo_barras,
        'precio_venta': p.precio_venta,
        'precio_compra': p.precio_compra,
        'stock': p.stock,
        'unidad': p.unidad,
        'image_url': image_url(p)
    } for p in resultados])


@productos_bp.route('/list_json')
@login_required
def list_json():
    try:
        page = int(request.args.get('page', 1))
    except Exception:
        page = 1
    per = int(request.args.get('per', 32))
    page = max(1, page)
    per = max(1, min(per, 100))
    search = request.args.get('q', '').strip()[:150]
    query = Producto.query
    if search:
        query = query.filter((Producto.nombre.ilike(f'%{search}%')) | (Producto.codigo_barras.ilike(f'%{search}%')))
    total = query.count()
    q = query.order_by(Producto.nombre).offset((page-1)*per).limit(per).all()
    return jsonify({
        'total': total,
        'page': page,
        'per': per,
        'items': [{
            'id': p.id,
            'nombre': p.nombre,
            'codigo_barras': p.codigo_barras,
            'precio_venta': p.precio_venta,
            'stock': p.stock,
            'unidad': p.unidad,
            'image_url': image_url(p)
        } for p in q]
    })


@productos_bp.before_request
def exigir_admin():
    from flask_login import current_user
    from flask import abort
    if current_user.is_authenticated and current_user.role != 'admin' and request.endpoint not in {'productos.buscar_codigo', 'productos.buscar_nombre', 'productos.list_json', 'productos.imagen'}:
        abort(403)
