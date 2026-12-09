from datetime import datetime, timedelta
from collections import defaultdict

from django.db.models import Q

from .models import BloqueoAgenda, Cita, Ciudadano


def bloqueado(fecha, sede=None, funcionario=None):
    bloqueos = BloqueoAgenda.objects.filter(desde__lte=fecha, hasta__gte=fecha)
    ambito = Q(sede__isnull=True, funcionario__isnull=True)
    if sede:
        ambito |= Q(sede=sede, funcionario__isnull=True)
    if funcionario:
        ambito |= Q(funcionario=funcionario, sede__isnull=True)
        if sede:
            ambito |= Q(funcionario=funcionario, sede=sede)
    return bloqueos.filter(ambito).exists()


def cupo_diario(sede, fecha):
    return not sede.limite_diario or Cita.objects.filter(
        turno_social__sede=sede, fecha=fecha,
    ).exclude(estado__in=('Cancelada', 'Reprogramada')).count() < sede.limite_diario


def ocupacion_turno(tramite, sede, fecha, hora):
    if tramite.servicio_procuraduria == 'psicologia':
        inicio=datetime.combine(fecha,hora)
        fin=inicio+timedelta(hours=1)
        citas=Cita.objects.filter(tramite=tramite,turno_social__sede=sede,fecha=fecha).exclude(estado__in=('Cancelada','Reprogramada'))
        return sum(datetime.combine(fecha,c.hora)<fin and datetime.combine(fecha,c.hora)+timedelta(hours=1)>inicio for c in citas)
    citas=Cita.objects.filter(turno_social__sede=sede,fecha=fecha,hora=hora).exclude(estado__in=('Cancelada','Reprogramada'))
    if tramite.servicio_estancia:
        citas=citas.exclude(tramite__servicio_estancia='')
    else:
        citas=citas.filter(tramite=tramite)
    return citas.count()


def personal_juridico(incluir_inactivos=False):
    usuarios = Ciudadano.objects.all() if incluir_inactivos else Ciudadano.objects.filter(is_active=True, is_staff=True)
    from .models import AsignacionFuncionario
    registros=AsignacionFuncionario.objects.all()
    if not incluir_inactivos:
        registros=registros.filter(activa=True)
    asignados=registros.filter(
        Q(tramite__es_adulto_mayor=True)|Q(area__tramite__es_adulto_mayor=True)).values('usuario_id')
    return usuarios.filter(
        Q(pk__in=asignados) |
        Q(user_permissions__content_type__app_label='ciudadanos', user_permissions__codename='atender_adulto_mayor')
        | Q(groups__permissions__content_type__app_label='ciudadanos', groups__permissions__codename='atender_adulto_mayor')
    ).filter(Q(asignaciones_operativas__isnull=True)|Q(pk__in=asignados)).distinct().order_by('curp')


def solicitudes_sin_asignar(desde, hasta):
    return Cita.objects.filter(tramite__es_adulto_mayor=True, funcionario__isnull=True,
        fecha__range=(desde, hasta)).exclude(estado__in=('Cancelada', 'Reprogramada'))


def admite_solicitud_sin_asignar(fecha, hora, sede):
    """Un solo cupo provisional mientras no se hayan configurado cuentas jurídicas."""
    if personal_juridico(incluir_inactivos=True).exists() or fecha.weekday() >= 5 or bloqueado(fecha, sede):
        return False
    inicio = datetime.combine(fecha, hora)
    fin = inicio + timedelta(minutes=50)
    return not any(datetime.combine(fecha, c.hora) < fin and
        datetime.combine(fecha, c.hora) + timedelta(minutes=50) > inicio
        for c in solicitudes_sin_asignar(fecha, fecha))


def bloqueo_juridico(fecha,sede):
    from .models import BloqueoAdultoMayor
    return BloqueoAdultoMayor.objects.filter(sede=sede,desde__lte=fecha,hasta__gte=fecha,tramite__es_adulto_mayor=True).exists()


def abogados_disponibles(fecha, hora, sede, excluir=None):
    if fecha.weekday() >= 5 or bloqueado(fecha, sede) or bloqueo_juridico(fecha,sede):
        return []
    inicio = datetime.combine(fecha, hora)
    fin = inicio + timedelta(minutes=50)
    if any(datetime.combine(fecha, c.hora) < fin and datetime.combine(fecha, c.hora) + timedelta(minutes=50) > inicio
           for c in solicitudes_sin_asignar(fecha, fecha).exclude(pk=excluir)):
        return []
    personal = []
    for usuario in personal_juridico():
        if bloqueado(fecha, sede, usuario):
            continue
        citas = Cita.objects.filter(funcionario=usuario, fecha=fecha).exclude(pk=excluir).exclude(estado__in=('Cancelada', 'Reprogramada'))
        if not any(datetime.combine(fecha, c.hora) < fin and datetime.combine(fecha, c.hora) + timedelta(minutes=50) > inicio for c in citas):
            personal.append(usuario)
    return personal


def disponibilidad_juridica(sede,desde,hasta):
    from .models import BloqueoAdultoMayor
    bloqueos_juridicos=list(BloqueoAdultoMayor.objects.filter(sede=sede,tramite__es_adulto_mayor=True,desde__lte=hasta,hasta__gte=desde))
    usuarios=list(personal_juridico())
    sin_configurar = not personal_juridico(incluir_inactivos=True).exists()
    citas=defaultdict(list)
    pendientes=defaultdict(list)
    for cita in solicitudes_sin_asignar(desde,hasta):
        pendientes[cita.fecha].append(cita.hora)
    for cita in Cita.objects.filter(funcionario__in=usuarios,fecha__range=(desde,hasta)).exclude(estado__in=('Cancelada','Reprogramada')):
        citas[(cita.funcionario_id,cita.fecha)].append(cita.hora)
    bloqueos=list(BloqueoAgenda.objects.filter(desde__lte=hasta,hasta__gte=desde).filter(
        Q(sede__isnull=True,funcionario__isnull=True)|Q(sede=sede)|Q(funcionario__in=usuarios)))
    def disponibles(fecha,hora):
        inicio=datetime.combine(fecha,hora);fin=inicio+timedelta(minutes=50)
        resultado=[]
        if fecha.weekday()>=5 or any(b.desde<=fecha<=b.hasta for b in bloqueos_juridicos):
            return resultado
        if any(datetime.combine(fecha,h)<fin and datetime.combine(fecha,h)+timedelta(minutes=50)>inicio
               for h in pendientes[fecha]):
            return resultado
        if sin_configurar:
            suspendido=any(b.desde<=fecha<=b.hasta and b.funcionario_id is None
                and (b.sede_id is None or b.sede_id==sede.pk) for b in bloqueos)
            return [] if suspendido else [None]
        for usuario in usuarios:
            suspendido=any(b.desde<=fecha<=b.hasta and (b.sede_id is None or b.sede_id==sede.pk)
                and (b.funcionario_id is None or b.funcionario_id==usuario.pk) for b in bloqueos)
            ocupado=any(datetime.combine(fecha,h)<fin and datetime.combine(fecha,h)+timedelta(minutes=50)>inicio
                for h in citas[(usuario.pk,fecha)])
            if not suspendido and not ocupado:
                resultado.append(usuario)
        return resultado
    return disponibles
