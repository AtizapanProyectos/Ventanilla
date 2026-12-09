from io import BytesIO

from django import forms
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin
from django.core.exceptions import PermissionDenied
from django.http import FileResponse
from django.shortcuts import get_object_or_404
from django.urls import path, reverse
from django.utils.html import format_html
from .models import *


@admin.register(Ciudadano)
class CiudadanoAdmin(UserAdmin):
    # Como Ciudadano usa curp como PK y no username, hay que sobreescribir
    # los fieldsets/list que UserAdmin trae por defecto
    model = Ciudadano
    list_display = ('curp', 'nombre', 'apellidos', 'email', 'is_active', 'is_staff')
    list_filter = ('is_active', 'is_staff', 'genero')
    search_fields = ('curp', 'nombre', 'apellidos', 'email')
    ordering = ('curp',)

    fieldsets = (
        (None, {'fields': ('curp', 'password')}),
        ('Datos personales', {
            'fields': (
                'nombre', 'apellidos', 'email', 'fecha_nacimiento', 'genero',
                'telefono_cel', 'telefono_casa',
            )
        }),
        ('Domicilio', {
            'fields': ('cp', 'colonia', 'calle', 'numero', 'numero_interior', 'municipio', 'estado_domicilio', 'mz_lt')
        }),
        ('Datos profesionales', {'fields': ('cedula_profesional', 'bienvenida_completada')}),
        ('Datos del proveedor', {'fields': ('tipo_persona', 'rfc', 'razon_social', 'tiene_representante')}),
        ('Permisos', {
            'description': 'Para entrar a Django Admin, la cuenta debe estar activa y marcada como staff.',
            'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions')
        }),
        ('Fechas', {'fields': ('fecha_registro', 'last_login')}),
    )

    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('curp', 'email', 'nombre', 'apellidos', 'password1', 'password2'),
        }),
    )

    readonly_fields = ('fecha_registro', 'last_login')


@admin.register(Documento)
class DocumentoAdmin(admin.ModelAdmin):
    list_display = ('ciudadano', 'archivo_curp', 'fecha_subida', 'verificado')
    list_filter = ('verificado',)
    search_fields = ('ciudadano__curp', 'ciudadano__nombre')


@admin.register(Direccion)
class DireccionAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'descripcion')
    search_fields = ('nombre',)


class RequisitoInline(admin.TabularInline):
    model = Requisito
    extra = 1


class TurnoMedicoInline(admin.TabularInline):
    model = TurnoMedico
    extra = 0


class HorarioProveedorInline(admin.TabularInline):
    model = HorarioProveedor
    extra = 0


class HorarioConsultaInline(admin.TabularInline):
    model = HorarioConsultaMedica
    extra = 0


class HorarioServicioSocialInline(admin.TabularInline):
    model = HorarioCitaServicioSocial
    extra = 0


@admin.register(BloqueoCitaServicioSocial)
class BloqueoServicioSocialAdmin(admin.ModelAdmin):
    list_display = ('tramite', 'desde', 'hasta', 'motivo')
    list_filter = ('tramite', 'desde')


@admin.register(BloqueoConsultaMedica)
class BloqueoConsultaAdmin(admin.ModelAdmin):
    list_display = ('tramite', 'desde', 'hasta', 'motivo')
    list_filter = ('tramite', 'desde')


@admin.register(Tramite)
class TramiteAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'direccion', 'tiempo', 'costo', 'modalidad', 'es_cita_medica', 'es_cita_dental', 'es_servicio_social')
    list_filter = ('direccion', 'modalidad', 'es_cita_medica', 'es_cita_dental', 'es_servicio_social', 'es_alta_proveedor')
    search_fields = ('nombre',)
    inlines = [RequisitoInline, TurnoMedicoInline]

    def get_inlines(self, request, obj=None):
        if obj and obj.es_servicio_social:
            return [RequisitoInline, HorarioServicioSocialInline]
        if obj and obj.es_cita_medica and not obj.es_cita_dental:
            return [RequisitoInline, HorarioConsultaInline]
        return [*self.inlines, HorarioProveedorInline] if obj and obj.es_alta_proveedor else self.inlines


@admin.register(SedeSocial)
class SedeSocialAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'direccion', 'telefono', 'limite_diario', 'activa')


@admin.register(HorarioSocial)
class HorarioSocialAdmin(admin.ModelAdmin):
    list_display = ('tramite', 'sede', 'dia', 'inicio', 'fin', 'duracion', 'cupo')
    list_filter = ('tramite', 'sede')

    def save_model(self, request, obj, form, change):
        from django.db import transaction
        with transaction.atomic():
            SedeSocial.objects.select_for_update().get(pk=obj.sede_id)
            obj.full_clean()
            super().save_model(request, obj, form, change)


@admin.register(BloqueoAgenda)
class BloqueoAgendaAdmin(admin.ModelAdmin):
    list_display = ('desde', 'hasta', 'sede', 'funcionario', 'motivo')
    list_filter = ('sede',)
    autocomplete_fields = ('funcionario',)


class FormatoEstanciaForm(forms.ModelForm):
    archivo = forms.FileField(label='Formato original (PDF o Word DOCX, hasta 10 MB)', required=False)

    class Meta:
        model = FormatoEstancia
        fields = ('tipo','mapeo_campos')

    def clean_mapeo_campos(self):
        mapa=self.cleaned_data.get('mapeo_campos') or {}
        if not isinstance(mapa,dict) or any(not isinstance(k,str) or not isinstance(v,str) for k,v in mapa.items()):
            raise forms.ValidationError('Utiliza un objeto con nombres de campos y datos del expediente como texto.')
        return mapa

    def clean_archivo(self):
        archivo = self.cleaned_data.get('archivo')
        if not archivo:
            if not self.instance.pk:
                raise forms.ValidationError('Selecciona el formato original.')
            return None
        if archivo.size > 10 * 1024 * 1024:
            raise forms.ValidationError('El archivo supera los 10 MB.')
        cabecera = archivo.read(5); archivo.seek(0)
        if not ((archivo.name.lower().endswith('.pdf') and cabecera==b'%PDF-') or
                (archivo.name.lower().endswith('.docx') and cabecera.startswith(b'PK'))):
            raise forms.ValidationError('Selecciona un PDF o Word DOCX válido.')
        return archivo

    def save(self, commit=True):
        obj = super().save(commit=False)
        archivo = self.cleaned_data.get('archivo')
        if archivo:
            obj.nombre, obj.contenido = archivo.name, archivo.read()
        if commit:
            obj.save()
        return obj


@admin.register(FormatoEstancia)
class FormatoEstanciaAdmin(admin.ModelAdmin):
    form = FormatoEstanciaForm
    list_display = ('tipo', 'nombre')
    readonly_fields = ('nombre',)

    def get_queryset(self, request):
        return super().get_queryset(request).defer('contenido')


@admin.register(Requisito)
class RequisitoAdmin(admin.ModelAdmin):
    list_display = ('tramite', 'descripcion')
    list_filter = ('tramite',)
    search_fields = ('descripcion',)


class ArchivoRequisitoForm(forms.ModelForm):
    class Meta:
        model = ArchivoRequisito
        fields = '__all__'

    def clean(self):
        datos = super().clean()
        if self.instance.pk and (self.instance.origen_id or self.instance.vinculos.exists()):
            protegidos = ('archivo', 'origen', 'tipo_documento', 'titular_documento', 'solicitud', 'requisito')
            if any(campo in self.changed_data for campo in protegidos):
                raise forms.ValidationError('El documento vinculado conserva su archivo e identidad originales.')
        origen = datos.get('origen')
        solicitud = datos.get('solicitud')
        if origen and (origen.origen_id or origen.pk == self.instance.pk or not solicitud
                       or origen.solicitud.ciudadano_id != solicitud.ciudadano_id
                       or origen.tipo_documento != datos.get('tipo_documento')
                       or origen.titular_documento != datos.get('titular_documento')):
            raise forms.ValidationError('El vínculo debe corresponder a un documento del mismo titular y tipo.')
        return datos


class ArchivoRequisitoInline(admin.TabularInline):
    model = ArchivoRequisito
    form = ArchivoRequisitoForm
    extra = 0

    def get_queryset(self, request):
        return super().get_queryset(request).defer('contenido_pdf')


@admin.register(Solicitud)
class SolicitudAdmin(admin.ModelAdmin):
    list_display = ('folio', 'tramite', 'ciudadano', 'estado', 'fecha_creacion')
    list_filter = ('estado', 'tramite')
    search_fields = ('folio', 'ciudadano__curp', 'ciudadano__nombre')
    readonly_fields = ('folio', 'fecha_creacion')
    inlines = [ArchivoRequisitoInline]


@admin.register(ArchivoRequisito)
class ArchivoRequisitoAdmin(admin.ModelAdmin):
    form = ArchivoRequisitoForm
    list_display = ('solicitud', 'requisito', 'estado_validacion', 'fecha_subida')
    list_filter = ('estado_validacion',)
    search_fields = ('solicitud__folio',)

    def get_queryset(self, request):
        return super().get_queryset(request).defer('contenido_pdf')


class CitaAdminForm(forms.ModelForm):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.fields['asistencia'].required=False

    def clean_asistencia(self):
        return self.cleaned_data.get('asistencia') or self.instance.asistencia or 'Pendiente'

    def _validar_reprogramacion(self, fecha, hora):
        cita = self.instance
        if cita.tramite.es_servicio_social:
            from .agenda_servicio_social import validar_turno
            Tramite.objects.select_for_update().get(pk=cita.tramite_id)
            try:
                validar_turno(cita.tramite, fecha, hora, cita.pk)
            except forms.ValidationError as error:
                self.add_error('fecha', error)
            return
        if cita.tramite.es_cita_medica and not cita.tramite.es_cita_dental:
            from .agenda_medica import validar_turno
            Tramite.objects.select_for_update().get(pk=cita.tramite_id)
            try:
                validar_turno(cita.tramite, fecha, hora, cita.pk)
            except forms.ValidationError as error:
                self.add_error('fecha', error)
            return
        activas = Cita.objects.exclude(pk=cita.pk).exclude(estado__in=('Cancelada', 'Reprogramada'))
        if cita.turno_social_id:
            from .agenda_comunitaria import bloqueado
            sede = SedeSocial.objects.select_for_update().get(pk=cita.turno_social.sede_id)
            if bloqueado(fecha, sede, cita.funcionario):
                self.add_error('fecha', 'La sede o el profesional no tienen atención disponible ese día.')
                return
            citas_sede = activas.filter(turno_social__sede=sede, fecha=fecha)
            if sede.limite_diario and citas_sede.count() >= sede.limite_diario:
                self.add_error('fecha', 'La sede ya alcanzó su límite de citas para ese día.')
                return
            ocupadas = citas_sede.filter(hora=hora)
            if cita.tramite.servicio_estancia:
                ocupadas = ocupadas.exclude(tramite__servicio_estancia='')
            else:
                ocupadas = ocupadas.filter(tramite_id=cita.tramite_id)
            cupo = HorarioSocial.objects.filter(
                tramite_id=cita.tramite_id, sede=sede, dia=fecha.weekday(), inicio__lte=hora, fin__gt=hora,
            ).order_by('-cupo').values_list('cupo', flat=True).first() or 1
            llena = ocupadas.count() >= cupo
        else:
            # Serialize administrative changes with reservations from the citizen agenda.
            Tramite.objects.select_for_update().get(pk=cita.tramite_id)
            llena = activas.filter(tramite_id=cita.tramite_id, fecha=fecha, hora=hora).exists()
        if llena:
            self.add_error('hora', 'Ese horario ya está ocupado. Elige otra hora.')

    def clean(self):
        datos = super().clean()
        tramite = datos.get('tramite')
        if tramite and tramite.es_cita_medica:
            self.add_error('tramite', 'La cita médica se crea desde la agenda del ciudadano.')
        if tramite and tramite.es_alta_proveedor:
            self.add_error('tramite', 'La cita de proveedor se crea desde la agenda del solicitante.')
        if self.instance.solicitud_id and self.instance.estado in ('Cancelada', 'Reprogramada'):
            if datos.get('estado') == 'Programada':
                self.add_error('estado', 'La cita debe reservarse de nuevo desde la agenda.')
        fecha, hora = datos.get('fecha'), datos.get('hora')
        if self.instance.pk and self.instance.solicitud_id and fecha and hora:
            if (fecha, hora) != (self.instance.fecha, self.instance.hora):
                self._validar_reprogramacion(fecha, hora)
        return datos


class ConsultaClinicaInline(admin.StackedInline):
    model = ConsultaClinica
    exclude = ('cedula_profesional',)
    extra = 0
    readonly_fields = ('elaborada',)

    def has_change_permission(self, request, obj=None):
        if obj and DocumentoClinico.objects.filter(consulta__cita=obj).exists():
            return False
        return super().has_change_permission(request, obj)


@admin.register(Cita)
class CitaAdmin(admin.ModelAdmin):
    form = CitaAdminForm
    list_display = ('folio_cita', 'ciudadano', 'funcionario', 'tramite', 'fecha', 'hora', 'estado','asistencia')
    list_filter = ('estado','asistencia', 'fecha', 'tramite')
    search_fields = ('folio_cita', 'ciudadano__curp', 'ciudadano__nombre')
    readonly_fields = ('folio_cita', 'fecha_creacion')
    date_hierarchy = 'fecha'

    def get_readonly_fields(self, request, obj=None):
        campos = (*self.readonly_fields, 'solicitud')
        if obj and obj.solicitud_id:
            campos = (*campos, 'ciudadano', 'tramite', 'turno_social', 'expediente')
            if obj.estado not in ('Pendiente', 'Programada') or obj.tramite.es_centro_comunitario:
                return (*campos, 'fecha', 'hora')
        return campos

    def save_model(self, request, obj, form, change):
        if change and obj.solicitud_id and obj.turno_social_id and {'fecha', 'hora'} & set(form.changed_data):
            # Keep the original shared slot intact and link this appointment to its new slot.
            obj.turno_social, _ = TurnoSocial.objects.get_or_create(
                tramite_id=obj.tramite_id, sede_id=obj.turno_social.sede_id, fecha=obj.fecha, hora=obj.hora,
            )
        super().save_model(request, obj, form, change)

    def get_inlines(self, request, obj=None):
        return [ConsultaClinicaInline] if obj and obj.solicitud_id and obj.tramite.es_cita_medica and not obj.tramite.es_cita_dental else []

    @admin.display(description='Expediente clínico')
    def expediente(self, cita):
        expediente = getattr(cita.ciudadano, 'expediente_clinico', None)
        if expediente:
            url = reverse('admin:ciudadanos_expedienteclinico_change', args=[expediente.pk])
            return format_html('<a href="{}">{}</a>', url, expediente)
        return 'Sin expediente'


@admin.register(HorarioDireccion)
class HorarioDireccionAdmin(admin.ModelAdmin):
    list_display = ('direccion', 'dia_semana', 'hora_inicio', 'hora_fin', 'duracion_cita_minutos')
    list_filter = ('direccion', 'dia_semana')


class DocumentoClinicoForm(forms.ModelForm):
    archivo = forms.FileField(label='PDF', help_text='Máximo 5 MB.', validators=[validar_pdf_clinico])

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if self.instance.pk:
            self.fields['archivo'].required = False
        if self.instance.consulta_id:
            self.fields['archivo'].disabled = True

    def save(self, commit=True):
        documento = super().save(commit=False)
        archivo = self.cleaned_data.get('archivo')
        if archivo:
            documento.nombre = archivo.name
            documento.contenido = archivo.read()
        if commit:
            documento.save()
        return documento


class DocumentoClinicoInline(admin.TabularInline):
    model = DocumentoClinico
    form = DocumentoClinicoForm
    fields = ('archivo', 'descarga', 'fecha_subida')
    readonly_fields = ('descarga', 'fecha_subida')
    extra = 0

    @admin.display(description='Documento guardado')
    def descarga(self, documento):
        if documento.pk:
            url = reverse('admin:ciudadanos_documentoclinico_descargar', args=[documento.pk])
            return format_html('<a href="{}">{}</a>', url, documento.nombre)
        return '—'

    def get_queryset(self, request):
        return super().get_queryset(request).defer('contenido')


@admin.register(ExpedienteClinico)
class ExpedienteClinicoAdmin(admin.ModelAdmin):
    list_display = ('id', 'ciudadano', 'creado')
    search_fields = ('ciudadano__curp', 'ciudadano__nombre', 'ciudadano__apellidos')
    autocomplete_fields = ('ciudadano',)
    readonly_fields = ('creado',)
    inlines = [DocumentoClinicoInline]

    def get_readonly_fields(self, request, obj=None):
        return (*self.readonly_fields, 'ciudadano') if obj else self.readonly_fields

    def get_urls(self):
        return [
            path('documento/<int:pk>/', self.admin_site.admin_view(self.descargar_documento),
                 name='ciudadanos_documentoclinico_descargar'),
            *super().get_urls(),
        ]

    def descargar_documento(self, request, pk):
        if not self.has_view_or_change_permission(request) or not request.user.has_perm(
            'ciudadanos.view_documentoclinico'
        ):
            raise PermissionDenied
        documento = get_object_or_404(DocumentoClinico, pk=pk)
        return FileResponse(
            BytesIO(documento.contenido), as_attachment=True, filename=documento.nombre,
            content_type='application/pdf',
        )


class HorarioComunitarioInline(admin.TabularInline):
    model = HorarioComunitario
    extra = 0


@admin.register(ActividadComunitaria)
class ActividadComunitariaAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'categoria', 'costo', 'activa')
    list_filter = ('categoria', 'activa')
    search_fields = ('nombre',)
    inlines = [HorarioComunitarioInline]


@admin.register(HorarioComunitario)
class HorarioComunitarioAdmin(admin.ModelAdmin):
    list_display = ('actividad', 'sede', 'dia', 'inicio', 'fin', 'cupo', 'confirmado', 'activo')
    list_filter = ('actividad', 'sede', 'dia', 'confirmado', 'activo')


@admin.register(ReservaComunitaria)
class ReservaComunitariaAdmin(admin.ModelAdmin):
    list_display = ('solicitud', 'horario', 'actualizado')
    readonly_fields = ('solicitud', 'horario', 'datos', 'actualizado')

    def has_add_permission(self, request):
        return False


@admin.register(AsignacionFuncionario)
class AsignacionFuncionarioAdmin(admin.ModelAdmin):
    list_display = ('usuario', 'area', 'tramite', 'activa')
    list_filter = ('activa', 'area', 'tramite')
    search_fields = ('usuario__curp', 'usuario__nombre', 'usuario__apellidos')
    autocomplete_fields = ('usuario', 'tramite')
    filter_horizontal = ('permisos_personalizados','sedes')
    fieldsets = (
        ('Funcionario y ámbito', {'fields': ('usuario','area','tramite','activa')}),
        ('Sedes de Estudio Socioeconómico y Estancias Infantiles', {'fields':('todas_las_sedes','sedes','puede_gestionar_cupos'),
          'description':'La administradora puede ver todas. Los usuarios ordinarios eligen una sede en su bienvenida.'}),
        ('Acciones permitidas', {'fields': ('puede_consultar','puede_validar','puede_capturar','puede_finalizar','puede_cancelar','puede_descargar')}),
        ('Permisos específicos (opcional)', {'fields': ('personalizar_permisos','permisos_personalizados'),
          'description': 'Los permisos seleccionados se limitan al trámite o área asignados; no otorgan administración de usuarios.'}),
    )


@admin.register(OfertaComunitaria)
class OfertaComunitariaAdmin(admin.ModelAdmin):
    list_display = ('actividad', 'sede', 'responsable', 'dias', 'horario_texto')
    list_filter = ('sede', 'actividad')
    search_fields = ('actividad__nombre', 'responsable')


class SalaEstanciaInline(admin.TabularInline):
    model=SalaEstancia
    extra=0


@admin.register(ControlEstancia)
class ControlEstanciaAdmin(admin.ModelAdmin):
    list_display=('sede','cupos_confirmados','recepcion_pausada','actualizado')
    readonly_fields=('actualizado',)
    inlines=(SalaEstanciaInline,)


@admin.register(SeguimientoAdultoMayor)
class SeguimientoAdultoMayorAdmin(admin.ModelAdmin):
    list_display=('registro','funcionario','creado','estado_anterior','estado_nuevo')
    readonly_fields=tuple(f.name for f in SeguimientoAdultoMayor._meta.fields)
    def has_add_permission(self,request):return False
    def has_delete_permission(self,request,obj=None):return False


@admin.register(BitacoraCita)
class BitacoraCitaAdmin(admin.ModelAdmin):
    list_display=('cita','actor','creado','comentario')
    readonly_fields=tuple(f.name for f in BitacoraCita._meta.fields)
    search_fields=('cita__folio_cita','actor__nombre','actor__curp')
    def has_add_permission(self,request):return False
    def has_delete_permission(self,request,obj=None):return request.user.is_superuser
