"""Una empresa inventada, para aprender a usar la app sin datos de clientes."""
from .modelo import agregar_socio, nuevo


def empresa_ejemplo() -> dict:
    exp = nuevo()
    exp.update(ejemplo=True, situacion="primera", notificada="no")
    exp["empresa"].update(ruc="20999999906", razon_social="EMPRESA DE EJEMPLO S.A.C.", tipo="SAC", fecha_inscripcion="2019-05-10",
                          celular="900000001", correo="empresa@ejemplo.pe", capital=10000.0)
    exp["capitales"] = [{"valor": 10000.0, "doc": "Escritura pública"}]
    exp["ingresos_2024"]["fv710"] = {"461": 90000.0, "473": 0.0, "475": 3000.0, "476": 0.0, "477": 0.0}
    exp["ingresos_2024"]["reporte"] = {"mensual": 91500.0}
    exp["representante"].update(num_doc="70000001", nombres="ANA INVENTADA PRUEBA", nacimiento="1985-03-12", relacion="05", telefono="900000002",
                                correo="ana@ejemplo.pe", domicilio="Av. Inventada 123, Miraflores, Lima, Lima")
    comun = {"fecha_cierta": "2019-04-30", "fecha_formato": "2026-12-10", "relacion": "30"}
    ana = agregar_socio(exp)
    ana.update(es_rep=True, acciones=9500.0, estado_civil="02", conyuge="LUIS EJEMPLO MUESTRA", doc_conyuge="70000002", regimen="01", **comun)
    luis = agregar_socio(exp)
    luis.update(num_doc="70000002", nombres="LUIS EJEMPLO MUESTRA", nacimiento="1982-07-01", telefono="900000003", correo="luis@ejemplo.pe",
                domicilio="Av. Inventada 123, Miraflores, Lima, Lima", acciones=500.0, estado_civil="02", conyuge="ANA INVENTADA PRUEBA",
                doc_conyuge="70000001", regimen="01", **comun)
    luis["tipo_acciones"] = "COMUNES"  # para que se vea una alerta
    return exp
