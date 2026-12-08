from datetime import datetime, timedelta
from uuid import uuid4

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from .asignaciones import permite, restringido
from .servicio_social import validada
from .models import BloqueoCitaServicioSocial, Cita, Solicitud, Tramite


def autorizado(user, tramite, accion='consultar'):
    if not (user.is_authenticated and user.is_active and user.is_staff and
            user.has_perm('ciudadanos.validar_servicio_social') and permite(user, tramite.pk)):
        return False
    if accion != 'consultar' and not user.has_perm('ciudadanos.validar_servicio_social'):
        return False
    if restringido(user):
        bandera = {'consultar': 'puede_consultar', 'capturar': 'puede_capturar', 'cancelar': 'puede_cancelar'}[accion]
        return user.asignaciones_operativas.filter(
            Q(tramite=tramite) | Q(area_id=tramite.direccion_id), activa=True, **{bandera: True},
        ).exists()
    return True


def validar_turno(tramite, fecha, hora, excluir=None):
    ahora = timezone.localtime()
    if datetime.combine(fecha, hora) <= ahora.replace(tzinfo=None):
        raise ValidationError('Selecciona una fecha y hora posteriores a este momento.')
    if tramite.bloqueos_cita_social.filter(desde__lte=fecha, hasta__gte=fecha).exists():
        raise ValidationError('Ese día está bloqueado por una gira o recorrido. Selecciona otra fecha.')
    horarios = tramite.horarios_cita_social.filter(dia=fecha.weekday())
    disponible = False
    for horario in horarios:
        inicio = datetime.combine(fecha, horario.inicio)
        fin = datetime.combine(fecha, horario.fin)
        paso = timedelta(minutes=horario.duracion or 30)
        elegido = datetime.combine(fecha, hora)
        if inicio <= elegido and elegido + paso <= fin and (elegido-inicio).total_seconds() % paso.total_seconds() == 0:
            disponible = True
    if not disponible:
        raise ValidationError('Selecciona un horario de atención: lunes a viernes, de 09:00 a 18:00.')
    if Cita.objects.filter(tramite=tramite, fecha=fecha, hora=hora).exclude(pk=excluir).exclude(
        estado__in=('Cancelada', 'Reprogramada'),
    ).exists():
        raise ValidationError('Ese horario ya está ocupado. Selecciona otro.')


class AsignacionCitaForm(forms.Form):
    fecha = forms.DateField(label='Fecha que se ofrecerá al ciudadano', widget=forms.DateInput(attrs={'type':'date'}))
    hora = forms.TimeField(label='Hora de atención', widget=forms.TimeInput(attrs={'type':'time', 'step':'1800'}))
    observaciones = forms.CharField(label='Indicaciones para el ciudadano (opcional)', required=False,
        max_length=2000, widget=forms.Textarea(attrs={'rows':3}))


@login_required(login_url='login_funcionario')
@never_cache
@require_http_methods(['GET', 'POST'])
def asignar(request, pk):
    solicitud = get_object_or_404(Solicitud.objects.select_related('tramite', 'ciudadano'), pk=pk,
        tramite__es_servicio_social=True)
    tramite = solicitud.tramite
    if not autorizado(request.user, tramite):
        raise PermissionDenied
    cita = Cita.objects.filter(solicitud=solicitud).first()
    editable = autorizado(request.user, tramite, 'capturar') and (not cita or cita.estado in ('Pendiente', 'Programada'))
    if cita and not autorizado(request.user, tramite, 'cancelar'):
        editable = False
    form = AsignacionCitaForm(request.POST if request.method == 'POST' else None,
        initial={'fecha': cita.fecha.isoformat(), 'hora': cita.hora, 'observaciones': cita.observaciones} if cita else None)
    guardada = False
    if request.method == 'POST':
        if not editable:
            raise PermissionDenied
        if form.is_valid():
            with transaction.atomic():
                tramite = Tramite.objects.select_for_update().get(pk=tramite.pk)
                solicitud = Solicitud.objects.select_for_update().get(pk=solicitud.pk)
                cita = Cita.objects.select_for_update().filter(solicitud=solicitud).first()
                if solicitud.estado != 'Aprobado' or not validada(solicitud):
                    form.add_error(None, 'Valida todos los requisitos de Servicio Social antes de asignar la cita.')
                elif cita and cita.estado not in ('Pendiente', 'Programada'):
                    form.add_error(None, 'Esta cita ya está cerrada. Inicia otra solicitud para una nueva atención.')
                elif cita and not autorizado(request.user, tramite, 'cancelar'):
                    raise PermissionDenied
                else:
                    try:
                        validar_turno(tramite, form.cleaned_data['fecha'], form.cleaned_data['hora'], cita.pk if cita else None)
                    except ValidationError as error:
                        form.add_error(None, error)
                    else:
                        cita = cita or Cita(solicitud=solicitud, tramite=tramite, ciudadano=solicitud.ciudadano,
                            folio_cita=f'CITA-{uuid4().hex[:15].upper()}')
                        cita.fecha, cita.hora = form.cleaned_data['fecha'], form.cleaned_data['hora']
                        cita.observaciones, cita.estado = form.cleaned_data['observaciones'], 'Programada'
                        cita.save()
                        solicitud.estado = 'Aprobado'
                        solicitud.save(update_fields=['estado'])
                        guardada = True
    return render(request, 'ventanilla/panel_asignar_servicio_social.html', {
        'solicitud': solicitud, 'cita': cita, 'formulario': form, 'editable': editable, 'guardada': guardada,
        'bloqueos': tramite.bloqueos_cita_social.filter(hasta__gte=timezone.localdate()),
    })


class BloqueoForm(forms.ModelForm):
    class Meta:
        model = BloqueoCitaServicioSocial
        fields = ('desde', 'hasta', 'motivo')
        widgets = {n: forms.DateInput(attrs={'type':'date'}) for n in ('desde','hasta')}


@login_required(login_url='login_funcionario')
@never_cache
@require_http_methods(['GET', 'POST'])
def bloqueos(request, pk):
    tramite = get_object_or_404(Tramite, pk=pk, es_servicio_social=True)
    if not autorizado(request.user, tramite):
        raise PermissionDenied
    form = BloqueoForm(request.POST if request.method == 'POST' else None,
        instance=BloqueoCitaServicioSocial(tramite=tramite))
    mensaje = ''
    if request.method == 'POST':
        accion = request.POST.get('accion')
        if not autorizado(request.user, tramite, 'cancelar' if accion == 'retirar' else 'capturar'):
            raise PermissionDenied
        with transaction.atomic():
            Tramite.objects.select_for_update().get(pk=tramite.pk)
            if accion == 'retirar':
                bloqueo = get_object_or_404(BloqueoCitaServicioSocial, pk=request.POST.get('bloqueo'), tramite=tramite)
                bloqueo.delete()
                mensaje = 'Bloqueo retirado. Revisa las fechas restantes en la lista.'
                form = BloqueoForm(instance=BloqueoCitaServicioSocial(tramite=tramite))
            elif form.is_valid():
                BloqueoCitaServicioSocial.objects.get_or_create(tramite=tramite, **form.cleaned_data)
                mensaje = 'Días bloqueados. Las citas existentes se conservan; revisa si necesitan reprogramarse.'
                form = BloqueoForm(instance=BloqueoCitaServicioSocial(tramite=tramite))
    dias = list(tramite.bloqueos_cita_social.filter(hasta__gte=timezone.localdate()))
    afectadas = Cita.objects.none()
    if dias:
        rangos = Q(pk__in=[])
        for dia in dias:
            rangos |= Q(fecha__gte=dia.desde, fecha__lte=dia.hasta)
        afectadas = Cita.objects.filter(rangos, tramite=tramite, estado='Programada').select_related('solicitud','ciudadano')
    return render(request, 'ventanilla/bloqueos_servicio_social.html', {'tramite': tramite, 'formulario': form,
        'bloqueos': dias, 'mensaje': mensaje, 'afectadas': afectadas,
        'puede_editar': autorizado(request.user, tramite, 'capturar'),
        'puede_retirar': autorizado(request.user, tramite, 'cancelar')})
