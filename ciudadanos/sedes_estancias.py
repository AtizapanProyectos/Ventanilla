from django.db.models import Q
from django.core.exceptions import PermissionDenied
from .models import AsignacionFuncionario,RegistroInfantil,Solicitud,Cita,ContactoInfantil,DocumentoInfantil,ControlEstancia


def asignaciones(user):
    return user.asignaciones_operativas.filter(activa=True,puede_consultar=True).filter(
        Q(tramite__servicio_estancia__in=('cita','inscripcion'))|Q(area__tramite__servicio_estancia__in=('cita','inscripcion'))).distinct()


def controles(user):
    qs=ControlEstancia.objects.select_related('sede').prefetch_related('salas').order_by('sede__nombre')
    if user.is_superuser:return qs
    registros=asignaciones(user)
    if not user.asignaciones_operativas.exists() and user.has_perm('ciudadanos.atender_estancias'):
        return qs
    if registros.filter(todas_las_sedes=True).exists():return qs
    return qs.filter(sede_id__in=registros.values('sedes'))


def puede_gestionar(user):
    return user.is_superuser or asignaciones(user).filter(puede_gestionar_cupos=True).exists()


def cupos_pendientes(user):
    return controles(user).filter(Q(cupos_confirmados=False)|Q(salas__isnull=True)).distinct()


def recepcion_abierta(tramite):
    from .models import SedeSocial
    return any(estado_recepcion(s)[0] for s in SedeSocial.objects.filter(activa=True,horariosocial__tramite=tramite).distinct())


def filtrar_solicitudes(user,qs):
    if user.is_superuser:return qs
    registros=asignaciones(user)
    if registros.filter(todas_las_sedes=True).exists() or (not user.asignaciones_operativas.exists() and user.has_perm('ciudadanos.atender_estancias')):
        return qs
    ids=registros.values('sedes')
    return qs.filter(~Q(tramite__servicio_estancia__in=('cita','inscripcion'))|Q(registro_infantil__sede_id__in=ids))


def estado_recepcion(sede):
    control=ControlEstancia.objects.filter(sede=sede).first()
    if not control:return True,'Cupos pendientes de confirmar'
    if control.recepcion_pausada:return False,'Recepción temporalmente pausada por coordinación'
    salas=list(control.salas.all())
    if control.cupos_confirmados and salas and sum(s.disponibles for s in salas)<=2:
        return False,'Recepción temporalmente pausada por disponibilidad limitada'
    return True,'' if control.cupos_confirmados else 'Cupos pendientes de confirmar'


class AmbitoEstanciasMiddleware:
    def __init__(self,get_response):self.get_response=get_response
    def __call__(self,request):return self.get_response(request)
    def process_view(self,request,view_func,view_args,kwargs):
        user=request.user
        if not user.is_authenticated or not user.is_staff or user.is_superuser:return
        nombre=request.resolver_match.url_name;pk=kwargs.get('pk');sol=None
        if nombre=='infantil_detalle':sol=Solicitud.objects.filter(pk=pk).first()
        elif nombre in ('social_ticket','social_agenda'):
            if nombre=='social_ticket':
                cita=Cita.objects.filter(pk=pk).first();sol=cita.solicitud if cita else None
            else:sol=Solicitud.objects.filter(pk=pk).first()
        elif nombre=='infantil_archivo' and kwargs.get('clase')!='formato':
            clase=kwargs.get('clase')
            if clase in ('expediente_pdf','expediente_word'):registro=RegistroInfantil.objects.filter(pk=pk).first()
            else:
                modelo=ContactoInfantil if clase=='foto' else DocumentoInfantil
                obj=modelo.objects.select_related('registro').filter(pk=pk).first();registro=obj.registro if obj else None
            sol=registro.solicitud if registro else None
        if sol and sol.tramite.servicio_estancia and sol.ciudadano_id!=user.pk and not filtrar_solicitudes(user,Solicitud.objects.filter(pk=sol.pk)).exists():
            raise PermissionDenied('Este expediente pertenece a otra estancia.')
