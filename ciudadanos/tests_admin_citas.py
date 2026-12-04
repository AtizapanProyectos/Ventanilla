from datetime import date, time

from django.test import TestCase, override_settings
from django.urls import reverse

from .models import Cita, Ciudadano, HorarioSocial, SedeSocial, Solicitud, Tramite, TurnoSocial


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class ReprogramacionAdminTests(TestCase):
    def setUp(self):
        admin = Ciudadano.objects.create_superuser('REAGENDA-ADMIN', 'admin-reagenda@example.invalid')
        self.persona = Ciudadano.objects.create_user('REAGENDA-PERSONA', 'persona-reagenda@example.invalid')
        self.tramite = Tramite.objects.get(servicio_estancia='cita')
        self.sede = SedeSocial.objects.create(nombre='Sede de prueba', limite_diario=5)
        self.original = TurnoSocial.objects.create(
            tramite=self.tramite, sede=self.sede, fecha=date(2026, 12, 30), hora=time(9),
        )
        solicitud = Solicitud.objects.create(ciudadano=self.persona, tramite=self.tramite)
        self.cita = Cita.objects.create(
            ciudadano=self.persona, tramite=self.tramite, solicitud=solicitud,
            turno_social=self.original, fecha=self.original.fecha, hora=self.original.hora,
        )
        HorarioSocial.objects.create(
            tramite=self.tramite, sede=self.sede, dia=4, inicio=time(8, 30), fin=time(14), duracion=30, cupo=1,
        )
        self.url = reverse('admin:ciudadanos_cita_change', args=[self.cita.pk])
        self.client.force_login(admin)

    def mover(self, **cambios):
        return self.client.post(self.url, {'fecha': '2026-12-04', 'hora': '10:30:00', 'estado': 'Programada', **cambios})

    def test_reprograma_y_sincroniza_turno_sin_mover_el_original(self):
        self.assertContains(self.client.get(self.url), 'name="fecha"')
        self.assertEqual(self.mover().status_code, 302)
        self.cita.refresh_from_db()
        self.original.refresh_from_db()
        self.assertEqual((self.cita.fecha, self.cita.hora), (date(2026, 12, 4), time(10, 30)))
        self.assertEqual((self.cita.turno_social.fecha, self.cita.turno_social.hora), (self.cita.fecha, self.cita.hora))
        self.assertEqual(self.cita.turno_social.sede, self.sede)
        self.assertEqual(self.original.fecha, date(2026, 12, 30))

    def test_rechaza_ocupado_y_conserva_la_cita(self):
        Cita.objects.create(ciudadano=self.persona, tramite=self.tramite, turno_social=self.original,
                            fecha=date(2026, 12, 4), hora=time(10, 30))
        self.assertContains(self.mover(), 'Ese horario ya está ocupado')
        self.cita.refresh_from_db()
        self.assertEqual(self.cita.fecha, self.original.fecha)
        self.assertEqual(self.cita.turno_social_id, self.original.pk)

    def test_cita_atendida_conserva_fecha_hora(self):
        self.cita.estado = 'Atendida'
        self.cita.save(update_fields=['estado'])
        self.assertNotContains(self.client.get(self.url), 'name="fecha"')
        self.assertEqual(self.mover(estado='Atendida').status_code, 302)
        self.cita.refresh_from_db()
        self.assertEqual(self.cita.fecha, self.original.fecha)

    def test_respeta_limite_diario(self):
        self.sede.limite_diario = 1
        self.sede.save(update_fields=['limite_diario'])
        Cita.objects.create(ciudadano=self.persona, tramite=self.tramite, turno_social=self.original,
                            fecha=date(2026, 12, 4), hora=time(11))
        self.assertContains(self.mover(), 'La sede ya alcanzó su límite')
