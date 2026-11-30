from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import math
from flask import Blueprint, flash, redirect, render_template, request, url_for, abort
from flask_login import current_user, login_required
from sqlalchemy import func
from app import db
from models.models import Venta, CierreCaja

caja_bp = Blueprint('caja', __name__, url_prefix='/caja')

@caja_bp.route('/cierres', methods=['GET', 'POST'])
@login_required
def cierres():
    local = datetime.now(ZoneInfo('America/Bogota'))
    fecha = local.date()
    inicio = datetime.combine(fecha, datetime.min.time(), ZoneInfo('America/Bogota')).astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
    fin = datetime.combine(fecha + timedelta(days=1), datetime.min.time(), ZoneInfo('America/Bogota')).astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
    def total(method):
        return float(db.session.query(func.coalesce(func.sum(Venta.total), 0)).filter(
            Venta.fecha >= inicio, Venta.fecha < fin, Venta.metodo_pago == method).scalar())
    efectivo = total('Efectivo')
    transferencias = total('Transferencia')
    cierre = CierreCaja.query.filter_by(fecha=fecha).first()
    if request.method == 'POST':
        if cierre:
            flash('El cierre de hoy ya está registrado.', 'warning')
            return redirect(url_for('caja.cierres'))
        try:
            declarado = float(request.form.get('efectivo_declarado', ''))
            if not math.isfinite(declarado) or declarado < 0:
                raise ValueError
        except ValueError:
            flash('Ingresa un efectivo contado válido.', 'danger')
            return redirect(url_for('caja.cierres'))
        nuevo = CierreCaja(fecha=fecha, efectivo_sistema=efectivo,
            transferencias_sistema=transferencias, efectivo_declarado=declarado,
            diferencia=round(declarado - efectivo, 2), usuario_id=current_user.id)
        try:
            db.session.add(nuevo)
            db.session.commit()
            flash('Cierre diario guardado.', 'success')
        except Exception:
            db.session.rollback()
            flash('No se pudo guardar el cierre.', 'danger')
        return redirect(url_for('caja.cierres'))
    historial = CierreCaja.query.order_by(CierreCaja.fecha.desc()).limit(30).all() if current_user.role == 'admin' else []
    return render_template('caja/cierres.html', efectivo=efectivo,
        transferencias=transferencias, cierre=cierre, historial=historial)


@caja_bp.route('/api/resumen')
@login_required
def mobile_resumen():
    from flask import jsonify
    local = datetime.now(ZoneInfo('America/Bogota'))
    fecha = local.date()
    inicio = datetime.combine(fecha, datetime.min.time(), ZoneInfo('America/Bogota')).astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
    fin = datetime.combine(fecha + timedelta(days=1), datetime.min.time(), ZoneInfo('America/Bogota')).astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
    def total(metodo):
        return float(db.session.query(func.coalesce(func.sum(Venta.total), 0)).filter(
            Venta.fecha >= inicio, Venta.fecha < fin, Venta.metodo_pago == metodo).scalar())
    cierre = CierreCaja.query.filter_by(fecha=fecha).first()
    return jsonify({'fecha': fecha.isoformat(), 'efectivo': total('Efectivo'),
        'transferencias': total('Transferencia'), 'cerrado': cierre is not None,
        'diferencia': cierre.diferencia if cierre else None})


@caja_bp.route('/api/cerrar', methods=['POST'])
@login_required
def mobile_cerrar():
    from flask import jsonify
    fecha = datetime.now(ZoneInfo('America/Bogota')).date()
    if CierreCaja.query.filter_by(fecha=fecha).first():
        return jsonify({'ok': False, 'error': 'El cierre de hoy ya está registrado.'}), 409
    try:
        declarado = float(request.form.get('efectivo_declarado', ''))
        if not math.isfinite(declarado) or declarado < 0:
            raise ValueError
    except ValueError:
        return jsonify({'ok': False, 'error': 'Ingresa un efectivo contado válido.'}), 400
    inicio = datetime.combine(fecha, datetime.min.time(), ZoneInfo('America/Bogota')).astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
    fin = datetime.combine(fecha + timedelta(days=1), datetime.min.time(), ZoneInfo('America/Bogota')).astimezone(ZoneInfo('UTC')).replace(tzinfo=None)
    def total(metodo):
        return float(db.session.query(func.coalesce(func.sum(Venta.total), 0)).filter(
            Venta.fecha >= inicio, Venta.fecha < fin, Venta.metodo_pago == metodo).scalar())
    efectivo = total('Efectivo')
    nuevo = CierreCaja(fecha=fecha, efectivo_sistema=efectivo,
        transferencias_sistema=total('Transferencia'), efectivo_declarado=declarado,
        diferencia=round(declarado - efectivo, 2), usuario_id=current_user.id)
    try:
        db.session.add(nuevo)
        db.session.commit()
    except Exception:
        db.session.rollback()
        return jsonify({'ok': False, 'error': 'No se pudo guardar. Comprueba si ya se registró el cierre.'}), 409
    return jsonify({'ok': True, 'diferencia': nuevo.diferencia})
