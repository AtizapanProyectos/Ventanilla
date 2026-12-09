from io import BytesIO

from django import forms
from django.forms import inlineformset_factory
from PIL import Image, ImageOps, UnidentifiedImageError

from .models import ContactoInfantil, RegistroInfantil, SedeSocial
from .social_forms import IdentificacionForm


COMPROMISOS = (
    ('revisar_salud', 'Revisaré diariamente el estado de salud del menor antes de asistir.'),
    ('no_enfermo', 'No llevaré al menor cuando presente síntomas de enfermedad.'),
    ('alta_medica', 'Presentaré el alta médica cuando corresponda.'),
    ('informar_contagios', 'Informaré las enfermedades infectocontagiosas.'),
)


class InfantilForm(IdentificacionForm):
    sede = forms.ModelChoiceField(label='Estancia infantil', queryset=SedeSocial.objects.none())
    nombre_padre = forms.CharField(label='Nombre del tutor o tutora 1', max_length=200, required=False)
    nombre_madre = forms.CharField(label='Nombre del tutor o tutora 2', max_length=200, required=False)
    telefono_particular = forms.CharField(label='Teléfono particular', max_length=25, required=False)
    telefono_trabajo = forms.CharField(label='Teléfono de trabajo', max_length=25, required=False)
    motivo = forms.CharField(label='Motivo de la cita', max_length=1500, widget=forms.Textarea(attrs={'rows': 3}), required=False)

    def __init__(self, *args, tramite, **kwargs):
        super().__init__(*args, psicologia=True, **kwargs)
        self.inscripcion = tramite.servicio_estancia == 'inscripcion'
        self.fields.pop('rfc_personal')
        self.fields['nombre'].label = 'Nombre completo del niño o niña'
        self.fields['fecha_nacimiento'].label = 'Fecha de nacimiento del menor'
        self.fields['parentesco'].label = 'Parentesco del titular de la cuenta con el menor'
        self.fields['telefono'].label = 'Teléfono celular del tutor o tutora'
        self.fields['sede'].queryset = SedeSocial.objects.filter(activa=True, horariosocial__tramite=tramite).distinct()
        if self.inscripcion:
            for nombre, etiqueta in COMPROMISOS:
                self.fields[nombre] = forms.BooleanField(label=etiqueta)
        else:
            self.fields['motivo'].required = True

    def clean_fecha_nacimiento(self):
        nacimiento = super().clean_fecha_nacimiento()
        from django.utils import timezone
        hoy = timezone.localdate()
        edad = hoy.year - nacimiento.year - ((hoy.month, hoy.day) < (nacimiento.month, nacimiento.day))
        if edad >= 18:
            raise forms.ValidationError('Registra los datos de un menor de edad.')
        return nacimiento


class ContactoForm(forms.ModelForm):
    fotografia = forms.FileField(label='Fotografía (JPG o PNG, hasta 5 MB)', required=False, widget=forms.FileInput(attrs={'accept': '.jpg,.jpeg,.png'}))

    class Meta:
        model = ContactoInfantil
        fields = ('nombre', 'parentesco', 'domicilio', 'telefono', 'puede_recoger', 'emergencia')

    def clean(self):
        datos = super().clean()
        if datos.get('nombre') and not datos.get('puede_recoger') and not datos.get('emergencia'):
            raise forms.ValidationError('Indica si esta persona puede recoger al menor o si es contacto de emergencia.')
        return datos

    def clean_fotografia(self):
        archivo = self.cleaned_data.get('fotografia')
        if not archivo:
            return None
        if archivo.size > 5 * 1024 * 1024:
            raise forms.ValidationError('La imagen supera los 5 MB.')
        try:
            with Image.open(BytesIO(archivo.read())) as foto:
                if foto.format not in ('JPEG', 'PNG'):
                    raise forms.ValidationError('Selecciona una fotografía JPG o PNG.')
                if foto.width*foto.height>20000000:
                    raise forms.ValidationError('Selecciona una fotografía de hasta 20 megapíxeles.')
                foto.verify()
        except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
            raise forms.ValidationError('No fue posible leer la fotografía.') from None
        finally:
            archivo.seek(0)
        return archivo

    def save(self, commit=True):
        contacto = super().save(commit=False)
        archivo = self.cleaned_data.get('fotografia')
        if archivo:
            with Image.open(archivo) as imagen:
                imagen=ImageOps.exif_transpose(imagen).convert('RGB')
                imagen.thumbnail((1000,1200))
                salida=BytesIO();imagen.save(salida,format='PNG')
            from pathlib import Path
            contacto.foto, contacto.nombre_foto = salida.getvalue(),Path(archivo.name).stem+'.png'
        if commit:
            contacto.save()
        return contacto


ContactosFormSet = inlineformset_factory(
    RegistroInfantil, ContactoInfantil, form=ContactoForm, extra=1, can_delete=True,
    min_num=1, validate_min=True, max_num=15, validate_max=True,
)


RIESGOS = (
    ('juicio_violencia', '¿Existe un procedimiento judicial activo por violencia familiar relacionado con los hechos?', ('Sí', 'No', 'Lo desconozco'), 'No'),
    ('amenazas', '¿Se han presentado amenazas, agresiones, intimidación o coacción?', ('Sí', 'No', 'Lo desconozco'), 'No'),
    ('voluntad', '¿La persona adulta mayor manifiesta libremente su voluntad de participar?', ('Sí', 'No', 'Requiere valoración adicional'), 'Sí'),
    ('comprension', '¿La persona adulta mayor puede expresar su voluntad y comprender los acuerdos?', ('Sí', 'No', 'Requiere valoración especializada'), 'Sí'),
    ('riesgo', '¿Existe riesgo para la integridad, seguridad o bienestar de la persona adulta mayor?', ('Sí', 'No', 'Lo desconozco'), 'No'),
    ('igualdad', '¿Las personas involucradas aceptan participar sin presiones y en condiciones de igualdad?', ('Sí', 'No', 'Requiere valoración'), 'Sí'),
)


class AdultoMayorForm(forms.Form):
    nombre_solicitante = forms.CharField(label='Nombre completo de la persona solicitante', max_length=250)
    nacimiento_solicitante = forms.DateField(label='Fecha de nacimiento de la persona solicitante', widget=forms.DateInput(attrs={'type': 'date'}, format='%Y-%m-%d'))
    telefono = forms.CharField(label='Teléfono de contacto', max_length=25)
    correo = forms.EmailField(label='Correo electrónico', required=False)
    domicilio = forms.CharField(label='Domicilio o municipio de residencia', max_length=400)
    solicitante = forms.ChoiceField(label='¿Quién solicita la cita?', choices=[(v, v) for v in ('Persona adulta mayor', 'Familiar o persona cuidadora', 'Representante o persona de apoyo', 'Institución o autoridad solicitante')])
    nombre_adulto = forms.CharField(label='Nombre de la persona adulta mayor', max_length=250, required=False)
    parentesco = forms.ChoiceField(label='Relación o parentesco', required=False,choices=[('', 'Selecciona'),*((v,v) for v in ('Cónyuge o pareja','Hija','Hijo','Nieta','Nieto','Hermana','Hermano','Familiar','Tutor o tutora','Persona cuidadora','Representante legal','Otro'))])
    conocimiento = forms.ChoiceField(label='¿La persona adulta mayor tiene conocimiento y está de acuerdo?', choices=[('', 'Selecciona'), ('Sí', 'Sí'), ('No', 'No'), ('Lo desconozco', 'Lo desconozco')])
    servicio = forms.ChoiceField(label='Servicio solicitado', choices=[('asesoria', 'Asesoría jurídica'), ('orientacion', 'Orientación')])
    motivo = forms.CharField(label='Motivo de la atención y descripción breve del asunto', max_length=5000, widget=forms.Textarea(attrs={'rows': 4}))
    personas = forms.CharField(label='Personas involucradas o familiares que desean participar y su parentesco', max_length=3000, required=False, widget=forms.Textarea(attrs={'rows': 3}))
    procedimiento = forms.CharField(label='Procedimiento judicial o administrativo, autoridad y número de expediente (si existen)', max_length=3000, required=False, widget=forms.Textarea(attrs={'rows': 3}))
    situacion = forms.CharField(label='Situaciones de violencia, amenaza, abandono, negligencia o vulnerabilidad', max_length=3000, required=False, widget=forms.Textarea(attrs={'rows': 3}))
    documentos = forms.CharField(label='Documentos con los que cuenta', max_length=2000, required=False, widget=forms.Textarea(attrs={'rows': 2}))
    desacuerdos = forms.CharField(label='Desacuerdos y tipo de apoyo o cuidado que se pretende acordar', max_length=3000, required=False, widget=forms.Textarea(attrs={'rows': 3}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.data.get('servicio')=='convenio' or self.initial.get('servicio')=='convenio':
            self.fields['servicio'].choices=[*self.fields['servicio'].choices,('convenio','Orientación para convenio de buenos cuidados, apoyo y mutuo respeto')]
        for nombre, etiqueta, opciones, _ in RIESGOS:
            self.fields[nombre] = forms.ChoiceField(label=etiqueta, choices=[('', 'Selecciona'), *((v, v) for v in opciones)], required=False)

    def clean(self):
        datos = super().clean()
        if datos.get('solicitante') != 'Persona adulta mayor':
            for campo in ('nombre_adulto', 'parentesco'):
                if not datos.get(campo):
                    self.add_error(campo, 'Completa este dato para solicitar atención a nombre de otra persona.')
        if datos.get('servicio') == 'convenio':
            for campo in ('personas', 'desacuerdos', *(r[0] for r in RIESGOS)):
                if not datos.get(campo):
                    self.add_error(campo, 'Completa esta información para valorar la orientación para convenio.')
        from django.utils import timezone
        if datos.get('nacimiento_solicitante') and datos['nacimiento_solicitante'] > timezone.localdate():
            self.add_error('nacimiento_solicitante', 'Revisa la fecha de nacimiento.')
        return datos

    def requiere_valoracion(self):
        return self.cleaned_data.get('servicio') == 'convenio' and any(
            self.cleaned_data.get(nombre) != seguro for nombre, _, _, seguro in RIESGOS
        )
