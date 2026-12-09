from django.contrib import admin
from django.urls import path
from django.contrib.auth import views as auth_views
from ciudadanos import bienvenida
from ciudadanos import agenda_medica
from ciudadanos import agenda_servicio_social
from ciudadanos import inasistencia_socio
from ciudadanos import comunitarios, adultos_mayores, infantiles, panel_clinico, proveedores, procuraduria, servicio_social, views
from ciudadanos import estancias_panel
from ciudadanos import agenda_adulto_mayor
from ciudadanos import citas_generales

from django.conf import settings
from django.conf.urls.static import static

urlpatterns = [
    path('funcionario/citas/<int:pk>/asistencia/',citas_generales.asistencia,name='asistencia_general'),
    path('mis-citas/<int:pk>/reprogramar/',citas_generales.reprogramar,name='reprogramar_cita_ciudadano'),
    path('funcionario/adultos-mayores/horarios/',agenda_adulto_mayor.horarios,name='horarios_adulto_mayor'),
    path('funcionario/adultos-mayores/cita/<int:pk>/reprogramar/',agenda_adulto_mayor.reprogramar,name='reprogramar_adulto_mayor'),
    path('funcionario/estancias/',estancias_panel.panel,name='panel_estancias'),
    path("comunitarios/reserva/<int:pk>/", comunitarios.detalle, name="cdc_detalle"),
    path("comunitarios/asistencia/", comunitarios.asistencia, name="cdc_asistencia"),
    path('estancias/solicitud/<int:pk>/', infantiles.detalle, name='infantil_detalle'),
    path('estancias/archivo/<str:clase>/<int:pk>/', infantiles.archivo, name='infantil_archivo'),
    path('adultos-mayores/solicitud/<int:pk>/', adultos_mayores.detalle, name='adulto_detalle'),
    path('adultos-mayores/agenda/<int:pk>/', adultos_mayores.agenda, name='adulto_agenda'),
    path('admin/', admin.site.urls), 
    
    # --- TUS RUTAS ---
    path('', views.inicio, name='inicio'),
    path('registro/', views.registro, name='registro'),
    path('registro/exito/', views.registro_exito, name='registro_exito'),
    path('activar/<uidb64>/<token>/', views.activar_cuenta, name='activar_cuenta'),
    path('entrar/', views.iniciar_sesion, name='iniciar_sesion'),
    path('salir/', views.cerrar_sesion, name='cerrar_sesion'),
    path('api/procesar-curp/', views.procesar_curp_pdf, name='procesar_curp_pdf'),
    path('mi-perfil/', views.perfil_ciudadano, name='perfil'),
    
    # --- RUTAS NATIVAS DE RECUPERACIÓN DE CONTRASEÑA ---
    path('recuperar-password/', auth_views.PasswordResetView.as_view(template_name='password_reset_form.html'), name='password_reset'),
    path('recuperar-password/enviado/', auth_views.PasswordResetDoneView.as_view(template_name='password_reset_done.html'), name='password_reset_done'),
    path('recuperar-password/<uidb64>/<token>/', auth_views.PasswordResetConfirmView.as_view(template_name='password_reset_confirm.html'), name='password_reset_confirm'),    
    path('recuperar-password/completo/', auth_views.PasswordResetCompleteView.as_view(template_name='password_reset_complete.html'), name='password_reset_complete'),


    ##- ---------- RUTAS DE TRAMITES JAREE

    path('tramite/<int:tramite_id>/iniciar/', views.iniciar_tramite, name='iniciar_tramite'),
    path('mis-tramites/', views.mis_tramites, name='mis_tramites'),
    path('funcionario/login/', views.login_funcionario, name='login_funcionario'),
    path('funcionario/bienvenida/', bienvenida.iniciar, name='bienvenida_funcionario'),
    path('funcionario/medica/solicitud/<int:pk>/', agenda_medica.asignar, name='asignar_cita_medica'),
    path('funcionario/medica/bloqueos/<int:pk>/', agenda_medica.bloqueos, name='bloqueos_cita_medica'),
    path('funcionario/servicio-social/solicitud/<int:pk>/', agenda_servicio_social.asignar, name='asignar_cita_servicio_social'),
    path('funcionario/servicio-social/bloqueos/<int:pk>/', agenda_servicio_social.bloqueos, name='bloqueos_cita_servicio_social'),
    path('funcionario/panel/', views.panel_funcionario, name='panel_funcionario'),
    path('funcionario/revisar/<int:solicitud_id>/', views.revisar_solicitud, name='revisar_solicitud'),
    path('funcionario/cita/<int:pk>/', panel_clinico.cita_detalle, name='panel_cita_medica'),
    path('funcionario/expediente/<int:pk>/', panel_clinico.expediente_detalle, name='panel_expediente_clinico'),
    path('documento-clinico/<int:pk>/', panel_clinico.documento_descargar, name='descargar_documento_clinico'),

    path('mis-tramites/detalle/<int:solicitud_id>/', views.corregir_solicitud, name='corregir_solicitud'),
    path('cita/<int:solicitud_id>/agendar/', views.agendar_cita, name='agendar_cita'),
    path('cita/<int:solicitud_id>/ticket/', views.ticket_cita_medica, name='ticket_cita_medica'),
    path('servicio-social/cita/<int:solicitud_id>/ticket/', views.ticket_servicio_social, name='ticket_servicio_social'),
    path('servicio-social/documento/<int:pk>/', servicio_social.descargar, name='descargar_documento_servicio_social'),
    path('proveedores/documento/<int:pk>/', proveedores.descargar, name='documento_proveedor'),
    path('proveedores/documento/version/<int:pk>/', proveedores.descargar_revision, name='revision_documento_proveedor'),
    path('proveedores/cita/<int:solicitud_id>/ticket/', views.ticket_proveedor, name='ticket_proveedor'),
    path('procuraduria/solicitud/<int:pk>/', procuraduria.solicitud_detalle, name='social_solicitud'),
    path('procuraduria/revisar/<int:pk>/', procuraduria.revisar, name='social_revisar'),
    path('procuraduria/agenda/<int:pk>/', procuraduria.agenda, name='social_agenda'),
    path('procuraduria/ticket/<int:pk>/', procuraduria.ticket, name='social_ticket'),
    path('procuraduria/documento/<int:pk>/', procuraduria.documento, name='social_documento'),
    path('procuraduria/atender/<int:pk>/', procuraduria.atender, name='social_atender'),
    path('procuraduria/inasistencia/<int:pk>/', inasistencia_socio.registrar, name='inasistencia_socio'),
    path('procuraduria/inasistencia/constancia/<int:pk>/', inasistencia_socio.descargar, name='constancia_inasistencia_socio'),
    path('procuraduria/formato/<int:pk>/<str:extension>/', procuraduria.formato, name='social_formato'),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
