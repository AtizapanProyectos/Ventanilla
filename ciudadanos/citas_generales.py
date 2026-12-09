from datetime import datetime,timedelta
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404,redirect,render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods
from .models import Cita,Tramite,Ciudadano,SedeSocial,HorarioComunitario,TurnoSocial,Solicitud
from .reagenda_disponibilidad import opciones


def destino(cita):
    if not cita.solicitud_id:return reverse('mis_tramites')
    t=cita.tramite
    if t.es_centro_comunitario:return reverse('cdc_detalle',args=[cita.solicitud_id])
    if t.servicio_estancia:return reverse('infantil_detalle',args=[cita.solicitud_id])
    if t.es_adulto_mayor:return reverse('adulto_detalle',args=[cita.solicitud_id])
    if t.servicio_procuraduria:return reverse('social_ticket',args=[cita.pk])
    if t.es_alta_proveedor:return reverse('ticket_proveedor',args=[cita.solicitud_id])
    if t.es_servicio_social:return reverse('ticket_servicio_social',args=[cita.solicitud_id])
    return reverse('ticket_cita_medica',args=[cita.solicitud_id])


def autorizado(user,cita,editar=False):
    from .asignaciones import permite,restringido
    from .views import es_funcionario
    from .sedes_socio import acceso
    from .sedes_estancias import filtrar_solicitudes
    if not user.is_authenticated or not user.is_staff or not user.is_active or not permite(user,cita.tramite_id):return False
    t=cita.tramite
    permiso=('atender_comunitario' if t.es_centro_comunitario else 'atender_adulto_mayor' if t.es_adulto_mayor else
        'atender_estancias' if t.servicio_estancia else 'atender_'+t.servicio_procuraduria if t.servicio_procuraduria else
        'validar_servicio_social' if t.es_servicio_social else 'validar_proveedores' if t.es_alta_proveedor else
        'view_cita' if t.es_cita_medica else 'operar_tramites_generales')
    if not es_funcionario(user) and not user.has_perm('ciudadanos.'+permiso):return False
    if cita.solicitud_id and (not acceso(user,cita.solicitud) or not filtrar_solicitudes(user,Solicitud.objects.filter(pk=cita.solicitud_id)).exists()):return False
    if editar:
        if t.es_cita_medica and not t.es_servicio_social and not es_funcionario(user) and not user.has_perm('ciudadanos.change_cita'):return False
        if restringido(user):
            return user.asignaciones_operativas.filter(Q(tramite=cita.tramite)|Q(area_id=cita.tramite.direccion_id),activa=True,puede_consultar=True,puede_finalizar=True).exists()
        return es_funcionario(user) or not cita.tramite.es_cita_medica or user.has_perm('ciudadanos.change_cita')
    return True


class AsistenciaForm(forms.Form):
    asistencia=forms.ChoiceField(label='¿La persona acudió a la cita?',choices=[('Asistió','Asistió'),('No asistió','No asistió')],widget=forms.RadioSelect)
    observaciones=forms.CharField(label='Observaciones para la bitácora del DIF (opcional)',required=False,max_length=2000,widget=forms.Textarea(attrs={'rows':3}))


@login_required(login_url='login_funcionario')
@never_cache
@require_http_methods(['GET','POST'])
def asistencia(request,pk):
    cita=get_object_or_404(Cita.objects.select_related('tramite','solicitud'),pk=pk)
    if not autorizado(request.user,cita):raise PermissionDenied
    editable=autorizado(request.user,cita,True)
    form=AsistenciaForm(request.POST if request.method=='POST' else None,initial={'asistencia':cita.asistencia})
    if cita.tramite.servicio_procuraduria=='socioeconomico':form.fields['observaciones'].max_length=600
    if request.method=='POST':
        if not editable:raise PermissionDenied
        if form.is_valid():
            if cita.tramite.servicio_procuraduria=='socioeconomico' and cita.estado=='Programada' and cita.asistencia=='Pendiente' and form.cleaned_data['asistencia']=='No asistió':
                from .inasistencia_socio import registrar
                return registrar(request,pk)
            with transaction.atomic():
                cita=Cita.objects.select_for_update().select_related('tramite','solicitud').get(pk=pk)
                if not autorizado(request.user,cita,True):raise PermissionDenied
                if cita.estado in ('Cancelada','Reprogramada'):
                    form.add_error(None,'La cita está cancelada o reprogramada. Su bitácora se conserva.')
                elif cita.estado=='Atendida' and form.cleaned_data['asistencia']=='No asistió':
                    form.add_error(None,'Esta cita ya tiene una atención finalizada. No puede marcarse como inasistencia.')
                elif cita.asistencia!='Pendiente' and form.cleaned_data['asistencia']!=cita.asistencia:
                    form.add_error(None,'La asistencia ya está registrada. Conserva el historial y consulta la aclaración con administración.')
                else:
                    cita.asistencia=form.cleaned_data['asistencia']
                    if cita.asistencia=='No asistió':cita.estado='No asistió'
                    cita._motivo_bitacora=f'Asistencia registrada: {cita.asistencia}. '+form.cleaned_data['observaciones']
                    cita.save(update_fields=['asistencia','estado'])
                    if cita.tramite.es_adulto_mayor and cita.estado=='No asistió':
                        registro=cita.solicitud.adulto_mayor;registro.estado='No asistió';registro.save(update_fields=['estado','actualizado'])
                    if cita.tramite.es_centro_comunitario:
                        from .models import NotaComunitaria
                        NotaComunitaria.objects.create(reserva=cita.solicitud.reserva_comunitaria,funcionario=request.user,comentario=cita._motivo_bitacora)
                    messages.success(request,'Asistencia guardada en la bitácora institucional del DIF.')
                    return redirect('asistencia_general',cita.pk)
    return render(request,'ventanilla/cita_asistencia_general.html',dict(cita=cita,formulario=form,editable=editable,eventos=cita.bitacora_general.select_related('actor').order_by('-creado','-pk')))


@login_required(login_url='iniciar_sesion')
@never_cache
@require_http_methods(['GET','POST'])
def reprogramar(request,pk):
    cita=get_object_or_404(Cita.objects.select_related('tramite','solicitud','turno_social'),pk=pk,ciudadano=request.user)
    if not cita.puede_reprogramar:
        return render(request,'ventanilla/cita_reprogramar_general.html',{'cita':cita,'cerrada':True,'volver':destino(cita)})
    class Formulario(forms.Form):
        fecha=forms.DateField(label='Nueva fecha',widget=forms.HiddenInput())
        turno=forms.ChoiceField(label='Horario disponible')
        motivo=forms.CharField(label='Motivo del cambio (opcional)',max_length=500,required=False,widget=forms.Textarea(attrs={'rows':2}))
    try:
        fecha=Formulario.base_fields['fecha'].clean(request.POST.get('fecha') or request.GET.get('fecha') or cita.fecha.isoformat())
    except forms.ValidationError:fecha=timezone.localdate()+timedelta(days=1)
    disponibles=opciones(cita,fecha)
    form=Formulario(request.POST if request.method=='POST' else None,initial={'fecha':fecha})
    form.fields['turno'].choices=[('','Selecciona un horario')]+[(o['clave'],o['etiqueta']) for o in disponibles]
    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            Tramite.objects.select_for_update().get(pk=cita.tramite_id)
            Ciudadano.objects.select_for_update().get(pk=request.user.pk)
            elegida=next((o for o in disponibles if o['clave']==form.cleaned_data['turno']),None)
            if elegida and elegida['sede']:
                SedeSocial.objects.select_for_update().get(pk=elegida['sede'].pk)
            if elegida and elegida['horario']:
                HorarioComunitario.objects.select_for_update().get(pk=elegida['horario'].pk)
            cita=Cita.objects.select_for_update().select_related('tramite','solicitud','turno_social').get(pk=pk,ciudadano=request.user)
            # Validar de nuevo después de tomar bloqueos: fecha límite, cupos y días inhábiles.
            elegida=next((o for o in opciones(cita,fecha) if o['clave']==form.cleaned_data['turno']),None)
            if not cita.puede_reprogramar:
                form.add_error(None,'Solo puedes reprogramar hasta el día anterior y mientras tu asistencia no esté registrada.')
            elif not elegida:
                form.add_error('turno','Este horario ya no está disponible. Elige otro.')
            else:
                sede=elegida['sede'];t=cita.tramite
                vieja_sede=cita.turno_social.sede_id if cita.turno_social_id else None
                if t.es_adulto_mayor:vieja_sede=cita.solicitud.adulto_mayor.datos.get('sede_id')
                if t.es_centro_comunitario:vieja_sede=cita.solicitud.reserva_comunitaria.horario.sede_id
                nombre_anterior=SedeSocial.objects.filter(pk=vieja_sede).values_list('nombre',flat=True).first() if vieja_sede else ''
                cita._contexto_bitacora={'anterior':{'sede_id':vieja_sede,'sede':nombre_anterior},'actual':{'sede_id':sede.pk if sede else None,'sede':sede.nombre if sede else ''}}
                if t.es_adulto_mayor:
                    disponibles_personal=elegida['personal']
                    elegido=next((u for u in disponibles_personal if u and u.pk==cita.funcionario_id),disponibles_personal[0])
                    if elegido:Ciudadano.objects.select_for_update().get(pk=elegido.pk)
                    cita.funcionario=elegido
                    registro=cita.solicitud.adulto_mayor
                    registro.datos={**registro.datos,'sede_id':sede.pk,'sede_nombre':sede.nombre,'sede_direccion':sede.direccion}
                    registro.save(update_fields=['datos','actualizado'])
                elif t.es_centro_comunitario:
                    reserva=cita.solicitud.reserva_comunitaria;h=elegida['horario']
                    reserva.horario=h;reserva.datos={**reserva.datos,'sede':sede.nombre,'direccion':sede.direccion,'telefono':sede.telefono,'mapa':sede.mapa,'fin':h.fin.isoformat(),'programacion_confirmada':h.confirmado}
                    reserva.save(update_fields=['horario','datos','actualizado'])
                    cita.estado='Programada' if h.confirmado else 'Pendiente'
                elif sede:
                    cita.turno_social,_=TurnoSocial.objects.get_or_create(tramite=t,sede=sede,fecha=fecha,hora=elegida['hora'])
                    if t.servicio_procuraduria=='socioeconomico':
                        sol=cita.solicitud;sol.sede_atencion=sede;sol.save(update_fields=['sede_atencion'])
                cita.fecha=fecha;cita.hora=elegida['hora']
                cita._motivo_bitacora='Reprogramación solicitada por el ciudadano. '+form.cleaned_data['motivo']
                cita.save()
                messages.success(request,'Tu cita fue reprogramada. Consulta e imprime el comprobante actualizado.')
                return redirect(destino(cita))
    return render(request,'ventanilla/cita_reprogramar_general.html',dict(cita=cita,formulario=form,fecha=fecha,disponibles=disponibles,volver=destino(cita)))
