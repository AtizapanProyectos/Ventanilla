from datetime import date,datetime,time
from unittest.mock import patch
from zoneinfo import ZoneInfo
from django.test import TestCase,override_settings
from django.urls import reverse
from .models import (Ciudadano,Tramite,SedeSocial,HorarioSocial,Solicitud,SolicitudAdultoMayor,Cita,AsignacionFuncionario,BloqueoAdultoMayor)
from .procuraduria import _turnos


@override_settings(STORAGES={'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},'staticfiles':{'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'}})
class AdultoEntregaTests(TestCase):
    def setUp(self):
        self.t=Tramite.objects.get(es_adulto_mayor=True)
        self.sede=SedeSocial.objects.filter(horariosocial__tramite=self.t).first()
        self.u=Ciudadano.objects.create_user('QA-ADULTO-CIUD','qa-adulto-ciud@example.invalid',nombre='Solicitante',apellidos='Prueba',is_active=True,fecha_nacimiento='1990-01-01',telefono_cel='5551234567',calle='Calle',numero='1',colonia='Centro',cp='52900')
        self.staff=Ciudadano.objects.create_user('QA-ADULTO-01','qa-adulto-01@example.invalid',is_staff=True,is_active=True,bienvenida_completada=True)
        AsignacionFuncionario.objects.create(usuario=self.staff,tramite=self.t)
        self.sol=Solicitud.objects.create(tramite=self.t,ciudadano=self.u,estado='Aprobado',folio='TRAM-JURIDICO-PRUEBA')
        self.r=SolicitudAdultoMayor.objects.create(solicitud=self.sol,datos={'nombre_adulto':'Adulta de prueba','sede_id':self.sede.pk,'servicio_atencion':'orientacion','servicio':'orientacion'})
        self.cita=Cita.objects.create(tramite=self.t,ciudadano=self.u,solicitud=self.sol,funcionario=self.staff,fecha=date(2026,11,25),hora=time(9),folio_cita='CITA-JURIDICO-PRUEBA')
        for name,value in [('localdate',date(2026,11,25)),('localtime',datetime(2026,11,25,8,tzinfo=ZoneInfo('America/Mexico_City')))]:
            m=patch('django.utils.timezone.'+name,return_value=value);m.start();self.addCleanup(m.stop)
        self.client.force_login(self.staff)

    def test_precarga_servicios_parentesco_y_sin_documentos(self):
        from .comunitarios_forms import AdultoMayorForm
        self.assertEqual(set(dict(AdultoMayorForm().fields['servicio'].choices)),{'asesoria','orientacion'})
        self.client.force_login(self.u)
        r=self.client.get(reverse('iniciar_tramite',args=[self.t.pk]))
        self.assertContains(r,'Solicitante Prueba');self.assertContains(r,'5551234567')
        self.assertContains(r,'<select name="parentesco"',html=False)
        self.assertContains(r,'No necesitas subir documentos')
        self.assertContains(self.client.get(reverse('adulto_detalle',args=[self.sol.pk])),'Orientación')

    def test_bitacora_preserva_comentarios_y_no_es_publica(self):
        url=reverse('adulto_detalle',args=[self.sol.pk])
        self.client.post(url,{'estado':'Programada','notas_personal':'Primera nota confidencial'})
        self.client.post(url,{'estado':'Atendida','notas_personal':'Segunda nota confidencial'})
        self.assertEqual(self.r.seguimientos.count(),2)
        self.assertContains(self.client.get(url),'Primera nota confidencial')
        self.client.force_login(self.u)
        self.assertNotContains(self.client.get(url),'Primera nota confidencial')
        self.assertTrue(Cita.objects.filter(pk=self.cita.pk,estado='Atendida').exists())

    def test_reprogramar_actualiza_ticket_y_preserva_fecha_anterior(self):
        url=reverse('reprogramar_adulto_mayor',args=[self.cita.pk])
        datos={'sede':self.sede.pk,'fecha':'2026-11-26','hora':'09:50','funcionario':self.staff.pk,'motivo':'Solicitud de cambio de fecha'}
        self.assertRedirects(self.client.post(url,datos),reverse('adulto_detalle',args=[self.sol.pk]))
        self.cita.refresh_from_db();self.assertEqual(self.cita.fecha,date(2026,11,26));self.assertEqual(self.cita.hora,time(9,50))
        e=self.r.seguimientos.get();self.assertEqual(e.datos['anterior']['fecha'],'2026-11-25');self.assertEqual(e.estado_nuevo,'Reprogramada')
        self.assertContains(self.client.post(url,{**datos,'hora':'14:00'}),'fuera de atención')
        self.cita.refresh_from_db();self.assertEqual(self.cita.hora,time(9,50))

    def test_quitar_jueves_y_bloquear_fechas_sin_borrar_citas(self):
        url=reverse('horarios_adulto_mayor')
        hs=list(HorarioSocial.objects.filter(tramite=self.t,sede=self.sede).order_by('dia','inicio'))
        datos={'sede':self.sede.pk,'accion':'horarios','horarios-TOTAL_FORMS':str(len(hs)),'horarios-INITIAL_FORMS':str(len(hs))}
        for i,h in enumerate(hs):
            datos.update({f'horarios-{i}-id':str(h.pk),f'horarios-{i}-dia':str(h.dia),f'horarios-{i}-inicio':h.inicio.isoformat(),f'horarios-{i}-fin':h.fin.isoformat()})
            if h.dia==3:datos[f'horarios-{i}-DELETE']='on'
        self.assertEqual(self.client.post(url,datos).status_code,302)
        self.assertEqual(list(_turnos(self.t,self.sede,date(2026,11,26))),[])
        self.assertTrue(Cita.objects.filter(pk=self.cita.pk).exists())
        self.assertEqual(self.client.post(url,{'sede':self.sede.pk,'accion':'bloquear','desde':'2026-11-27','hasta':'2026-11-27','motivo':'Recorrido institucional'}).status_code,302)
        self.assertEqual(list(_turnos(self.t,self.sede,date(2026,11,27))),[])
        self.assertEqual(BloqueoAdultoMayor.objects.count(),1)

    def test_sin_permiso_no_modifica_horarios_ni_reprograma(self):
        self.staff.asignaciones_operativas.update(puede_capturar=False,puede_cancelar=False)
        self.assertEqual(self.client.post(reverse('horarios_adulto_mayor'),{'sede':self.sede.pk,'accion':'bloquear','desde':'2026-11-27','hasta':'2026-11-27','motivo':'No autorizado'}).status_code,403)
        self.assertEqual(self.client.get(reverse('reprogramar_adulto_mayor',args=[self.cita.pk])).status_code,403)
        self.client.force_login(self.u)
        self.assertEqual(self.client.get(reverse('horarios_adulto_mayor')).status_code,403)

    def test_disponibilidad_consulta_bloqueos_una_vez(self):
        from .agenda_comunitaria import disponibilidad_juridica
        BloqueoAdultoMayor.objects.create(tramite=self.t,sede=self.sede,desde=date(2026,11,26),hasta=date(2026,11,26),motivo='Recorrido de prueba')
        disponibilidad=disponibilidad_juridica(self.sede,date(2026,11,25),date(2026,11,27))
        with self.assertNumQueries(0):
            self.assertEqual(disponibilidad(date(2026,11,26),time(9)),[])
            self.assertEqual(disponibilidad(date(2026,11,26),time(9,50)),[])
