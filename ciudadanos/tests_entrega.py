from django.test import TestCase,override_settings
from django.urls import reverse
from django.core.exceptions import ValidationError
from .models import *
from .asignaciones import tramites_usuario
from .agenda_comunitaria import personal_juridico


@override_settings(STORAGES={'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},
 'staticfiles':{'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'}})
class EntregaDiciembreTests(TestCase):
    def setUp(self):
        self.staff=Ciudadano.objects.create_user('ASIGNADO','qa@example.com',is_active=True,is_staff=True, bienvenida_completada=True)
        self.owner=Ciudadano.objects.create_user('TITULAR','titular@example.com',is_active=True)
        self.alta=Tramite.objects.get(servicio_estancia='inscripcion')
        self.cita=Tramite.objects.get(servicio_estancia='cita')

    def test_asignacion_efectiva_revocable_y_ambito_directo(self):
        a=AsignacionFuncionario.objects.create(usuario=self.staff,tramite=self.alta,todas_las_sedes=True)
        self.assertTrue(self.staff.has_perm('ciudadanos.atender_estancias'))
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get('/admin/').status_code,403)
        s1=Solicitud.objects.create(ciudadano=self.owner,tramite=self.alta)
        s2=Solicitud.objects.create(ciudadano=self.owner,tramite=self.cita)
        sede=SedeSocial.objects.first()
        RegistroInfantil.objects.create(solicitud=s1,sede=sede,datos={'nombre':'Menor autorizado'})
        RegistroInfantil.objects.create(solicitud=s2,sede=sede,datos={'nombre':'Menor no autorizado'})
        self.assertEqual(self.client.get(reverse('infantil_detalle',args=[s2.pk])).status_code,403)
        panel=self.client.get(reverse('panel_funcionario'))
        self.assertContains(panel,s1.folio)
        self.assertNotContains(panel,s2.folio)
        a.activa=False;a.save()
        self.assertFalse(Ciudadano.objects.get(pk=self.staff.pk).has_perm('ciudadanos.atender_estancias'))
        self.assertEqual(self.client.get(reverse('infantil_detalle',args=[s1.pk])).status_code,403)

    def test_area_y_personal_juridico(self):
        t=Tramite.objects.get(es_adulto_mayor=True)
        a=AsignacionFuncionario.objects.create(usuario=self.staff,tramite=t)
        self.assertIn(self.staff,personal_juridico())
        a.activa=False;a.save()
        self.assertNotIn(self.staff,personal_juridico())
        a.delete()
        AsignacionFuncionario.objects.create(usuario=self.staff,area=self.alta.direccion)
        self.assertIn(self.alta,tramites_usuario(self.staff))
        invalida=AsignacionFuncionario(usuario=self.staff,area=self.alta.direccion,tramite=t)
        with self.assertRaises(ValidationError): invalida.full_clean()

    def test_catalogos_documentos_y_precios(self):
        self.assertEqual(OfertaComunitaria.objects.values('sede').distinct().count(),13)
        self.assertEqual(ActividadComunitaria.objects.get(nombre='Panadería').costo,
          '$250 MXN al mes · Pago en efectivo al profesor de la sede')
        self.assertTrue(OfertaComunitaria.objects.filter(horario_texto='Horario abierto').exists())
        self.assertFalse(HorarioComunitario.objects.filter(oferta__horario_texto='Horario abierto').exists())
        self.assertTrue(HorarioComunitario.objects.filter(actividad__nombre='Arte en uñas',inicio='14:00').exists())
        self.alta.refresh_from_db()
        self.assertIn('$250',self.alta.indicaciones)
        self.assertIn('$65',self.alta.indicaciones)
        self.assertEqual(HorarioSocial.objects.filter(tramite__servicio_procuraduria='socioeconomico',
          sede__nombre='DIF Subsistema Emiliano Zapata',fin='14:00',dia__in=(0,4)).count(),2)
