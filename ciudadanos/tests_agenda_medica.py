from datetime import date, datetime, time
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import AsignacionFuncionario, BloqueoConsultaMedica, Cita, Ciudadano, Direccion, ExpedienteClinico, HorarioConsultaMedica, Solicitud, Tramite


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class AgendaAdministrativaMedicaTests(TestCase):
    def setUp(self):
        self.tramite = Tramite.objects.create(nombre='Cita Médica', es_cita_medica=True,
            direccion=Direccion.objects.create(nombre='DIF Médico'))
        for dia in range(5):
            HorarioConsultaMedica.objects.create(tramite=self.tramite, dia=dia)
        self.personal = Ciudadano.objects.create_user('MEDICAOPQA','medicaop@example.invalid',
            is_staff=True, is_active=True, bienvenida_completada=True)
        self.asignacion = AsignacionFuncionario.objects.create(usuario=self.personal, tramite=self.tramite)
        self.owner = Ciudadano.objects.create_user('PACIENTEOPQA','pacienteop@example.invalid', is_active=True)
        ExpedienteClinico.objects.create(ciudadano=self.owner,edad=30,genero='Mujer',estado_civil='Soltera',
            ocupacion='Otra',escolaridad='Otra',lugar_origen='Atizapán',lugar_residencia='Atizapán',
            domicilio='Domicilio de prueba',telefono='5551234567')
        self.solicitud = Solicitud.objects.create(ciudadano=self.owner, tramite=self.tramite)
        self.url = reverse('asignar_cita_medica',args=[self.solicitud.pk])
        self.bloqueos = reverse('bloqueos_cita_medica',args=[self.tramite.pk])
        reloj = patch('django.utils.timezone.localtime',return_value=datetime(2026,12,8,10,tzinfo=ZoneInfo('America/Mexico_City')))
        reloj.start(); self.addCleanup(reloj.stop)
        self.client.force_login(self.personal)

    def asignar(self, **datos):
        return self.client.post(self.url, {'fecha':'2026-12-09','hora':'09:00',**datos})

    def test_ciudadano_no_reserva_y_reutiliza_solicitud(self):
        self.client.force_login(self.owner)
        agenda = reverse('agendar_cita',args=[self.solicitud.pk])
        self.assertContains(self.client.post(agenda,{'turno':'2026-12-09|09:00'}),'Pendiente de asignación')
        self.assertFalse(Cita.objects.filter(solicitud=self.solicitud).exists())
        self.assertEqual(self.client.post(self.url,{'fecha':'2026-12-09','hora':'09:00'}).status_code,403)
        inicio = reverse('iniciar_tramite',args=[self.tramite.pk])
        self.assertRedirects(self.client.post(inicio,{}),agenda)
        self.assertEqual(Solicitud.objects.filter(ciudadano=self.owner).count(),1)

    def test_asigna_reprograma_sin_duplicar_y_publica_ticket(self):
        self.assertContains(self.asignar(),'Cita asignada')
        cita = Cita.objects.get(solicitud=self.solicitud)
        original = cita.pk, cita.folio_cita
        self.assertContains(self.asignar(hora='10:00'),'Cita asignada')
        cita.refresh_from_db()
        self.assertEqual((cita.pk,cita.folio_cita),original)
        self.assertEqual(cita.hora,time(10))
        self.client.force_login(self.owner)
        ticket = reverse('ticket_cita_medica',args=[self.solicitud.pk])
        self.assertContains(self.client.get(ticket),'10:00')
        self.assertRedirects(self.client.get(reverse('agendar_cita',args=[self.solicitud.pk])),ticket)

    def test_operador_bloquea_sin_borrar_cita_y_rechaza_asignacion(self):
        self.asignar()
        self.assertContains(self.client.post(self.bloqueos,{'desde':'2026-12-09','hasta':'2026-12-09',
            'motivo':'Gira de prueba','accion':'bloquear'}),'Días bloqueados')
        self.assertEqual(Cita.objects.filter(solicitud=self.solicitud).count(),1)
        self.assertContains(self.client.get(self.bloqueos),'Citas que requieren revisión')
        self.assertContains(self.asignar(hora='10:00'),'Ese día está bloqueado')
        bloqueo = BloqueoConsultaMedica.objects.get(tramite=self.tramite)
        self.assertContains(self.client.post(self.bloqueos,{'accion':'retirar','bloqueo':bloqueo.pk}),'Bloqueo retirado')
        self.assertContains(self.asignar(hora='10:00'),'Cita asignada')

    def test_ocupacion_horarios_y_permisos(self):
        Cita.objects.create(ciudadano=self.owner,tramite=self.tramite,fecha=date(2026,12,9),hora=time(9))
        self.assertContains(self.asignar(),'Ese horario ya está ocupado')
        self.assertContains(self.asignar(hora='18:00'),'Selecciona un horario de atención')
        self.assertContains(self.asignar(fecha='2026-12-12'),'Selecciona un horario de atención')
        self.assertContains(self.asignar(fecha='2026-12-08',hora='09:00'),'posteriores a este momento')
        self.asignacion.puede_capturar=False; self.asignacion.save()
        self.assertEqual(self.asignar(hora='10:00').status_code,403)
        self.asignacion.puede_capturar=True;self.asignacion.puede_cancelar=False;self.asignacion.save()
        self.assertContains(self.asignar(hora='10:00'),'Cita asignada')
        self.assertEqual(self.asignar(hora='11:00').status_code,403)
