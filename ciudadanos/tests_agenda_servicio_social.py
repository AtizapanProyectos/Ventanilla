from datetime import datetime
from unittest.mock import patch
from zoneinfo import ZoneInfo
from django.test import TestCase, override_settings
from django.urls import reverse
from .models import (ArchivoRequisito, AsignacionFuncionario, BloqueoCitaServicioSocial,
    BloqueoConsultaMedica, Cita, Ciudadano, Direccion, Solicitud, Tramite)


@override_settings(STORAGES={
    'default': {'BACKEND':'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class AgendaServicioSocialTests(TestCase):
    def setUp(self):
        self.tramite=Tramite.objects.get(es_servicio_social=True)
        self.owner=Ciudadano.objects.create_user('SOCIALAGOWNER','socialagowner@example.invalid',is_active=True)
        self.staff=Ciudadano.objects.create_user('SOCIALAGSTAFF','socialagstaff@example.invalid',
            is_active=True,is_staff=True,bienvenida_completada=True)
        self.asignacion=AsignacionFuncionario.objects.create(usuario=self.staff,tramite=self.tramite)
        self.solicitud=Solicitud.objects.create(tramite=self.tramite,ciudadano=self.owner,
            nivel_estudios='tecnico',porcentaje_creditos=50,estado='Aprobado')
        for req in self.tramite.requisitos.all():
            ArchivoRequisito.objects.create(solicitud=self.solicitud,requisito=req,estado_validacion='Aprobado',
                nombre_pdf='documento.pdf',contenido_pdf=b'%PDF-1.4')
        self.url=reverse('asignar_cita_servicio_social',args=[self.solicitud.pk])
        self.bloqueos=reverse('bloqueos_cita_servicio_social',args=[self.tramite.pk])
        reloj=patch('django.utils.timezone.localtime',return_value=datetime(2026,12,8,10,tzinfo=ZoneInfo('America/Mexico_City')))
        reloj.start();self.addCleanup(reloj.stop)
        self.client.force_login(self.staff)

    def asignar(self):
        return self.client.post(self.url,{'fecha':'2026-12-09','hora':'09:00'})

    def test_asignacion_exige_documentos_aprobados(self):
        archivo=self.solicitud.archivos.first()
        archivo.estado_validacion='Rechazado';archivo.save()
        self.assertContains(self.asignar(),'Valida todos los requisitos')
        self.assertFalse(Cita.objects.filter(solicitud=self.solicitud).exists())
        archivo.estado_validacion='Aprobado';archivo.save()
        self.assertContains(self.asignar(),'Cita asignada')
        self.assertContains(self.asignar(),'Cita asignada')
        self.assertEqual(Cita.objects.filter(solicitud=self.solicitud).count(),1)
        self.client.force_login(self.owner)
        ticket=self.client.get(reverse('ticket_servicio_social',args=[self.solicitud.pk]))
        for texto in ('fotografías tamaño infantil','Certificado médico expedido por el DIF','Folder azul cielo tamaño carta'):
            self.assertContains(ticket,texto)

    def test_ciudadano_no_reserva_y_medica_no_tiene_acceso(self):
        self.client.force_login(self.owner)
        self.assertContains(self.client.post(reverse('agendar_cita',args=[self.solicitud.pk]),
            {'turno':'2026-12-09|09:00'}),'Pendiente de asignación')
        self.assertFalse(Cita.objects.filter(solicitud=self.solicitud).exists())
        self.assertEqual(self.asignar().status_code,403)
        medico=Tramite.objects.create(nombre='Médica de prueba',es_cita_medica=True,
            direccion=Direccion.objects.create(nombre='Médica independiente'))
        self.asignacion.tramite=medico;self.asignacion.save()
        self.client.force_login(self.staff)
        self.assertEqual(self.asignar().status_code,403)

    def test_bloqueos_independientes_y_permisos(self):
        self.assertContains(self.client.post(self.bloqueos,{'accion':'bloquear','desde':'2026-12-09',
            'hasta':'2026-12-09','motivo':'Gira Servicio Social'}),'Días bloqueados')
        self.assertEqual(BloqueoConsultaMedica.objects.count(),0)
        self.assertContains(self.asignar(),'Ese día está bloqueado')
        bloqueo=BloqueoCitaServicioSocial.objects.get(tramite=self.tramite)
        self.assertContains(self.client.post(self.bloqueos,{'accion':'retirar','bloqueo':bloqueo.pk}),'Bloqueo retirado')
        self.asignacion.puede_capturar=False;self.asignacion.save()
        self.assertEqual(self.asignar().status_code,403)
