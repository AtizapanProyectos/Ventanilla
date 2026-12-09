from datetime import date, datetime, time
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse

from .models import (ActividadComunitaria, ArchivoRequisito, BloqueoAgenda, Cita, Ciudadano,
                     HorarioComunitario, PersonaSocial, ReservaComunitaria, Solicitud, Tramite)


@override_settings(STORAGES={'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},
    'staticfiles':{'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'}})
class CentrosComunitariosTests(TestCase):
    def setUp(self):
        self.user=Ciudadano.objects.create_user('CDCQA','cdc@example.com',nombre='Persona',apellidos='de prueba',is_active=True)
        self.otro=Ciudadano.objects.create_user('CDCOTRO','otro@example.com',is_active=True)
        self.staff=Ciudadano.objects.create_user('CDCSTAFF','staff@example.com',is_active=True,is_staff=True, bienvenida_completada=True)
        self.staff.groups.add(Group.objects.get(name='Centros de Desarrollo Comunitario'))
        self.tramite=Tramite.objects.get(es_centro_comunitario=True)
        self.horario=HorarioComunitario.objects.get(actividad__nombre='Manualidades',dia=0)
        self.horario.cupo=1;self.horario.activo=True;self.horario.save()
        self.fecha=date(2026,11,30)
        self.ahora=datetime(2026,11,30,8,tzinfo=ZoneInfo('America/Mexico_City'))
        m=patch('django.utils.timezone.localtime',side_effect=lambda *args,**kwargs:self.ahora);m.start();self.addCleanup(m.stop)
        m=patch('django.utils.timezone.localdate',return_value=self.fecha);m.start();self.addCleanup(m.stop)
        self.client.force_login(self.user)

    def reservar(self, **extras):
        datos={'actividad':self.horario.actividad_id,'horario_fecha':f'{self.horario.pk}|{self.fecha.isoformat()}'}
        datos.update(extras)
        return self.client.post(reverse('iniciar_tramite',args=[self.tramite.pk]),datos)

    def test_sin_documentos_cupo_idempotencia_y_cancelacion(self):
        pagina=self.client.get(reverse('iniciar_tramite',args=[self.tramite.pk]),{'actividad':self.horario.actividad_id})
        self.assertContains(pagina,'Sin carga de documentos')
        self.assertNotContains(pagina,'type="file"')
        self.assertEqual(self.reservar().status_code,302)
        reserva=ReservaComunitaria.objects.get()
        detalle=reverse('cdc_detalle',args=[reserva.solicitud_id])
        self.assertRedirects(self.reservar(),detalle)
        self.assertEqual(ReservaComunitaria.objects.count(),1)
        self.assertEqual(ArchivoRequisito.objects.count(),0)
        self.assertEqual(reserva.solicitud.cita.estado,'Pendiente')
        self.client.force_login(self.otro)
        self.assertContains(self.reservar(),'Se ocuparon los lugares')
        self.assertEqual(self.client.get(detalle).status_code,404)
        self.client.force_login(self.user)
        self.assertRedirects(self.client.post(detalle,{'accion':'cancelar'}),detalle)
        self.client.force_login(self.otro)
        self.assertEqual(self.reservar().status_code,302)

    def test_asistencia_permisos_fecha_confirmacion_y_panel(self):
        self.reservar();reserva=ReservaComunitaria.objects.get();url=reverse('cdc_detalle',args=[reserva.solicitud_id])
        self.assertEqual(self.client.post(url,{'accion':'asistio'}).status_code,403)
        self.assertEqual(self.client.get(reverse('cdc_asistencia')).status_code,403)
        self.client.force_login(self.staff)
        self.assertContains(self.client.get(reverse('panel_funcionario')),'Reserva y asistencia')
        self.assertRedirects(self.client.post(url,{'accion':'confirmar'}),url)
        reserva.solicitud.cita.refresh_from_db();self.assertEqual(reserva.solicitud.cita.estado,'Programada')
        respuesta=self.client.post(url,{'accion':'asistio','lista':'1'})
        self.assertRedirects(respuesta,reverse('cdc_asistencia')+'?fecha=2026-11-30')
        reserva.solicitud.cita.refresh_from_db();self.assertEqual(reserva.solicitud.cita.estado,'Atendida')
        self.assertEqual(reserva.solicitud.cita.funcionario,self.staff)
        self.assertContains(self.client.post(url,{'accion':'ausente'}),'ya está cerrada')

    def test_bloqueos_fechas_manipuladas_y_programacion_inactiva(self):
        self.assertContains(self.reservar(horario_fecha=f'{self.horario.pk}|2026-12-01'),'no está disponible')
        self.assertContains(self.reservar(horario_fecha=f'{self.horario.pk}|2027-11-29'),'no está disponible')
        BloqueoAgenda.objects.create(sede=self.horario.sede,desde=self.fecha,hasta=self.fecha,motivo='Suspensión')
        self.assertContains(self.reservar(),'no está disponible')
        BloqueoAgenda.objects.all().delete()
        self.horario.activo=False;self.horario.save()
        self.assertContains(self.reservar(),'no está disponible')
        self.assertFalse(ReservaComunitaria.objects.exists())

    def test_participante_no_ajeno_ni_actividades_superpuestas(self):
        persona=PersonaSocial.objects.create(responsable=self.otro,clave='otro',nombre='Otro menor',fecha_nacimiento='2020-01-01')
        self.assertEqual(self.reservar(persona=persona.pk).status_code,404)
        self.reservar()
        otra=ActividadComunitaria.objects.create(nombre='Otra actividad')
        horario=HorarioComunitario.objects.create(actividad=otra,sede=self.horario.sede,dia=0,inicio=time(10,30),fin=time(12),cupo=10)
        self.assertContains(self.reservar(actividad=otra.pk,horario_fecha=f'{horario.pk}|2026-11-30'),'no se cruce')

    def test_comprobante_conserva_datos_y_eliminacion_cascada_ciudadano(self):
        self.horario.confirmado=True;self.horario.save()
        self.reservar();reserva=ReservaComunitaria.objects.get()
        self.assertEqual(reserva.solicitud.cita.estado,'Programada')
        self.horario.actividad.nombre='Nombre nuevo';self.horario.actividad.save()
        self.horario.delete()
        reserva.refresh_from_db();self.assertIsNone(reserva.horario_id)
        self.assertContains(self.client.get(reverse('cdc_detalle',args=[reserva.solicitud_id])),'Manualidades')
        self.user.delete()
        self.assertFalse(ReservaComunitaria.objects.exists())
        self.assertFalse(Cita.objects.filter(tramite=self.tramite).exists())

    def test_horarios_invalidos_y_duplicados(self):
        horario=HorarioComunitario(actividad=self.horario.actividad,sede=self.horario.sede,dia=0,inicio=time(10),fin=time(9),cupo=0)
        with self.assertRaises(ValidationError):horario.full_clean()
        horario.fin=time(11);horario.cupo=15
        with self.assertRaises(ValidationError):horario.full_clean()

    def test_observaciones_internas_y_notas_despues_de_inasistencia(self):
        self.reservar();reserva=ReservaComunitaria.objects.get();url=reverse('cdc_detalle',args=[reserva.solicitud_id])
        self.client.force_login(self.staff)
        self.assertRedirects(self.client.post(url,{'accion':'nota','comentario':'Pago pendiente del mes'}),url)
        self.assertRedirects(self.client.post(url,{'accion':'ausente'}),url)
        self.assertRedirects(self.client.post(url,{'accion':'nota','comentario':'Seguimiento después de la inasistencia'}),url)
        self.assertEqual(reserva.notas.count(),3)
        self.assertContains(self.client.get(url),'Pago pendiente del mes')
        reserva.solicitud.cita.refresh_from_db();self.assertEqual(reserva.solicitud.cita.estado,'No asistió')
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(url),'Pago pendiente del mes')
        self.assertNotContains(self.client.get(url),'Observaciones administrativas internas')
        self.assertEqual(self.client.post(url,{'accion':'nota','comentario':'No autorizado'}).status_code,403)

    def test_consulta_global_y_filtros_por_sede_y_actividad(self):
        from .models import SedeSocial,AsignacionFuncionario
        self.reservar()
        otra=ActividadComunitaria.objects.create(nombre='Actividad en otra sede')
        sede=SedeSocial.objects.create(nombre='Otra sede CDC de prueba')
        h=HorarioComunitario.objects.create(actividad=otra,sede=sede,dia=0,inicio=time(14),fin=time(15),cupo=10)
        self.client.force_login(self.otro)
        self.reservar(actividad=otra.pk,horario_fecha=f'{h.pk}|{self.fecha.isoformat()}')
        AsignacionFuncionario.objects.create(usuario=self.staff,tramite=self.tramite,todas_las_sedes=True)
        self.client.force_login(self.staff)
        url=reverse('cdc_asistencia')
        r=self.client.get(url);self.assertEqual(r.context['reservas'].count(),2)
        self.assertContains(r,'Imprimir lista de asistencia')
        self.assertEqual(self.client.get(url,{'sede':sede.pk}).context['reservas'].count(),1)
        self.assertEqual(self.client.get(url,{'actividad':otra.pk}).context['reservas'].count(),1)
        self.assertContains(r,'captúrala después desde una conexión central')

    def test_permiso_capturar_notas_es_revocable(self):
        from .models import AsignacionFuncionario
        self.reservar();reserva=ReservaComunitaria.objects.get();url=reverse('cdc_detalle',args=[reserva.solicitud_id])
        AsignacionFuncionario.objects.create(usuario=self.staff,tramite=self.tramite,puede_capturar=False)
        self.client.force_login(self.staff)
        self.assertNotContains(self.client.get(url),'Guardar observación')
        self.assertEqual(self.client.post(url,{'accion':'nota','comentario':'No autorizado'}).status_code,403)
        self.assertFalse(reserva.notas.exists())
