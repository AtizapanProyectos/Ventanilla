from io import BytesIO
from datetime import date
import re
from xml.sax.saxutils import escape

from django.conf import settings
from django.utils import timezone
from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.shared import Inches, Pt, RGBColor
from pypdf import PdfReader, PdfWriter
from pypdf.generic import NameObject
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Image, KeepTogether, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import FormatoEstancia
from .social_documentos import convertir_pdf


ORDEN = tuple(FormatoEstancia._meta.get_field('tipo').choices)
TINTA = colors.HexColor('#202032')
ESTILO = ParagraphStyle('DatoEstancia',fontName='Helvetica',fontSize=10,leading=14,textColor=TINTA,spaceAfter=8)


def valores(registro):
    datos = registro.datos.copy()
    nacimiento=registro.solicitud.persona_social.fecha_nacimiento
    try:
        nacimiento=date.fromisoformat(datos.get('fecha_nacimiento',''))
    except (ValueError,TypeError):
        pass
    datos.update(nombre=datos.get('nombre') or registro.solicitud.persona_social.nombre,
        fecha_nacimiento=nacimiento.strftime('%d/%m/%Y'),
        grupo=registro.grupo,titular_sala=registro.titular_sala,
        nombre_responsable=registro.datos.get('nombre_responsable') or f'{registro.solicitud.ciudadano.nombre} {registro.solicitud.ciudadano.apellidos}'.strip(),
        estancia=registro.sede.nombre,direccion_estancia=registro.sede.direccion,telefono_estancia=registro.sede.telefono,
        folio=registro.solicitud.folio,fecha_inscripcion=(registro.fecha_inscripcion or timezone.localdate()).strftime('%d/%m/%Y'))
    datos['domicilio']=', '.join(str(datos.get(n) or '') for n in ('calle','numero','numero_interior','colonia','municipio','estado_domicilio','cp'))
    for clave,filtro in (('contactos_emergencia',{'emergencia':True}),('autorizados_recoger',{'puede_recoger':True})):
        datos[clave]='\n'.join(f'{c.nombre} · {c.parentesco} · {c.domicilio} · {c.telefono}' for c in registro.contactos.filter(**filtro))
    return datos


def contenido(tipo, d, contactos):
    basicos=[('Folio',d['folio']),('Estancia infantil',d['estancia']),('Nombre del menor',d['nombre'])]
    if tipo=='identificacion':
        campos=basicos+[('Fecha de nacimiento',d['fecha_nacimiento']),('CURP',d.get('curp','')),('Domicilio',d['domicilio']),('Grupo o sala',d['grupo']),('Titular de sala o grupo',d['titular_sala'])]
    elif tipo=='tutores':
        campos=basicos+[('Tutor o tutora responsable',d['nombre_responsable']),('Parentesco',d.get('parentesco','')),('Nombre del tutor o tutora 1',d.get('nombre_padre','')),('Nombre del tutor o tutora 2',d.get('nombre_madre','')),('Domicilio',d['domicilio']),('Teléfono particular',d.get('telefono_particular','')),('Teléfono de trabajo',d.get('telefono_trabajo','')),('Teléfono celular',d.get('telefono','')),('Correo',d.get('correo',''))]
    elif tipo=='compromiso':
        campos=basicos+[('Tutor o tutora responsable',d['nombre_responsable']),('Fecha',d['fecha_inscripcion'])]
    elif tipo=='constancia':
        campos=basicos+[('Fecha de inscripción',d['fecha_inscripcion']),('Domicilio',d['domicilio']),('Tutor o tutora 1',d.get('nombre_padre','')),('Tutor o tutora 2',d.get('nombre_madre','')),('Tutor o tutora responsable',d['nombre_responsable']),('Teléfono de contacto',d.get('telefono','')),('Grupo o sala',d['grupo']),('Titular de sala',d['titular_sala'])]
    else:
        campos=basicos
    if tipo in ('contactos','emergencias'):
        lista=[c for c in contactos if c.emergencia and (tipo!='emergencias' or not c.puede_recoger)]
    elif tipo in ('recogida','constancia'):
        lista=[c for c in contactos if c.puede_recoger]
    else:
        lista=[]
    return campos,lista


def cabecera(canvas,doc):
    w,h=doc.pagesize
    canvas.drawImage(str(settings.BASE_DIR/'static/assets/Ati.png'),42,h-77,width=38,height=54,preserveAspectRatio=True,mask='auto')
    canvas.drawImage(str(settings.BASE_DIR/'static/assets/DIF.png'),w-146,h-76,width=104,height=54,preserveAspectRatio=True,mask='auto')
    canvas.setFillColor(TINTA);canvas.setFont('Helvetica-Bold',11)
    canvas.drawCentredString(w/2,h-42,'SISTEMA MUNICIPAL DIF')
    canvas.setFont('Helvetica',9);canvas.drawCentredString(w/2,h-57,'Atizapán de Zaragoza · Estancias Infantiles')
    if doc.page>1:
        canvas.setFont('Helvetica-Bold',9);canvas.drawString(42,h-88,doc.title+' · Continuación')
    canvas.setFont('Helvetica',8);canvas.setFillColor(colors.HexColor('#555565'))
    canvas.drawString(42,27,'Expediente de inscripción · Uso institucional')
    canvas.drawRightString(w-42,27,f'Página {doc.page}')


def parrafo(texto):
    return Paragraph(escape(str(texto)).replace('\n','<br/>'),ESTILO)


def pdf_base(tipo,titulo,d,contactos):
    salida=BytesIO()
    documento=SimpleDocTemplate(salida,pagesize=(612,792),leftMargin=42,rightMargin=42,topMargin=103,bottomMargin=45)
    documento.title=titulo
    titulo_estilo=ParagraphStyle('Titulo',parent=ESTILO,fontName='Helvetica-Bold',fontSize=15,leading=20,spaceAfter=20)
    partes=[Paragraph(escape(titulo),titulo_estilo)]
    campos,lista=contenido(tipo,d,contactos)
    celdas=[Paragraph(f'<b>{escape(etiqueta)}</b><br/>{escape(str(valor or "No registrado"))}',ESTILO) for etiqueta,valor in campos]
    if len(celdas)%2:celdas.append(parrafo(''))
    tabla_datos=Table([celdas[i:i+2] for i in range(0,len(celdas),2)],colWidths=[264,264])
    tabla_datos.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LINEBELOW',(0,0),(-1,-1),.5,colors.HexColor('#D9D9D9')),
        ('LEFTPADDING',(0,0),(-1,-1),8),('RIGHTPADDING',(0,0),(-1,-1),12),('TOPPADDING',(0,0),(-1,-1),7),('BOTTOMPADDING',(0,0),(-1,-1),8)]))
    partes.extend([tabla_datos,Spacer(1,12)])
    if tipo=='compromiso':
        partes.append(Spacer(1,10))
        for texto in (
            'Me comprometo a revisar diariamente el estado de salud del menor antes de asistir a la estancia infantil.',
            'Acepto no llevar al menor cuando presente síntomas de enfermedad.',
            'Me comprometo a presentar el alta médica cuando corresponda.',
            'Informaré oportunamente las enfermedades infectocontagiosas del menor.',
        ):
            partes.append(parrafo(texto))
    ultima_persona=None
    for i,c in enumerate(lista):
        detalle=[parrafo(c.nombre),parrafo(f'Parentesco: {c.parentesco}\nDomicilio: {c.domicilio}\nTeléfono celular: {c.telefono}')]
        foto=Image(BytesIO(bytes(c.foto)),width=68,height=75,kind='proportional') if c.foto else parrafo('Fotografía pendiente')
        tabla=Table([[detalle,foto]],colWidths=[430,98])
        tabla.setStyle(TableStyle([('VALIGN',(0,0),(-1,-1),'TOP'),('LINEBELOW',(0,0),(-1,-1),.5,colors.HexColor('#D9D9D9')),('LEFTPADDING',(0,0),(-1,-1),0),('BOTTOMPADDING',(0,0),(-1,-1),12),('TOPPADDING',(0,0),(-1,-1),8)]))
        if i==len(lista)-1:
            ultima_persona=tabla
        else:
            partes.append(tabla)
    if tipo in ('contactos','emergencias','recogida','constancia') and not lista:
        partes.append(parrafo('Sin personas registradas para esta modalidad de autorización.'))
    firmas=[Spacer(1,24),parrafo('Nombre y firma del tutor o tutora legal'),parrafo(d['nombre_responsable']),parrafo('Firma: ____________________________________')]
    if tipo=='constancia':
        firmas.extend([Spacer(1,15),parrafo('Nombre y firma del personal responsable: ____________________________________')])
    partes.append(KeepTogether(([ultima_persona] if ultima_persona else [])+firmas))
    documento.build(partes,onFirstPage=cabecera,onLaterPages=cabecera)
    return salida.getvalue()


def word_base(d,contactos):
    doc=Document();seccion=doc.sections[0]
    seccion.page_width,seccion.page_height=Inches(8.5),Inches(11)
    seccion.top_margin,seccion.bottom_margin=Inches(1.15),Inches(.7)
    seccion.left_margin=seccion.right_margin=Inches(.65)
    seccion.header_distance=Inches(.25)
    normal=doc.styles['Normal'];normal.font.name='Calibri';normal.font.size=Pt(10)
    normal.paragraph_format.space_after=Pt(7)
    for nombre,tamano in [('Title',18),('Heading 1',13)]:
        estilo=doc.styles[nombre];estilo.font.color.rgb=RGBColor(0,0,0);estilo.font.size=Pt(tamano)
        for borde in estilo.element.xpath('.//w:pBdr'):
            borde.getparent().remove(borde)
    cab=seccion.header.paragraphs[0]
    cab.style=doc.styles['Normal']
    cab.paragraph_format.tab_stops.add_tab_stop(Inches(7.1),WD_TAB_ALIGNMENT.RIGHT)
    cab.add_run().add_picture(str(settings.BASE_DIR/'static/assets/Ati.png'),height=Inches(.6))
    cab.add_run('\t').add_picture(str(settings.BASE_DIR/'static/assets/DIF.png'),width=Inches(1.25))
    pie=seccion.footer.paragraphs[0];pie.text='Sistema Municipal DIF · Atizapán de Zaragoza · Estancias Infantiles'
    for i,(tipo,titulo) in enumerate(ORDEN):
        encabezado=doc.add_paragraph(titulo,style='Title')
        encabezado.paragraph_format.keep_with_next=True
        encabezado.paragraph_format.page_break_before=bool(i)
        campos,lista=contenido(tipo,d,contactos)
        for etiqueta,valor in campos:
            p=doc.add_paragraph();p.add_run(etiqueta+': ').bold=True;p.add_run(str(valor or 'No registrado'))
        if tipo=='compromiso':
            for texto in ('Revisaré diariamente el estado de salud del menor antes de asistir.','No llevaré al menor cuando presente síntomas de enfermedad.','Presentaré el alta médica cuando corresponda.','Informaré las enfermedades infectocontagiosas.'):
                doc.add_paragraph(texto)
        for indice,c in enumerate(lista):
            doc.add_heading(c.nombre,1)
            detalle=doc.add_paragraph(f'Parentesco: {c.parentesco}\nDomicilio: {c.domicilio}\nTeléfono celular: {c.telefono}')
            detalle.paragraph_format.keep_together=True
            detalle.paragraph_format.keep_with_next=bool(c.foto) or indice==len(lista)-1
            if c.foto:
                foto=doc.add_paragraph();foto.paragraph_format.keep_with_next=indice==len(lista)-1
                imagen=foto.add_run().add_picture(BytesIO(bytes(c.foto)),width=Inches(.7))
                if imagen.height>Inches(.9):
                    imagen.width=int(imagen.width*Inches(.9)/imagen.height)
                    imagen.height=Inches(.9)
        if tipo in ('contactos','emergencias','recogida','constancia') and not lista:
            doc.add_paragraph('Sin personas registradas para esta modalidad de autorización.')
        doc.add_paragraph('Nombre y firma del tutor o tutora legal').paragraph_format.keep_with_next=True
        doc.add_paragraph(d['nombre_responsable']+'\nFirma: ____________________________________').paragraph_format.keep_together=True
        if tipo=='constancia':
            doc.add_paragraph('Nombre y firma del personal responsable: ____________________________________')
    salida=BytesIO();doc.save(salida);return salida.getvalue()


def plantilla_original(formato,d):
    if formato.nombre.lower().endswith('.docx'):
        doc=Document(BytesIO(bytes(formato.contenido)))
        rellenados=0;pendientes=set()
        def rellenar(parrafos):
            nonlocal rellenados
            for p in parrafos:
                for coincidencia in reversed(list(re.finditer(r'\{\{([a-zA-Z0-9_]+)\}\}',p.text))):
                    if coincidencia.group(1) not in d:
                        pendientes.add(coincidencia.group(1))
                        continue
                    inicio,fin=coincidencia.span();posicion=0;primero=ultimo=None
                    for indice,run in enumerate(p.runs):
                        siguiente=posicion+len(run.text)
                        if primero is None and posicion<=inicio<siguiente:
                            primero=(indice,inicio-posicion)
                        if posicion<fin<=siguiente:
                            ultimo=(indice,fin-posicion);break
                        posicion=siguiente
                    if primero is None or ultimo is None:
                        continue
                    i,a=primero;j,b=ultimo;dato=d[coincidencia.group(1)];valor=('Sí' if dato else 'No') if isinstance(dato,bool) else str(dato)
                    if i==j:
                        p.runs[i].text=p.runs[i].text[:a]+valor+p.runs[i].text[b:]
                    else:
                        p.runs[i].text=p.runs[i].text[:a]+valor
                        for k in range(i+1,j):p.runs[k].text=''
                        p.runs[j].text=p.runs[j].text[b:]
                    rellenados+=1
        rellenar(doc.paragraphs)
        for tabla in doc.tables:
            for fila in tabla.rows:
                for celda in fila.cells:rellenar(celda.paragraphs)
        for seccion in doc.sections:
            rellenar(seccion.header.paragraphs);rellenar(seccion.footer.paragraphs)
        if not rellenados or pendientes:
            raise ValueError('El formato Word necesita marcadores de captura configurados.')
        salida=BytesIO();doc.save(salida)
        return convertir_pdf(salida.getvalue())
    reader=PdfReader(BytesIO(bytes(formato.contenido)))
    campos=reader.get_fields() or {}
    if any(campo.get('/FT')=='/Sig' and campo.get('/V') for campo in campos.values()):
        raise ValueError('Utiliza una plantilla en blanco; los documentos firmados se integran al expediente individual.')
    mapeo=formato.mapeo_campos or {nombre:nombre for nombre in campos if nombre in d}
    if not isinstance(mapeo,dict):
        raise ValueError('Revisa la configuración de los campos del formato original.')
    if not campos or not mapeo or any(nombre not in campos or clave not in d for nombre,clave in mapeo.items()):
        raise ValueError('El formato original necesita campos de captura configurados.')
    writer=PdfWriter();writer.clone_document_from_reader(reader)
    datos_pdf={nombre:'/Off' if campo.get('/FT')=='/Btn' else '' for nombre,campo in campos.items()}
    for nombre,clave in mapeo.items():
        valor=d[clave]
        if campos[nombre].get('/FT')=='/Btn':
            estados=[v for v in campos[nombre].get('/_States_',[]) if v!='/Off']
            datos_pdf[nombre]=estados[0] if valor and estados else '/Off'
        else:
            datos_pdf[nombre]=str(valor)
    writer.update_page_form_field_values(None,datos_pdf,auto_regenerate=False,flatten=True)
    writer.remove_annotations(subtypes='/Widget')
    writer._root_object.pop(NameObject('/AcroForm'),None)
    salida=BytesIO();writer.write(salida);return salida.getvalue()


def unir_pdf(documentos):
    writer=PdfWriter()
    for contenido_pdf in documentos:
        writer.append(PdfReader(BytesIO(bytes(contenido_pdf))))
    salida=BytesIO();writer.write(salida);return salida.getvalue()


def generar(registro):
    d=valores(registro);contactos=list(registro.contactos.all())
    plantillas={f.tipo:f for f in FormatoEstancia.objects.all()}
    firmados={f.tipo:f for f in registro.documentos.filter(es_generado=False)}
    documentos=[]
    for tipo,titulo in ORDEN:
        if tipo in firmados:
            pdf=bytes(firmados[tipo].contenido)
        elif tipo in plantillas:
            pdf=plantilla_original(plantillas[tipo],d)
        else:
            pdf=pdf_base(tipo,titulo,d,contactos)
        documentos.append((tipo,titulo+'.pdf',pdf,tipo not in firmados))
    return documentos,unir_pdf([p[2] for p in documentos]),word_base(d,contactos)
