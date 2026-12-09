from datetime import time
from django.db import migrations


def configurar(apps, schema_editor):
    alias=schema_editor.connection.alias
    Tramite=apps.get_model('ciudadanos','Tramite')
    Sede=apps.get_model('ciudadanos','SedeSocial')
    Horario=apps.get_model('ciudadanos','HorarioSocial')
    for tramite in Tramite.objects.using(alias).filter(servicio_procuraduria='psicologia'):
        sedes=list(Sede.objects.using(alias).filter(activa=True,horariosocial__tramite=tramite).distinct())
        if not sedes:
            sede,_=Sede.objects.using(alias).get_or_create(nombre='Sistema Municipal DIF',defaults={'direccion':'Atizapán de Zaragoza, Estado de México','activa':True})
            sedes=[sede]
        Horario.objects.using(alias).filter(tramite=tramite).delete()
        for sede in sedes:
            for dia in range(5):
                Horario.objects.using(alias).create(tramite=tramite,sede=sede,dia=dia,inicio=time(9),fin=time(17),duracion=60,cupo=1)


class Migration(migrations.Migration):
    dependencies=[('ciudadanos','0033_estudio_sedes_inasistencia')]
    operations=[migrations.RunPython(configurar,migrations.RunPython.noop)]
