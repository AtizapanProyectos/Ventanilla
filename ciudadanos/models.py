from decimal import Decimal, ROUND_HALF_UP

from asgiref.sync import sync_to_async
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models,transaction
from django.utils import timezone

class CiudadanoManager(BaseUserManager):
    def get_by_natural_key(self, username):
        curp = username.strip()
        try:
            return super().get_by_natural_key(curp)
        except self.model.DoesNotExist:
            try:
                return self.get(curp__iexact=curp)
            except self.model.MultipleObjectsReturned:
                raise self.model.DoesNotExist from None

    async def aget_by_natural_key(self, username):
        return await sync_to_async(self.get_by_natural_key)(username)

    def create_user(self, curp, email, password=None, **extra_fields):
        if not curp:
            raise ValueError('La CURP es obligatoria')
        email = self.normalize_email(email)
        user = self.model(curp=curp, email=email, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, curp, email, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('is_active', True)
        return self.create_user(curp, email, password, **extra_fields)

class Ciudadano(AbstractBaseUser, PermissionsMixin):
    TIPOS_PERSONA = [('fisica', 'Persona Física'), ('moral', 'Persona Moral (Persona Jurídica Colectiva)')]
    # --- LA CURP ES LA LLAVE PRIMARIA (PK) ---
    curp = models.CharField(max_length=18, primary_key=True, unique=True)
    
    # --- DATOS BASE Y AUTENTICACIÓN ---
    email = models.EmailField(unique=True)
    nombre = models.CharField(max_length=150)
    apellidos = models.CharField(max_length=150)
    bienvenida_completada = models.BooleanField('bienvenida de funcionario completada', default=False)
    cedula_profesional = models.CharField('cédula profesional', max_length=30, blank=True)
    tipo_persona = models.CharField(max_length=6, choices=TIPOS_PERSONA, blank=True)
    rfc = models.CharField('RFC del proveedor', max_length=13, blank=True)
    razon_social = models.CharField('razón social', max_length=250, blank=True)
    tiene_representante = models.BooleanField('actúa mediante representante legal', default=False)
    
    # --- DATOS EXTRAÍDOS DEL PDF ---
    fecha_nacimiento = models.CharField(max_length=20, blank=True, null=True)
    
    # --- DOMICILIO ---
    cp = models.CharField(max_length=5, blank=True, null=True)
    colonia = models.CharField(max_length=150, blank=True, null=True)
    calle = models.CharField(max_length=150, blank=True, null=True)
    numero = models.CharField(max_length=50, blank=True, null=True)
    mz_lt = models.CharField(max_length=50, blank=True, null=True)
    numero_interior = models.CharField(max_length=50, blank=True)
    municipio = models.CharField(max_length=150, blank=True)
    estado_domicilio = models.CharField('estado del domicilio', max_length=150, blank=True)
    
    # --- CONTACTO Y GÉNERO ---
    genero = models.CharField(max_length=50, blank=True, null=True)
    telefono_cel = models.CharField(max_length=10, blank=True, null=True)
    telefono_casa = models.CharField(max_length=10, blank=True, null=True)
    
    # --- REQUISITOS INTERNOS DE DJANGO ---
    is_active = models.BooleanField(default=False)
    is_staff = models.BooleanField(default=False)
    fecha_registro = models.DateTimeField(auto_now_add=True)

    objects = CiudadanoManager()

    USERNAME_FIELD = 'curp'
    EMAIL_FIELD = 'email'
    REQUIRED_FIELDS = ['email', 'nombre', 'apellidos']

    def __str__(self):
        return self.curp


# --- DOCUMENTOS VINCULADOS AL CIUDADANO ---

class Documento(models.Model):
    ciudadano = models.ForeignKey(Ciudadano, on_delete=models.CASCADE, related_name='documentos')
    archivo_curp = models.FileField(upload_to='documentos_curp/')
    fecha_subida = models.DateTimeField(auto_now_add=True)
    verificado = models.BooleanField(default=False)

    def __str__(self):
        return f"CURP PDF de {self.ciudadano.curp}"


# --- CATÁLOGOS DE TRÁMITES Y DIRECCIONES ---

class Direccion(models.Model):
    nombre = models.CharField(max_length=150)
    descripcion = models.TextField(blank=True, null=True)

    def __str__(self):
        return self.nombre


class Tramite(models.Model):
    nombre = models.CharField(max_length=200)
    descripcion = models.TextField(blank=True, null=True)
    indicaciones = models.TextField(blank=True)
    direccion = models.ForeignKey(Direccion, on_delete=models.CASCADE)
    tiempo = models.CharField(max_length=50)
    costo = models.CharField(max_length=50)
    modalidad = models.CharField(max_length=50)
    es_cita_medica = models.BooleanField(
        'Cita médica', default=False,
        help_text='Usa la ficha clínica y los turnos médicos en lugar de los requisitos generales.',
    )
    es_servicio_social = models.BooleanField('Servicio social estudiantil', default=False)
    es_alta_proveedor = models.BooleanField('Alta de proveedor', default=False)
    servicio_estancia = models.CharField(max_length=12, blank=True, choices=[('cita', 'Cita en estancia infantil'), ('inscripcion', 'Inscripción a estancia infantil')])
    es_adulto_mayor = models.BooleanField('Procuraduría del Adulto Mayor', default=False)
    es_centro_comunitario = models.BooleanField('Centros de Desarrollo Comunitario', default=False)
    servicio_procuraduria = models.CharField(max_length=15, blank=True, choices=[
        ('socioeconomico', 'Estudio Socioeconómico'), ('psicologia', 'Consulta Psicológica'),
    ])
    es_cita_dental = models.BooleanField(
        'Cita dental', default=False,
        help_text='Usa el formato de odontología. Activa también la opción Cita médica para la agenda clínica.',
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(es_cita_dental=False) | models.Q(es_cita_medica=True),
                name='cita_dental_usa_agenda_clinica',
            ),
        ]

    def __str__(self):
        return self.nombre


class Requisito(models.Model):
    tramite = models.ForeignKey(Tramite, on_delete=models.CASCADE, related_name='requisitos')
    descripcion = models.CharField(max_length=255)
    tipo_documento = models.CharField(max_length=40, blank=True, help_text='Código para reutilizar el documento.')
    aplica_persona = models.CharField(max_length=6, choices=Ciudadano.TIPOS_PERSONA, blank=True)
    requiere_representante = models.BooleanField(default=False)
    es_fotografia = models.BooleanField(default=False)

    def __str__(self):
        return f"{self.tramite.nombre} - {self.descripcion}"


# --- GESTIÓN DE SOLICITUDES Y ARCHIVOS ---

class Solicitud(models.Model):
    NIVELES_SERVICIO_SOCIAL = [('licenciatura', 'Licenciatura'), ('tecnico', 'Nivel técnico')]
    ESTADO_CHOICES = [
        ('Pendiente', 'Pendiente de revisión'),
        ('En proceso', 'En proceso'),
        ('Aprobado', 'Aprobado'),
        ('Rechazado', 'Rechazado / Con observaciones'),
        ('En revisión', 'En revisión'),
        ('Requiere corrección', 'Requiere corrección'),
    ]

    tramite = models.ForeignKey(Tramite, on_delete=models.CASCADE)
    folio = models.CharField(max_length=20, unique=True, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)
    
    # Relación real con el modelo Ciudadano
    ciudadano = models.ForeignKey(
        Ciudadano, on_delete=models.CASCADE, related_name='solicitudes'
    )

    estado = models.CharField(max_length=20, choices=ESTADO_CHOICES, default='Pendiente')
    nivel_estudios = models.CharField(max_length=12, choices=NIVELES_SERVICIO_SOCIAL, blank=True)
    porcentaje_creditos = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    datos_proveedor = models.JSONField(default=dict, blank=True, editable=False)
    persona_social = models.ForeignKey('PersonaSocial', on_delete=models.CASCADE, null=True, blank=True)
    sede_atencion = models.ForeignKey('SedeSocial', on_delete=models.SET_NULL, null=True, blank=True, related_name='solicitudes_atencion')
    datos_sociales = models.JSONField(default=dict, blank=True, editable=False)

    class Meta:
        permissions = [
            ('validar_servicio_social', 'Puede validar solicitudes de Servicio Social'),
            ('validar_proveedores', 'Puede validar alta de proveedores'),
            ('revisar_procuraduria', 'Puede revisar documentos de Procuraduría Social'),
            ('atender_socioeconomico', 'Puede atender estudios socioeconómicos'),
            ('atender_psicologia', 'Puede atender consultas psicológicas'),
            ('atender_estancias', 'Puede atender citas e inscripciones de estancias infantiles'),
            ('atender_adulto_mayor', 'Puede atender citas jurídicas de Adultos Mayores'),
            ('operar_tramites_generales', 'Puede operar trámites generales asignados'),
            ('atender_comunitario', 'Puede gestionar reservas y asistencia de Centros de Desarrollo Comunitario'),
        ]

    def save(self, *args, **kwargs):
        if not self.folio:
            self.folio = f"TRAM-{timezone.now().strftime('%Y%m%d')}-{Solicitud.objects.count() + 1}"
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.folio} - {self.tramite.nombre} ({self.estado})"


class ArchivoRequisito(models.Model):
    ESTADO_DOC_CHOICES = [
        ('Pendiente', 'Pendiente de revisión'),
        ('Aprobado', 'Documento Válido'),
        ('Rechazado', 'Rechazado / Con errores'),
    ]

    solicitud = models.ForeignKey(Solicitud, on_delete=models.CASCADE, related_name='archivos')
    requisito = models.ForeignKey(Requisito, on_delete=models.CASCADE)
    archivo = models.FileField(upload_to='tramites_archivos/', blank=True)
    contenido_pdf = models.BinaryField(null=True, blank=True)
    nombre_pdf = models.CharField(max_length=255, blank=True, editable=False)
    origen = models.ForeignKey(
        'self', on_delete=models.CASCADE, null=True, blank=True, related_name='vinculos',
        help_text='Documento reutilizado. Sus archivos y validación anteriores se conservan.',
    )
    tipo_documento = models.CharField(max_length=40, blank=True)
    titular_documento = models.CharField(
        max_length=30, blank=True, help_text='CURP:clave o RFC:clave del titular, para reutilización.',
    )
    fecha_subida = models.DateTimeField(auto_now_add=True)

    estado_validacion = models.CharField(max_length=20, choices=ESTADO_DOC_CHOICES, default='Pendiente')
    observaciones = models.TextField(blank=True, null=True)

    def save(self, *args, **kwargs):
        if not self.tipo_documento and self.requisito.tipo_documento in (
            'acta_nacimiento', 'identificacion_oficial',
        ):
            self.tipo_documento = self.requisito.tipo_documento
            self.titular_documento = f'CURP:{self.solicitud.ciudadano_id}'
        if self.pk and self.vinculos.exists():
            previo = type(self).objects.get(pk=self.pk)
            if (previo.archivo != self.archivo or previo.contenido_pdf != self.contenido_pdf
                    or previo.nombre_pdf != self.nombre_pdf or previo.origen_id != self.origen_id
                    or previo.tipo_documento != self.tipo_documento
                    or previo.titular_documento != self.titular_documento):
                raise ValidationError('El archivo vinculado conserva su contenido e identidad originales.')
        super().save(*args, **kwargs)

    def __str__(self):
        return f"Archivo para {self.requisito.descripcion} - Solicitud {self.solicitud.folio}"

    @property
    def historial_proveedor(self):
        return RevisionDocumentoProveedor.objects.filter(archivo__solicitud_id=self.solicitud_id,
            archivo__requisito_id=self.requisito_id).order_by('-creado','-pk')


class RevisionDocumentoProveedor(models.Model):
    archivo = models.ForeignKey(ArchivoRequisito, on_delete=models.CASCADE, related_name='revisiones_proveedor')
    nombre = models.CharField(max_length=255)
    contenido = models.BinaryField(null=True, blank=True)
    ruta_original = models.CharField(max_length=500, blank=True)
    estado_validacion = models.CharField(max_length=20)
    observaciones = models.TextField(blank=True)
    fecha_original = models.DateTimeField()
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'versiones de documentos de proveedores'
        ordering = ('-creado', '-pk')



class Cita(models.Model):
    asistencia=models.CharField(max_length=12,default='Pendiente',choices=[('Pendiente','Por registrar'),('Asistió','Asistió'),('No asistió','No asistió')])
    ESTADO_CITA_CHOICES = [
        ('Pendiente', 'Pendiente de confirmación'),
        ('Programada', 'Programada'),
        ('Atendida', 'Atendida'),
        ('Cancelada', 'Cancelada'),
        ('Reprogramada', 'Reprogramada'),
        ('No asistió', 'No asistió'),
    ]

    # --- RELACIONES ---
    # El ciudadano que saca la cita
    ciudadano = models.ForeignKey(
        Ciudadano, on_delete=models.CASCADE, related_name='citas_como_ciudadano'
    )
    
    # El funcionario asignado para atenderlo (on_delete=SET_NULL por si el funcionario renuncia, no se borre la cita)
    funcionario = models.ForeignKey(
        Ciudadano, on_delete=models.SET_NULL, null=True, blank=True, related_name='citas_como_funcionario'
    )
    
    # El trámite que se va a gestionar
    tramite = models.ForeignKey(
        Tramite, on_delete=models.CASCADE, related_name='citas'
    )
    solicitud = models.OneToOneField(
        Solicitud, on_delete=models.CASCADE, null=True, blank=True, related_name='cita'
    )
    turno_social = models.ForeignKey('TurnoSocial', on_delete=models.PROTECT, null=True, blank=True)

    # --- FECHA Y HORA ---
    fecha = models.DateField()
    hora = models.TimeField()

    # --- CAMPOS EXTRA RECOMENDADOS ---
    folio_cita = models.CharField(max_length=20, unique=True, blank=True)
    estado = models.CharField(max_length=20, choices=ESTADO_CITA_CHOICES, default='Programada')
    observaciones = models.TextField(blank=True, null=True, help_text="Notas o instrucciones para el ciudadano")
    fecha_creacion = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = 'principal_cita' # Mantenemos el estándar de tus tablas
        ordering = ['fecha', 'hora'] # Ordena las citas de la más próxima a la más lejana

    def save(self, *args, **kwargs):
        # Generación automática de folio único (Igual que como lo hiciste en Solicitud)
        if not self.folio_cita:
            self.folio_cita = f"CITA-{timezone.now().strftime('%Y%m%d')}-{Cita.objects.count() + 1}"
        from .citas_contexto import actor_cita,identidad_actor
        campos=('estado','asistencia','fecha','hora','turno_social_id','funcionario_id','observaciones')
        def serializar(datos):
            return {n:v.isoformat() if hasattr(v,'isoformat') else v for n,v in datos.items()}
        with transaction.atomic():
            anterior=type(self).objects.select_for_update().filter(pk=self.pk).values(*campos).first() if self.pk else None
            actualiza=kwargs.get('update_fields')
            if anterior and self.estado in ('Pendiente','Programada') and (actualiza is None or {'fecha','hora'} & set(actualiza)) and (self.fecha!=anterior['fecha'] or self.hora!=anterior['hora']):
                self.asistencia='Pendiente'
                if actualiza is not None:kwargs['update_fields']=set(actualiza)|{'asistencia'}
            if actualiza is None or 'estado' in actualiza:
                if self.estado=='Atendida':self.asistencia='Asistió'
                elif self.estado=='No asistió':self.asistencia='No asistió'
                if actualiza is not None:kwargs['update_fields']=set(actualiza)|{'asistencia'}
            super().save(*args, **kwargs)
            actual=type(self).objects.filter(pk=self.pk).values(*campos).get()
            if anterior!=actual or getattr(self,'_motivo_bitacora',''):
                contexto=getattr(self,'_contexto_bitacora',{})
                responsable={'responsable':identidad_actor.get()} if identidad_actor.get() else {}
                BitacoraCita.objects.create(cita=self,actor_id=actor_cita.get(),anterior=serializar({**(anterior or {}),**contexto.get('anterior',{})}),actual=serializar({**actual,**contexto.get('actual',{}),**responsable}),
                    comentario=getattr(self,'_motivo_bitacora','') or ('Cita creada' if anterior is None else 'Actualización de la cita'))

    @property
    def puede_reprogramar(self):
        return self.estado in ('Pendiente','Programada') and self.asistencia=='Pendiente' and timezone.localdate()<self.fecha

    @property
    def persona_citada(self):
        if self.solicitud_id:
            sol=self.solicitud
            if self.tramite.es_adulto_mayor:return sol.adulto_mayor.datos.get('nombre_adulto','')
            if self.tramite.es_centro_comunitario:return sol.reserva_comunitaria.datos.get('participante','')
            if self.tramite.es_alta_proveedor:return sol.datos_proveedor.get('nombre_proveedor','')
            if sol.datos_sociales.get('primera_cita_tutor'):return sol.datos_sociales.get('nombre_citado','')
            if sol.persona_social_id:return sol.persona_social.nombre
        return f'{self.ciudadano.nombre} {self.ciudadano.apellidos}'.strip()

    def __str__(self):
        return f"{self.folio_cita} - {self.ciudadano.nombre} ({self.fecha} a las {self.hora})"



class BitacoraCita(models.Model):
    cita=models.ForeignKey(Cita,on_delete=models.CASCADE,related_name='bitacora_general')
    actor=models.ForeignKey(Ciudadano,on_delete=models.SET_NULL,null=True)
    creado=models.DateTimeField(auto_now_add=True)
    anterior=models.JSONField(default=dict)
    actual=models.JSONField(default=dict)
    comentario=models.TextField(blank=True)

    class Meta:
        ordering=('creado','pk')
        verbose_name='bitácora de cita'
        verbose_name_plural='bitácoras de citas'


class HorarioDireccion(models.Model):
    DIAS_SEMANA = [
        (0, 'Lunes'),
        (1, 'Martes'),
        (2, 'Miércoles'),
        (3, 'Jueves'),
        (4, 'Viernes'),
        (5, 'Sábado'),
        (6, 'Domingo'),
    ]

    direccion = models.ForeignKey(Direccion, on_delete=models.CASCADE, related_name='horarios')
    dia_semana = models.IntegerField(choices=DIAS_SEMANA)
    hora_inicio = models.TimeField(help_text="Hora a la que abren la ventanilla")
    hora_fin = models.TimeField(help_text="Hora a la que cierran la ventanilla")
    duracion_cita_minutos = models.IntegerField(default=30, help_text="¿Cuánto dura cada cita en minutos?")

    class Meta:
        db_table = 'principal_horario_direccion'
        unique_together = ('direccion', 'dia_semana') # Evita que registren dos horarios para el mismo lunes

    def __str__(self):
        return f"{self.direccion.nombre} - {self.get_dia_semana_display()} ({self.hora_inicio} a {self.hora_fin})"


class HorarioProveedor(models.Model):
    tramite = models.ForeignKey(Tramite, on_delete=models.CASCADE, related_name='horarios_proveedor')
    dia = models.PositiveSmallIntegerField(choices=HorarioDireccion.DIAS_SEMANA[:5])
    inicio = models.TimeField()
    fin = models.TimeField()
    duracion = models.PositiveSmallIntegerField('duración en minutos', default=60)

    class Meta:
        ordering = ('dia', 'inicio')
        verbose_name = 'horario de proveedores'
        verbose_name_plural = 'horarios de proveedores'
        constraints = [models.UniqueConstraint(fields=('tramite', 'dia', 'inicio'), name='horario_proveedor_unico')]

    def clean(self):
        if self.tramite_id and not self.tramite.es_alta_proveedor:
            raise ValidationError('Selecciona un trámite de alta de proveedores.')
        if self.dia is not None and self.dia > 4:
            raise ValidationError('La atención es de lunes a viernes.')
        if self.inicio and self.fin and (self.fin <= self.inicio or not self.duracion):
            raise ValidationError('Revisa las horas de inicio y fin y la duración.')


class HorarioConsultaMedica(models.Model):
    tramite = models.ForeignKey(Tramite, on_delete=models.CASCADE, related_name='horarios_consulta')
    dia = models.PositiveSmallIntegerField(choices=HorarioDireccion.DIAS_SEMANA[:5])
    inicio = models.TimeField(default='09:00')
    fin = models.TimeField(default='18:00')
    duracion = models.PositiveSmallIntegerField('duración en minutos', default=30)

    class Meta:
        ordering = ('dia', 'inicio')
        verbose_name_plural = 'horarios de consulta médica presencial'
        constraints = [models.UniqueConstraint(fields=('tramite', 'dia'), name='horario_consulta_dia_unico')]

    def clean(self):
        if self.tramite_id and (not self.tramite.es_cita_medica or self.tramite.es_cita_dental):
            raise ValidationError('Selecciona Cita Médica, no Cita Dental.')
        if self.inicio and self.fin and (self.inicio >= self.fin or not self.duracion):
            raise ValidationError('Revisa las horas de atención y la duración.')


class BloqueoConsultaMedica(models.Model):
    tramite = models.ForeignKey(Tramite, on_delete=models.CASCADE, related_name='bloqueos_consulta')
    desde = models.DateField()
    hasta = models.DateField()
    motivo = models.CharField(max_length=200, default='Recorrido o gira a periféricos')

    class Meta:
        ordering = ('desde', 'pk')
        verbose_name_plural = 'bloqueos de consulta médica por giras'

    def clean(self):
        if self.tramite_id and (not self.tramite.es_cita_medica or self.tramite.es_cita_dental):
            raise ValidationError('Este bloqueo corresponde exclusivamente a Citas Médicas.')
        if self.desde and self.hasta and self.hasta < self.desde:
            raise ValidationError('La fecha final debe ser igual o posterior a la inicial.')


class HorarioCitaServicioSocial(models.Model):
    tramite = models.ForeignKey(Tramite, on_delete=models.CASCADE, related_name='horarios_cita_social')
    dia = models.PositiveSmallIntegerField(choices=HorarioDireccion.DIAS_SEMANA[:5])
    inicio = models.TimeField(default='09:00')
    fin = models.TimeField(default='18:00')
    duracion = models.PositiveSmallIntegerField('duración en minutos', default=30)

    class Meta:
        ordering = ('dia', 'inicio')
        verbose_name_plural = 'horarios de cita de Servicio Social'
        constraints = [models.UniqueConstraint(fields=('tramite', 'dia'), name='horario_cita_social_dia_unico')]

    def clean(self):
        if self.tramite_id and not self.tramite.es_servicio_social:
            raise ValidationError('Selecciona un trámite de Servicio Social.')
        if self.inicio and self.fin and (self.inicio >= self.fin or not self.duracion):
            raise ValidationError('Revisa las horas de atención y la duración.')


class BloqueoCitaServicioSocial(models.Model):
    tramite = models.ForeignKey(Tramite, on_delete=models.CASCADE, related_name='bloqueos_cita_social')
    desde = models.DateField()
    hasta = models.DateField()
    motivo = models.CharField(max_length=200, default='Recorrido o gira a periféricos')

    class Meta:
        ordering = ('desde', 'pk')
        verbose_name_plural = 'bloqueos de Servicio Social por giras'

    def clean(self):
        if self.tramite_id and not self.tramite.es_servicio_social:
            raise ValidationError('Este bloqueo corresponde exclusivamente a Servicio Social.')
        if self.desde and self.hasta and self.hasta < self.desde:
            raise ValidationError('La fecha final debe ser igual o posterior a la inicial.')


class TurnoMedico(models.Model):
    tramite = models.ForeignKey(Tramite, on_delete=models.CASCADE, related_name='turnos_medicos')
    dia_semana = models.PositiveSmallIntegerField('día', choices=[(0, 'Lunes'), (1, 'Martes')])
    hora = models.TimeField()

    class Meta:
        ordering = ('dia_semana', 'hora')
        verbose_name_plural = 'turnos médicos'
        constraints = [
            models.UniqueConstraint(fields=('tramite', 'dia_semana', 'hora'), name='turno_medico_unico'),
            models.CheckConstraint(condition=models.Q(dia_semana__in=(0, 1)), name='turno_medico_lunes_martes'),
        ]

    def __str__(self):
        return f'{self.get_dia_semana_display()} {self.hora:%H:%M}'


class ExpedienteClinico(models.Model):
    CAMPOS_ANTECEDENTES = (
        'antecedentes_familiares', 'antecedentes_no_patologicos',
        'antecedentes_patologicos', 'antecedentes_gineco_obstetricos',
    )

    ciudadano = models.OneToOneField(
        Ciudadano, on_delete=models.CASCADE, related_name='expediente_clinico'
    )
    creado = models.DateTimeField(auto_now_add=True)
    edad = models.PositiveSmallIntegerField()
    genero = models.CharField('género', max_length=50)
    estado_civil = models.CharField(max_length=50)
    ocupacion = models.CharField('ocupación', max_length=150)
    lugar_origen = models.CharField(max_length=150)
    lugar_residencia = models.CharField(max_length=150)
    escolaridad = models.CharField(max_length=100)
    domicilio = models.CharField(max_length=250)
    telefono = models.CharField('teléfono', max_length=25)
    tutor = models.CharField('nombre del tutor o tutora', max_length=200, blank=True)
    parentesco = models.CharField(max_length=100, blank=True)
    antecedentes_familiares = models.TextField('antecedentes heredofamiliares', blank=True)
    antecedentes_no_patologicos = models.TextField('antecedentes personales no patológicos', blank=True)
    antecedentes_patologicos = models.TextField('antecedentes personales patológicos', blank=True)
    antecedentes_gineco_obstetricos = models.TextField('antecedentes gineco-obstétricos', blank=True)

    class Meta:
        verbose_name = 'expediente clínico'
        verbose_name_plural = 'expedientes clínicos'

    def __str__(self):
        return f'Expediente {self.pk} · {self.ciudadano}'


class ConsultaClinica(models.Model):
    SISTEMAS = (
        ('cardiovascular', 'Cardiovascular'), ('respiratorio', 'Respiratorio'),
        ('gastrointestinal', 'Gastrointestinal'), ('genitourinario', 'Genitourinario'),
        ('hematico_linfatico', 'Hemático y linfático'), ('endocrino', 'Endocrino'),
        ('nervioso', 'Nervioso'), ('musculoesqueletico', 'Musculoesquelético'),
        ('piel', 'Piel, mucosas y anexos'), ('psicosomatico', 'Psicosomático'),
    )
    REGIONES = (
        ('cabeza', 'Cabeza'), ('cuello', 'Cuello'), ('torax', 'Tórax'),
        ('abdomen', 'Abdomen'), ('extremidades', 'Extremidades'), ('genitales', 'Genitales'),
    )

    cita = models.OneToOneField(Cita, on_delete=models.CASCADE, related_name='consulta_clinica')
    datos_odontologicos = models.JSONField(default=dict, blank=True, editable=False)
    elaborada = models.DateTimeField(auto_now_add=True)
    padecimiento_actual = models.TextField(blank=True)
    interrogatorio = models.TextField('interrogatorio por aparatos y sistemas', blank=True)
    signos_vitales = models.TextField(blank=True)
    peso_kg = models.DecimalField('Peso (kg)', max_digits=5, decimal_places=2, null=True, blank=True,
                                  validators=[MinValueValidator(Decimal('0.01'))])
    talla_m = models.DecimalField('Talla (m)', max_digits=4, decimal_places=2, null=True, blank=True,
                                  validators=[MinValueValidator(Decimal('0.01'))])
    tension_arterial = models.CharField('Tensión arterial (mmHg)', max_length=15, blank=True)
    frecuencia_cardiaca = models.PositiveSmallIntegerField('Frecuencia cardíaca (por minuto)', null=True, blank=True)
    frecuencia_respiratoria = models.PositiveSmallIntegerField('Frecuencia respiratoria (por minuto)', null=True, blank=True)
    temperatura_c = models.DecimalField('Temperatura (°C)', max_digits=4, decimal_places=1, null=True, blank=True)
    saturacion_oxigeno = models.PositiveSmallIntegerField('Saturación de oxígeno (%)', null=True, blank=True,
                                                           validators=[MaxValueValidator(100)])
    glucosa_mg_dl = models.PositiveSmallIntegerField('Glucosa (mg/dL)', null=True, blank=True)
    revision_sistemas = models.JSONField(default=dict, blank=True)
    revision_regiones = models.JSONField(default=dict, blank=True)
    habitus_exterior = models.TextField(blank=True)
    exploracion_regiones = models.TextField('exploración por regiones', blank=True)
    resultados = models.TextField('resultados de laboratorio y gabinete', blank=True)
    diagnostico = models.TextField('impresión diagnóstica', blank=True)
    tratamiento = models.TextField('tratamiento e indicaciones', blank=True)
    indicaciones_especiales = models.TextField(blank=True)
    pronostico = models.TextField('pronóstico', blank=True)
    guia_clinica = models.TextField('guía de práctica clínica de referencia', blank=True)
    acciones_linea_vida = models.TextField('acciones de línea de vida', blank=True)
    medico = models.CharField('nombre del médico', max_length=200)
    cedula_profesional = models.CharField('cédula profesional', max_length=30)

    class Meta:
        verbose_name = 'consulta clínica'
        verbose_name_plural = 'consultas clínicas'

    def __str__(self):
        return self.cita.folio_cita

    @property
    def imc(self):
        if self.peso_kg and self.talla_m:
            return (self.peso_kg / self.talla_m ** 2).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
        return None


def validar_pdf_clinico(archivo):
    if archivo.size > 5 * 1024 * 1024:
        raise ValidationError('El PDF supera los 5 MB.')
    cabecera = archivo.read(5)
    archivo.seek(0)
    if not archivo.name.lower().endswith('.pdf') or cabecera != b'%PDF-':
        raise ValidationError('Selecciona un archivo PDF.')


class DocumentoClinico(models.Model):
    expediente = models.ForeignKey(ExpedienteClinico, on_delete=models.CASCADE, related_name='documentos')
    consulta = models.OneToOneField(
        ConsultaClinica, on_delete=models.CASCADE, null=True, blank=True,
        related_name='pdf_institucional', editable=False,
    )
    generado_por = models.ForeignKey(
        Ciudadano, on_delete=models.SET_NULL, null=True, blank=True, editable=False,
    )
    nombre = models.CharField(max_length=255, editable=False)
    contenido = models.BinaryField()
    fecha_subida = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'documento clínico'
        verbose_name_plural = 'documentos clínicos'

    def __str__(self):
        return self.nombre


class PersonaSocial(models.Model):
    responsable = models.ForeignKey(Ciudadano, on_delete=models.CASCADE, related_name='personas_sociales')
    clave = models.CharField(max_length=40)
    nombre = models.CharField(max_length=250)
    curp = models.CharField(max_length=18, blank=True)
    fecha_nacimiento = models.DateField()
    parentesco = models.CharField(max_length=80)
    datos = models.JSONField(default=dict, blank=True)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('responsable', 'clave'), name='persona_social_unica')]

    def __str__(self):
        return self.nombre


class SedeSocial(models.Model):
    nombre = models.CharField(max_length=200)
    direccion = models.CharField('dirección', max_length=350)
    activa = models.BooleanField(default=True)
    telefono = models.CharField('teléfono', max_length=60, blank=True)
    mapa = models.URLField('ubicación en mapa', blank=True)
    limite_diario = models.PositiveSmallIntegerField('límite de citas por día (0 sin límite)', default=0)

    def __str__(self):
        return self.nombre


class HorarioSocial(models.Model):
    tramite = models.ForeignKey(Tramite, on_delete=models.CASCADE)
    sede = models.ForeignKey(SedeSocial, on_delete=models.CASCADE)
    dia = models.PositiveSmallIntegerField(choices=HorarioDireccion.DIAS_SEMANA)
    inicio = models.TimeField()
    fin = models.TimeField()
    duracion = models.PositiveSmallIntegerField('duración en minutos', default=30)
    cupo = models.PositiveSmallIntegerField(default=1)

    def clean(self):
        if not self.tramite_id or not self.sede_id or self.dia is None or self.inicio is None or self.fin is None:
            return
        if not (self.tramite.servicio_procuraduria or self.tramite.servicio_estancia or self.tramite.es_adulto_mayor):
            raise ValidationError('Selecciona un trámite de Procuraduría Social o Estancias Infantiles.')
        if self.fin <= self.inicio or not self.duracion or not self.cupo:
            raise ValidationError('Revisa horario, duración y cupo.')
        if self.tramite.es_adulto_mayor:
            from datetime import time
            if self.dia > 4 or self.inicio < time(9) or self.fin > time(14) or self.duracion != 50:
                raise ValidationError('Adultos Mayores: lunes a viernes, de 09:00 a 14:00, citas de 50 minutos.')
        similares = type(self).objects.filter(
            tramite=self.tramite, sede=self.sede, dia=self.dia,
            inicio__lt=self.fin, fin__gt=self.inicio,
        ).exclude(pk=self.pk)
        if similares.exists():
            raise ValidationError('Este horario se cruza con otro del mismo trámite y sede.')


class TurnoSocial(models.Model):
    tramite = models.ForeignKey(Tramite, on_delete=models.CASCADE)
    sede = models.ForeignKey(SedeSocial, on_delete=models.PROTECT)
    fecha = models.DateField()
    hora = models.TimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=('tramite', 'sede', 'fecha', 'hora'), name='turno_social_unico')]


class DocumentoSocial(models.Model):
    responsable = models.ForeignKey(Ciudadano, on_delete=models.CASCADE)
    persona = models.ForeignKey(PersonaSocial, on_delete=models.CASCADE)
    tipo = models.CharField(max_length=40)
    contexto = models.CharField(max_length=64)
    archivo_original = models.ForeignKey(ArchivoRequisito, on_delete=models.CASCADE, null=True, blank=True)
    contenido = models.BinaryField(null=True, blank=True)
    nombre = models.CharField(max_length=255)
    estado = models.CharField(max_length=20, default='Pendiente')
    observaciones = models.TextField(blank=True)
    fecha_documento = models.DateField(null=True, blank=True)
    vence = models.DateField(null=True, blank=True)
    sin_vencimiento = models.BooleanField(default=False)
    revisor = models.ForeignKey(Ciudadano, on_delete=models.SET_NULL, null=True, related_name='+')
    creado = models.DateTimeField(auto_now_add=True)
    validado = models.DateTimeField(null=True, blank=True)


class RequisitoSocial(models.Model):
    solicitud = models.ForeignKey(Solicitud, on_delete=models.CASCADE, related_name='requisitos_sociales')
    tipo = models.CharField(max_length=40)
    documento = models.ForeignKey(DocumentoSocial, on_delete=models.CASCADE)
    reutilizado = models.BooleanField(default=False)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('solicitud', 'tipo'), name='requisito_social_unico')]


class AtencionSocial(models.Model):
    cita = models.OneToOneField(Cita, on_delete=models.CASCADE, related_name='atencion_social')
    datos = models.JSONField(default=dict)
    identificacion = models.JSONField(default=dict)
    version = models.PositiveIntegerField(default=0)
    finalizada = models.DateTimeField(null=True, blank=True)
    funcionario = models.ForeignKey(Ciudadano, on_delete=models.SET_NULL, null=True)
    word = models.BinaryField(null=True, blank=True)
    pdf = models.BinaryField(null=True, blank=True)
    actualizado = models.DateTimeField(auto_now=True)


class ConstanciaInasistenciaSocial(models.Model):
    cita = models.OneToOneField(Cita, on_delete=models.CASCADE, related_name='constancia_inasistencia')
    tolerancia_minutos = models.PositiveSmallIntegerField(default=10)
    limite_tolerancia = models.DateTimeField()
    registrado = models.DateTimeField(auto_now_add=True)
    funcionario = models.ForeignKey(Ciudadano, on_delete=models.SET_NULL, null=True, related_name='+')
    observaciones = models.TextField(blank=True)
    pdf = models.BinaryField()

    class Meta:
        verbose_name_plural = 'constancias de inasistencia de Estudio Socioeconómico'


class BloqueoAgenda(models.Model):
    sede = models.ForeignKey(SedeSocial, on_delete=models.CASCADE, null=True, blank=True)
    funcionario = models.ForeignKey(Ciudadano, on_delete=models.CASCADE, null=True, blank=True)
    desde = models.DateField()
    hasta = models.DateField()
    motivo = models.CharField(max_length=200)

    class Meta:
        verbose_name = 'día inhábil o suspensión'
        verbose_name_plural = 'días inhábiles, vacaciones y suspensiones'

    def clean(self):
        if self.desde and self.hasta and self.hasta < self.desde:
            raise ValidationError('La fecha final debe ser posterior a la inicial.')

    def __str__(self):
        return f'{self.desde} a {self.hasta} · {self.motivo}'


class RegistroInfantil(models.Model):
    sala = models.ForeignKey('SalaEstancia', on_delete=models.SET_NULL, null=True, blank=True, related_name='inscripciones')
    solicitud = models.OneToOneField(Solicitud, on_delete=models.CASCADE, related_name='registro_infantil')
    datos = models.JSONField(default=dict)
    sede = models.ForeignKey(SedeSocial, on_delete=models.CASCADE)
    grupo = models.CharField('grupo o sala', max_length=100, blank=True)
    titular_sala = models.CharField('titular de sala o grupo', max_length=200, blank=True)
    estado = models.CharField(max_length=15, default='Por atender', choices=[('Por atender', 'Por atender'), ('Observado', 'Requiere corrección'), ('Inscrito', 'Inscrito')])
    observaciones = models.TextField(blank=True)
    fecha_inscripcion = models.DateField(null=True, blank=True)
    funcionario = models.ForeignKey(Ciudadano, on_delete=models.SET_NULL, null=True, blank=True)
    expediente_pdf = models.BinaryField(null=True, blank=True)
    expediente_word = models.BinaryField(null=True, blank=True)


class ControlEstancia(models.Model):
    sede = models.OneToOneField(SedeSocial,on_delete=models.CASCADE,related_name='control_estancia')
    cupos_confirmados = models.BooleanField('Cuadro de cupos confirmado por coordinación',default=False)
    recepcion_pausada = models.BooleanField('Pausar nuevas solicitudes',default=False)
    actualizado = models.DateTimeField(auto_now=True)

    def __str__(self):
        return str(self.sede)

    class Meta:
        verbose_name='control de estancia'
        verbose_name_plural='control de estancias'


class SalaEstancia(models.Model):
    control = models.ForeignKey(ControlEstancia,on_delete=models.CASCADE,related_name='salas')
    nombre = models.CharField(max_length=100)
    capacidad = models.PositiveSmallIntegerField('Capacidad total')
    matricula_reportada = models.PositiveSmallIntegerField('Matrícula previa al registro de esta sala en plataforma',default=0,
        help_text='No incluir las inscripciones que se generen después en esta plataforma; se suman automáticamente.')
    actualizado = models.DateTimeField(auto_now=True)

    @property
    def matricula(self):
        return self.matricula_reportada+self.inscripciones.filter(estado='Inscrito').count()

    @property
    def disponibles(self):
        return max(0,self.capacidad-self.matricula)

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.capacidad is not None and self.matricula_reportada is not None and self.capacidad < self.matricula_reportada+(self.inscripciones.filter(estado='Inscrito').count() if self.pk else 0):
            raise ValidationError('La capacidad no puede ser menor que la matrícula registrada.')

    def __str__(self):
        return f'{self.control.sede} · {self.nombre}'

    class Meta:
        verbose_name='sala de estancia'
        verbose_name_plural='salas y cupos de estancias'
        constraints=[models.UniqueConstraint(fields=('control','nombre'),name='sala_estancia_nombre_unico')]


class ContactoInfantil(models.Model):
    registro = models.ForeignKey(RegistroInfantil, on_delete=models.CASCADE, related_name='contactos')
    nombre = models.CharField(max_length=200)
    parentesco = models.CharField(max_length=100)
    domicilio = models.CharField(max_length=400)
    telefono = models.CharField('teléfono celular', max_length=25)
    puede_recoger = models.BooleanField('autorizado para ingresar y recoger al menor', default=False)
    emergencia = models.BooleanField('contacto de emergencia', default=True)
    foto = models.BinaryField(null=True, blank=True)
    nombre_foto = models.CharField(max_length=255, blank=True)


class FormatoEstancia(models.Model):
    tipo = models.CharField(max_length=20, unique=True, choices=[
        ('identificacion', 'Ficha de identificación del menor'), ('tutores', 'Datos de tutores o tutoras'),
        ('contactos', 'Directorio de contactos de emergencia'), ('compromiso', 'Carta compromiso de salud'),
        ('constancia', 'Constancia de inscripción'), ('recogida', 'Autorizados para recoger al menor'),
        ('emergencias', 'Autorizados exclusivamente para emergencias'),
    ])
    nombre = models.CharField(max_length=255)
    contenido = models.BinaryField()
    mapeo_campos = models.JSONField(default=dict, blank=True, help_text='PDF rellenable: nombre del campo PDF → dato del expediente. En Word se utilizan marcadores como {{nombre}}.')

    class Meta:
        verbose_name = 'formato original de estancia'
        verbose_name_plural = 'formatos originales de estancias'

    def __str__(self):
        return self.get_tipo_display()


class DocumentoInfantil(models.Model):
    registro = models.ForeignKey(RegistroInfantil, on_delete=models.CASCADE, related_name='documentos')
    tipo = models.CharField(max_length=20)
    nombre = models.CharField(max_length=255)
    contenido = models.BinaryField()
    es_generado = models.BooleanField(default=True)
    creado = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=('registro', 'tipo'), name='documento_infantil_unico')]


class SolicitudAdultoMayor(models.Model):
    solicitud = models.OneToOneField(Solicitud, on_delete=models.CASCADE, related_name='adulto_mayor')
    datos = models.JSONField(default=dict)
    requiere_valoracion = models.BooleanField(default=False)
    estado = models.CharField(max_length=40, default='Pendiente de confirmación')
    notas_personal = models.TextField(blank=True)
    actualizado = models.DateTimeField(auto_now=True)


class SeguimientoAdultoMayor(models.Model):
    registro=models.ForeignKey(SolicitudAdultoMayor,on_delete=models.CASCADE,related_name='seguimientos')
    funcionario=models.ForeignKey(Ciudadano,on_delete=models.SET_NULL,null=True)
    creado=models.DateTimeField(auto_now_add=True)
    estado_anterior=models.CharField(max_length=40)
    estado_nuevo=models.CharField(max_length=40)
    comentario=models.TextField(blank=True)
    datos=models.JSONField(default=dict)

    class Meta:
        ordering=('creado','pk')
        verbose_name='seguimiento de Adulto Mayor'
        verbose_name_plural='bitácora de Adulto Mayor'


class BloqueoAdultoMayor(models.Model):
    tramite=models.ForeignKey(Tramite,on_delete=models.CASCADE)
    sede=models.ForeignKey(SedeSocial,on_delete=models.CASCADE)
    desde=models.DateField()
    hasta=models.DateField()
    motivo=models.CharField(max_length=200)

    def clean(self):
        if self.desde and self.hasta and self.hasta<self.desde:
            raise ValidationError('La fecha final debe ser igual o posterior a la inicial.')

    class Meta:
        verbose_name='bloqueo de Adulto Mayor'
        verbose_name_plural='bloqueos de Adulto Mayor'


class ActividadComunitaria(models.Model):
    CATEGORIAS = [('taller', 'Taller'), ('capacitacion', 'Capacitación'), ('actividad', 'Actividad')]
    nombre = models.CharField(max_length=160)
    categoria = models.CharField(max_length=15, choices=CATEGORIAS, default='taller')
    descripcion = models.TextField(blank=True)
    costo = models.CharField(max_length=100, default='Por confirmar en sede')
    activa = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'actividad comunitaria'
        verbose_name_plural = 'actividades comunitarias'
        ordering = ['nombre']

    def __str__(self):
        return self.nombre


class HorarioComunitario(models.Model):
    oferta = models.ForeignKey('OfertaComunitaria', on_delete=models.SET_NULL, null=True, blank=True)
    actividad = models.ForeignKey(ActividadComunitaria, on_delete=models.CASCADE, related_name='horarios')
    sede = models.ForeignKey(SedeSocial, on_delete=models.CASCADE, related_name='horarios_comunitarios')
    dia = models.PositiveSmallIntegerField(choices=[(i,n) for i,n in enumerate(('Lunes','Martes','Miércoles','Jueves','Viernes','Sábado','Domingo'))])
    inicio = models.TimeField()
    fin = models.TimeField()
    cupo = models.PositiveSmallIntegerField(default=15)
    confirmado = models.BooleanField('Programación confirmada por el centro', default=False)
    activo = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'horario comunitario'
        verbose_name_plural = 'horarios comunitarios'
        ordering = ['dia', 'inicio']
        constraints = [
            models.CheckConstraint(condition=models.Q(fin__gt=models.F('inicio')), name='comunitario_hora_fin_posterior'),
            models.CheckConstraint(condition=models.Q(cupo__gte=1), name='comunitario_cupo_positivo'),
            models.CheckConstraint(condition=models.Q(dia__lte=6), name='comunitario_dia_valido'),
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        super().clean()
        if self.inicio and self.fin and self.inicio >= self.fin:
            raise ValidationError('La hora final debe ser posterior a la hora de inicio.')
        if not self.cupo or self.cupo > 300:
            raise ValidationError({'cupo': 'Indica un cupo de 1 a 300 personas.'})
        if self.actividad_id and self.sede_id and self.inicio and self.fin:
            if HorarioComunitario.objects.filter(actividad_id=self.actividad_id,sede_id=self.sede_id,dia=self.dia,
                    inicio__lt=self.fin,fin__gt=self.inicio,activo=True).exclude(pk=self.pk).exists() and self.activo:
                raise ValidationError('Ya hay un horario de esta actividad que se cruza en la misma sede.')

    def __str__(self):
        return f'{self.actividad} · {self.sede} · {self.get_dia_display()} {self.inicio:%H:%M}'


class ReservaComunitaria(models.Model):
    solicitud = models.OneToOneField(Solicitud, on_delete=models.CASCADE, related_name='reserva_comunitaria')
    horario = models.ForeignKey(HorarioComunitario, on_delete=models.SET_NULL, null=True, related_name='reservas')
    datos = models.JSONField(default=dict)
    actualizado = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'reserva comunitaria'
        verbose_name_plural = 'reservas comunitarias'

    def __str__(self):
        return self.solicitud.folio


class NotaComunitaria(models.Model):
    reserva=models.ForeignKey(ReservaComunitaria,on_delete=models.CASCADE,related_name='notas')
    funcionario=models.ForeignKey(Ciudadano,on_delete=models.SET_NULL,null=True)
    creado=models.DateTimeField(auto_now_add=True)
    comentario=models.TextField(max_length=2000)

    class Meta:
        ordering=('creado','pk')
        verbose_name='nota administrativa comunitaria'
        verbose_name_plural='notas administrativas comunitarias'

class AsignacionFuncionario(models.Model):
    usuario = models.ForeignKey(Ciudadano, on_delete=models.CASCADE, related_name='asignaciones_operativas')
    area = models.ForeignKey(Direccion, on_delete=models.CASCADE, null=True, blank=True)
    tramite = models.ForeignKey(Tramite, on_delete=models.CASCADE, null=True, blank=True)
    activa = models.BooleanField(default=True)
    todas_las_sedes = models.BooleanField('Ver todas las sedes del trámite asignado', default=False)
    puede_gestionar_cupos = models.BooleanField('Gestionar cupos y pausar recepción de estancias', default=False)
    sedes = models.ManyToManyField('SedeSocial', blank=True, related_name='asignaciones_funcionarios')
    puede_consultar = models.BooleanField('Consultar expedientes y citas', default=True)
    puede_validar = models.BooleanField('Validar documentos y confirmar lugares', default=True)
    puede_capturar = models.BooleanField('Capturar y modificar información', default=True)
    puede_finalizar = models.BooleanField('Finalizar atención y registrar asistencia', default=True)
    puede_cancelar = models.BooleanField('Cancelar o reprogramar citas', default=True)
    puede_descargar = models.BooleanField('Descargar documentos', default=True)
    personalizar_permisos = models.BooleanField('Usar solamente los permisos seleccionados', default=False,
        help_text='Desactivado: permisos operativos completos del trámite. Activado sin seleccionar permisos: sin acceso operativo.')
    permisos_personalizados = models.ManyToManyField('auth.Permission', blank=True,
        limit_choices_to={'content_type__app_label':'ciudadanos'}, related_name='+')

    class Meta:
        verbose_name = 'asignación de funcionario'
        verbose_name_plural = 'asignaciones de funcionarios por área o trámite'
        constraints = [models.CheckConstraint(condition=(
            models.Q(area__isnull=False,tramite__isnull=True)|models.Q(area__isnull=True,tramite__isnull=False)),
            name='asignacion_area_o_tramite')]

    def clean(self):
        from django.core.exceptions import ValidationError
        if bool(self.area_id)==bool(self.tramite_id):
            raise ValidationError('Selecciona un área o un trámite, exclusivamente.')
        if self.usuario_id and not self.usuario.is_staff:
            raise ValidationError('El usuario debe tener activada la opción staff en su cuenta.')

    def __str__(self):
        return f'{self.usuario} · {self.tramite or self.area}'


class OfertaComunitaria(models.Model):
    actividad = models.ForeignKey(ActividadComunitaria, on_delete=models.CASCADE, related_name='ofertas')
    sede = models.ForeignKey(SedeSocial, on_delete=models.CASCADE)
    responsable = models.CharField(max_length=200, blank=True)
    dias = models.CharField(max_length=200)
    horario_texto = models.CharField(max_length=100)
    fuente = models.CharField(max_length=200, default='PDF CDC recibido el 02/12/2026')

    class Meta:
        verbose_name = 'oferta oficial comunitaria'
        verbose_name_plural = 'ofertas oficiales comunitarias'
