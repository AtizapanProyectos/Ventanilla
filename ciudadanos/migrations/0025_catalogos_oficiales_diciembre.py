from datetime import time
from django.db import migrations
from ._catalogo_cdc_diciembre import CATALOGO


def cargar(apps, schema_editor):
    db=schema_editor.connection.alias
    A=apps.get_model('ciudadanos','ActividadComunitaria')
    S=apps.get_model('ciudadanos','SedeSocial')
    H=apps.get_model('ciudadanos','HorarioComunitario')
    O=apps.get_model('ciudadanos','OfertaComunitaria')
    T=apps.get_model('ciudadanos','Tramite')
    HS=apps.get_model('ciudadanos','HorarioSocial')
    # Retirar exclusivamente la programación inicial propuesta; conservar reservas e historial.
    H.objects.using(db).filter(oferta__isnull=True,actividad__nombre__in=[
        'Manualidades','Computación básica','Activación física'],sede__nombre__in=[
        'Procuraduría Municipal de Niñas, Niños y Adolescentes (DIF Central)',
        'DIF Subsistema Emiliano Zapata','DIF Subsistema San Lorenzo']).update(activo=False)
    A.objects.using(db).filter(nombre='Computación básica').update(activa=False)
    sede=None;responsable=''
    def hora(valor):
        h,m=map(int,valor.split(':'))
        return time(h+12 if 1<=h<=7 else h,m)
    dias=('Lunes','Martes','Miércoles','Jueves','Viernes')
    for linea in CATALOGO.strip().splitlines():
        if linea.startswith('#') or sede is None:
            nombre,responsable=linea.lstrip('#').split('|')
            direccion='Dirección pendiente de confirmar con la sede'
            if nombre=='CDC Central':
                direccion='Av. Ruiz Cortines s/n esq. Acambay, Col. Lomas de Atizapán'
            elif nombre=='CDC Subsistema Emiliano Zapata':
                direccion='Av. Emiliano Zapata s/n, Col. Emiliano Zapata'
            elif nombre=='CDC Lomas de San Lorenzo':
                direccion='Pedro Guzmán 17, Col. Lomas de San Lorenzo'
            sede,_=S.objects.using(db).get_or_create(nombre=nombre,defaults={'direccion':direccion})
            continue
        nombre,dias_raw,texto=linea.split('|')
        precio='$250 MXN al mes' if nombre=='Panadería' else '$150 MXN al mes'
        actividad,_=A.objects.using(db).update_or_create(nombre=nombre,defaults={
            'descripcion':'Actividad incluida en el catálogo CDC. Pago mensual en efectivo directamente al profesor de la sede.',
            'costo':precio+' · Pago en efectivo al profesor de la sede','activa':True})
        oferta,_=O.objects.using(db).get_or_create(actividad=actividad,sede=sede,
            dias=', '.join(dias[int(d)] for d in dias_raw),horario_texto=texto,
            defaults={'responsable':responsable})
        if '-' not in texto:
            continue
        inicio,fin=map(hora,texto.split('-'))
        for d in dias_raw:
            H.objects.using(db).update_or_create(actividad=actividad,sede=sede,dia=int(d),inicio=inicio,
                defaults={'fin':fin,'cupo':15,'confirmado':False,'activo':True,'oferta':oferta})
    # El folleto de estancias no trae nuevas horas: conservar agenda anterior.
    S.objects.using(db).filter(nombre='Maestro Santiago Enríquez de Rivera (DIF Central)').update(telefono='5591484601 ext. 4609')
    indicaciones=(
        'Inscripción: $250. Presentar dos copias: acta de nacimiento; CURP del menor y tutor o tutora; '
        'cartilla de vacunación; cuatro fotografías infantiles del menor con nombre al reverso; '
        'tres fotografías a color de personas autorizadas para recogerlo (pueden agregarse dos contactos de emergencia; '
        'copia de identificación cuando corresponda); comprobante de domicilio; certificado médico y estudios '
        'de laboratorio (copro en serie III, exudado faríngeo y tipo de sangre), original y copia; formatos de la dirección escolar; '
        'estudio socioeconómico y comprobante de pago. Llevar dos fólderes beige tamaño oficio, dos portahojas carta, '
        'dos portahojas oficio y un bolígrafo azul.\n'
        'Estudio socioeconómico: $65. Presentar una copia de acta de nacimiento y CURP del menor; '
        'identificación del tutor o tutora; comprobante de domicilio y comprobante de ingresos de responsables.')
    T.objects.using(db).filter(servicio_estancia='inscripcion').update(costo='$250 MXN de inscripción',indicaciones=indicaciones)
    fuentes=[
        ('Procuraduría Municipal de Niñas, Niños y Adolescentes (DIF Central)','Av. Ruiz Cortines s/n esq. Acambay, Col. Lomas de Atizapán','5591484601 ext. 4607',18),
        ('DIF Subsistema Emiliano Zapata','Av. Emiliano Zapata s/n, Col. Emiliano Zapata','5515799843',17),
        ('DIF Subsistema San Lorenzo','Pedro Guzmán 17, Col. Lomas de San Lorenzo','5575921311',17),
        ('Unidad de Atención Psicológica Integral de Niñas, Niños y Adolescentes','Av. Océano Pacífico 80, Col. Lomas Lindas (estacionamiento SAPASA)','',18),
    ]
    for nombre,direccion,telefono,fin in fuentes:
        sede,_=S.objects.using(db).update_or_create(nombre=nombre,defaults={'direccion':direccion,'telefono':telefono})
        for tramite in T.objects.using(db).filter(servicio_procuraduria__in=['psicologia','socioeconomico']):
            prev=HS.objects.using(db).filter(tramite=tramite,sede=sede).first()
            duracion=prev.duracion if prev else 45 if tramite.servicio_procuraduria=='psicologia' else 30
            HS.objects.using(db).filter(tramite=tramite,sede=sede).delete()
            for dia in range(5):
                HS.objects.using(db).create(tramite=tramite,sede=sede,dia=dia,inicio=time(9),fin=time(fin),duracion=duracion,cupo=1)


class Migration(migrations.Migration):
    dependencies=[('ciudadanos','0024_ofertacomunitaria_horariocomunitario_oferta')]
    operations=[migrations.RunPython(cargar,migrations.RunPython.noop)]
