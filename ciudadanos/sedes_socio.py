from django.db.models import Q
from django.core.exceptions import PermissionDenied
from .models import AsignacionFuncionario, AtencionSocial, Cita, ConstanciaInasistenciaSocial, DocumentoSocial, Solicitud


def asignaciones(user):
    return user.asignaciones_operativas.filter(activa=True,puede_consultar=True).filter(
        Q(tramite__servicio_procuraduria='socioeconomico')|Q(area__tramite__servicio_procuraduria='socioeconomico')).distinct()


def ambito(user):
    if user.is_superuser:
        return True, []
    registros=asignaciones(user)
    return registros.filter(todas_las_sedes=True).exists(), list(registros.values_list('sedes__pk',flat=True))


def requiere_sede(user):
    if user.is_superuser or not user.is_staff:
        return False
    registros=asignaciones(user)
    return registros.exists() and not registros.filter(Q(todas_las_sedes=True)|Q(sedes__isnull=False)).exists()


def filtrar_solicitudes(user, qs):
    todas, sedes=ambito(user)
    if todas:
        return qs
    return qs.filter(~Q(tramite__servicio_procuraduria='socioeconomico')|Q(sede_atencion_id__in=sedes))


def acceso(user, solicitud):
    return solicitud.tramite.servicio_procuraduria!='socioeconomico' or filtrar_solicitudes(user,
        Solicitud.objects.filter(pk=solicitud.pk)).exists()


def accion_permitida(user, solicitud, bandera):
    if user.is_superuser:
        return True
    return acceso(user,solicitud) and asignaciones(user).filter(**{bandera:True}).exists()


class AmbitoSedeSocioMiddleware:
    def __init__(self,get_response): self.get_response=get_response
    def __call__(self,request): return self.get_response(request)

    def process_view(self,request,view_func,view_args,kwargs):
        user=request.user
        if not user.is_authenticated or not user.is_staff or user.is_superuser:
            return
        nombre=request.resolver_match.url_name
        pk=kwargs.get('pk') or kwargs.get('solicitud_id')
        solicitud=None
        if nombre in ('social_solicitud','social_revisar','social_agenda','revisar_solicitud','corregir_solicitud','agendar_cita'):
            solicitud=Solicitud.objects.select_related('tramite').filter(pk=pk).first()
        elif nombre in ('social_atender','social_ticket','inasistencia_socio'):
            cita=Cita.objects.select_related('solicitud__tramite').filter(pk=pk).first()
            solicitud=cita.solicitud if cita and cita.solicitud_id else None
        elif nombre=='social_formato':
            registro=AtencionSocial.objects.select_related('cita__solicitud__tramite').filter(pk=pk).first()
            solicitud=registro.cita.solicitud if registro else None
        elif nombre=='constancia_inasistencia_socio':
            registro=ConstanciaInasistenciaSocial.objects.select_related('cita__solicitud__tramite').filter(pk=pk).first()
            solicitud=registro.cita.solicitud if registro else None
        elif nombre=='social_documento':
            doc=DocumentoSocial.objects.filter(pk=pk).first()
            if doc and doc.responsable_id!=user.pk:
                enlaces=Solicitud.objects.filter(requisitos_sociales__documento=doc,tramite__servicio_procuraduria='socioeconomico')
                if not ambito(user)[0] and not filtrar_solicitudes(user,enlaces).exists():
                    raise PermissionDenied('El documento pertenece a otra sede.')
        if solicitud and solicitud.ciudadano_id!=user.pk and not acceso(user,solicitud):
            raise PermissionDenied('El registro pertenece a otra sede.')
