from datetime import time
from django.db import migrations


def preparar(apps, schema_editor):
    db=schema_editor.connection.alias
    Direccion=apps.get_model('ciudadanos','Direccion')
    Tramite=apps.get_model('ciudadanos','Tramite')
    Sede=apps.get_model('ciudadanos','SedeSocial')
    Actividad=apps.get_model('ciudadanos','ActividadComunitaria')
    Horario=apps.get_model('ciudadanos','HorarioComunitario')
    direccion,_=Direccion.objects.using(db).get_or_create(nombre='Centros de Desarrollo Comunitario')
    tramite,_=Tramite.objects.using(db).get_or_create(nombre='Talleres, capacitaciones y actividades',
        defaults=dict(direccion=direccion,tiempo='Según actividad',costo='Consultar en sede',modalidad='Presencial'))
    tramite.es_centro_comunitario=True;tramite.save(using=db,update_fields=['es_centro_comunitario'])
    fuentes=[
        ('Procuraduría Municipal de Niñas, Niños y Adolescentes (DIF Central)','Av. Ruiz Cortines s/n esq. Acambay, Col. Lomas de Atizapán'),
        ('DIF Subsistema Emiliano Zapata','Av. Emiliano Zapata s/n, Col. Emiliano Zapata'),
        ('DIF Subsistema San Lorenzo','Pedro Guzmán 17, Col. Lomas de San Lorenzo'),
    ]
    sedes=[Sede.objects.using(db).get_or_create(nombre=nombre,defaults={'direccion':domicilio})[0] for nombre,domicilio in fuentes]
    for nombre,categoria,descripcion,cupo,turnos in [
        ('Manualidades','taller','Propuesta inicial de taller de manualidades. Sujeta a confirmación por el centro.',15,[(0,0,10,0,11,30),(1,2,10,0,11,30)]),
        ('Computación básica','capacitacion','Propuesta inicial de capacitación en habilidades digitales. Sujeta a confirmación por el centro.',12,[(1,1,11,0,12,30),(2,3,11,0,12,30)]),
        ('Activación física','actividad','Propuesta inicial de actividad física comunitaria. Sujeta a confirmación por el centro.',20,[(2,0,9,0,10,0),(0,4,9,0,10,0)]),
    ]:
        actividad,_=Actividad.objects.using(db).get_or_create(nombre=nombre,defaults={'categoria':categoria,'descripcion':descripcion})
        for sede,dia,hi,mi,hf,mf in turnos:
            Horario.objects.using(db).get_or_create(actividad=actividad,sede=sedes[sede],dia=dia,inicio=time(hi,mi),
                defaults={'fin':time(hf,mf),'cupo':cupo,'confirmado':False})
    CT=apps.get_model('contenttypes','ContentType')
    P=apps.get_model('auth','Permission')
    G=apps.get_model('auth','Group')
    ct,_=CT.objects.using(db).get_or_create(app_label='ciudadanos',model='solicitud')
    permiso,_=P.objects.using(db).get_or_create(content_type=ct,codename='atender_comunitario',
        defaults={'name':'Puede gestionar reservas y asistencia de Centros de Desarrollo Comunitario'})
    grupo,_=G.objects.using(db).get_or_create(name='Centros de Desarrollo Comunitario')
    grupo.permissions.add(permiso)


class Migration(migrations.Migration):
    dependencies=[('ciudadanos','0021_actividadcomunitaria_alter_solicitud_options_and_more')]
    operations=[migrations.RunPython(preparar,migrations.RunPython.noop)]
