from datetime import datetime, timedelta, time
from uuid import uuid4

from django.contrib.auth.decorators import login_required
from django import forms
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache

from .agenda_comunitaria import bloqueado
from .models import (ActividadComunitaria, Cita, Ciudadano, HorarioComunitario,
                     PersonaSocial, ReservaComunitaria, Solicitud, Tramite, SedeSocial,NotaComunitaria)

CERRADOS = ('Cancelada', 'Reprogramada')


def personal(user):
    return user.is_authenticated and user.is_active and user.is_staff and user.has_perm('ciudadanos.atender_comunitario')


def accion_permitida(user,tramite,bandera):
    from .asignaciones import permite,restringido
    return personal(user) and permite(user,tramite.pk) and (user.is_superuser or not restringido(user) or
        user.asignaciones_operativas.filter(Q(tramite=tramite)|Q(area_id=tramite.direccion_id),activa=True,puede_consultar=True,**{bandera:True}).exists())


class NotaForm(forms.Form):
    comentario=forms.CharField(label='Observación administrativa',max_length=2000,
        help_text='Por ejemplo: pago pendiente o una situación de seguimiento. Esta nota es interna y no aparece en el comprobante del ciudadano.',widget=forms.Textarea(attrs={'rows':3}))


def reservas_horario(horario, fecha):
    return ReservaComunitaria.objects.filter(horario=horario,solicitud__cita__fecha=fecha).exclude(solicitud__cita__estado__in=CERRADOS)


@login_required(login_url='iniciar_sesion')
@never_cache
def catalogo(request, tramite):
    actividades=ActividadComunitaria.objects.filter(activa=True).filter(Q(horarios__activo=True,horarios__sede__activa=True)|Q(ofertas__isnull=False)).distinct()
    actividad_id=request.POST.get('actividad') or request.GET.get('actividad')
    if actividad_id and not actividad_id.isdecimal():
        raise Http404
    actividad=get_object_or_404(actividades,pk=actividad_id) if actividad_id else None
    horarios=HorarioComunitario.objects.filter(actividad=actividad,activo=True,sede__activa=True).select_related('sede') if actividad else []
    ofertas=actividad.ofertas.select_related('sede').all() if actividad else []
    personas=request.user.personas_sociales.exclude(clave='titular')
    error=''
    ahora=timezone.localtime()
    if request.method=='POST':
        try:
            horario_texto,fecha_texto=request.POST.get('horario_fecha','').split('|',1)
            fecha=datetime.strptime(fecha_texto,'%Y-%m-%d').date()
            horario_id=int(horario_texto)
        except (ValueError,TypeError):
            fecha=None;horario_id=None
        persona_id=request.POST.get('persona','')
        if persona_id and not persona_id.isdecimal():
            raise Http404
        persona=get_object_or_404(personas,pk=persona_id) if persona_id else None
        with transaction.atomic():
            Ciudadano.objects.select_for_update().get(pk=request.user.pk)
            horario=HorarioComunitario.objects.select_for_update().filter(pk=horario_id,actividad=actividad,
                actividad__activa=True,activo=True,sede__activa=True).select_related('sede').first()
            if not (horario and fecha and ahora.date()<=fecha<=ahora.date()+timedelta(days=27)
                    and fecha.weekday()==horario.dia and datetime.combine(fecha,horario.inicio)>ahora.replace(tzinfo=None)
                    and not bloqueado(fecha,horario.sede)):
                error='Ese horario no está disponible. Elige otra fecha.'
            else:
                existentes=ReservaComunitaria.objects.filter(solicitud__ciudadano=request.user,
                    solicitud__persona_social=persona,solicitud__cita__fecha=fecha).exclude(solicitud__cita__estado__in=CERRADOS).select_related('solicitud__cita')
                repetida=existentes.filter(horario=horario,solicitud__cita__hora=horario.inicio).first()
                if repetida:
                    return redirect('cdc_detalle',repetida.solicitud_id)
                if any(r.solicitud.cita.hora<horario.fin and time.fromisoformat(r.datos['fin'])>horario.inicio for r in existentes):
                    error='Esta persona ya tiene otra actividad en ese horario. Elige uno que no se cruce.'
                elif reservas_horario(horario,fecha).count()>=horario.cupo:
                    error='Se ocuparon los lugares de ese horario. Elige otra fecha.'
                else:
                    nombre=persona.nombre if persona else f'{request.user.nombre} {request.user.apellidos}'.strip()
                    solicitud=Solicitud.objects.create(ciudadano=request.user,persona_social=persona,tramite=tramite,
                        folio=f'TRAM-{uuid4().hex[:15].upper()}',estado='Aprobado')
                    ReservaComunitaria.objects.create(solicitud=solicitud,horario=horario,datos={
                        'participante':nombre,'actividad':actividad.nombre,'categoria':actividad.get_categoria_display(),
                        'sede':horario.sede.nombre,'direccion':horario.sede.direccion,'telefono':horario.sede.telefono,
                        'mapa':horario.sede.mapa,'fin':horario.fin.isoformat(),'costo':actividad.costo,
                        'programacion_confirmada':horario.confirmado})
                    Cita.objects.create(solicitud=solicitud,tramite=tramite,ciudadano=request.user,fecha=fecha,hora=horario.inicio,
                        estado='Programada' if horario.confirmado else 'Pendiente',folio_cita=f'CITA-{uuid4().hex[:15].upper()}')
                    return redirect('cdc_detalle',solicitud.pk)
    sedes=SedeSocial.objects.filter(ofertacomunitaria__actividad=actividad,activa=True).distinct() if actividad else SedeSocial.objects.none()
    sede_id=request.GET.get('sede') or request.POST.get('sede')
    if sede_id and not sede_id.isdecimal(): raise Http404
    sede=(sedes.filter(pk=sede_id).first() if sede_id else None) or sedes.first()
    if sede:
        horarios=horarios.filter(sede=sede)
        ofertas=ofertas.filter(sede=sede)
    opciones=[]
    if actividad:
        ids=[h.pk for h in horarios]
        ocupacion={}
        for reserva in ReservaComunitaria.objects.filter(horario_id__in=ids,solicitud__cita__fecha__range=(ahora.date(),ahora.date()+timedelta(days=27))).exclude(
                solicitud__cita__estado__in=CERRADOS).values('horario_id','solicitud__cita__fecha'):
            clave=(reserva['horario_id'],reserva['solicitud__cita__fecha'])
            ocupacion[clave]=ocupacion.get(clave,0)+1
        for i in range(28):
            fecha=ahora.date()+timedelta(days=i)
            for h in horarios:
                if fecha.weekday()!=h.dia or datetime.combine(fecha,h.inicio)<=ahora.replace(tzinfo=None) or bloqueado(fecha,h.sede):
                    continue
                opciones.append({'fecha':fecha,'horario':h,'libres':max(0,h.cupo-ocupacion.get((h.pk,fecha),0))})
    return render(request,'ventanilla/cdc_catalogo.html',{'tramite':tramite,'actividades':actividades,'actividad':actividad,
        'opciones':opciones,'personas':personas,'error':error,'ofertas':ofertas,'sedes':sedes,'sede':sede})


@login_required(login_url='iniciar_sesion')
@never_cache
def detalle(request,pk):
    reserva=get_object_or_404(ReservaComunitaria.objects.select_related('solicitud__ciudadano','solicitud__cita'),solicitud_id=pk)
    es_personal=personal(request.user)
    if reserva.solicitud.ciudadano_id!=request.user.pk and not es_personal:
        raise Http404
    cita=get_object_or_404(Cita,solicitud=reserva.solicitud)
    error=''
    puede_notas=accion_permitida(request.user,reserva.solicitud.tramite,'puede_capturar') if es_personal else False
    nota_form=NotaForm(request.POST if request.method=='POST' and request.POST.get('accion')=='nota' else None)
    if request.method=='POST':
        accion=request.POST.get('accion')
        if accion=='nota':
            if not puede_notas:raise PermissionDenied
            if nota_form.is_valid():
                NotaComunitaria.objects.create(reserva=reserva,funcionario=request.user,comentario=nota_form.cleaned_data['comentario'])
                return redirect('cdc_detalle',pk)
            return render(request,'ventanilla/cdc_detalle.html',{'reserva':reserva,'solicitud':reserva.solicitud,'cita':cita,'es_personal':es_personal,'puede_notas':puede_notas,'nota_form':nota_form,'error':'Revisa la observación administrativa.'})
        if not es_personal and accion!='cancelar':
            raise PermissionDenied
        estados={'confirmar':'Programada','asistio':'Atendida','ausente':'No asistió','cancelar':'Cancelada'}
        with transaction.atomic():
            reserva=ReservaComunitaria.objects.select_for_update().get(pk=reserva.pk)
            cita=Cita.objects.select_for_update().get(pk=cita.pk)
            if accion not in estados:
                error='Selecciona una acción válida.'
            elif cita.estado in ('Cancelada','Reprogramada','Atendida','No asistió'):
                error='Esta reserva ya está cerrada.'
            elif not es_personal and datetime.combine(cita.fecha,cita.hora)<=timezone.localtime().replace(tzinfo=None):
                error='La actividad ya comenzó. Contacta al centro para cualquier cambio.'
            else:
                cita.estado=estados[accion]
                if es_personal:
                    cita.funcionario=request.user
                cita.save(update_fields=['estado','funcionario'])
                reserva.save(update_fields=['actualizado'])
                if es_personal:
                    NotaComunitaria.objects.create(reserva=reserva,funcionario=request.user,comentario=f'Estado registrado: {"Asistió" if cita.estado=="Atendida" else cita.estado}.')
                if es_personal and request.POST.get('lista')=='1':
                    return redirect(f'{reverse("cdc_asistencia")}?fecha={cita.fecha.isoformat()}')
                return redirect('cdc_detalle',pk)
    return render(request,'ventanilla/cdc_detalle.html',{'reserva':reserva,'solicitud':reserva.solicitud,'cita':cita,
        'es_personal':es_personal,'error':error,'puede_notas':puede_notas,'nota_form':nota_form})


@login_required(login_url='login_funcionario')
@never_cache
def asistencia(request):
    if not personal(request.user):
        raise PermissionDenied
    try:
        fecha=datetime.strptime(request.GET.get('fecha',''),'%Y-%m-%d').date() if request.GET.get('fecha') else timezone.localdate()
    except ValueError:
        fecha=timezone.localdate()
    reservas=ReservaComunitaria.objects.filter(solicitud__cita__fecha=fecha).select_related('solicitud__cita','solicitud__ciudadano').order_by('solicitud__cita__hora','pk')
    from .asignaciones import restringido, tramites_usuario
    if restringido(request.user):
        reservas=reservas.filter(solicitud__tramite__in=tramites_usuario(request.user))
    sede_id=request.GET.get('sede','');actividad_id=request.GET.get('actividad','')
    if sede_id.isdecimal():reservas=reservas.filter(horario__sede_id=sede_id)
    if actividad_id.isdecimal():reservas=reservas.filter(horario__actividad_id=actividad_id)
    for reserva in reservas:
        reserva.puede_registrar=reserva.solicitud.cita.estado in ('Pendiente', 'Programada')
    return render(request,'ventanilla/cdc_asistencia.html',{'reservas':reservas,'fecha':fecha,
        'sedes':SedeSocial.objects.filter(horarios_comunitarios__isnull=False).distinct().order_by('nombre'),
        'actividades':ActividadComunitaria.objects.order_by('nombre'),'sede_id':sede_id,'actividad_id':actividad_id})
