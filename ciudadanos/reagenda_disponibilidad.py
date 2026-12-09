from datetime import datetime,timedelta,time
from django.utils import timezone
from .models import Cita,SedeSocial,HorarioSocial,HorarioComunitario
from .agenda_comunitaria import bloqueado,bloqueo_juridico,abogados_disponibles,personal_juridico
from .citas_medicas import en_ventana

CERRADAS=('Cancelada','Reprogramada')


def horas(configuracion,fecha):
    inicio=datetime.combine(fecha,configuracion.inicio);fin=datetime.combine(fecha,configuracion.fin)
    paso=timedelta(minutes=configuracion.duracion)
    if paso.total_seconds()<=0:return
    while inicio+paso<=fin:
        yield inicio.time()
        inicio+=paso


def opciones(cita,fecha):
    ahora=timezone.localtime();t=cita.tramite
    if fecha<=ahora.date() or not ahora.date()<=fecha<ahora.date()+timedelta(days=28):return []
    resultado=[]
    def agregar(hora,identificador=0,sede=None,horario=None,personal=None):
        if not en_ventana(fecha,hora,ahora):return
        resultado.append(dict(clave=f'{hora.isoformat()}|{identificador}',hora=hora,sede=sede,horario=horario,personal=personal,
            etiqueta=f'{hora:%H:%M}'+(f' · {sede.nombre}' if sede else '')))
    if t.es_centro_comunitario:
        reserva=cita.solicitud.reserva_comunitaria
        if not reserva.horario_id:return []
        qs=HorarioComunitario.objects.filter(actividad_id=reserva.horario.actividad_id,actividad__activa=True,activo=True,sede__activa=True,dia=fecha.weekday()).select_related('sede')
        for h in qs:
            if bloqueado(fecha,h.sede):continue
            ocupadas=h.reservas.filter(solicitud__cita__fecha=fecha).exclude(solicitud__cita__pk=cita.pk).exclude(solicitud__cita__estado__in=CERRADAS).count()
            # Mantener una actividad por participante en cada intervalo.
            existentes=Cita.objects.filter(ciudadano=cita.ciudadano,solicitud__persona_social=cita.solicitud.persona_social,tramite__es_centro_comunitario=True,fecha=fecha).exclude(pk=cita.pk).exclude(estado__in=CERRADAS).select_related('solicitud__reserva_comunitaria')
            choque=any(c.hora<h.fin and time.fromisoformat(c.solicitud.reserva_comunitaria.datos['fin'])>h.inicio for c in existentes)
            if ocupadas<h.cupo and not choque:agregar(h.inicio,h.pk,h.sede,h)
    elif t.servicio_procuraduria or t.servicio_estancia or t.es_adulto_mayor:
        sedes=SedeSocial.objects.filter(activa=True,horariosocial__tramite=t).distinct()
        if t.servicio_estancia:sedes=sedes.filter(pk=cita.solicitud.registro_infantil.sede_id)
        for sede in sedes:
            if bloqueado(fecha,sede) or (t.es_adulto_mayor and bloqueo_juridico(fecha,sede)):continue
            if sede.limite_diario and Cita.objects.filter(turno_social__sede=sede,fecha=fecha).exclude(pk=cita.pk).exclude(estado__in=CERRADAS).count()>=sede.limite_diario:continue
            otras=Cita.objects.filter(turno_social__sede=sede,fecha=fecha).exclude(pk=cita.pk).exclude(estado__in=CERRADAS)
            otras=otras.exclude(tramite__servicio_estancia='') if t.servicio_estancia else otras.filter(tramite=t)
            reservas=list(otras.values_list('hora',flat=True))
            for h in HorarioSocial.objects.filter(tramite=t,sede=sede,dia=fecha.weekday()):
                for hora in horas(h,fecha):
                    if t.es_adulto_mayor:
                        disponibles=abogados_disponibles(fecha,hora,sede,excluir=cita.pk)
                        if not disponibles and not personal_juridico(incluir_inactivos=True).exists():
                            pendientes=Cita.objects.filter(tramite=t,funcionario__isnull=True,fecha=fecha).exclude(pk=cita.pk).exclude(estado__in=CERRADAS)
                            if not any(abs((datetime.combine(fecha,c.hora)-datetime.combine(fecha,hora)).total_seconds())<3000 for c in pendientes):disponibles=[None]
                        if disponibles:agregar(hora,sede.pk,sede,personal=disponibles)
                    else:
                        ocupadas=sum(abs((datetime.combine(fecha,hora)-datetime.combine(fecha,r)).total_seconds())<3600 for r in reservas) if t.servicio_procuraduria=='psicologia' else reservas.count(hora)
                        if ocupadas<h.cupo:agregar(hora,sede.pk,sede)
    else:
        ocupadas=set(Cita.objects.filter(tramite=t,fecha=fecha).exclude(pk=cita.pk).exclude(estado__in=CERRADAS).values_list('hora',flat=True))
        if t.es_cita_dental:
            for hora in t.turnos_medicos.filter(dia_semana=fecha.weekday()).values_list('hora',flat=True):
                if hora not in ocupadas:agregar(hora)
        else:
            if t.es_cita_medica:
                if t.bloqueos_consulta.filter(desde__lte=fecha,hasta__gte=fecha).exists():return []
                configuracion=t.horarios_consulta.filter(dia=fecha.weekday())
            elif t.es_servicio_social:
                if t.bloqueos_cita_social.filter(desde__lte=fecha,hasta__gte=fecha).exists():return []
                configuracion=t.horarios_cita_social.filter(dia=fecha.weekday())
            elif t.es_alta_proveedor:configuracion=t.horarios_proveedor.filter(dia=fecha.weekday())
            else:return []
            for h in configuracion:
                for hora in horas(h,fecha):
                    if hora not in ocupadas:agregar(hora)
    # No ofrecer la fecha y hora actuales como una reprogramación.
    return [o for o in resultado if not (fecha==cita.fecha and o['hora']==cita.hora and
        (not o['sede'] or (cita.turno_social_id and cita.turno_social.sede_id==o['sede'].pk) or
         (t.es_adulto_mayor and cita.solicitud.adulto_mayor.datos.get('sede_id')==o['sede'].pk) or
         (t.es_centro_comunitario and cita.solicitud.reserva_comunitaria.horario_id==o['horario'].pk)))]
