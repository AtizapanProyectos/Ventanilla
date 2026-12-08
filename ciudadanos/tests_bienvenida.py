from django.test import TestCase, override_settings
from django.urls import reverse
from .models import Ciudadano, AsignacionFuncionario, Tramite


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class BienvenidaTests(TestCase):
    def setUp(self):
        self.user = Ciudadano.objects.create_user('BIENVENIDAQA', 'bienvenida@example.invalid',
            is_staff=True, is_active=True, nombre='Cuenta de prueba')
        AsignacionFuncionario.objects.create(usuario=self.user, tramite=Tramite.objects.get(es_alta_proveedor=True))
        self.client.force_login(self.user)
        self.url = reverse('bienvenida_funcionario')

    def test_impide_saltar_la_bienvenida_y_guarda_solo_identidad(self):
        self.assertRedirects(self.client.get(reverse('panel_funcionario')), self.url)
        self.assertRedirects(self.client.get(reverse('inicio')), self.url)
        self.assertContains(self.client.get(self.url), '¿Cómo te llamas?')
        self.assertRedirects(self.client.post(self.url, {'nombre': ' María José ', 'apellidos': 'De la Cruz',
            'is_superuser': 'True', 'cedula_profesional': 'falsa'}), reverse('panel_funcionario'))
        self.user.refresh_from_db()
        self.assertEqual(self.user.nombre, 'María José')
        self.assertEqual(self.user.apellidos, 'De la Cruz')
        self.assertTrue(self.user.bienvenida_completada)
        self.assertFalse(self.user.is_superuser)
        self.assertEqual(self.user.cedula_profesional, '')
        self.assertRedirects(self.client.post(self.url, {'nombre':'Otra', 'apellidos':'Persona'}), reverse('panel_funcionario'))
        self.user.refresh_from_db()
        self.assertEqual(self.user.nombre, 'María José')

    def test_validacion_y_salida_disponible(self):
        self.assertContains(self.client.post(self.url, {'nombre':'   ', 'apellidos':''}), 'Revisa los campos')
        self.user.refresh_from_db()
        self.assertFalse(self.user.bienvenida_completada)
        self.assertEqual(self.client.get(reverse('cerrar_sesion')).status_code, 302)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_ciudadano_no_recibe_bienvenida_y_admin_no_se_bloquea(self):
        ciudadano = Ciudadano.objects.create_user('CIUDADANOBQA', 'ciudadanob@example.invalid', is_active=True)
        self.client.force_login(ciudadano)
        self.assertEqual(self.client.get(reverse('inicio')).status_code, 200)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        admin = Ciudadano.objects.create_superuser('ADMINBQA', 'adminb@example.invalid')
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse('panel_funcionario')).status_code, 200)
