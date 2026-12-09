from datetime import datetime, timedelta
from uuid import uuid4

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache

from .agenda_comunitaria import (abogados_disponibles, disponibilidad_juridica, personal_juridico,
                                admite_solicitud_sin_asignar, bloqueado)
from .comunitarios_forms import AdultoMayorForm, RIESGOS
from .models import Cita, Ciudadano, SedeSocial, Solicitud, SolicitudAdultoMayor, Tramite,SeguimientoAdultoMayor
from .procuraduria import _turnos, domicilio
from .social_forms import datos_cuenta, serializable


AVISO = (
    'La Procuraduría Municipal de Protección al Adulto Mayor brinda servicios de orientación y asesoría jurídica, '
    'así como valoración de procedencia para la construcción de acuerdos voluntarios en materia de buenos cuidados, apoyo y mutuo respeto.',
    'La formalización de dichos convenios se limitará a asuntos susceptibles de orientación, conciliación o construcción de acuerdos voluntarios, '
    'siempre que no exista impedimento legal y se encuentren debidamente protegidos los derechos, la seguridad, la dignidad y la libre determinación de la persona adulta mayor.',
    'No procederá la formalización del convenio cuando exista un procedimiento judicial activo por violencia familiar relacionado con los hechos materia del acuerdo, '
    'o cuando las circunstancias del caso revelen violencia, intimidación, coacción, riesgo grave o una desigualdad de poder que comprometa la libertad de decisión '
    'o la seguridad de cualquiera de las personas participantes.',
    'La programación de una cita no constituye reconocimiento de procedencia jurídica, ni implica obligación de formalizar un convenio. '
    'La determinación corresponderá al personal jurídico de la Procuraduría, previa valoración del caso.',
    'La información proporcionada será tratada con confidencialidad y conforme a las disposiciones aplicables en materia de protección de datos personales.',
)
RECOMENDACIONES = (
    'Identificación oficial de la persona solicitante, si cuenta con ella.',
    'Identificación o documento que permita conocer la identidad de la persona adulta mayor.',
    'Documentos relacionados con el asunto, convenios o acuerdos previos, si existen.',
    'Citatorios, notificaciones u oficios de autoridades, cuando corresponda.',
)


def personal(user):
    return user.is_authenticated and user.is_active and user.is_staff and user.has_perm('ciudadanos.atender_adulto_mayor')


@login_required(login_url='iniciar_sesion')
@never_cache
def iniciar(request, tramite):
    perfil = datos_cuenta(request.user)
    previa = SolicitudAdultoMayor.objects.filter(solicitud__ciudadano=request.user).order_by('-pk').first()
    inicial = {
        'nombre_solicitante':perfil['nombre'],'nacimiento_solicitante':perfil['fecha_nacimiento'],
        'telefono':perfil['telefono'],'correo':perfil['correo'],'domicilio':domicilio(perfil),
    }
    if previa:
        for nombre in ('nombre_solicitante','nacimiento_solicitante','telefono','correo','domicilio','solicitante','nombre_adulto','parentesco'):
            if not inicial.get(nombre):
                inicial[nombre] = previa.datos.get(nombre, inicial.get(nombre))
    formulario = AdultoMayorForm(request.POST if request.method=='POST' else None,initial=inicial)
    if request.method=='POST' and formulario.is_valid():
        with transaction.atomic():
            Ciudadano.objects.select_for_update().get(pk=request.user.pk)
            activa = SolicitudAdultoMayor.objects.filter(solicitud__ciudadano=request.user, solicitud__tramite=tramite).exclude(
                solicitud__cita__estado__in=('Atendida','Cancelada','Reprogramada','No asistió'),
            ).first()
            if activa:
                return redirect('adulto_agenda',activa.solicitud_id)
            datos = serializable(formulario.cleaned_data)
            nacimiento=formulario.cleaned_data['nacimiento_solicitante'];hoy=timezone.localdate()
            datos['edad_solicitante']=hoy.year-nacimiento.year-((hoy.month,hoy.day)<(nacimiento.month,nacimiento.day))
            if datos['solicitante']=='Persona adulta mayor':
                datos['nombre_adulto'] = datos['nombre_solicitante']
            requiere = formulario.requiere_valoracion()
            datos['servicio_atencion'] = 'asesoria' if requiere else datos['servicio']
            solicitud = Solicitud.objects.create(ciudadano=request.user,tramite=tramite,estado='Aprobado',
                folio=f'TRAM-{uuid4().hex[:15].upper()}')
            SolicitudAdultoMayor.objects.create(solicitud=solicitud,datos=datos,requiere_valoracion=requiere,
                estado='Pendiente de valoración jurídica' if requiere else 'Pendiente de confirmación')
        return redirect('adulto_agenda',solicitud.pk)
    return render(request,'ventanilla/adulto_inicio.html',{'formulario':formulario,'tramite':tramite,'aviso':AVISO})


@login_required(login_url='iniciar_sesion')
@never_cache
def agenda(request,pk):
    registro = get_object_or_404(SolicitudAdultoMayor.objects.select_related('solicitud__tramite'),solicitud_id=pk,solicitud__ciudadano=request.user)
    solicitud = registro.solicitud
    if hasattr(solicitud,'cita'):
        return redirect('adulto_detalle',pk)
    sedes = SedeSocial.objects.filter(activa=True,horariosocial__tramite=solicitud.tramite).distinct()
    sede_id = request.POST.get('sede') or request.GET.get('sede')
    sede = get_object_or_404(sedes,pk=sede_id) if sede_id else sedes.first()
    ahora = timezone.localtime()
    error = ''
    if request.method=='POST' and sede:
        from .citas_medicas import leer_turno, en_ventana
        elegido = leer_turno(request.POST.get('turno',''))
        if elegido:
            fecha,hora=elegido
            with transaction.atomic():
                Tramite.objects.select_for_update().get(pk=solicitud.tramite_id)
                SedeSocial.objects.select_for_update().get(pk=sede.pk)
                solicitud=Solicitud.objects.select_for_update().get(pk=pk)
                if hasattr(solicitud,'cita'):
                    return redirect('adulto_detalle',pk)
                horas = {h for h,_ in _turnos(solicitud.tramite,sede,fecha)}
                if sede.activa and hora in horas and en_ventana(fecha,hora,ahora):
                    for candidato in abogados_disponibles(fecha,hora,sede):
                        usuario=Ciudadano.objects.select_for_update().get(pk=candidato.pk)
                        if usuario not in abogados_disponibles(fecha,hora,sede):
                            continue
                        cita=Cita.objects.create(solicitud=solicitud,tramite=solicitud.tramite,ciudadano=request.user,
                            funcionario=usuario,fecha=fecha,hora=hora,estado='Pendiente',folio_cita=f'CITA-{uuid4().hex[:15].upper()}',
                            observaciones='Pendiente de valoración jurídica' if registro.requiere_valoracion else '')
                        datos=registro.datos.copy(); datos.update(sede_id=sede.pk,sede_nombre=sede.nombre,sede_direccion=sede.direccion)
                        registro.datos=datos; registro.save(update_fields=['datos','actualizado'])
                        return redirect('adulto_detalle',pk)
                    if admite_solicitud_sin_asignar(fecha,hora,sede):
                        Cita.objects.create(solicitud=solicitud,tramite=solicitud.tramite,ciudadano=request.user,
                            fecha=fecha,hora=hora,estado='Pendiente',folio_cita=f'CITA-{uuid4().hex[:15].upper()}',
                            observaciones='Pendiente de asignación de personal jurídico')
                        registro.datos={**registro.datos,'sede_id':sede.pk,'sede_nombre':sede.nombre,'sede_direccion':sede.direccion}
                        registro.save(update_fields=['datos','actualizado'])
                        return redirect('adulto_detalle',pk)
        error='El horario ya no está disponible. Selecciona otro turno.'
    dias=[]
    sin_personal = not personal_juridico(incluir_inactivos=True).exists()
    if sede:
        disponibles=disponibilidad_juridica(sede,ahora.date(),ahora.date()+timedelta(days=27))
        for i in range(28):
            fecha=ahora.date()+timedelta(days=i)
            horarios=[]
            for hora,_ in _turnos(solicitud.tramite,sede,fecha):
                if (fecha,hora)<=(ahora.date(),ahora.time()):
                    continue
                libre = bool(disponibles(fecha,hora))
                horarios.append((hora,not libre))
            if horarios:
                dias.append((fecha,horarios))
    return render(request,'ventanilla/adulto_agenda.html',{'registro':registro,'solicitud':solicitud,'sede':sede,'sedes':sedes,'dias':dias,'error':error,'recomendaciones':RECOMENDACIONES,'sin_personal':sin_personal})


@login_required(login_url='iniciar_sesion')
@never_cache
def detalle(request,pk):
    registro=get_object_or_404(SolicitudAdultoMayor.objects.select_related('solicitud__ciudadano','solicitud__tramite'),solicitud_id=pk)
    es_personal=personal(request.user)
    if registro.solicitud.ciudadano_id!=request.user.pk and not es_personal:
        raise Http404
    cita=getattr(registro.solicitud,'cita',None)
    formulario=forms.Form(request.POST if request.method=='POST' else None)
    formulario.fields['estado']=forms.ChoiceField(label='Estado de la cita',choices=[
        ('Pendiente','Pendiente de confirmación'),('Programada','Confirmada'),('Atendida','Atendida'),
        ('Cancelada','Cancelada'),('No asistió','No asistió'),
        ('Valoración','Pendiente de valoración jurídica')],initial=cita.estado if cita else 'Pendiente')
    formulario.fields['notas_personal']=forms.CharField(label='Bitácora y notas de valoración jurídica',required=False,
        initial=registro.notas_personal,widget=forms.Textarea(attrs={'rows':5}))
    if cita and cita.estado=='Reprogramada':
        formulario.fields['estado'].choices=[*formulario.fields['estado'].choices,('Reprogramada','Reprogramada')]
    error=''
    if request.method=='POST':
        if not es_personal or not cita:
            raise PermissionDenied
        if formulario.is_valid():
            with transaction.atomic():
                registro=SolicitudAdultoMayor.objects.select_for_update().get(pk=registro.pk)
                cita=Cita.objects.select_for_update().get(pk=cita.pk)
                anterior=cita.estado
                estado=formulario.cleaned_data['estado']
                requiere_valoracion=estado=='Valoración'
                if requiere_valoracion:
                    estado='Pendiente'
                if cita.estado in ('Cancelada','Reprogramada','Atendida','No asistió') and estado!=cita.estado:
                    error='La cita ya está cerrada. Inicia una nueva solicitud para otra atención.'
                else:
                    if not cita.funcionario_id and estado not in ('Cancelada','Reprogramada'):
                        usuario=Ciudadano.objects.select_for_update().get(pk=request.user.pk)
                        conflictos=Cita.objects.filter(funcionario=usuario,fecha=cita.fecha).exclude(
                            estado__in=('Cancelada','Reprogramada')).exclude(pk=cita.pk)
                        inicio=datetime.combine(cita.fecha,cita.hora)
                        sede_cita=SedeSocial.objects.filter(pk=registro.datos.get('sede_id')).first()
                        if bloqueado(cita.fecha,sede_cita,usuario) or any(
                            abs((datetime.combine(cita.fecha,c.hora)-inicio).total_seconds())<3000 for c in conflictos):
                            error='No puedes tomar esa cita: tienes otra atención o un bloqueo en la agenda.'
                        if not error:
                            cita.funcionario=usuario
                    if error:
                        formulario.add_error(None,error)
                    else:
                        cita.save(update_fields=['funcionario'])
                if not error:
                    cita.estado=estado; cita.save(update_fields=['estado'])
                    registro.estado='Pendiente de valoración jurídica' if requiere_valoracion else 'Confirmada' if estado=='Programada' else dict(formulario.fields['estado'].choices)[estado]
                    if requiere_valoracion:
                        registro.requiere_valoracion=True
                        registro.datos={**registro.datos,'servicio_atencion':'asesoria'}
                    registro.notas_personal=formulario.cleaned_data['notas_personal']
                    registro.save(update_fields=['estado','requiere_valoracion','datos','notas_personal','actualizado'])
                    SeguimientoAdultoMayor.objects.create(registro=registro,funcionario=request.user,
                        estado_anterior=anterior,estado_nuevo=registro.estado,comentario=formulario.cleaned_data['notas_personal'],
                        datos={'fecha':cita.fecha.isoformat(),'hora':cita.hora.isoformat(),'folio':cita.folio_cita})
                    return redirect('adulto_detalle',pk)
    campos=AdultoMayorForm().fields
    def dato_visible(nombre):
        valor=registro.datos.get(nombre)
        campo=campos.get(nombre)
        if isinstance(campo,forms.ChoiceField):
            return dict(campo.choices).get(valor,valor)
        if isinstance(campo,forms.DateField) and valor:
            from django.utils.formats import date_format
            try:
                return date_format(datetime.fromisoformat(str(valor)).date(),'j F Y')
            except ValueError:
                pass
        return valor
    grupos=(
        ('Persona solicitante',('nombre_solicitante','nacimiento_solicitante','edad_solicitante','solicitante','nombre_adulto','parentesco','conocimiento')),
        ('Contacto y domicilio',('telefono','correo','domicilio')),
        ('Motivo y antecedentes de la atención',('servicio','motivo','personas','procedimiento','situacion','documentos','desacuerdos',*(r[0] for r in RIESGOS))),
    )
    secciones=[]
    for titulo,nombres in grupos:
        datos=[('Edad de la persona solicitante' if n=='edad_solicitante' else campos[n].label,dato_visible(n))
               for n in nombres if registro.datos.get(n) not in (None,'')]
        if datos:
            secciones.append((titulo,datos))
    sede=SedeSocial.objects.filter(pk=registro.datos.get('sede_id')).first()
    return render(request,'ventanilla/adulto_detalle.html',{'registro':registro,'solicitud':registro.solicitud,'cita':cita,
        'es_personal':es_personal,'formulario':formulario,'error':error,'secciones':secciones,'aviso':AVISO,'recomendaciones':RECOMENDACIONES,
        'direccion_atencion':registro.datos.get('sede_direccion') or (sede.direccion if sede else '')})
