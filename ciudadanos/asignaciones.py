from django.contrib.auth.backends import ModelBackend
from django.db.models import Q
from django.core.exceptions import PermissionDenied
from .models import *


def tramites_usuario(user):
    asignaciones=user.asignaciones_operativas.filter(activa=True,puede_consultar=True)
    return Tramite.objects.filter(Q(pk__in=asignaciones.values('tramite_id'))|
        Q(direccion_id__in=asignaciones.values('area_id')))


def restringido(user):
    return user.is_authenticated and not user.is_superuser and user.asignaciones_operativas.exists()


def permite(user,tramite_id):
    return not restringido(user) or tramites_usuario(user).filter(pk=tramite_id).exists()


def permisos_tramite(t):
    if t.es_centro_comunitario: return {'atender_comunitario'}
    if t.es_adulto_mayor: return {'atender_adulto_mayor'}
    if t.servicio_estancia: return {'atender_estancias'}
    if t.es_servicio_social: return {'validar_servicio_social'}
    if t.es_alta_proveedor: return {'validar_proveedores'}
    if t.servicio_procuraduria: return {'atender_'+t.servicio_procuraduria,'revisar_procuraduria'}
    if t.es_cita_medica:
        return {'view_cita','change_cita','view_expedienteclinico','view_documentoclinico',
                'add_documentoclinico','add_consultaclinica','change_consultaclinica'}
    return {'operar_tramites_generales'}


class AsignacionesBackend(ModelBackend):
    def has_perm(self,user_obj,perm,obj=None):
        if not user_obj.is_active or not user_obj.is_staff or not perm.startswith('ciudadanos.'):
            return False
        codigo=perm.split('.',1)[1]
        for asignacion in user_obj.asignaciones_operativas.filter(activa=True,puede_consultar=True).prefetch_related('permisos_personalizados'):
            tramites=Tramite.objects.filter(pk=asignacion.tramite_id) if asignacion.tramite_id else Tramite.objects.filter(direccion_id=asignacion.area_id)
            if not any(codigo in permisos_tramite(t) for t in tramites): continue
            if codigo.startswith(('add_','change_')) and not asignacion.puede_capturar: continue
            if codigo=='view_documentoclinico' and not asignacion.puede_descargar: continue
            if asignacion.personalizar_permisos and not any(p.codename==codigo for p in asignacion.permisos_personalizados.all()): continue
            return True
        return False


class AmbitoFuncionarioMiddleware:
    def __init__(self,get_response): self.get_response=get_response
    def __call__(self,request): return self.get_response(request)

    def process_view(self,request,view_func,view_args,kwargs):
        user=request.user
        if not restringido(user) or not user.is_staff: return
        if request.resolver_match.app_name=='admin':
            raise PermissionDenied('Las cuentas asignadas operan desde el panel del funcionario.')
        nombre=request.resolver_match.url_name
        pk=kwargs.get('pk') or kwargs.get('solicitud_id')
        solicitud=None
        tramite_ids=[]
        if nombre in ('infantil_detalle','adulto_detalle','cdc_detalle','adulto_agenda','social_solicitud',
                      'social_revisar','social_agenda','revisar_solicitud','corregir_solicitud','agendar_cita',
                      'ticket_cita_medica','ticket_servicio_social','ticket_proveedor'):
            solicitud=Solicitud.objects.filter(pk=pk).first()
        elif nombre=='social_formato':
            entrevista=AtencionSocial.objects.select_related('cita').filter(pk=pk).first()
            if entrevista: tramite_ids=[entrevista.cita.tramite_id]
            if entrevista and entrevista.cita.ciudadano_id!=user.pk and not permite(user,entrevista.cita.tramite_id):
                raise PermissionDenied
        elif nombre in ('panel_cita_medica','social_atender','social_ticket'):
            cita=Cita.objects.filter(pk=pk).first()
            if cita: tramite_ids=[cita.tramite_id]
            if cita and cita.ciudadano_id!=user.pk and not permite(user,cita.tramite_id): raise PermissionDenied
        elif nombre in ('documento_proveedor','descargar_documento_servicio_social'):
            archivo=ArchivoRequisito.objects.select_related('solicitud').filter(pk=pk).first()
            solicitud=archivo.solicitud if archivo else None
        elif nombre=='infantil_archivo' and kwargs.get('clase')!='formato':
            clase=kwargs.get('clase')
            if clase in ('expediente_pdf','expediente_word'):
                registro=RegistroInfantil.objects.filter(pk=pk).first()
            else:
                modelo=ContactoInfantil if clase=='foto' else DocumentoInfantil
                obj=modelo.objects.select_related('registro').filter(pk=pk).first()
                registro=obj.registro if obj else None
            solicitud=registro.solicitud if registro else None
        elif nombre=='social_documento':
            doc=DocumentoSocial.objects.filter(pk=pk).first()
            if doc: tramite_ids=list(RequisitoSocial.objects.filter(documento=doc).values_list('solicitud__tramite_id',flat=True))
            if doc and doc.responsable_id!=user.pk:
                if not RequisitoSocial.objects.filter(documento=doc,solicitud__tramite__in=tramites_usuario(user)).exists():
                    raise PermissionDenied
        elif nombre in ('panel_expediente_clinico','descargar_documento_clinico'):
            obj=(ExpedienteClinico.objects.filter(pk=pk).first() if nombre=='panel_expediente_clinico'
                 else DocumentoClinico.objects.select_related('expediente').filter(pk=pk).first())
            expediente=obj if nombre=='panel_expediente_clinico' else obj.expediente if obj else None
            if nombre=='descargar_documento_clinico' and obj and obj.consulta_id:
                cita=obj.consulta.cita
                if cita.ciudadano_id!=user.pk and not permite(user,cita.tramite_id): raise PermissionDenied
            if expediente: tramite_ids=list(Solicitud.objects.filter(ciudadano_id=expediente.ciudadano_id,tramite__es_cita_medica=True).values_list('tramite_id',flat=True))
            if expediente and expediente.ciudadano_id!=user.pk:
                if not Solicitud.objects.filter(ciudadano_id=expediente.ciudadano_id,tramite__in=tramites_usuario(user),tramite__es_cita_medica=True).exists():
                    raise PermissionDenied
        if solicitud and solicitud.ciudadano_id!=user.pk and not permite(user,solicitud.tramite_id): raise PermissionDenied

        if solicitud: tramite_ids=[solicitud.tramite_id]
        if not tramite_ids: return
        bandera=None
        if nombre in ('descargar_documento_clinico','social_documento','social_formato','documento_proveedor','descargar_documento_servicio_social','infantil_archivo'):
            bandera='puede_descargar'
        if request.method=='POST' and nombre in ('panel_cita_medica','panel_expediente_clinico','social_atender','social_revisar','revisar_solicitud','infantil_detalle','adulto_detalle','cdc_detalle'):
            accion=request.POST.get('accion','')
            estado=request.POST.get('estado','')
            bandera='puede_capturar'
            if nombre=='panel_cita_medica': bandera='puede_finalizar'
            if nombre in ('social_revisar','revisar_solicitud') or accion in ('confirmar','corregir'): bandera='puede_validar'
            if accion in ('finalizar','inscribir','atender','asistio','ausente') or estado in ('Atendida','No asistió'): bandera='puede_finalizar'
            if accion in ('cancelar','reprogramar') or estado in ('Cancelada','Reprogramada'): bandera='puede_cancelar'
        if bandera:
            ids=Tramite.objects.filter(pk__in=tramite_ids)
            autorizaciones=user.asignaciones_operativas.filter(activa=True,puede_consultar=True).filter(
                Q(tramite_id__in=ids.values('pk'))|Q(area_id__in=ids.values('direccion_id'))).filter(**{bandera:True})
            if not autorizaciones.exists(): raise PermissionDenied('Esta acción está deshabilitada en tu asignación.')
