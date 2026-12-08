from datetime import date, datetime, time
from io import BytesIO
from unittest.mock import patch
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import (BloqueoAgenda,Cita,Ciudadano,ContactoInfantil,DocumentoInfantil,FormatoEstancia,
                     RegistroInfantil,SedeSocial,Solicitud,SolicitudAdultoMayor,Tramite)


@override_settings(STORAGES={
    'default':{'BACKEND':'django.core.files.storage.FileSystemStorage'},
    'staticfiles':{'BACKEND':'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class ComunitariosTests(TestCase):
    def setUp(self):
        self.usuario=Ciudadano.objects.create_user('TUTORQA','tutor@example.com',nombre='Madre',apellidos='Prueba',is_active=True,
            telefono_cel='5555555555',calle='Calle',numero='1',colonia='Centro',cp='52900',fecha_nacimiento='1990-01-01')
        self.otro=Ciudadano.objects.create_user('OTROTUTORQA','otro@example.com',is_active=True)
        self.estancia=Tramite.objects.get(servicio_estancia='cita')
        self.alta=Tramite.objects.get(servicio_estancia='inscripcion')
        self.adulto=Tramite.objects.get(es_adulto_mayor=True)
        self.sede=SedeSocial.objects.get(nombre='Margarita Maza de Juárez')
        self.juridico=Ciudadano.objects.create_user('JURIDICOQA','juridico@example.com',nombre='Abogada',apellidos='Prueba',is_active=True,is_staff=True, bienvenida_completada=True)
        self.juridico.groups.add(Group.objects.get(name='Adultos Mayores · Personal jurídico'))
        self.personal=Ciudadano.objects.create_user('ESTANCIAQA','estancia@example.com',nombre='Responsable',is_active=True,is_staff=True, bienvenida_completada=True)
        self.personal.groups.add(Group.objects.get(name='Estancias Infantiles'))
        self.hoy=date(2026,11,25)
        self.ahora=datetime(2026,11,25,8,tzinfo=ZoneInfo('America/Mexico_City'))
        for nombre,valor in [('localdate',self.hoy),('localtime',self.ahora)]:
            mock=patch('django.utils.timezone.'+nombre,return_value=valor); mock.start(); self.addCleanup(mock.stop)
        self.client.force_login(self.usuario)

    def datos_menor(self, **extras):
        datos = dict(persona='nueva',nombre='Menor Prueba',curp='MENORQA',fecha_nacimiento='2023-01-10',parentesco='Madre',
            telefono='5555555555',correo='tutor@example.com',calle='Calle',numero='1',colonia='Centro',municipio='Atizapán',
            estado_domicilio='México',cp='52900',sede=self.sede.pk,motivo='Información para ingreso')
        datos.update(extras)
        return datos

    def iniciar_menor(self, tramite=None, **extras):
        tramite=tramite or self.estancia
        respuesta=self.client.post(reverse('iniciar_tramite',args=[tramite.pk]),self.datos_menor(**extras))
        self.assertEqual(respuesta.status_code,302)
        return RegistroInfantil.objects.latest('pk')

    def reservar_menor(self,registro,hora='08:30:00'):
        return self.client.post(reverse('social_agenda',args=[registro.solicitud_id]),{'sede':self.sede.pk,'turno':'2026-11-25|'+hora})

    def foto(self):
        buf=BytesIO(); Image.new('RGB',(10,10),'blue').save(buf,format='PNG')
        return SimpleUploadedFile('persona.png',buf.getvalue(),'image/png')

    def test_cita_infantil_cupo_diario_sedes_y_privacidad(self):
        registro=self.iniciar_menor()
        self.assertRedirects(self.reservar_menor(registro),reverse('infantil_detalle',args=[registro.solicitud_id]))
        self.assertRedirects(self.reservar_menor(registro),reverse('infantil_detalle',args=[registro.solicitud_id]))
        self.assertEqual(Cita.objects.filter(solicitud=registro.solicitud).count(),1)
        self.assertContains(self.client.get(reverse('infantil_detalle',args=[registro.solicitud_id])),self.sede.telefono)
        self.client.force_login(self.otro)
        self.assertEqual(self.client.get(reverse('infantil_detalle',args=[registro.solicitud_id])).status_code,404)
        self.client.force_login(self.usuario)
        for i,hora in enumerate(('09:00:00','09:30:00','10:00:00','10:30:00'),1):
            nuevo=self.iniciar_menor(curp=f'MENORQA{i}')
            self.assertEqual(self.reservar_menor(nuevo,hora).status_code,302)
        ultimo=self.iniciar_menor(curp='MENORQASEIS')
        self.assertContains(self.reservar_menor(ultimo,'11:00:00'),'ya no tiene cupo')
        self.assertFalse(Cita.objects.filter(solicitud=ultimo.solicitud).exists())
        self.assertEqual(Cita.objects.filter(turno_social__sede=self.sede,fecha=self.hoy).count(),5)

    def test_registro_sin_curp_no_duplica_al_reenviar(self):
        primero=self.iniciar_menor(curp='')
        segundo=self.iniciar_menor(curp='')
        self.assertEqual(primero.pk,segundo.pk)
        self.assertEqual(self.usuario.personas_sociales.count(),1)
        self.assertEqual(RegistroInfantil.objects.filter(solicitud__ciudadano=self.usuario).count(),1)

    def test_cita_se_atiende_sin_bloqueo_de_fecha_ni_observaciones(self):
        registro = self.iniciar_menor()
        self.reservar_menor(registro)
        cita = registro.solicitud.cita
        cita.fecha = date(2026, 12, 30)
        cita.save(update_fields=['fecha'])
        self.client.force_login(self.personal)
        detalle = reverse('infantil_detalle', args=[registro.solicitud_id])
        self.assertNotContains(self.client.get(detalle), 'name="grupo"')
        self.assertRedirects(self.client.post(detalle, {'accion': 'atender'}), detalle)
        cita.refresh_from_db()
        self.assertEqual(cita.estado, 'Atendida')
        self.assertEqual(cita.funcionario, self.personal)
        self.assertRedirects(self.client.post(detalle, {'accion': 'atender'}), detalle)
        self.assertContains(self.client.get(detalle), 'Atención registrada')
        self.assertNotContains(self.client.get(detalle), 'value="atender"')

    def test_inscripcion_originales_contactos_fotografia_y_cascada(self):
        datos=self.datos_menor()
        datos.update(revisar_salud=True,no_enfermo=True,alta_medica=True,informar_contagios=True,
            **{'contactos-TOTAL_FORMS':'1','contactos-INITIAL_FORMS':'0','contactos-0-nombre':'Abuela Prueba',
               'contactos-0-parentesco':'Abuela','contactos-0-domicilio':'Calle 2','contactos-0-telefono':'5551234567',
               'contactos-0-puede_recoger':True,'contactos-0-emergencia':True,'contactos-0-fotografia':self.foto()})
        r=self.client.post(reverse('iniciar_tramite',args=[self.alta.pk]),datos)
        self.assertEqual(r.status_code,302)
        registro=RegistroInfantil.objects.get(solicitud__tramite=self.alta)
        self.reservar_menor(registro)
        contacto=registro.contactos.get()
        foto=reverse('infantil_archivo',args=['foto',contacto.pk])
        self.assertEqual(self.client.get(foto).status_code,200)
        self.client.force_login(self.otro)
        self.assertEqual(self.client.get(foto).status_code,404)
        self.client.force_login(self.personal)
        detalle=reverse('infantil_detalle',args=[registro.solicitud_id])
        self.assertContains(self.client.get(reverse('panel_funcionario')),'Ver expediente infantil')
        self.assertContains(self.client.post(detalle,{'accion':'inscribir'}),'Completa grupo')
        archivos={'accion':'inscribir','grupo':'Sala 1','titular_sala':'Profesora'}
        plantilla_invalida=FormatoEstancia.objects.create(tipo='identificacion',nombre='original.pdf',contenido=b'%PDF-invalido')
        with self.assertLogs('ciudadanos.infantiles',level='ERROR'):
            self.assertContains(self.client.post(detalle,archivos),'Tu captura quedó guardada')
        registro.refresh_from_db()
        self.assertEqual(registro.estado,'Por atender')
        self.assertEqual(registro.grupo,'Sala 1')
        self.assertEqual(registro.solicitud.cita.estado,'Programada')
        plantilla_invalida.delete()
        self.assertRedirects(self.client.post(detalle,archivos),detalle)
        registro.refresh_from_db()
        self.assertEqual(registro.estado,'Inscrito')
        self.assertEqual(registro.documentos.count(),7)
        from pypdf import PdfReader, PdfWriter
        lector=PdfReader(BytesIO(bytes(registro.expediente_pdf)))
        self.assertGreaterEqual(len(lector.pages),7)
        self.assertIn('Abuela Prueba',' '.join(p.extract_text() for p in lector.pages))
        self.assertTrue(bytes(registro.expediente_word).startswith(b'PK'))
        self.assertEqual(registro.documentos.filter(es_generado=True).count(),7)
        self.assertEqual(registro.solicitud.cita.estado,'Atendida')
        original_pdf=BytesIO(); writer=PdfWriter();writer.add_blank_page(width=612,height=792);writer.write(original_pdf)
        self.assertRedirects(self.client.post(detalle,{'accion':'archivar','constancia':SimpleUploadedFile('constancia-firmada.pdf',original_pdf.getvalue(),'application/pdf')}),detalle)
        self.assertFalse(registro.documentos.get(tipo='constancia').es_generado)
        self.client.force_login(self.usuario)
        self.assertEqual(self.client.get(reverse('infantil_archivo',args=['documento',registro.documentos.first().pk])).status_code,200)
        self.usuario.delete()
        self.assertFalse(RegistroInfantil.objects.filter(pk=registro.pk).exists())
        self.assertFalse(ContactoInfantil.objects.filter(pk=contacto.pk).exists())
        self.assertEqual(DocumentoInfantil.objects.count(),0)

    def test_formato_original_reemplazable_y_error_conserva_captura(self):
        from .infantiles_documentos import plantilla_original
        from reportlab.pdfgen import canvas
        archivo=BytesIO();c=canvas.Canvas(archivo);c.acroForm.textfield(name='nombre_menor',x=60,y=600,width=300,height=30);c.showPage();c.save()
        formato=FormatoEstancia.objects.create(tipo='identificacion',nombre='original.pdf',contenido=archivo.getvalue(),mapeo_campos={'nombre_menor':'nombre'})
        resultado=plantilla_original(formato,{'nombre':'Menor Prueba'})
        from pypdf import PdfReader
        lector=PdfReader(BytesIO(resultado))
        self.assertIn('Menor Prueba',lector.pages[0].extract_text())
        self.assertFalse(lector.get_fields())
        self.assertNotIn('/AcroForm',lector.trailer['/Root'])
        formato.mapeo_campos={'no_existe':'nombre'}
        with self.assertRaises(ValueError):
            plantilla_original(formato,{'nombre':'Menor Prueba'})
        from docx import Document
        doc=Document();p=doc.add_paragraph();p.add_run('Nombre: ').bold=True;p.add_run('{{nom');p.add_run('bre}}');p.add_run(' · original').italic=True
        archivo_word=BytesIO();doc.save(archivo_word)
        formato.nombre='original.docx';formato.contenido=archivo_word.getvalue()
        def revisar_word(contenido):
            resultado=Document(BytesIO(contenido));p=resultado.paragraphs[0]
            self.assertEqual(p.text,'Nombre: Menor Prueba · original')
            self.assertTrue(p.runs[0].bold)
            self.assertTrue(p.runs[-1].italic)
            return b'%PDF-reemplazado'
        with patch('ciudadanos.infantiles_documentos.convertir_pdf',side_effect=revisar_word):
            self.assertEqual(plantilla_original(formato,{'nombre':'Menor Prueba'}),b'%PDF-reemplazado')

    def datos_adulto(self, **extras):
        datos=dict(nombre_solicitante='Madre Prueba',nacimiento_solicitante='1990-01-01',telefono='5555555555',
            domicilio='Atizapán',solicitante='Familiar o persona cuidadora',nombre_adulto='Abuela Prueba',
            parentesco='Hija',conocimiento='Sí',servicio='asesoria',motivo='Orientación familiar')
        datos.update(extras); return datos

    def iniciar_adulto(self, **extras):
        r=self.client.post(reverse('iniciar_tramite',args=[self.adulto.pk]),self.datos_adulto(**extras))
        self.assertEqual(r.status_code,302)
        return SolicitudAdultoMayor.objects.latest('pk')

    def reservar_adulto(self,registro,hora='09:00:00'):
        sede=SedeSocial.objects.get(nombre='Procuraduría Municipal de Protección al Adulto Mayor')
        return self.client.post(reverse('adulto_agenda',args=[registro.solicitud_id]),{'sede':sede.pk,'turno':'2026-11-25|'+hora})

    def test_adulto_riesgo_no_formaliza_y_permiso_asigna_sin_doble_cita(self):
        registro=self.iniciar_adulto(servicio='convenio',personas='Familiares',desacuerdos='Apoyo en cuidados',
            juicio_violencia='Sí',amenazas='No',voluntad='Sí',comprension='Sí',riesgo='No',igualdad='Sí')
        self.assertTrue(registro.requiere_valoracion)
        self.assertEqual(registro.datos['servicio_atencion'],'asesoria')
        self.assertContains(self.client.get(reverse('adulto_agenda',args=[registro.solicitud_id])),'no es para formalizar')
        self.assertRedirects(self.reservar_adulto(registro),reverse('adulto_detalle',args=[registro.solicitud_id]))
        cita=registro.solicitud.cita
        self.assertEqual(cita.funcionario,self.juridico)
        self.assertEqual(cita.estado,'Pendiente')
        self.client.force_login(self.otro)
        segundo=self.iniciar_adulto()
        self.assertContains(self.reservar_adulto(segundo),'ya no está disponible')
        self.assertFalse(Cita.objects.filter(solicitud=segundo.solicitud).exists())
        self.assertEqual(self.client.get(reverse('adulto_detalle',args=[registro.solicitud_id])).status_code,404)
        self.client.force_login(self.juridico)
        self.assertContains(self.client.get(reverse('panel_funcionario')),'Atención jurídica')
        self.client.post(reverse('adulto_detalle',args=[registro.solicitud_id]),{'estado':'Programada','notas_personal':'Por valorar'})
        cita.refresh_from_db(); self.assertEqual(cita.estado,'Programada')
        cita.fecha = date(2026, 12, 30)
        cita.save(update_fields=['fecha'])
        self.assertRedirects(self.client.post(reverse('adulto_detalle',args=[registro.solicitud_id]),
            {'estado':'Atendida'}),reverse('adulto_detalle',args=[registro.solicitud_id]))
        cita.refresh_from_db()
        self.assertEqual(cita.estado, 'Atendida')

    def test_bloqueos_vacaciones_y_personal_inactivo(self):
        registro=self.iniciar_adulto()
        BloqueoAgenda.objects.create(desde=self.hoy,hasta=self.hoy,motivo='Día inhábil')
        self.assertContains(self.reservar_adulto(registro),'ya no está disponible')
        self.assertFalse(Cita.objects.exists())
        BloqueoAgenda.objects.all().delete()
        BloqueoAgenda.objects.create(desde=self.hoy,hasta=self.hoy,funcionario=self.juridico,motivo='Vacaciones')
        self.assertContains(self.reservar_adulto(registro),'ya no está disponible')
        BloqueoAgenda.objects.all().delete()
        self.juridico.is_active=False; self.juridico.save()
        self.assertContains(self.reservar_adulto(registro),'ya no está disponible')
        self.assertFalse(Cita.objects.exists())
        menor=self.iniciar_menor()
        BloqueoAgenda.objects.create(desde=self.hoy,hasta=self.hoy,sede=self.sede,motivo='Suspensión')
        self.assertContains(self.reservar_menor(menor),'ya no tiene cupo')

    def test_turno_compartido_estancias_y_dos_abogados(self):
        registro=self.iniciar_menor()
        self.reservar_menor(registro)
        solicitud=Solicitud.objects.create(ciudadano=self.usuario,tramite=self.alta,persona_social=registro.solicitud.persona_social,estado='Aprobado')
        inscripcion=RegistroInfantil.objects.create(solicitud=solicitud,sede=self.sede,datos=registro.datos)
        self.assertContains(self.reservar_menor(inscripcion),'ya no tiene cupo')
        self.assertFalse(Cita.objects.filter(solicitud=solicitud).exists())
        segundo=Ciudadano.objects.create_user('JURIDICO2QA','juridico2@example.com',is_active=True,is_staff=True, bienvenida_completada=True)
        segundo.groups.add(Group.objects.get(name='Adultos Mayores · Personal jurídico'))
        adulto=self.iniciar_adulto();self.reservar_adulto(adulto)
        self.assertRedirects(self.reservar_adulto(adulto),reverse('adulto_detalle',args=[adulto.solicitud_id]))
        self.client.force_login(self.otro)
        otro_adulto=self.iniciar_adulto();self.reservar_adulto(otro_adulto)
        self.assertNotEqual(adulto.solicitud.cita.funcionario_id,otro_adulto.solicitud.cita.funcionario_id)
        self.assertEqual(Cita.objects.filter(tramite=self.adulto,fecha=self.hoy,hora=time(9)).count(),2)

    def test_agenda_sin_personal_solicita_y_asigna_sin_duplicar(self):
        grupo=Group.objects.get(name='Adultos Mayores · Personal jurídico')
        self.juridico.groups.remove(grupo)
        registro=self.iniciar_adulto()
        pagina=self.client.get(reverse('adulto_agenda',args=[registro.solicitud_id]))
        self.assertContains(pagina,'09:00')
        self.assertContains(pagina,'13:10')
        self.assertContains(pagina,'de asignación de personal jurídico')
        self.assertRedirects(self.reservar_adulto(registro),reverse('adulto_detalle',args=[registro.solicitud_id]))
        cita=registro.solicitud.cita
        self.assertIsNone(cita.funcionario_id)
        self.assertEqual(cita.estado,'Pendiente')
        detalle=self.client.get(reverse('adulto_detalle',args=[registro.solicitud_id]))
        self.assertContains(detalle,'Pendiente de asignación')
        self.assertContains(detalle,'Comprobante de cita')
        self.assertContains(detalle,'1 Enero 1990')
        self.assertNotContains(detalle,'<dd>asesoria</dd>')
        self.client.force_login(self.otro)
        segundo=self.iniciar_adulto()
        self.assertContains(self.reservar_adulto(segundo),'ya no está disponible')
        self.juridico.groups.add(grupo)
        # Incorporar personal después no libera los turnos ya reservados.
        self.assertContains(self.reservar_adulto(segundo),'ya no está disponible')
        self.client.force_login(self.juridico)
        conflicto=Cita.objects.create(tramite=self.estancia,ciudadano=self.usuario,funcionario=self.juridico,
            fecha=self.hoy,hora=time(9),estado='Programada')
        self.assertContains(self.client.post(reverse('adulto_detalle',args=[registro.solicitud_id]),
            {'estado':'Programada','notas_personal':''}),'No puedes tomar esa cita')
        cita.refresh_from_db()
        self.assertIsNone(cita.funcionario_id)
        conflicto.delete()
        self.client.post(reverse('adulto_detalle',args=[registro.solicitud_id]),{'estado':'Programada','notas_personal':''})
        cita.refresh_from_db()
        self.assertEqual(cita.funcionario,self.juridico)
        self.assertEqual(cita.estado,'Programada')

    def test_sin_personal_respeta_suspension_y_no_reserva_fuera_de_horario(self):
        self.juridico.groups.clear()
        registro=self.iniciar_adulto()
        self.assertContains(self.reservar_adulto(registro,'14:00:00'),'ya no está disponible')
        BloqueoAgenda.objects.create(desde=self.hoy,hasta=self.hoy,motivo='Suspensión')
        self.assertContains(self.reservar_adulto(registro),'ya no está disponible')
        self.assertFalse(Cita.objects.filter(solicitud=registro.solicitud).exists())

    def test_etiquetas_de_tutoria_conservan_datos_anteriores(self):
        from .comunitarios_forms import InfantilForm
        from .citas_medicas import FichaClinicaForm
        from .social_forms import EntrevistaForm
        infantil=InfantilForm(tramite=self.alta,initial={'nombre_padre':'Persona uno','nombre_madre':'Persona dos'})
        self.assertEqual(infantil['nombre_padre'].value(),'Persona uno')
        self.assertIn('tutor o tutora',infantil['nombre_madre'].label)
        self.assertIn('tutor o tutora',FichaClinicaForm()['tutor'].label)
        entrevista=EntrevistaForm(servicio='socioeconomico',initial={'ingreso_padre':'1000','ingreso_madre':'2000'})
        self.assertEqual(entrevista['ingreso_padre'].value(),'1000')
        self.assertEqual(entrevista['ingreso_madre'].label,'Ingreso de tutor o tutora 2')
