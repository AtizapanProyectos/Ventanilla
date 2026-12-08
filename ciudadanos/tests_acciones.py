from django.test import TestCase,override_settings
from django.urls import reverse
from django.contrib.auth.models import Permission
from .models import *
from .asignaciones import AsignacionesBackend


@override_settings(STORAGES={'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},
 'staticfiles':{'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'}})
class AccionesFuncionarioTests(TestCase):
    def setUp(self):
        self.user=Ciudadano.objects.create_user('ACCIONESQA','acciones@example.invalid',is_active=True,is_staff=True, bienvenida_completada=True)
        self.owner=Ciudadano.objects.create_user('DUEÑOQA','dueno@example.invalid',is_active=True)
        self.tramite=Tramite.objects.get(es_centro_comunitario=True)
        self.asignacion=AsignacionFuncionario.objects.create(usuario=self.user,tramite=self.tramite)
        self.solicitud=Solicitud.objects.create(ciudadano=self.owner,tramite=self.tramite)
        Cita.objects.create(solicitud=self.solicitud,ciudadano=self.owner,tramite=self.tramite,fecha='2026-01-01',hora='09:00',estado='Pendiente')
        ReservaComunitaria.objects.create(solicitud=self.solicitud,horario=HorarioComunitario.objects.first(),datos={'actividad':'Prueba','fin':'10:00'})
        self.url=reverse('cdc_detalle',args=[self.solicitud.pk])
        self.client.force_login(self.user)

    def test_validar_cancelar_finalizar_y_lectura(self):
        self.asignacion.puede_validar=False;self.asignacion.save()
        self.assertEqual(self.client.post(self.url,{'accion':'confirmar'}).status_code,403)
        self.assertEqual(self.client.get(self.url).status_code,200)
        self.asignacion.puede_finalizar=False;self.asignacion.puede_cancelar=False;self.asignacion.save()
        self.assertEqual(self.client.post(self.url,{'accion':'asistio'}).status_code,403)
        self.assertEqual(self.client.post(self.url,{'accion':'cancelar'}).status_code,403)
        self.asignacion.puede_consultar=False;self.asignacion.save()
        self.assertEqual(self.client.get(self.url).status_code,403)

    def test_permisos_personalizados_no_escalan_a_otro_tramite(self):
        backend=AsignacionesBackend()
        self.assertTrue(backend.has_perm(self.user,'ciudadanos.atender_comunitario'))
        self.asignacion.personalizar_permisos=True;self.asignacion.save()
        self.assertFalse(backend.has_perm(self.user,'ciudadanos.atender_comunitario'))
        self.asignacion.permisos_personalizados.add(Permission.objects.get(codename='atender_estancias'))
        self.assertFalse(backend.has_perm(self.user,'ciudadanos.atender_estancias'))
        self.asignacion.permisos_personalizados.add(Permission.objects.get(codename='atender_comunitario'))
        self.assertTrue(backend.has_perm(self.user,'ciudadanos.atender_comunitario'))
