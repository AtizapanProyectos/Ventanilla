from datetime import date, datetime, time
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .models import (AsignacionFuncionario, AtencionSocial, Cita, Ciudadano, ConstanciaInasistenciaSocial,
    DocumentoSocial, HorarioSocial, PersonaSocial, RequisitoSocial, SedeSocial, Solicitud, Tramite, TurnoSocial)


@override_settings(STORAGES={'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},
    'staticfiles':{'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'}})
class SedesSocioTests(TestCase):
    def setUp(self):
        self.tramite=Tramite.objects.get(servicio_procuraduria='socioeconomico')
        self.sedes=list(SedeSocial.objects.filter(horariosocial__tramite=self.tramite).distinct().order_by('pk'))
        self.a,self.b=self.sedes[:2]
        self.owner=Ciudadano.objects.create_user('SEDESOWNER','sedesowner@example.invalid',is_active=True)
        self.persona=PersonaSocial.objects.create(responsable=self.owner,clave='titular',nombre='Persona Prueba',fecha_nacimiento=date(1990,1,1))
        self.staff,self.asignacion=self.crear_staff('SEDESSTAFF',self.a)
        self.admin,self.admin_asignacion=self.crear_staff('SEDESADMIN',todas=True)
        self.solicitudes=[];self.citas=[];self.documentos=[]
        for i,sede in enumerate((self.a,self.b)):
            solicitud=Solicitud.objects.create(tramite=self.tramite,ciudadano=self.owner,persona_social=self.persona,
                sede_atencion=sede,folio=f'TRAM-SEDE-{i}',estado='Aprobado',datos_sociales={'nombre':'Persona Prueba','modalidad':'hospital','referencia':'Hospital de prueba'})
            turno=TurnoSocial.objects.create(tramite=self.tramite,sede=sede,fecha=date(2026,12,11),hora=time(9))
            cita=Cita.objects.create(tramite=self.tramite,ciudadano=self.owner,solicitud=solicitud,
                turno_social=turno,fecha=turno.fecha,hora=turno.hora)
            doc=DocumentoSocial.objects.create(responsable=self.owner,persona=self.persona,tipo='identificacion_oficial',
                contexto='prueba',nombre=f'ID-{i}.pdf',contenido=b'%PDF-1.4')
            RequisitoSocial.objects.create(solicitud=solicitud,tipo='identificacion_oficial',documento=doc)
            self.solicitudes.append(solicitud);self.citas.append(cita);self.documentos.append(doc)
        self.ahora=datetime(2026,12,11,9,9,tzinfo=ZoneInfo('America/Mexico_City'))
        reloj=patch('django.utils.timezone.localtime',side_effect=lambda *args,**kwargs:self.ahora)
        reloj.start();self.addCleanup(reloj.stop)
        self.client.force_login(self.staff)

    def crear_staff(self,curp,sede=None,todas=False):
        user=Ciudadano.objects.create_user(curp,curp.lower()+'@example.invalid',nombre='Persona',apellidos='Trabajadora',
            is_staff=True,is_active=True,bienvenida_completada=True)
        asignacion=AsignacionFuncionario.objects.create(usuario=user,tramite=self.tramite,todas_las_sedes=todas)
        if sede: asignacion.sedes.add(sede)
        return user,asignacion

    def test_usuario_solo_su_sede_admin_todas_y_urls_directas(self):
        panel=self.client.get(reverse('panel_funcionario'))
        self.assertContains(panel,'TRAM-SEDE-0');self.assertNotContains(panel,'TRAM-SEDE-1')
        self.assertEqual(self.client.get(reverse('social_revisar',args=[self.solicitudes[0].pk])).status_code,200)
        self.assertEqual(self.client.get(reverse('social_revisar',args=[self.solicitudes[1].pk])).status_code,403)
        self.assertEqual(self.client.get(reverse('social_atender',args=[self.citas[1].pk])).status_code,403)
        self.assertEqual(self.client.get(reverse('social_documento',args=[self.documentos[1].pk])).status_code,403)
        atencion=AtencionSocial.objects.create(cita=self.citas[1],finalizada=timezone.now(),word=b'WORD',pdf=b'%PDF')
        self.assertEqual(self.client.get(reverse('social_formato',args=[atencion.pk,'pdf'])).status_code,403)
        self.client.force_login(self.admin)
        panel=self.client.get(reverse('panel_funcionario'))
        self.assertContains(panel,'TRAM-SEDE-0');self.assertContains(panel,'TRAM-SEDE-1')
        self.assertEqual(self.client.get(reverse('social_documento',args=[self.documentos[1].pk])).status_code,200)

    def test_bienvenida_sede_unica_sin_escalar_a_administrador(self):
        user,asignacion=self.crear_staff('SEDESNUEVO')
        self.client.force_login(user)
        bienvenida=reverse('bienvenida_funcionario')
        self.assertRedirects(self.client.get(reverse('panel_funcionario')),bienvenida)
        self.assertContains(self.client.get(bienvenida),'¿En qué sede trabajas?')
        self.assertRedirects(self.client.post(bienvenida,{'nombre':'Miguel','apellidos':'Prueba','sede':self.b.pk,
            'todas_las_sedes':'True','is_superuser':'True'}),reverse('panel_funcionario'))
        asignacion.refresh_from_db();user.refresh_from_db()
        self.assertEqual(list(asignacion.sedes.values_list('pk',flat=True)),[self.b.pk])
        self.assertFalse(asignacion.todas_las_sedes);self.assertFalse(user.is_superuser)
        self.client.post(bienvenida,{'nombre':'Otro','apellidos':'Nombre','sede':self.a.pk})
        self.assertEqual(list(asignacion.sedes.values_list('pk',flat=True)),[self.b.pk])

    def test_inasistencia_tolerancia_y_constancia_privada_idempotente(self):
        cita=self.citas[0];url=reverse('inasistencia_socio',args=[cita.pk])
        self.assertEqual(self.client.post(url,{}).status_code,400)
        self.assertEqual(ConstanciaInasistenciaSocial.objects.count(),0)
        self.ahora=self.ahora.replace(minute=10)
        self.assertRedirects(self.client.post(url,{'observaciones':'No se presentó en ventanilla.'}),reverse('social_atender',args=[cita.pk]))
        cita.refresh_from_db();self.assertEqual(cita.estado,'No asistió')
        constancia=ConstanciaInasistenciaSocial.objects.get(cita=cita)
        self.assertEqual(constancia.funcionario,self.staff)
        self.assertEqual(constancia.tolerancia_minutos,10)
        self.assertTrue(bytes(constancia.pdf).startswith(b'%PDF'))
        self.assertRedirects(self.client.post(url,{}),reverse('social_atender',args=[cita.pk]))
        self.assertEqual(ConstanciaInasistenciaSocial.objects.count(),1)
        descarga=reverse('constancia_inasistencia_socio',args=[constancia.pk])
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(descarga).status_code,200)
        otro,_=self.crear_staff('SEDEOTRO',self.b);self.client.force_login(otro)
        self.assertEqual(self.client.get(descarga).status_code,403)

    def test_motivos_y_horarios(self):
        from .social_forms import IdentificacionForm
        self.assertEqual(set(dict(IdentificacionForm.base_fields['modalidad'].choices)),{'beca','estancia','hospital'})
        self.assertIn('modalidad',IdentificacionForm({'modalidad':'judicial'}).errors)
        horarios=HorarioSocial.objects.filter(tramite=self.tramite)
        self.assertEqual(horarios.count(),8)
        self.assertEqual(set(horarios.values_list('dia',flat=True)),{0,4})
        self.assertFalse(horarios.exclude(inicio=time(9),fin=time(14)).exists())

    def test_no_permite_registrar_sin_permiso_ni_leer_documento_huerfano(self):
        self.asignacion.puede_finalizar=False;self.asignacion.save()
        self.ahora=self.ahora.replace(minute=30)
        self.assertEqual(self.client.post(reverse('inasistencia_socio',args=[self.citas[0].pk]),{}).status_code,403)
        doc=DocumentoSocial.objects.create(responsable=self.owner,persona=self.persona,tipo='comprobante_ingresos',
            contexto='huerfano',nombre='Sin-vinculo.pdf',contenido=b'%PDF-1.4')
        self.assertEqual(self.client.get(reverse('social_documento',args=[doc.pk])).status_code,403)

    def test_ciudadano_puede_agendar_cualquier_sede_y_traslada_el_ambito(self):
        from .procuraduria import tipos_requeridos,contexto
        solicitud=Solicitud.objects.create(tramite=self.tramite,ciudadano=self.owner,persona_social=self.persona,
            sede_atencion=self.a,estado='Aprobado',datos_sociales={'modalidad':'hospital','referencia':'Hospital'})
        for tipo in tipos_requeridos(solicitud):
            doc=DocumentoSocial.objects.create(responsable=self.owner,persona=self.persona,tipo=tipo,
                contexto=contexto(solicitud,tipo),nombre=tipo+'.pdf',contenido=b'%PDF-1.4',estado='Aprobado')
            RequisitoSocial.objects.create(solicitud=solicitud,tipo=tipo,documento=doc)
        self.ahora=self.ahora.replace(hour=8,minute=0)
        self.client.force_login(self.owner)
        url=reverse('social_agenda',args=[solicitud.pk])
        respuesta=self.client.post(url,{'sede':self.b.pk,'turno':'2026-12-11|09:30:00'})
        cita=Cita.objects.get(solicitud=solicitud)
        self.assertRedirects(respuesta,reverse('social_ticket',args=[cita.pk]))
        solicitud.refresh_from_db();self.assertEqual(solicitud.sede_atencion,self.b)
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(reverse('social_revisar',args=[solicitud.pk])).status_code,403)
