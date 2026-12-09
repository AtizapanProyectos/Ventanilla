from datetime import datetime, timedelta
from io import BytesIO

from django import forms
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import FileResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .models import Cita, ConstanciaInasistenciaSocial
from .sedes_socio import accion_permitida

TOLERANCIA_MINUTOS = 10


def limite(cita):
    return timezone.make_aware(datetime.combine(cita.fecha,cita.hora),timezone.get_current_timezone())+timedelta(minutes=TOLERANCIA_MINUTOS)


def generar_constancia(cita, funcionario, registrado, observaciones):
    from reportlab.pdfgen import canvas
    from reportlab.lib.utils import simpleSplit
    salida=BytesIO()
    pagina=canvas.Canvas(salida,pagesize=(612,792))
    pagina.setTitle(f'Constancia de inasistencia {cita.folio_cita}')
    assets=settings.BASE_DIR/'static'/'assets'
    pagina.drawImage(str(assets/'Ati.png'),42,699,width=42,height=62,preserveAspectRatio=True,mask='auto')
    pagina.drawImage(str(assets/'DIF.png'),430,698,width=140,height=65,preserveAspectRatio=True,mask='auto')
    pagina.setFillColorRGB(.15,.11,.42)
    pagina.setFont('Helvetica-Bold',12)
    pagina.drawCentredString(306,682,'Sistema Municipal DIF Atizapán de Zaragoza')
    pagina.setFont('Helvetica-Bold',18)
    pagina.drawString(42,644,'Constancia de inasistencia')
    pagina.setFont('Helvetica',10)
    pagina.drawString(42,624,f'Estudio Socioeconómico · {cita.folio_cita}')
    pagina.setStrokeColorRGB(.8,.77,.9);pagina.line(42,610,570,610)
    y=584
    def texto(titulo,valor):
        nonlocal y
        pagina.setFillColorRGB(.28,.26,.38);pagina.setFont('Helvetica-Bold',9)
        pagina.drawString(42,y,titulo);y-=16
        pagina.setFont('Helvetica',10)
        for linea in simpleSplit(str(valor or 'Sin observaciones'),'Helvetica',10,520):
            pagina.drawString(42,y,linea);y-=14
        y-=16
    texto('Persona citada',cita.solicitud.persona_social.nombre)
    texto('Sede',cita.turno_social.sede.nombre)
    texto('Cita programada',f'{cita.fecha:%d/%m/%Y} a las {cita.hora:%H:%M}')
    texto('Tolerancia y hora límite',f'{TOLERANCIA_MINUTOS} minutos · {timezone.localtime(limite(cita)):%d/%m/%Y %H:%M}')
    texto('Registro efectuado',f'{timezone.localtime(registrado):%d/%m/%Y %H:%M} · Hora de Ciudad de México')
    texto('Personal responsable',f'{funcionario.nombre} {funcionario.apellidos}'.strip())
    texto('Constancia','El personal responsable registra que la persona citada no se presentó una vez transcurrido el tiempo de tolerancia de la cita.')
    texto('Observaciones',observaciones)
    pagina.setFont('Helvetica',8);pagina.setFillColorRGB(.4,.37,.48)
    pagina.drawString(42,47,f'Folio de solicitud: {cita.solicitud.folio} · Registro institucional de Trabajo Social')
    pagina.save()
    return salida.getvalue()


@login_required(login_url='login_funcionario')
@require_POST
@never_cache
def registrar(request,pk):
    from .procuraduria import atender_permitido
    cita=get_object_or_404(Cita.objects.select_related('solicitud__tramite'),pk=pk,tramite__servicio_procuraduria='socioeconomico',
        solicitud__isnull=False,turno_social__isnull=False)
    if not atender_permitido(request.user,'socioeconomico') or not accion_permitida(request.user,cita.solicitud,'puede_finalizar'):
        raise PermissionDenied
    form=forms.Form(request.POST)
    form.fields['observaciones']=forms.CharField(required=False,max_length=600)
    error=''
    if form.is_valid():
        with transaction.atomic():
            cita=Cita.objects.select_for_update().select_related('solicitud__persona_social','turno_social__sede').get(pk=pk)
            if ConstanciaInasistenciaSocial.objects.filter(cita=cita).exists():
                return redirect('social_atender',pk)
            ahora=timezone.localtime()
            if cita.estado!='Programada':
                error='Solo se puede registrar inasistencia de una cita programada.'
            elif cita.asistencia=='Asistió':
                error='La llegada de esta persona ya está registrada. No procede una constancia de inasistencia.'
            elif ahora<limite(cita):
                error='Todavía no han transcurrido los 10 minutos de tolerancia.'
            else:
                observaciones=form.cleaned_data['observaciones']
                pdf=generar_constancia(cita,request.user,ahora,observaciones)
                ConstanciaInasistenciaSocial.objects.create(cita=cita,limite_tolerancia=limite(cita),
                    funcionario=request.user,observaciones=observaciones,pdf=pdf)
                cita.estado='No asistió';cita.funcionario=request.user
                cita.save(update_fields=['estado','funcionario'])
                return redirect('social_atender',pk)
    else:
        error='Las observaciones deben tener como máximo 600 caracteres.'
    return render(request,'ventanilla/error_inasistencia_socio.html',{'cita':cita,'error':error},status=400)


@login_required(login_url='iniciar_sesion')
@require_GET
@never_cache
def descargar(request,pk):
    from .procuraduria import atender_permitido
    constancia=get_object_or_404(ConstanciaInasistenciaSocial.objects.select_related('cita__solicitud__tramite'),pk=pk)
    if constancia.cita.ciudadano_id!=request.user.pk and not (
        atender_permitido(request.user,'socioeconomico') and accion_permitida(request.user,constancia.cita.solicitud,'puede_descargar')):
        raise PermissionDenied
    return FileResponse(BytesIO(bytes(constancia.pdf)),filename=f'Inasistencia-{constancia.cita.folio_cita}.pdf',content_type='application/pdf')
