from datetime import date,time
from django.test import TestCase,override_settings
from django.urls import reverse
from django.core.exceptions import ValidationError
from .models import (Ciudadano,Tramite,SedeSocial,ControlEstancia,SalaEstancia,AsignacionFuncionario,
    PersonaSocial,Solicitud,RegistroInfantil,Cita,TurnoSocial,DocumentoInfantil)
from .sedes_estancias import estado_recepcion


@override_settings(STORAGES={'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},'staticfiles':{'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'}})
class EstanciasAccesosTests(TestCase):
    def setUp(self):
        self.t=Tramite.objects.get(servicio_estancia='cita')
        self.inscripcion=Tramite.objects.get(servicio_estancia='inscripcion')
        self.a=SedeSocial.objects.create(nombre='Estancia de prueba A',direccion='Dirección A')
        self.b=SedeSocial.objects.create(nombre='Estancia de prueba B',direccion='Dirección B')
        self.ca=ControlEstancia.objects.create(sede=self.a)
        self.cb=ControlEstancia.objects.create(sede=self.b)
        self.ciudadano=Ciudadano.objects.create_user('QA-EST-CIUD','qa-est-ciud@example.invalid',is_active=True)
        self.persona=PersonaSocial.objects.create(responsable=self.ciudadano,clave='menor',nombre='Menor de prueba',fecha_nacimiento=date(2022,1,1))
        self.registros=[]
        for n,s in enumerate((self.a,self.b)):
            sol=Solicitud.objects.create(ciudadano=self.ciudadano,persona_social=self.persona,tramite=self.t,estado='Aprobado',folio='TRAM-EST-PRUEBA-'+str(n))
            self.registros.append(RegistroInfantil.objects.create(solicitud=sol,sede=s,datos={'nombre':'Menor de prueba'}))
        self.directora=self.usuario('DIRECTORA',False,self.a)
        self.lesly=self.usuario('LESLY',True)
        self.veronica=self.usuario('VERONICA',False)

    def usuario(self,codigo,gestiona,sede=None):
        u=Ciudadano.objects.create_user('QA-EST-'+codigo,'qa-est-'+codigo.lower()+'@example.invalid',is_staff=True,is_active=True,bienvenida_completada=True)
        for t in (self.t,self.inscripcion):
            a=AsignacionFuncionario.objects.create(usuario=u,tramite=t,todas_las_sedes=sede is None,puede_gestionar_cupos=gestiona,
                puede_capturar=gestiona,puede_validar=gestiona,puede_finalizar=gestiona,puede_cancelar=gestiona)
            if sede:a.sedes.add(sede)
        return u

    def test_directora_solo_su_estancia_y_archivos(self):
        self.client.force_login(self.directora)
        r=self.client.get(reverse('panel_funcionario'))
        self.assertContains(r,'TRAM-EST-PRUEBA-0')
        self.assertNotContains(r,'TRAM-EST-PRUEBA-1')
        self.assertEqual(self.client.get(reverse('infantil_detalle',args=[self.registros[1].solicitud_id])).status_code,403)
        doc=DocumentoInfantil.objects.create(registro=self.registros[1],tipo='test',nombre='test.pdf',contenido=b'%PDF')
        self.assertEqual(self.client.get(reverse('infantil_archivo',args=['documento',doc.pk])).status_code,403)
        self.assertEqual(self.client.get(reverse('panel_estancias')+'?control='+str(self.cb.pk)).status_code,404)
        self.assertContains(self.client.get(reverse('panel_estancias')),'Estancia de prueba A')

    def test_monitoreo_no_puede_modificar_ni_por_post_manual(self):
        self.client.force_login(self.veronica)
        r=self.client.get(reverse('panel_funcionario'))
        self.assertContains(r,'TRAM-EST-PRUEBA-0');self.assertContains(r,'TRAM-EST-PRUEBA-1')
        detalle=reverse('infantil_detalle',args=[self.registros[0].solicitud_id])
        self.assertNotContains(self.client.get(detalle),'Guardar captura')
        for accion in ('guardar','atender','corregir','archivar','inscribir'):
            self.assertEqual(self.client.post(detalle,{'accion':accion,'observaciones':'No autorizado'}).status_code,403)
        self.assertEqual(self.client.post(reverse('panel_estancias'),{'control':self.ca.pk,'accion':'pausar_todas'}).status_code,403)
        self.registros[0].refresh_from_db();self.assertEqual(self.registros[0].observaciones,'')

    def test_coordinacion_pausa_y_reabre_sin_cancelar_citas(self):
        self.client.force_login(self.lesly)
        turno=TurnoSocial.objects.create(tramite=self.t,sede=self.a,fecha=date(2027,1,4),hora=time(9))
        cita=Cita.objects.create(solicitud=self.registros[0].solicitud,ciudadano=self.ciudadano,tramite=self.t,turno_social=turno,fecha=turno.fecha,hora=turno.hora,folio_cita='CITA-EST-PAUSA')
        self.assertEqual(self.client.post(reverse('panel_estancias'),{'control':self.ca.pk,'accion':'pausar_todas'}).status_code,302)
        self.assertFalse(estado_recepcion(self.a)[0])
        cita.refresh_from_db();self.assertEqual(cita.estado,'Programada')
        self.client.force_login(self.ciudadano)
        self.assertContains(self.client.get(reverse('social_agenda',args=[self.registros[1].solicitud_id])),'Recepción temporalmente pausada')
        self.assertEqual(self.client.get(reverse('infantil_detalle',args=[self.registros[0].solicitud_id])).status_code,200)
        self.assertContains(self.client.get(reverse('iniciar_tramite',args=[self.t.pk])),'Recepción temporalmente pausada')
        self.assertContains(self.client.get(reverse('iniciar_tramite',args=[self.inscripcion.pk])),'Recepción temporalmente pausada')
        portal=self.client.get(reverse('inicio'))
        for t in (self.t,self.inscripcion):
            self.assertNotContains(portal,'href="'+reverse('iniciar_tramite',args=[t.pk])+'"')
        self.assertContains(portal,'Temporalmente suspendido por disponibilidad de cupos')
        self.client.force_login(self.lesly)
        self.client.post(reverse('panel_estancias'),{'control':self.ca.pk,'accion':'abrir_todas'})
        self.assertTrue(estado_recepcion(self.a)[0])

    def test_cupos_reales_umbral_y_matricula_automatica(self):
        sala=SalaEstancia.objects.create(control=self.ca,nombre='Maternal',capacidad=10,matricula_reportada=7)
        self.assertTrue(estado_recepcion(self.a)[0])
        self.ca.cupos_confirmados=True;self.ca.save()
        self.assertTrue(estado_recepcion(self.a)[0])
        r=self.registros[0];r.sala=sala;r.estado='Inscrito';r.save()
        self.assertEqual(sala.matricula,8);self.assertEqual(sala.disponibles,2)
        self.assertFalse(estado_recepcion(self.a)[0])
        sala.capacidad=7
        with self.assertRaises(ValidationError):sala.full_clean()

    def test_actualizacion_cupos_requiere_salas_y_respeta_totales(self):
        self.client.force_login(self.lesly)
        datos={'control':self.ca.pk,'cupos_confirmados':'on','salas-TOTAL_FORMS':'1','salas-INITIAL_FORMS':'0',
               'salas-0-nombre':'Maternal','salas-0-capacidad':'10','salas-0-matricula_reportada':'6'}
        self.assertEqual(self.client.post(reverse('panel_estancias'),datos).status_code,302)
        self.ca.refresh_from_db();self.assertTrue(self.ca.cupos_confirmados)
        self.assertEqual(self.ca.salas.get().disponibles,4)
        self.assertEqual(self.client.get(reverse('panel_estancias')+'?control='+str(self.cb.pk)).status_code,200)

    def test_finalizacion_rechaza_sala_sin_cupo(self):
        from unittest.mock import patch
        sala=SalaEstancia.objects.create(control=self.ca,nombre='Sala llena',capacidad=10,matricula_reportada=10)
        self.ca.cupos_confirmados=True;self.ca.save()
        r=self.registros[0];r.solicitud.tramite=self.inscripcion;r.solicitud.save()
        Cita.objects.create(solicitud=r.solicitud,ciudadano=self.ciudadano,tramite=self.inscripcion,fecha=date(2027,1,4),hora=time(9),folio_cita='CITA-EST-SALA-LLENA')
        self.client.force_login(self.lesly)
        with patch('ciudadanos.infantiles_documentos.generar') as generar:
            respuesta=self.client.post(reverse('infantil_detalle',args=[r.solicitud_id]),{'accion':'inscribir','sala':sala.pk,'titular_sala':'Responsable de prueba','observaciones':''})
            self.assertContains(respuesta,'Esta sala ya no tiene espacios disponibles')
            generar.assert_not_called()
        r.refresh_from_db();self.assertNotEqual(r.estado,'Inscrito')

    def test_revocar_un_tramite_tambien_oculta_sus_registros_del_panel(self):
        self.client.force_login(self.veronica)
        url=reverse('panel_estancias')+'?control='+str(self.ca.pk)
        self.assertContains(self.client.get(url),'TRAM-EST-PRUEBA-0')
        self.veronica.asignaciones_operativas.filter(tramite=self.t).delete()
        self.assertNotContains(self.client.get(url),'TRAM-EST-PRUEBA-0')

    def test_recordatorio_y_carga_de_varias_salas_solo_coordinacion(self):
        self.client.force_login(self.lesly)
        self.assertContains(self.client.get(reverse('panel_funcionario')),'Recuerda cargar tus cupos de Inscripción a Estancias Infantiles')
        self.assertContains(self.client.get(reverse('panel_estancias')),'Cargar cupos por sala')
        datos={'control':self.ca.pk,'cupos_confirmados':'on','salas-TOTAL_FORMS':'2','salas-INITIAL_FORMS':'0',
            'salas-0-nombre':'Maternal','salas-0-capacidad':'10','salas-0-matricula_reportada':'6',
            'salas-1-nombre':'Preescolar','salas-1-capacidad':'15','salas-1-matricula_reportada':'12'}
        self.assertEqual(self.client.post(reverse('panel_estancias'),datos).status_code,302)
        self.assertEqual(self.ca.salas.count(),2)
        self.assertEqual(sum(s.disponibles for s in self.ca.salas.all()),7)
        self.assertNotContains(self.client.get(reverse('panel_estancias')+'?control='+str(self.ca.pk)),'Aún no se ha capturado el cuadro de salas')
        self.client.force_login(self.directora)
        panel=self.client.get(reverse('panel_funcionario'))
        self.assertNotContains(panel,'Recuerda cargar tus cupos')
        self.assertNotContains(self.client.get(reverse('panel_estancias')),'data-agregar-sala')
        self.assertEqual(self.client.post(reverse('panel_estancias'),datos).status_code,403)
