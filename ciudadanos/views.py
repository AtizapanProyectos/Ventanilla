from django.db import IntegrityError, transaction
from django.utils.http import urlsafe_base64_decode
from django.utils.encoding import force_str
from django.contrib.auth.tokens import default_token_generator
from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, authenticate, logout, get_user_model
from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.http import JsonResponse
from django.core.exceptions import PermissionDenied
from django.views.csrf import csrf_failure
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe
import re
from unicodedata import normalize
from django.contrib.auth.decorators import login_required, user_passes_test
import pdfplumber
import datetime
from django.utils import timezone
import random
from django.db.models import Case, When, Value, IntegerField, Q


Ciudadano = get_user_model()
from .models import *
from . import comunitarios, adultos_mayores, citas_medicas, infantiles, panel_clinico, proveedores, procuraduria, servicio_social

SERVICIOS_DIF = (
    ('Área Médica', 'Citas médicas y dentales.', ('Cita Médica', 'Cita Dental')),
    ('Servicio Social', 'Servicio social.', ('Servicio Social',)),
    ('Administración', 'Cita para alta y renovación de cédula de proveedores.',
     ('Alta de Proveedor',)),
    ('Procuraduría Social', 'Estudio socioeconómico / Consulta psicológica.',
     ('Estudio Socioeconómico', 'Consulta Psicológica')),
    ('Centros de Desarrollo Comunitario', 'Talleres, capacitaciones y actividades.',
     ('Talleres, capacitaciones y actividades',)),
    ('Procuraduría del Adulto Mayor', 'Citas.', ('Cita para la Procuraduría del Adulto Mayor',)),
    ('Estancias Infantiles', 'Citas e inicio de inscripción.',
     ('Cita para Estancias Infantiles', 'Inscripción a Estancias Infantiles')),
)


def _texto_busqueda(texto):
    return normalize('NFD', texto.lower()).encode('ascii', 'ignore').decode()


def inicio(request):
    consulta = request.GET.get('q', '').strip()
    filtro = _texto_busqueda(consulta)
    tramites_por_nombre = {}
    from .sedes_estancias import recepcion_abierta
    for tramite in Tramite.objects.only('nombre', 'es_cita_medica','servicio_estancia').order_by('-es_cita_medica', 'pk'):
        tramite.recepcion_pausada=bool(tramite.servicio_estancia) and not recepcion_abierta(tramite)
        tramites_por_nombre.setdefault(_texto_busqueda(tramite.nombre), tramite)
    servicios = []
    for area, descripcion, nombres in SERVICIOS_DIF:
        tramites = [
            tramites_por_nombre[clave] for nombre in nombres
            if (clave := _texto_busqueda(nombre)) in tramites_por_nombre
        ]
        busqueda = _texto_busqueda(' '.join((area, descripcion, *nombres)))
        servicios.append({
            'area': area, 'descripcion': descripcion, 'tramites': tramites,
            'busqueda': busqueda, 'visible': filtro in busqueda,
        })
    return render(request, 'ventanilla/index.html', {
        'servicios': servicios, 'query': consulta,
        'hay_resultados': any(servicio['visible'] for servicio in servicios),
    })


@never_cache
def registro(request):
    if request.method == 'POST':
        curp = request.POST.get('curp', '').strip().upper()
        nombre = request.POST.get('nombre', '').strip()
        paterno = request.POST.get('paterno', '').strip()
        materno = request.POST.get('materno', '').strip()
        email = request.POST.get('email', '').strip()
        password = request.POST.get('password')
        
        fecha_nacimiento = request.POST.get('fecha_nacimiento')
        cp = request.POST.get('cp')
        colonia = request.POST.get('colonia', '').strip()
        calle = request.POST.get('calle')
        numero = request.POST.get('numero')
        mz_lt = request.POST.get('mz')
        genero = request.POST.get('genero')
        telefono_cel = request.POST.get('telefono_cel')
        telefono_casa = request.POST.get('telefono_casa')
        
        apellidos_completos = f"{paterno} {materno}".strip()
        tipo_persona = request.POST.get('tipo_persona', 'fisica')
        if tipo_persona not in dict(Ciudadano.TIPOS_PERSONA):
            return render(request, 'registro.html', {'error': 'Selecciona el tipo de persona.'})
        datos_proveedor = {'tipo_persona': tipo_persona}
        if tipo_persona == 'moral' or request.POST.get('rfc'):
            perfil_proveedor = proveedores.PerfilProveedorForm(request.POST)
            if not perfil_proveedor.is_valid():
                return render(request, 'registro.html', {
                    'error': 'Revisa los datos del proveedor.', 'perfil_proveedor': perfil_proveedor,
                })
            datos_proveedor = perfil_proveedor.cleaned_data
        
        if not curp or len(curp) > 18 or not password or password != request.POST.get('password-conf'):
            return render(request, 'registro.html', {'error': 'Revisa la CURP y confirma tu contraseña.'})

        if not nombre or not email:
            return render(request, 'registro.html', {'error': 'Completa tu nombre y correo electrónico.'})

        if not colonia or len(colonia) > 150:
            return render(request, 'registro.html', {'error': 'Escribe una colonia de hasta 150 caracteres.'})

        if Ciudadano.objects.filter(curp__iexact=curp).exists():
            return render(request, 'registro.html', {'error': 'Esta CURP ya está registrada.'})
            
        if Ciudadano.objects.filter(email=email).exists():
            return render(request, 'registro.html', {'error': 'Este correo electrónico ya está en uso.'})

        try:
            with transaction.atomic():
                nuevo_ciudadano = Ciudadano.objects.create_user(
                    curp=curp, email=email, password=password, 
                    nombre=nombre, apellidos=apellidos_completos, is_active=True,
                    fecha_nacimiento=fecha_nacimiento, cp=cp, colonia=colonia,
                    calle=calle, numero=numero, mz_lt=mz_lt, genero=genero,
                    telefono_cel=telefono_cel, telefono_casa=telefono_casa,
                    **datos_proveedor,
                )
                
                archivo_pdf = request.FILES.get('curp_file')
                if archivo_pdf:
                    Documento.objects.create(
                        ciudadano=nuevo_ciudadano,
                        archivo_curp=archivo_pdf,
                        verificado=False
                    )
                
        except IntegrityError:
            if Ciudadano.objects.filter(curp__iexact=curp).exists():
                return render(request, 'registro.html', {'error': 'Esta CURP ya está registrada.'})
            if Ciudadano.objects.filter(email=email).exists():
                return render(request, 'registro.html', {'error': 'Este correo electrónico ya está en uso.'})
            raise

        login(request, nuevo_ciudadano, backend="django.contrib.auth.backends.ModelBackend")
        request.session['registro_completado'] = nuevo_ciudadano.pk
        return redirect('registro_exito')

    return render(request, 'registro.html', {'perfil_proveedor': proveedores.PerfilProveedorForm()})

def _registro_completado(request):
    return request.user.is_authenticated and request.session.get('registro_completado') == request.user.pk


@never_cache
@require_safe
def registro_exito(request):
    if not _registro_completado(request):
        return redirect('inicio')
    return render(request, 'registro_exito.html')


def csrf_error(request, reason=''):
    ruta = request.resolver_match
    if request.method == 'POST' and ruta and ruta.url_name == 'registro' and _registro_completado(request):
        return redirect('registro_exito')
    return csrf_failure(request, reason=reason)


def activar_cuenta(request, uidb64, token):
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = Ciudadano.objects.get(pk=uid)
    except(TypeError, ValueError, OverflowError, Ciudadano.DoesNotExist):
        user = None

    if user is not None and default_token_generator.check_token(user, token):
        user.is_active = True 
        user.save()
        
        documento = Documento.objects.filter(ciudadano=user).first()
        if documento:
            documento.verificado = True
            documento.save()
            
        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        return render(request, 'registro_exito.html')
    else:
        return render(request, 'registro_invalido.html')

def cerrar_sesion(request):
    logout(request)
    return redirect('inicio')

def iniciar_sesion(request):
    if request.method == 'POST':
        curp = request.POST.get('login_username')
        password = request.POST.get('login_password')
        
        user = authenticate(request, username=curp, password=password)
        if user is not None:
            login(request, user)
            return redirect('inicio')
        else:
            return render(request, 'index.html', {'error_login': 'CURP o contraseña incorrectos. Verifica tus datos.'})
    return redirect('inicio')

def procesar_curp_pdf(request):
    if request.method == 'POST' and request.FILES.get('curp_file'):
        pdf_file = request.FILES['curp_file']
        try:
            texto_completo = ""
            with pdfplumber.open(pdf_file) as pdf:
                for pagina in pdf.pages:
                    texto_completo += pagina.extract_text() + "\n"
            
            curp_match = re.search(r'([A-Z][AEIOU][A-Z]{2}\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])[HM][A-Z]{5}[A-Z0-9]\d)', texto_completo, re.IGNORECASE)
            curp = curp_match.group(1).upper() if curp_match else ''

            lineas = [linea.strip() for linea in texto_completo.split('\n') if linea.strip()]
            nombre_completo = ""
            for i, linea in enumerate(lineas):
                if linea.upper() == "NOMBRE" and i + 1 < len(lineas):
                    nombre_completo = lineas[i+1]
                    break

            nombre_limpio = re.sub(r'[^A-ZÑÁÉÍÓÚ\s]', '', nombre_completo.upper()).strip()
            nombres, paterno, materno = "", "", ""
            if nombre_limpio:
                partes = nombre_limpio.split()
                if len(partes) >= 3:
                    materno = partes.pop()
                    paterno = partes.pop()
                    nombres = " ".join(partes)
                elif len(partes) == 2:
                    paterno = partes[0]
                    materno = partes[1]
                else:
                    nombres = nombre_limpio

            fecha_nacimiento = ""
            if curp:
                year_str = curp[4:6]
                month_str = curp[6:8]
                day_str = curp[8:10]
                year_int = int(year_str)
                year = f"19{year_str}" if year_int > 30 else f"20{year_str}"
                fecha_nacimiento = f"{day_str}/{month_str}/{year}"

            datos_extraidos = {
                'curp': curp, 'nombre': nombres, 'paterno': paterno, 
                'materno': materno, 'fecha_nacimiento': fecha_nacimiento,
            }
            return JsonResponse({'success': True, 'data': datos_extraidos})
            
        except Exception as e:
            return JsonResponse({'success': False, 'error': str(e)})
            
    return JsonResponse({'success': False, 'error': 'No se recibió ningún archivo válido.'})

# --- VISTA: PERFIL CIUDADANO PROTEGIDO ---
@login_required(login_url='inicio')
def perfil_ciudadano(request):
    usuario = request.user
    documento = Documento.objects.filter(ciudadano=usuario).first()
    archivos_requisito = ArchivoRequisito.objects.filter(
        solicitud__ciudadano=usuario, solicitud__tramite__es_servicio_social=False,
        solicitud__tramite__es_alta_proveedor=False, origen__isnull=True, vinculos__isnull=True,
    ).defer('contenido_pdf')
    
    edicion_habilitada = False
    error_password = None
    perfil_actualizado = False 
    
    if request.method == 'POST':
        if 'action_desbloquear' in request.POST:
            password_ingresada = request.POST.get('password_unlock')
            if usuario.check_password(password_ingresada):
                edicion_habilitada = True
            else:
                error_password = "La contraseña es incorrecta. Intenta de nuevo."
                
        elif 'action_guardar' in request.POST:
            nuevo_email = request.POST.get('email')
            
            if nuevo_email != usuario.email and Ciudadano.objects.filter(email=nuevo_email).exists():
                error_password = "El correo electrónico ya pertenece a otra cuenta."
                edicion_habilitada = True 
            else:
                usuario.nombre = request.POST.get('nombre', usuario.nombre)
                usuario.apellidos = request.POST.get('apellidos', usuario.apellidos)
                usuario.email = nuevo_email
                usuario.fecha_nacimiento = request.POST.get('fecha_nacimiento', usuario.fecha_nacimiento)
                usuario.telefono_cel = request.POST.get('telefono_cel', usuario.telefono_cel)
                usuario.telefono_casa = request.POST.get('telefono_casa', usuario.telefono_casa)
                
                usuario.cp = request.POST.get('cp', usuario.cp)
                usuario.colonia = request.POST.get('colonia', usuario.colonia)
                usuario.calle = request.POST.get('calle', usuario.calle) 
                usuario.numero = request.POST.get('numero', usuario.numero)
                usuario.mz_lt = request.POST.get('mz_lt', usuario.mz_lt)
                usuario.save()

                # --- SISTEMA DE DIAGNÓSTICO Y GUARDADO REAL ---
                archivos_modificados = 0
                
                for archivo in archivos_requisito:
                    input_name = f'reemplazar_doc_{archivo.id}'
                    nuevo_archivo = request.FILES.get(input_name)
                    
                    if nuevo_archivo:
                        archivo.archivo = nuevo_archivo
                        archivo.estado_validacion = 'Pendiente'
                        archivo.observaciones = ''
                        archivo.save() # Aquí se ejecuta el UPDATE real en la BDD
                        archivos_modificados += 1

                # Alertas visuales para que sepas exactamente qué pasó
                if archivos_modificados > 0:
                    messages.success(request, f"✅ ¡Se han reemplazado {archivos_modificados} documento(s) correctamente en tu expediente!")
                elif request.FILES:
                    messages.warning(request, f"⚠️ El archivo llegó, pero no coincidió. (Inputs: {list(request.FILES.keys())})")
                else:
                    messages.info(request, "Tus datos se guardaron, pero no se detectó ningún archivo PDF nuevo para reemplazar.")

                perfil_actualizado = True
                edicion_habilitada = False # Cierra el modo edición tras guardar con éxito

    return render(request, 'perfil.html', {
        'documento': documento,
        'archivos_requisito': archivos_requisito, 
        'edicion_habilitada': edicion_habilitada,
        'error_password': error_password,
        'perfil_actualizado': perfil_actualizado 
    })

#----- viwes de tramites --------------

@login_required(login_url='iniciar_sesion')
def iniciar_tramite(request, tramite_id):
    tramite = get_object_or_404(Tramite, id=tramite_id)
    if tramite.es_centro_comunitario:
        return comunitarios.catalogo(request, tramite)
    if tramite.servicio_estancia:
        return infantiles.iniciar(request, tramite)
    if tramite.es_adulto_mayor:
        return adultos_mayores.iniciar(request, tramite)
    if not tramite.es_alta_proveedor and _texto_busqueda(tramite.nombre) in (
        'inscripcion al padron de proveedores', 'cita para alta y renovacion de cedula de proveedores',
    ):
        vigente = Tramite.objects.filter(es_alta_proveedor=True, nombre__iexact='Alta de Proveedor').first()
        if vigente:
            return redirect('iniciar_tramite', tramite_id=vigente.pk)
    if tramite.servicio_procuraduria:
        return procuraduria.iniciar(request, tramite)
    if tramite.es_cita_medica:
        return citas_medicas.iniciar(request, tramite)
    if tramite.es_servicio_social:
        return servicio_social.cuestionario(request, tramite)
    if tramite.es_alta_proveedor:
        return proveedores.iniciar(request, tramite)
    # Convertimos a lista para poder inyectarle atributos temporales
    requisitos = list(tramite.requisitos.all()) 

    # 👇 1. LÓGICA DE PRE-CARGA 👇
    for req in requisitos:
        # Buscamos si ya existe un archivo aprobado para este ciudadano con la misma descripción
        archivo_previo = ArchivoRequisito.objects.filter(
            solicitud__ciudadano=request.user,
            solicitud__tramite__es_servicio_social=False,
            solicitud__tramite__es_alta_proveedor=False, origen__isnull=True,
            requisito__descripcion=req.descripcion,
            estado_validacion='Aprobado' # Garantizamos que sea un doc válido
        ).order_by('-fecha_subida').first()
        
        req.archivo_previo = archivo_previo

    if request.method == 'POST':
        nueva_solicitud = Solicitud.objects.create(
            tramite=tramite,
            ciudadano=request.user
        )

        for req in requisitos:
            input_name = f'req_{req.id}'
            
            if input_name in request.FILES:
                # El usuario decidió subir un archivo nuevo
                archivo_fisico = request.FILES[input_name]
                ArchivoRequisito.objects.create(
                    solicitud=nueva_solicitud,
                    requisito=req,
                    archivo=archivo_fisico
                )
            elif req.archivo_previo:
                # 👇 2. RECICLAJE DE ARCHIVO 👇
                # El usuario no subió nada, pero tenía uno precargado. Reutilizamos el archivo.
                ArchivoRequisito.objects.create(
                    solicitud=nueva_solicitud,
                    requisito=req,
                    archivo=req.archivo_previo.archivo
                )

        messages.success(request, f'¡Tu solicitud para "{tramite.nombre}" ha sido enviada con éxito! Folio: {nueva_solicitud.folio}')
        return redirect('mis_tramites') # Te lo cambié a 'mis_tramites' para que vea su nuevo expediente

    contexto = {
        'tramite': tramite,
        'requisitos': requisitos
    }
    return render(request, 'ventanilla/detalle_tramite.html', contexto)

@login_required(login_url='iniciar_sesion')
def mis_tramites(request):
    # Definimos prioridad: Rechazado (1), Pendiente/En proceso (2), Aprobado (3)
    mis_solicitudes = Solicitud.objects.filter(ciudadano=request.user).select_related(
        'tramite__direccion', 'cita',
    ).annotate(
        prioridad_estado=Case(
            When(estado='Rechazado', then=Value(1)),
            When(estado='Pendiente', then=Value(2)),
            When(estado='En proceso', then=Value(2)),
            When(estado='Aprobado', then=Value(3)),
            default=Value(4),
            output_field=IntegerField()
        )
    ).order_by('tramite__direccion__nombre', 'prioridad_estado', '-fecha_creacion')
    
    citas_usuario = Cita.objects.filter(ciudadano=request.user, estado='Programada').order_by('fecha', 'hora')
    proxima_cita = citas_usuario.first()

    for sol in mis_solicitudes:
        if sol.tramite.es_centro_comunitario or sol.tramite.servicio_procuraduria or sol.tramite.servicio_estancia or sol.tramite.es_adulto_mayor or sol.tramite.es_cita_medica or sol.tramite.es_servicio_social or sol.tramite.es_alta_proveedor:
            cita = getattr(sol, 'cita', None)
        else:
            cita = citas_usuario.filter(tramite=sol.tramite).first()
        sol.cita_agendada = cita 
        if sol.tramite.es_servicio_social and sol.estado == 'Aprobado' and not cita:
            sol.requisitos_validados = servicio_social.validada(sol)
        if sol.tramite.es_alta_proveedor and sol.estado == 'Aprobado' and not cita:
            sol.requisitos_validados = proveedores.validada(sol)

    contexto = {
        'solicitudes': mis_solicitudes,
        'proxima_cita': proxima_cita,
        'total_tramites': mis_solicitudes.count(),
    }

    return render(request, 'ventanilla/mis_tramites.html', contexto)

###############################################################################################################################

# 1. Definimos la función que comprueba si es superuser (funcionario)
def es_funcionario(user):
    return user.is_authenticated and (user.is_superuser or user.has_perm('ciudadanos.operar_tramites_generales'))


def puede_abrir_panel(user):
    return (es_funcionario(user) or panel_clinico.personal_clinico(user)
            or servicio_social.puede_validar(user) or proveedores.puede_validar(user)
            or procuraduria.revisar_permitido(user)
            or procuraduria.atender_permitido(user, 'socioeconomico')
            or procuraduria.atender_permitido(user, 'psicologia')
            or infantiles.personal(user) or adultos_mayores.personal(user) or comunitarios.personal(user))

# 2. Tu nueva vista de Login para Funcionarios
def login_funcionario(request):
    # Si ya está logueado y es superuser, lo mandamos directo al panel
    if puede_abrir_panel(request.user):
        return redirect('panel_funcionario')

    if request.method == 'POST':
        curp = request.POST.get('curp')
        password = request.POST.get('password')

        # Autenticamos usando tu modelo (que usa la CURP como USERNAME_FIELD)
        user = authenticate(request, username=curp, password=password)

        if user is not None:
            # Aquí verificamos la columna is_superuser de tu tabla
            if puede_abrir_panel(user):
                login(request, user)
                return redirect('panel_funcionario')
            else:
                return render(request, 'ventanilla/login_funcionario.html', {
                    'error': 'Acceso denegado. Esta cuenta no tiene permisos de funcionario.'
                })
        else:
            return render(request, 'ventanilla/login_funcionario.html', {
                'error': 'CURP o contraseña incorrectos.'
            })

    return render(request, 'ventanilla/login_funcionario.html')


@user_passes_test(puede_abrir_panel, login_url='login_funcionario')
@never_cache
def panel_funcionario(request):
    # ORDENADO POR RETRASO: Las solicitudes más antiguas (fecha de creación ascendente) aparecen primero
    todas_las_solicitudes = Solicitud.objects.select_related(
        'tramite', 'cita', 'persona_social', 'ciudadano__expediente_clinico',
    ).order_by('fecha_creacion')
    
    todas_las_citas = Cita.objects.filter(Q(estado='Programada') | Q(estado='Pendiente', tramite__es_adulto_mayor=True) | Q(estado='Pendiente', tramite__es_centro_comunitario=True)).order_by('fecha', 'hora')
    if not es_funcionario(request.user):
        filtro = Q(pk__in=[])
        if panel_clinico.personal_clinico(request.user):
            filtro |= Q(tramite__es_cita_medica=True)
        if servicio_social.puede_validar(request.user):
            filtro |= Q(tramite__es_servicio_social=True)
        if proveedores.puede_validar(request.user):
            filtro |= Q(tramite__es_alta_proveedor=True)
        filtro |= procuraduria.filtro_personal(request.user)
        if infantiles.personal(request.user):
            filtro |= ~Q(tramite__servicio_estancia='')
        if comunitarios.personal(request.user):
            filtro |= Q(tramite__es_centro_comunitario=True)
        if adultos_mayores.personal(request.user):
            filtro |= Q(tramite__es_adulto_mayor=True)
        todas_las_solicitudes = todas_las_solicitudes.filter(filtro)
        todas_las_citas = todas_las_citas.filter(filtro)
    from .asignaciones import restringido, tramites_usuario
    if restringido(request.user):
        permitidos=tramites_usuario(request.user)
        todas_las_solicitudes=todas_las_solicitudes.filter(tramite__in=permitidos)
        todas_las_citas=todas_las_citas.filter(tramite__in=permitidos)
    hoy = timezone.localdate()
    from .sedes_socio import filtrar_solicitudes
    ids_sede=filtrar_solicitudes(request.user,Solicitud.objects.all()).values('pk')
    todas_las_solicitudes=filtrar_solicitudes(request.user,todas_las_solicitudes)
    todas_las_citas=todas_las_citas.filter(~Q(tramite__servicio_procuraduria='socioeconomico')|Q(solicitud_id__in=ids_sede))
    from .sedes_estancias import filtrar_solicitudes as filtrar_estancias
    ids_estancias=filtrar_estancias(request.user,Solicitud.objects.all()).values('pk')
    todas_las_solicitudes=filtrar_estancias(request.user,todas_las_solicitudes)
    todas_las_citas=todas_las_citas.filter(~Q(tramite__servicio_estancia__in=('cita','inscripcion'))|Q(solicitud_id__in=ids_estancias))

    citas_hoy = todas_las_citas.filter(fecha=hoy)
    citas_futuras = todas_las_citas.filter(fecha__gt=hoy)
    citas_pasadas = todas_las_citas.filter(fecha__lt=hoy)

    for sol in todas_las_solicitudes:
        if sol.tramite.es_centro_comunitario or sol.tramite.servicio_procuraduria or sol.tramite.servicio_estancia or sol.tramite.es_adulto_mayor or sol.tramite.es_cita_medica or sol.tramite.es_servicio_social or sol.tramite.es_alta_proveedor:
            sol.cita_agendada = getattr(sol, 'cita', None)
            continue
        cita = Cita.objects.filter(ciudadano=sol.ciudadano, tramite=sol.tramite, estado='Programada').first()
        sol.cita_agendada = cita

    contexto = {
        'solicitudes': todas_las_solicitudes,
        'citas_hoy': citas_hoy,
        'citas_futuras': citas_futuras,
        'citas_pasadas': citas_pasadas,
    }
    
    from .agenda_medica import autorizado
    contexto['tramites_medicos'] = [t for t in Tramite.objects.filter(es_cita_medica=True, es_cita_dental=False)
                                    if autorizado(request.user, t)]
    from .agenda_servicio_social import autorizado as autorizado_social
    contexto['tramites_servicio_social'] = [t for t in Tramite.objects.filter(es_servicio_social=True)
                                           if autorizado_social(request.user, t)]
    if infantiles.personal(request.user):
        from .sedes_estancias import cupos_pendientes,puede_gestionar
        contexto['estancias_cupos_pendientes']=cupos_pendientes(request.user).count()
        contexto['gestionar_cupos_estancias']=puede_gestionar(request.user)
    return render(request, 'ventanilla/panel_funcionario.html', contexto)

@user_passes_test(puede_abrir_panel, login_url='login_funcionario')
def revisar_solicitud(request, solicitud_id):
    solicitud = get_object_or_404(Solicitud, id=solicitud_id)
    if solicitud.tramite.es_centro_comunitario:
        return redirect('cdc_detalle', solicitud.pk)
    if solicitud.tramite.servicio_estancia:
        return redirect('infantil_detalle', solicitud.pk)
    if solicitud.tramite.es_adulto_mayor:
        return redirect('adulto_detalle', solicitud.pk)
    if solicitud.tramite.servicio_procuraduria:
        return procuraduria.revisar(request, solicitud_id)
    if solicitud.tramite.es_alta_proveedor:
        if not proveedores.puede_validar(request.user):
            raise PermissionDenied
        return proveedores.revisar(request, solicitud)
    if solicitud.tramite.es_servicio_social:
        if not servicio_social.puede_validar(request.user):
            raise PermissionDenied
        return servicio_social.revisar(request, solicitud)
    if not es_funcionario(request.user):
        raise PermissionDenied
    if solicitud.tramite.es_cita_medica:
        expediente = get_object_or_404(ExpedienteClinico, ciudadano=solicitud.ciudadano)
        return redirect('panel_expediente_clinico', expediente.pk)
    archivos = solicitud.archivos.defer('contenido_pdf')

    if request.method == 'POST':
        nuevo_estado_gral = request.POST.get('estado_solicitud')
        if nuevo_estado_gral:
            solicitud.estado = nuevo_estado_gral
            solicitud.save()

        for archivo in archivos:
            estado_doc = request.POST.get(f'estado_doc_{archivo.id}')
            obs_doc = request.POST.get(f'obs_doc_{archivo.id}')

            if estado_doc:
                archivo.estado_validacion = estado_doc
            if obs_doc is not None:
                archivo.observaciones = obs_doc
            archivo.save()

        return redirect('panel_funcionario')

    return render(request, 'ventanilla/revisar_solicitud.html', {'solicitud': solicitud, 'archivos': archivos})

@login_required(login_url='iniciar_sesion')
def corregir_solicitud(request, solicitud_id):
    # 👇 CAMBIO: antes filtraba por nombre_ciudadano=request.user.username
    solicitud = get_object_or_404(Solicitud, id=solicitud_id, ciudadano=request.user)
    if solicitud.tramite.es_centro_comunitario:
        return redirect('cdc_detalle', solicitud.pk)
    if solicitud.tramite.servicio_estancia:
        return redirect('infantil_detalle', solicitud.pk)
    if solicitud.tramite.es_adulto_mayor:
        return redirect('adulto_detalle', solicitud.pk)
    if solicitud.tramite.servicio_procuraduria:
        return redirect('social_solicitud', solicitud_id)
    if solicitud.tramite.es_alta_proveedor:
        return proveedores.iniciar(request, solicitud.tramite, solicitud)
    if solicitud.tramite.es_servicio_social:
        return servicio_social.cuestionario(request, solicitud.tramite, solicitud)
    archivos = solicitud.archivos.defer('contenido_pdf')

    if request.method == 'POST':
        hubo_correcciones = False

        for archivo in archivos:
            if archivo.estado_validacion == 'Rechazado':
                input_name = f'doc_corregido_{archivo.id}'

                if input_name in request.FILES:
                    archivo.archivo = request.FILES[input_name]
                    archivo.estado_validacion = 'Pendiente'
                    archivo.observaciones = ''
                    archivo.save()
                    hubo_correcciones = True

        if hubo_correcciones:
            solicitud.estado = 'Pendiente'
            solicitud.save()

        return redirect('mis_tramites')

    return render(request, 'ventanilla/corregir_solicitud.html', {'solicitud': solicitud, 'archivos': archivos})



@login_required(login_url='iniciar_sesion')
def agendar_cita(request, solicitud_id):
    solicitud = get_object_or_404(Solicitud, id=solicitud_id, ciudadano=request.user)
    if solicitud.tramite.es_centro_comunitario:
        return redirect('cdc_detalle', solicitud.pk)
    if solicitud.tramite.servicio_estancia:
        return redirect('social_agenda', solicitud.pk)
    if solicitud.tramite.es_adulto_mayor:
        return redirect('adulto_agenda', solicitud.pk)
    if solicitud.tramite.servicio_procuraduria:
        return redirect('social_agenda', solicitud_id)
    if solicitud.tramite.es_cita_medica and not solicitud.tramite.es_cita_dental:
        return citas_medicas.agendar(request, solicitud)
    
    # Bloqueo de seguridad: Si alguien intenta entrar a la URL pero no está aprobado, lo rebotamos
    if solicitud.estado != 'Aprobado':
        messages.error(request, "Tu trámite aún no ha sido aprobado para agendar cita.")
        return redirect('mis_tramites')

    if solicitud.tramite.es_cita_medica:
        return citas_medicas.agendar(request, solicitud)
    if solicitud.tramite.es_servicio_social:
        return servicio_social.agendar(request, solicitud)
    if solicitud.tramite.es_alta_proveedor:
        return proveedores.agendar(request, solicitud)

    # Aquí traemos los horarios que la dependencia configuró
    horarios_disponibles = solicitud.tramite.direccion.horarios.all()

    # Si se envía el formulario del calendario por POST
    if request.method == 'POST':
        fecha_seleccionada = request.POST.get('fecha')
        hora_seleccionada = request.POST.get('hora')
        
        # Guardamos la cita en el modelo Cita que creamos en el paso anterior
        nueva_cita = Cita.objects.create(
            ciudadano=request.user,
            tramite=solicitud.tramite,
            fecha=fecha_seleccionada,
            hora=hora_seleccionada,
            estado='Programada'
        )
        messages.success(request, f"¡Tu cita ha sido agendada con éxito! Folio: {nueva_cita.folio_cita}")
        return redirect('mis_tramites')

    contexto = {
        'solicitud': solicitud,
        'horarios': horarios_disponibles
    }
    return render(request, 'ventanilla/agendar_cita.html', contexto)


@login_required(login_url='iniciar_sesion')
@never_cache
def ticket_cita_medica(request, solicitud_id):
    cita = get_object_or_404(
        Cita.objects.select_related('tramite__direccion', 'solicitud', 'ciudadano'),
        solicitud_id=solicitud_id, solicitud__ciudadano=request.user, tramite__es_servicio_social=False,
    )
    documento = DocumentoClinico.objects.filter(consulta__cita=cita).defer('contenido').first()
    return render(request, 'ventanilla/cita_medica_ticket.html', {'cita': cita, 'documento': documento})


@login_required(login_url='iniciar_sesion')
@never_cache
def ticket_servicio_social(request, solicitud_id):
    cita = get_object_or_404(
        Cita.objects.select_related('tramite__direccion', 'solicitud', 'ciudadano'),
        solicitud_id=solicitud_id, solicitud__ciudadano=request.user, tramite__es_servicio_social=True,
    )
    return render(request, 'ventanilla/cita_medica_ticket.html', {
        'cita': cita, 'requisitos_cita': servicio_social.REQUISITOS_CITA,
    })


@login_required(login_url='iniciar_sesion')
@never_cache
def ticket_proveedor(request, solicitud_id):
    cita = get_object_or_404(
        Cita.objects.select_related('tramite__direccion', 'solicitud', 'ciudadano'),
        solicitud_id=solicitud_id, solicitud__ciudadano=request.user, tramite__es_alta_proveedor=True,
    )
    return render(request, 'ventanilla/cita_medica_ticket.html', {'cita': cita})
