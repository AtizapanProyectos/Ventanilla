from datetime import date,datetime,time
from unittest.mock import patch
from zoneinfo import ZoneInfo
from django.test import TestCase,override_settings
from django.urls import reverse
from .models import (Cita,Ciudadano,Tramite,Solicitud,PersonaSocial,RegistroInfantil,SolicitudAdultoMayor,
    HorarioSocial,HorarioComunitario,ReservaComunitaria,AsignacionFuncionario,TurnoSocial,ConstanciaInasistenciaSocial,HorarioConsultaMedica,TurnoMedico)
from .citas_generales import destino
from .reagenda_disponibilidad import opciones


@override_settings(STORAGES={'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},'staticfiles':{'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'}})
class CitasGeneralesTests(TestCase):
    def setUp(self):
        dental=Tramite.objects.get(es_cita_dental=True)
        med,_=Tramite.objects.get_or_create(nombre='Cita Médica',defaults={'direccion':dental.direccion,'es_cita_medica':True})
        for dia in range(5):HorarioConsultaMedica.objects.get_or_create(tramite=med,dia=dia,defaults={'inicio':time(9),'fin':time(18),'duracion':30})
        for dia in (0,1):TurnoMedico.objects.get_or_create(tramite=dental,dia_semana=dia,hora=time(9))
        self.u=Ciudadano.objects.create_user('QA-CITAS-OWNER','qa-citas-owner@example.invalid',nombre='Persona',apellidos='De prueba',is_active=True)
        self.otro=Ciudadano.objects.create_user('QA-CITAS-OTRO','qa-citas-otro@example.invalid',is_active=True)
        self.admin=Ciudadano.objects.create_superuser('QA-CITAS-ADMIN','qa-citas-admin@example.invalid',nombre='Responsable',apellidos='DIF')
        self.persona=PersonaSocial.objects.create(responsable=self.u,clave='titular',nombre='Persona De prueba',fecha_nacimiento=date(1980,1,1))
        self.hoy=date(2026,12,7);self.ahora=datetime(2026,12,7,10,tzinfo=ZoneInfo('America/Mexico_City'))
        for nombre,valor in [('localdate',self.hoy),('localtime',self.ahora)]:
            p=patch('django.utils.timezone.'+nombre,return_value=valor);p.start();self.addCleanup(p.stop)
        self.client.force_login(self.u)
        self.n=0

    def crear(self,t):
        self.n+=1
        sol=Solicitud.objects.create(ciudadano=self.u,tramite=t,persona_social=self.persona,estado='Aprobado',folio='TRAM-GENERAL-'+str(self.n),
            datos_sociales={'nombre':self.persona.nombre,'fecha_nacimiento':'1980-01-01','curp':self.u.pk,'telefono':'5551234567','correo':self.u.email},
            datos_proveedor={'nombre_proveedor':'Proveedor de prueba','rfc':'PRUEBA'})
        kwargs={};hora=time(9)
        if t.servicio_procuraduria or t.servicio_estancia or t.es_adulto_mayor:
            h=HorarioSocial.objects.filter(tramite=t,dia=0).first();self.assertIsNotNone(h)
            hora=h.inicio
            if t.es_adulto_mayor:
                SolicitudAdultoMayor.objects.create(solicitud=sol,datos={'nombre_adulto':'Persona adulta mayor','sede_id':h.sede_id,'sede_nombre':h.sede.nombre,'servicio_atencion':'asesoria'})
                AsignacionFuncionario.objects.get_or_create(usuario=self.admin,tramite=t)
                kwargs['funcionario']=self.admin
            else:
                turno,_=TurnoSocial.objects.get_or_create(tramite=t,sede=h.sede,fecha=date(2026,12,14),hora=hora)
                kwargs['turno_social']=turno
                if t.servicio_estancia:RegistroInfantil.objects.create(solicitud=sol,sede=h.sede,datos={'nombre':self.persona.nombre})
                if t.servicio_procuraduria=='socioeconomico':sol.sede_atencion=h.sede;sol.save(update_fields=['sede_atencion'])
        elif t.es_centro_comunitario:
            h=HorarioComunitario.objects.first()
            h2,_=HorarioComunitario.objects.get_or_create(actividad=h.actividad,sede=h.sede,dia=1,inicio=time(14),fin=time(15),defaults={'cupo':15,'confirmado':True})
            hora=h.inicio
            ReservaComunitaria.objects.create(solicitud=sol,horario=h,datos={'participante':self.persona.nombre,'actividad':h.actividad.nombre,'sede':h.sede.nombre,'fin':h.fin.isoformat(),'costo':h.actividad.costo})
        return Cita.objects.create(solicitud=sol,ciudadano=self.u,tramite=t,fecha=date(2026,12,14),hora=hora,folio_cita='CITA-GENERAL-'+str(self.n),**kwargs)

    def tramites(self):
        return Tramite.objects.filter(pk__in=[t.pk for t in Tramite.objects.all() if t.es_cita_medica or t.es_servicio_social or t.es_alta_proveedor or t.servicio_procuraduria or t.servicio_estancia or t.es_adulto_mayor or t.es_centro_comunitario])

    def test_reprogramacion_y_aviso_en_los_diez_tramites_dif(self):
        ts=self.tramites();self.assertEqual(ts.count(),10)
        for t in ts:
            with self.subTest(tramite=t.nombre):
                cita=self.crear(t)
                comprobante=self.client.get(destino(cita))
                self.assertContains(comprobante,'Tolerancia máxima: 10 minutos.')
                self.assertContains(comprobante,'Si no te presentas dentro de ese tiempo, perderás tu cita.')
                self.assertContains(comprobante,reverse('reprogramar_cita_ciudadano',args=[cita.pk]))
                fecha=date(2026,12,18) if t.servicio_procuraduria=='socioeconomico' else date(2026,12,15)
                turnos=opciones(cita,fecha);self.assertTrue(turnos,t.nombre)
                nuevo=turnos[0]
                respuesta=self.client.post(reverse('reprogramar_cita_ciudadano',args=[cita.pk]),{'fecha':fecha.isoformat(),'turno':nuevo['clave'],'motivo':'Cambio solicitado de prueba'})
                self.assertEqual(respuesta.status_code,302)
                cita.refresh_from_db();self.assertEqual(cita.fecha,fecha);self.assertEqual(cita.hora,nuevo['hora'])
                self.assertEqual(Cita.objects.filter(solicitud=cita.solicitud).count(),1)
                evento=cita.bitacora_general.last();self.assertEqual(evento.actor,self.u)
                self.assertEqual(evento.anterior['fecha'],'2026-12-14')
                self.assertEqual(evento.actual['fecha'],fecha.isoformat())
                self.assertEqual(cita.asistencia,'Pendiente')

    def test_asistencia_todas_las_citas_y_bitacora_con_autor(self):
        for t in self.tramites():
            with self.subTest(tramite=t.nombre):
                cita=self.crear(t);self.client.force_login(self.admin)
                respuesta=self.client.post(reverse('asistencia_general',args=[cita.pk]),{'asistencia':'Asistió','observaciones':'Llegada registrada para el DIF'})
                self.assertEqual(respuesta.status_code,302)
                cita.refresh_from_db();self.assertEqual(cita.asistencia,'Asistió');self.assertEqual(cita.estado,'Programada')
                self.assertEqual(cita.bitacora_general.last().actor,self.admin)
                self.assertIn('Llegada registrada',cita.bitacora_general.last().comentario)
                self.client.force_login(self.u)
                self.assertEqual(self.client.get(reverse('asistencia_general',args=[cita.pk])).status_code,403)
                self.assertContains(self.client.get(reverse('reprogramar_cita_ciudadano',args=[cita.pk])),'ya no está disponible')

    def test_limite_dia_anterior_y_rechazo_el_mismo_dia(self):
        t=Tramite.objects.get(es_cita_medica=True,es_cita_dental=False,es_servicio_social=False)
        cita=self.crear(t);url=reverse('reprogramar_cita_ciudadano',args=[cita.pk])
        with patch('django.utils.timezone.localdate',return_value=date(2026,12,13)),patch('django.utils.timezone.localtime',return_value=datetime(2026,12,13,23,59,tzinfo=ZoneInfo('America/Mexico_City'))):
            self.assertTrue(cita.puede_reprogramar)
        with patch('django.utils.timezone.localdate',return_value=date(2026,12,14)),patch('django.utils.timezone.localtime',return_value=datetime(2026,12,14,0,0,tzinfo=ZoneInfo('America/Mexico_City'))):
            self.assertFalse(cita.puede_reprogramar)
            r=self.client.post(url,{'fecha':'2026-12-15','turno':'09:00:00|0'})
            self.assertContains(r,'La reprogramación ya no está disponible')
        cita.refresh_from_db();self.assertEqual(cita.fecha,date(2026,12,14))

    def test_no_se_puede_mover_cita_ajena_ni_ocupada(self):
        t=Tramite.objects.get(es_cita_dental=True);cita=self.crear(t)
        url=reverse('reprogramar_cita_ciudadano',args=[cita.pk]);turnos=opciones(cita,date(2026,12,15))
        self.assertTrue(turnos)
        self.client.force_login(self.otro);self.assertEqual(self.client.get(url).status_code,404)
        self.client.force_login(self.u)
        with patch('ciudadanos.citas_generales.opciones',side_effect=[turnos,[]]):
            r=self.client.post(url,{'fecha':'2026-12-15','turno':turnos[0]['clave']})
            self.assertContains(r,'ya no está disponible')
        cita.refresh_from_db();self.assertEqual(cita.fecha,date(2026,12,14))

    def test_estados_antiguos_guardan_asistencia_y_no_pierden_historial(self):
        cita=self.crear(Tramite.objects.get(es_cita_dental=True))
        cita.estado='Atendida';cita.save(update_fields=['estado'])
        cita.refresh_from_db();self.assertEqual(cita.asistencia,'Asistió')
        self.assertEqual(cita.bitacora_general.count(),2)
        self.assertFalse(cita.puede_reprogramar)

    def test_inasistencia_general_y_constancia_social_con_tolerancia(self):
        socio=Tramite.objects.get(servicio_procuraduria='socioeconomico');cita=self.crear(socio)
        cita.fecha=date(2026,12,7);cita.hora=time(9);cita.save(update_fields=['fecha','hora'])
        self.client.force_login(self.admin)
        r=self.client.post(reverse('asistencia_general',args=[cita.pk]),{'asistencia':'No asistió','observaciones':'No se presentó dentro de tolerancia'})
        self.assertEqual(r.status_code,302)
        self.assertTrue(ConstanciaInasistenciaSocial.objects.filter(cita=cita).exists())
        cita.refresh_from_db();self.assertEqual(cita.asistencia,'No asistió')
        self.assertEqual(cita.bitacora_general.last().actor,self.admin)

    def test_ambito_de_funcionario_y_de_sede_se_respeta(self):
        t=Tramite.objects.get(servicio_procuraduria='socioeconomico');cita=self.crear(t)
        staff=Ciudadano.objects.create_user('QA-CITAS-STAFF','qa-citas-staff@example.invalid',is_active=True,is_staff=True,bienvenida_completada=True)
        a=AsignacionFuncionario.objects.create(usuario=staff,tramite=t)
        sedes=HorarioSocial.objects.filter(tramite=t).exclude(sede=cita.turno_social.sede).values_list('sede_id',flat=True)
        a.sedes.add(sedes.first())
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse('asistencia_general',args=[cita.pk])).status_code,403)
        a.sedes.set([cita.turno_social.sede]);self.assertEqual(self.client.get(reverse('asistencia_general',args=[cita.pk])).status_code,200)
        a.puede_finalizar=False;a.save()
        self.assertEqual(self.client.post(reverse('asistencia_general',args=[cita.pk]),{'asistencia':'Asistió'}).status_code,403)

    def test_permiso_clinico_solo_lectura_no_registra_asistencia(self):
        from django.contrib.auth.models import Permission
        t=Tramite.objects.get(es_cita_dental=True);cita=self.crear(t)
        staff=Ciudadano.objects.create_user('QA-CITA-LECTOR','qa-cita-lector@example.invalid',is_active=True,is_staff=True,bienvenida_completada=True)
        a=AsignacionFuncionario.objects.create(usuario=staff,tramite=t,personalizar_permisos=True)
        a.permisos_personalizados.add(Permission.objects.get(codename='view_cita',content_type__app_label='ciudadanos'))
        self.client.force_login(staff);url=reverse('asistencia_general',args=[cita.pk])
        self.assertNotContains(self.client.get(url),'Guardar asistencia en bitácora')
        self.assertEqual(self.client.post(url,{'asistencia':'Asistió'}).status_code,403)

    def test_reprogramacion_administrativa_reinicia_asistencia_sin_borrar_registro(self):
        cita=self.crear(Tramite.objects.get(es_cita_dental=True))
        cita.asistencia='Asistió';cita.save(update_fields=['asistencia'])
        cita.fecha=date(2026,12,15);cita.save(update_fields=['fecha'])
        cita.refresh_from_db();self.assertEqual(cita.asistencia,'Pendiente')
        evento=cita.bitacora_general.last();self.assertEqual(evento.anterior['asistencia'],'Asistió');self.assertEqual(evento.actual['asistencia'],'Pendiente')

    def test_identidad_institucional_se_conserva_aunque_se_elimine_la_cuenta_staff(self):
        cita=self.crear(Tramite.objects.get(es_cita_dental=True))
        codigo=self.admin.pk;self.client.force_login(self.admin)
        self.client.post(reverse('asistencia_general',args=[cita.pk]),{'asistencia':'Asistió'})
        evento=cita.bitacora_general.last();self.assertEqual(evento.actual['responsable']['usuario'],codigo)
        self.admin.delete();evento.refresh_from_db()
        self.assertIsNone(evento.actor_id)
        self.assertEqual(evento.actual['responsable']['usuario'],codigo)
        self.assertEqual(evento.actual['responsable']['nombre'],'Responsable DIF')

    def test_bitacora_no_bloquea_el_borrado_explicito_en_cascada_del_administrador(self):
        self.crear(Tramite.objects.get(es_cita_dental=True));self.client.force_login(self.admin)
        respuesta=self.client.get(reverse('admin:ciudadanos_ciudadano_delete',args=[self.u.pk]))
        self.assertEqual(respuesta.status_code,200)
        self.assertFalse(respuesta.context['perms_lacking'])
        self.assertFalse(respuesta.context['protected'])
