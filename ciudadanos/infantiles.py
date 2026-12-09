from io import BytesIO
from uuid import uuid4

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .comunitarios_forms import ContactosFormSet, InfantilForm
from .models import (Ciudadano, ContactoInfantil, DocumentoInfantil, FormatoEstancia, PersonaSocial,
                     RegistroInfantil, Solicitud, validar_pdf_clinico)
from .social_forms import datos_cuenta, serializable


def validar_formato_pdf(archivo):
    validar_pdf_clinico(archivo)
    from pypdf import PdfReader
    from pypdf.errors import PdfReadError
    try:
        if not PdfReader(archivo).pages:
            raise forms.ValidationError('El PDF no contiene páginas.')
    except (PdfReadError,ValueError,OSError):
        raise forms.ValidationError('No fue posible leer el PDF. Selecciona un documento válido.') from None
    finally:
        archivo.seek(0)


def personal(user):
    return user.is_authenticated and user.is_active and user.is_staff and user.has_perm('ciudadanos.atender_estancias')


@login_required(login_url='iniciar_sesion')
@never_cache
def iniciar(request, tramite, registro=None):
    from .sedes_estancias import estado_recepcion
    personas = request.user.personas_sociales.exclude(clave='titular')
    seleccion = request.POST.get('persona') or request.GET.get('persona') or 'nueva'
    persona = registro.solicitud.persona_social if registro else None
    if not registro and seleccion != 'nueva':
        persona = get_object_or_404(personas, pk=seleccion)
    inicial = datos_cuenta(request.user)
    inicial.update(nombre='', curp='', fecha_nacimiento=None, parentesco='', rfc_personal='')
    inicial.update(municipio=inicial.get('municipio') or 'Atizapán de Zaragoza', estado_domicilio=inicial.get('estado_domicilio') or 'Estado de México')
    if persona:
        inicial.update(persona.datos)
        inicial.update(nombre=persona.nombre,curp=persona.curp,fecha_nacimiento=persona.fecha_nacimiento,parentesco=persona.parentesco)
        inicial.update(nombre=persona.nombre, curp=persona.curp, fecha_nacimiento=persona.fecha_nacimiento)
    if registro:
        inicial.update(registro.datos, sede=registro.sede_id)
    instancia = registro or RegistroInfantil()
    formulario = InfantilForm(request.POST if request.method == 'POST' else None, initial=inicial, tramite=tramite)
    if registro is None:
        abiertas=[s.pk for s in formulario.fields['sede'].queryset if estado_recepcion(s)[0]]
        formulario.fields['sede'].queryset=formulario.fields['sede'].queryset.filter(pk__in=abiertas)
        if not abiertas:
            return render(request,'ventanilla/estancias_pausadas.html',{'tramite':tramite})
    contactos = ContactosFormSet(request.POST if request.method == 'POST' else None, request.FILES or None,
                                instance=instancia, prefix='contactos') if tramite.servicio_estancia == 'inscripcion' else None
    error = ''
    if request.method == 'POST' and formulario.is_valid() and (contactos is None or contactos.is_valid()):
        datos = formulario.cleaned_data.copy()
        sede = datos.pop('sede')
        datos = serializable(datos)
        datos.update(nombre_responsable=f'{request.user.nombre} {request.user.apellidos}'.strip(), curp_responsable=request.user.pk)
        with transaction.atomic():
            Ciudadano.objects.select_for_update().get(pk=request.user.pk)
            if registro is None:
                from .models import ControlEstancia
                ControlEstancia.objects.select_for_update().filter(sede=sede).first()
                if not estado_recepcion(sede)[0]:
                    return render(request,'ventanilla/estancias_pausadas.html',{'tramite':tramite})
            if registro:
                registro = RegistroInfantil.objects.select_for_update().get(pk=registro.pk)
                if registro.estado == 'Inscrito':
                    raise PermissionDenied('La inscripción ya está cerrada.')
                if hasattr(registro.solicitud, 'cita') and sede.pk != registro.sede_id:
                    error = 'La sede ya está asociada a tu cita. Conserva la estancia seleccionada.'
            if not error:
                if persona is None:
                    clave = f'infantil:{datos["curp"]}' if datos['curp'] else uuid4().hex
                    persona = personas.filter(curp__iexact=datos['curp']).first() if datos['curp'] else personas.filter(
                        nombre__iexact=datos['nombre'],fecha_nacimiento=formulario.cleaned_data['fecha_nacimiento']).first()
                    if persona is None:
                        persona = PersonaSocial(responsable=request.user, clave=clave)
                if registro is None and persona.pk:
                    activa=RegistroInfantil.objects.filter(solicitud__ciudadano=request.user,solicitud__tramite=tramite,
                        solicitud__persona_social=persona).exclude(solicitud__cita__estado__in=('Cancelada','Reprogramada','Atendida','No asistió')).first()
                    if activa:
                        return redirect('infantil_detalle',activa.solicitud_id)
                persona.nombre, persona.curp = datos['nombre'], datos['curp']
                persona.fecha_nacimiento = formulario.cleaned_data['fecha_nacimiento']
                persona.parentesco, persona.datos = datos['parentesco'], datos
                persona.save()
                if registro is None:
                    solicitud = Solicitud.objects.create(ciudadano=request.user, tramite=tramite, persona_social=persona,
                        datos_sociales=datos, estado='Aprobado', folio=f'TRAM-{uuid4().hex[:15].upper()}')
                    registro = RegistroInfantil.objects.create(solicitud=solicitud, sede=sede, datos=datos)
                else:
                    registro.datos, registro.sede, registro.estado = datos, sede, 'Por atender'
                    registro.save(update_fields=['datos','sede','estado'])
                    registro.solicitud.datos_sociales = datos
                    registro.solicitud.save(update_fields=['datos_sociales'])
                if contactos is not None:
                    contactos.instance = registro
                    contactos.save()
                return redirect('social_agenda', registro.solicitud_id)
    return render(request, 'ventanilla/infantil_inicio.html', {
        'tramite':tramite,'formulario':formulario,'contactos':contactos,'personas':personas,
        'seleccion':str(persona.pk) if persona else seleccion,'registro':registro,'error':error,
    })


@login_required(login_url='iniciar_sesion')
@never_cache
def detalle(request, pk):
    registro = get_object_or_404(RegistroInfantil.objects.select_related('solicitud__tramite','solicitud__persona_social','sede'), solicitud_id=pk)
    es_personal = personal(request.user)
    from .asignaciones import restringido
    from django.db.models import Q
    def accion_disponible(bandera):
        return es_personal and (request.user.is_superuser or not restringido(request.user) or request.user.asignaciones_operativas.filter(
            Q(tramite=registro.solicitud.tramite)|Q(area_id=registro.solicitud.tramite.direccion_id),
            activa=True,puede_consultar=True,**{bandera:True}).exists())
    puede_editar=accion_disponible('puede_capturar')
    if registro.solicitud.ciudadano_id != request.user.pk and not es_personal:
        raise Http404
    if request.GET.get('editar') and registro.solicitud.ciudadano_id == request.user.pk and registro.estado != 'Inscrito':
        return iniciar(request, registro.solicitud.tramite, registro)
    formulario = forms.Form(request.POST if request.method == 'POST' else None, request.FILES or None)
    if es_personal and registro.estado != 'Inscrito':
        formulario.fields.update({
            'grupo':forms.CharField(label='Grupo o sala asignada', max_length=100, required=False, initial=registro.grupo),
            'titular_sala':forms.CharField(label='Nombre de la titular de sala o grupo', max_length=200, required=False, initial=registro.titular_sala),
            'observaciones':forms.CharField(label='Observaciones', required=False, initial=registro.observaciones, widget=forms.Textarea(attrs={'rows':3})),
        })
        if registro.solicitud.tramite.servicio_estancia == 'cita':
            formulario.fields.pop('grupo')
            formulario.fields.pop('titular_sala')
    if es_personal and registro.solicitud.tramite.servicio_estancia == 'inscripcion':
        from .models import SalaEstancia
        if registro.estado != 'Inscrito' and hasattr(registro.sede,'control_estancia') and registro.sede.control_estancia.cupos_confirmados:
            formulario.fields['sala']=forms.ModelChoiceField(label='Sala de la estancia',queryset=SalaEstancia.objects.filter(control__sede=registro.sede),initial=registro.sala_id)
        for tipo, etiqueta in FormatoEstancia._meta.get_field('tipo').choices:
            formulario.fields[tipo] = forms.FileField(label=f'{etiqueta} · copia firmada en PDF', required=False, validators=[validar_formato_pdf])
    error = ''
    if request.method == 'POST':
        bandera='puede_finalizar' if request.POST.get('accion') in ('inscribir','atender') else 'puede_validar' if request.POST.get('accion')=='corregir' else 'puede_capturar'
        if not accion_disponible(bandera):
            raise PermissionDenied
        with transaction.atomic():
            from .models import ControlEstancia
            ControlEstancia.objects.select_for_update().filter(sede=registro.sede).first()
            registro = RegistroInfantil.objects.select_for_update().get(pk=registro.pk)
            cita = getattr(registro.solicitud, 'cita', None)
            if registro.estado == 'Inscrito':
                if request.POST.get('accion') == 'archivar' and formulario.is_valid():
                    cambio=False
                    for tipo,_ in FormatoEstancia._meta.get_field('tipo').choices:
                        archivo=formulario.cleaned_data.get(tipo)
                        if archivo:
                            DocumentoInfantil.objects.update_or_create(registro=registro,tipo=tipo,
                                defaults={'contenido':archivo.read(),'nombre':archivo.name,'es_generado':False})
                            cambio=True
                    if cambio:
                        from .infantiles_documentos import unir_pdf, ORDEN
                        documentos={d.tipo:d.contenido for d in registro.documentos.all()}
                        registro.expediente_pdf=unir_pdf([documentos[t] for t,_ in ORDEN])
                        registro.save(update_fields=['expediente_pdf'])
                return redirect('infantil_detalle', pk)
            if formulario.is_valid():
                datos = formulario.cleaned_data
                registro.grupo = datos.get('grupo', registro.grupo)
                if datos.get('sala'):
                    registro.sala=datos['sala']
                    registro.grupo=registro.sala.nombre
                registro.titular_sala = datos.get('titular_sala', registro.titular_sala)
                registro.observaciones, registro.funcionario = datos['observaciones'], request.user
                for tipo, _ in FormatoEstancia._meta.get_field('tipo').choices:
                    if datos.get(tipo):
                        archivo = datos[tipo]
                        DocumentoInfantil.objects.update_or_create(registro=registro,tipo=tipo,
                            defaults={'contenido':archivo.read(),'nombre':archivo.name,'es_generado':False})
                accion = request.POST.get('accion')
                if accion in ('inscribir','atender'):
                    if not cita:
                        error = 'Agenda una cita antes de registrar la atención.'
                    elif cita.estado not in ('Programada', 'Atendida'):
                        error = 'La cita está cancelada o pendiente de confirmación. Actívala antes de registrar la atención.'
                    elif accion == 'inscribir':
                        if registro.solicitud.tramite.servicio_estancia != 'inscripcion':
                            raise PermissionDenied
                        if registro.sala_id and registro.sala.disponibles < 1:
                            error='Esta sala ya no tiene espacios disponibles. Selecciona otra sala con cupo.'
                        elif not registro.grupo or not registro.titular_sala:
                            error = 'Completa grupo y titular de sala antes de finalizar la inscripción.'
                        elif registro.contactos.filter(foto__isnull=True).exists():
                            error = 'Completa las fotografías de las personas autorizadas antes de finalizar la inscripción.'
                        else:
                            from .infantiles_documentos import generar
                            from pypdf.errors import PdfReadError
                            from reportlab.platypus.doctemplate import LayoutError
                            from zipfile import BadZipFile
                            registro.fecha_inscripcion = timezone.localdate()
                            try:
                                documentos,pdf,word = generar(registro)
                            except (ValueError,OSError,RuntimeError,PdfReadError,LayoutError,BadZipFile):
                                import logging
                                logging.getLogger(__name__).exception('No se generó el expediente infantil %s',registro.pk)
                                registro.fecha_inscripcion = None
                                error='Tu captura quedó guardada. No fue posible generar los formatos. Revisa la configuración con la coordinación y vuelve a finalizar.'
                            else:
                                for tipo,nombre,contenido,es_generado in documentos:
                                    DocumentoInfantil.objects.update_or_create(registro=registro,tipo=tipo,
                                        defaults={'nombre':nombre,'contenido':contenido,'es_generado':es_generado})
                                registro.expediente_pdf, registro.expediente_word = pdf,word
                                registro.estado='Inscrito'
                    if not error and cita.estado != 'Atendida':
                        cita.estado, cita.funcionario = 'Atendida', request.user
                        cita.save(update_fields=['estado','funcionario'])
                elif accion == 'corregir':
                    if not registro.observaciones:
                        error = 'Indica qué información debe corregirse.'
                    else:
                        registro.estado = 'Observado'
                registro.save()
                if not error:
                    return redirect('infantil_detalle', pk)
    etiquetas={n:f.label or n.replace('_',' ').capitalize() for n,f in InfantilForm.base_fields.items()}
    etiquetas.update({'nombre':'Nombre del menor','curp':'CURP del menor','fecha_nacimiento':'Fecha de nacimiento',
        'nombre_responsable':'Tutor o tutora responsable','curp_responsable':'CURP del responsable',
        'revisar_salud':'Revisar diariamente la salud','no_enfermo':'No asistir con síntomas',
        'alta_medica':'Presentar alta médica','informar_contagios':'Informar enfermedades infectocontagiosas'})
    datos_vista=[(etiquetas.get(clave,clave.replace('_',' ').capitalize()),
        ('Sí' if valor else 'No') if isinstance(valor,bool) else registro.solicitud.persona_social.fecha_nacimiento.strftime('%d/%m/%Y') if clave=='fecha_nacimiento' else valor)
        for clave,valor in registro.datos.items() if valor is not None and valor!='']
    return render(request, 'ventanilla/infantil_detalle.html', {
        'registro':registro,'solicitud':registro.solicitud,'es_personal':es_personal,'puede_editar':puede_editar,'formulario':formulario,'error':error,
        'formatos':FormatoEstancia.objects.defer('contenido').order_by('pk'),
        'documentos':registro.documentos.defer('contenido').all(),
        'datos_vista':datos_vista,
    })


@login_required(login_url='iniciar_sesion')
@require_GET
@never_cache
def archivo(request, clase, pk):
    if clase in ('expediente_pdf','expediente_word'):
        registro=get_object_or_404(RegistroInfantil.objects.select_related('solicitud'),pk=pk,estado='Inscrito')
        if registro.solicitud.ciudadano_id != request.user.pk and not personal(request.user):
            raise Http404
        contenido=getattr(registro,clase)
        nombre=f'{registro.solicitud.folio}.pdf' if clase=='expediente_pdf' else f'{registro.solicitud.folio}-captura.docx'
    elif clase == 'formato':
        if not personal(request.user) and not RegistroInfantil.objects.filter(solicitud__ciudadano=request.user).exists():
            raise Http404
        obj = get_object_or_404(FormatoEstancia,pk=pk)
        contenido, nombre = obj.contenido, obj.nombre
    else:
        modelo = ContactoInfantil if clase == 'foto' else DocumentoInfantil if clase == 'documento' else None
        if modelo is None:
            raise Http404
        obj = get_object_or_404(modelo.objects.select_related('registro__solicitud'),pk=pk)
        if obj.registro.solicitud.ciudadano_id != request.user.pk and not personal(request.user):
            raise Http404
        contenido, nombre = (obj.foto,obj.nombre_foto) if clase == 'foto' else (obj.contenido,obj.nombre)
    if not contenido:
        raise Http404
    tipo = 'application/pdf' if nombre.lower().endswith('.pdf') else 'image/png' if nombre.lower().endswith('.png') else 'image/jpeg' if nombre.lower().endswith(('.jpg','.jpeg')) else 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    return FileResponse(BytesIO(bytes(contenido)),filename=nombre,content_type=tipo,as_attachment=clase=='formato')
