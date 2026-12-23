from decimal import Decimal

import pytest
from sqlalchemy import event

from app.models.movimiento_dinero import MovimientoDinero
from app.models.pago import ComprobantePago, Pago
from app.models.tarea import Tarea
from app.services.pago_service import listar_pagos_visibles


@pytest.mark.parametrize("rol,cantidad", [("gerente", 4), ("ana", 2)])
def test_pagos_con_recibos_y_comprobantes_sin_consultas_por_fila(db, mundo, cuentas, rol, cantidad):
    usuario = getattr(mundo, rol)
    assert usuario.rol.codigo
    for cliente in (mundo.cliente_ana, mundo.cliente_beto):
        for indice in range(2):
            tarea = Tarea(
                titulo=f"Tramite {indice}", cliente_id=cliente.id,
                usuario_asignado_id=cliente.usuario_responsable_id,
                asignado_por_id=mundo.gerente.id,
            )
            db.add(tarea)
            db.flush()
            pago = Pago(tarea_id=tarea.id, monto=Decimal("10.00"), estado="pendiente")
            db.add(pago)
            db.flush()
            for monto, anulado in (("5.00", False), ("3.00", False), ("100.00", True)):
                db.add(MovimientoDinero(
                    pago_id=pago.id, cuenta_id=cuentas.caja.id, tipo="ingreso", concepto="cobro",
                    monto=Decimal(monto), responsable_id=cliente.usuario_responsable_id,
                    registrado_por_id=mundo.gerente.id, anulado=anulado,
                ))
            for numero in (1, 2):
                db.add(ComprobantePago(
                    pago_id=pago.id, archivo_url=f"/uploads/comprobantes/{numero}.pdf",
                    subido_por_id=cliente.usuario_responsable_id,
                ))
    db.commit()
    # Recargar el usuario antes de vaciar la sesión, fuera del conteo de consultas.
    assert usuario.rol.codigo
    usuario_id = usuario.id
    db.expunge_all()
    consultas = []
    def contar(*args):
        consultas.append(args[2])
    event.listen(db.bind, "before_cursor_execute", contar)
    try:
        pagos = listar_pagos_visibles(db, usuario)
        assert len(pagos) == cantidad
        assert all(p.total_recibido == Decimal("8.00") for p in pagos)
        assert all(len(p.recibos) == 2 and len(p.comprobantes) == 2 for p in pagos)
        assert all(r.cuenta_nombre == "Caja" and r.responsable_nombre for p in pagos for r in p.recibos)
        if rol == "ana":
            assert all(p.usuario_asignado_id == usuario_id for p in pagos)
        assert len(consultas) == 3
    finally:
        event.remove(db.bind, "before_cursor_execute", contar)
