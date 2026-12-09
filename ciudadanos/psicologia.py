from django import forms
from django.utils import timezone
from .models import Cita


def menor(persona,fecha=None):
    fecha=fecha or timezone.localdate()
    nacimiento=persona.fecha_nacimiento if persona else None
    return nacimiento and fecha.year-nacimiento.year-((fecha.month,fecha.day)<(nacimiento.month,nacimiento.day))<18


def primera(persona):
    return persona is None or not Cita.objects.filter(solicitud__persona_social=persona,
        tramite__servicio_procuraduria='psicologia',estado='Atendida').exists()


def primera_con_tutor(solicitud,fecha=None):
    return solicitud.tramite.servicio_procuraduria=='psicologia' and menor(solicitud.persona_social,fecha) and primera(solicitud.persona_social)


class TutorPrimeraCitaForm(forms.Form):
    tutor_nombre=forms.CharField(label='Nombre completo del tutor o tutora que acudirá a la primera cita',max_length=250,
        error_messages={'required':'Indica el nombre del tutor o tutora que acudirá a esta primera cita.'})
